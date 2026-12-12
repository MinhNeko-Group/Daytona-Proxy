#!/usr/bin/env python3
"""Small authenticated HTTP/HTTPS CONNECT forward proxy for Daytona."""
from __future__ import annotations

import asyncio
import base64
import binascii
import hmac
import ipaddress
import logging
import os
import socket
import sys
from urllib.parse import urlsplit

LOG = logging.getLogger("daytona_proxy")


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


def _valid_token(token: str) -> bool:
    return len(token) >= 24


def _authorized(header_value: str | None, token: str) -> bool:
    if not header_value:
        return False
    scheme, _, credential = header_value.partition(" ")
    if scheme.lower() == "bearer":
        return hmac.compare_digest(credential.strip(), token)
    if scheme.lower() != "basic":
        return False
    try:
        decoded = base64.b64decode(credential.strip(), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return False
    username, separator, password = decoded.partition(":")
    # Common proxy URLs are http://TOKEN@proxy:port; user:password is also accepted.
    return hmac.compare_digest(username, token) or (bool(separator) and hmac.compare_digest(password, token))


def _parse_authority(authority: str) -> tuple[str, int]:
    parsed = urlsplit("//" + authority)
    if parsed.username is not None or parsed.password is not None or not parsed.hostname or parsed.path or parsed.query or parsed.fragment:
        raise ValueError("invalid authority")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("invalid port") from exc
    if port is None or not 1 <= port <= 65535:
        raise ValueError("port is required")
    return parsed.hostname, port


def _destination_allowed(address: str, allow_private: bool) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    return allow_private or ip.is_global


async def _open_destination(host: str, port: int, allow_private: bool) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    loop = asyncio.get_running_loop()
    records = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    candidates: list[tuple[int, int, int, str, tuple]] = []
    for family, socktype, proto, canonname, sockaddr in records:
        address = sockaddr[0]
        if _destination_allowed(address, allow_private):
            candidates.append((family, socktype, proto, canonname, sockaddr))
    if not candidates:
        raise PermissionError("destination resolves only to non-public addresses")

    last_error: OSError | None = None
    for family, socktype, proto, _canonname, sockaddr in candidates:
        sock = socket.socket(family, socktype, proto)
        sock.setblocking(False)
        try:
            await loop.sock_connect(sock, sockaddr)
            return await asyncio.open_connection(sock=sock)
        except OSError as exc:
            last_error = exc
            sock.close()
    raise last_error or OSError("could not connect to destination")


async def _write_error(writer: asyncio.StreamWriter, status: int, message: str, *, auth: bool = False) -> None:
    reason = {400: "Bad Request", 403: "Forbidden", 407: "Proxy Authentication Required", 417: "Expectation Failed", 502: "Bad Gateway", 504: "Gateway Timeout"}.get(status, "Error")
    extra = b"Proxy-Authenticate: Basic realm=\"Daytona-Proxy\"\r\n" if auth else b""
    body = (message + "\n").encode("utf-8")
    writer.write(
        f"HTTP/1.1 {status} {reason}\r\n".encode("ascii")
        + b"Connection: close\r\nContent-Type: text/plain; charset=utf-8\r\n"
        + f"Content-Length: {len(body)}\r\n".encode("ascii")
        + extra + b"\r\n" + body
    )
    await writer.drain()


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, timeout: float) -> None:
    try:
        while data := await asyncio.wait_for(reader.read(65536), timeout):
            writer.write(data)
            await writer.drain()
    finally:
        try:
            writer.write_eof()
        except (OSError, RuntimeError, AttributeError):
            pass


async def _relay_chunked_body(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, timeout: float) -> None:
    while True:
        line = await asyncio.wait_for(reader.readline(), timeout)
        if not line or len(line) > 8192:
            raise ValueError("invalid chunk framing")
        writer.write(line)
        size_text = line.split(b";", 1)[0].strip()
        try:
            size = int(size_text, 16)
        except ValueError as exc:
            raise ValueError("invalid chunk size") from exc
        if size < 0:
            raise ValueError("invalid chunk size")
        if size == 0:
            # Forward optional trailer headers through the terminating blank line.
            while True:
                trailer = await asyncio.wait_for(reader.readline(), timeout)
                if not trailer or len(trailer) > 8192:
                    raise ValueError("invalid chunk trailers")
                writer.write(trailer)
                if trailer in (b"\r\n", b"\n"):
                    return
        else:
            remaining = size + 2  # payload plus CRLF
            while remaining:
                part = await asyncio.wait_for(reader.readexactly(min(65536, remaining)), timeout)
                writer.write(part)
                remaining -= len(part)
        await writer.drain()


async def _relay_request_body(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, headers: dict[str, list[str]], timeout: float) -> None:
    transfer = ",".join(headers.get("transfer-encoding", [])).lower()
    lengths = headers.get("content-length", [])
    if transfer:
        if transfer.strip().split(",")[-1].strip() != "chunked":
            raise ValueError("unsupported transfer encoding")
        if lengths:
            raise ValueError("both transfer-encoding and content-length")
        await _relay_chunked_body(reader, writer, timeout)
        return
    if not lengths:
        return
    if len(set(lengths)) != 1:
        raise ValueError("conflicting content-length values")
    try:
        remaining = int(lengths[0])
    except ValueError as exc:
        raise ValueError("invalid content-length") from exc
    if not 0 <= remaining <= 2**63 - 1:
        raise ValueError("invalid content-length")
    while remaining:
        part = await asyncio.wait_for(reader.readexactly(min(65536, remaining)), timeout)
        writer.write(part)
        remaining -= len(part)
        await writer.drain()


async def _handle(reader: asyncio.StreamReader, client: asyncio.StreamWriter, token: str, allow_private: bool, timeout: float) -> None:
    upstream: asyncio.StreamWriter | None = None
    peer = client.get_extra_info("peername")
    try:
        first = await asyncio.wait_for(reader.readline(), timeout)
        if not first or len(first) > 8192:
            await _write_error(client, 400, "Invalid request line")
            return
        try:
            method, target, version = first.decode("latin-1").rstrip("\r\n").split(" ", 2)
        except ValueError:
            await _write_error(client, 400, "Invalid request line")
            return
        if version not in ("HTTP/1.0", "HTTP/1.1"):
            await _write_error(client, 400, "Unsupported HTTP version")
            return
        raw_headers = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout)
        if len(raw_headers) > 65536:
            await _write_error(client, 400, "Headers too large")
            return
        headers: dict[str, list[str]] = {}
        parsed_headers: list[tuple[str, str]] = []
        for line in raw_headers[:-4].split(b"\r\n"):
            if not line or line[:1] in (b" ", b"\t") or b":" not in line:
                await _write_error(client, 400, "Invalid header")
                return
            name, value = line.split(b":", 1)
            try:
                key = name.decode("ascii").strip()
                val = value.decode("latin-1").strip()
            except UnicodeDecodeError:
                await _write_error(client, 400, "Invalid header")
                return
            if not key or any(ch.isspace() for ch in key):
                await _write_error(client, 400, "Invalid header name")
                return
            lower = key.lower()
            headers.setdefault(lower, []).append(val)
            parsed_headers.append((key, val))

        if not _authorized(headers.get("proxy-authorization", [None])[0], token):
            await _write_error(client, 407, "Proxy authentication required", auth=True)
            return

        expectations = [value.strip().lower() for value in headers.get("expect", [])]
        if any(value != "100-continue" for value in expectations):
            await _write_error(client, 417, "Unsupported expectation")
            return
        expect_continue = bool(expectations)

        is_connect = method.upper() == "CONNECT"
        if is_connect:
            host, port = _parse_authority(target)
        else:
            parsed = urlsplit(target)
            if parsed.scheme.lower() != "http" or not parsed.hostname or parsed.username is not None or parsed.password is not None:
                await _write_error(client, 400, "Use an absolute http:// URL or CONNECT for HTTPS")
                return
            host = parsed.hostname
            try:
                port = 80 if parsed.port is None else parsed.port
            except ValueError:
                await _write_error(client, 400, "Invalid destination port")
                return
            if not 1 <= port <= 65535:
                await _write_error(client, 400, "Invalid destination port")
                return

        try:
            upstream_reader, upstream = await asyncio.wait_for(_open_destination(host, port, allow_private), timeout)
        except PermissionError:
            await _write_error(client, 403, "Destination resolves to a private or reserved IP address")
            return
        except asyncio.TimeoutError:
            await _write_error(client, 504, "Timed out connecting to destination")
            return
        except (OSError, socket.gaierror):
            await _write_error(client, 502, "Could not connect to destination")
            return

        if is_connect:
            client.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await client.drain()
            await asyncio.gather(_pipe(reader, upstream, timeout), _pipe(upstream_reader, client, timeout), return_exceptions=True)
            return

        # Remove hop-by-hop/proxy credentials, including headers nominated by Connection.
        hop = {"connection", "proxy-connection", "proxy-authorization", "keep-alive", "te", "upgrade", "expect"}
        for value in headers.get("connection", []):
            hop.update(part.strip().lower() for part in value.split(","))
        if hop.intersection({"content-length", "transfer-encoding", "host"}):
            await _write_error(client, 400, "Connection header conflicts with message framing")
            return
        request_target = parsed.path or "/"
        if parsed.query:
            request_target += "?" + parsed.query
        outbound = [f"{method} {request_target} {version}\r\n"]
        for key, value in parsed_headers:
            if key.lower() not in hop:
                outbound.append(f"{key}: {value}\r\n")
        outbound.extend(("Connection: close\r\n", "\r\n"))
        upstream.write("".join(outbound).encode("latin-1"))
        await upstream.drain()
        if expect_continue:
            # The client is waiting for this interim response before sending its body.
            # We remove Expect upstream, so the origin will simply read the body.
            client.write(b"HTTP/1.1 100 Continue\r\n\r\n")
            await client.drain()
        await _relay_request_body(reader, upstream, headers, timeout)
        try:
            upstream.write_eof()
        except (OSError, RuntimeError, AttributeError):
            pass
        while data := await asyncio.wait_for(upstream_reader.read(65536), timeout):
            client.write(data)
            await client.drain()
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ValueError) as exc:
        LOG.debug("Malformed request from %s: %s", peer, exc)
        if not client.is_closing():
            try:
                await _write_error(client, 400, "Malformed request")
            except OSError:
                pass
    except TimeoutError:
        if not client.is_closing():
            try:
                await _write_error(client, 504, "Proxy request timed out")
            except OSError:
                pass
    except (ConnectionError, OSError) as exc:
        LOG.debug("Connection error from %s: %s", peer, exc)
    finally:
        if upstream is not None:
            upstream.close()
            try:
                await upstream.wait_closed()
            except OSError:
                pass
        client.close()
        try:
            await client.wait_closed()
        except OSError:
            pass


async def main() -> None:
    token = os.getenv("PROXY_AUTH_TOKEN", "")
    if not _valid_token(token):
        raise SystemExit("Set PROXY_AUTH_TOKEN to a random secret of at least 24 characters.")
    host = os.getenv("PROXY_HOST", "0.0.0.0")
    port = int(os.getenv("PROXY_PORT", os.getenv("PORT", "8080")))
    timeout = float(os.getenv("PROXY_TIMEOUT", "30"))
    allow_private = _env_bool("PROXY_ALLOW_PRIVATE", False)
    if not 1 <= port <= 65535 or timeout <= 0:
        raise SystemExit("PROXY_PORT must be 1..65535 and PROXY_TIMEOUT must be positive.")
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(), format="%(asctime)s %(levelname)s %(message)s")
    server = await asyncio.start_server(
        lambda r, w: _handle(r, w, token, allow_private, timeout),
        host,
        port,
        limit=65536,
    )
    sockets = server.sockets or []
    for sock in sockets:
        LOG.info("Proxy listening on %s (private destinations %s)", sock.getsockname(), "allowed" if allow_private else "blocked")
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
