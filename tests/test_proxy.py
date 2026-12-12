import asyncio
import base64
import unittest
from unittest.mock import patch

import proxy
from proxy import _authorized, _destination_allowed, _handle, _parse_authority


class ProxyHelperTests(unittest.TestCase):
    def setUp(self):
        self.username = "random-proxy-user"
        self.password = "random-proxy-password-value"

    def test_basic_proxy_auth_requires_both_credentials(self):
        encoded = base64.b64encode((self.username + ":" + self.password).encode()).decode()
        self.assertTrue(_authorized("Basic " + encoded, self.username, self.password))
        wrong_password = base64.b64encode((self.username + ":wrong").encode()).decode()
        self.assertFalse(_authorized("Basic " + wrong_password, self.username, self.password))
        wrong_username = base64.b64encode(("wrong:" + self.password).encode()).decode()
        self.assertFalse(_authorized("Basic " + wrong_username, self.username, self.password))

    def test_reject_missing_malformed_and_bearer_auth(self):
        self.assertFalse(_authorized(None, self.username, self.password))
        self.assertFalse(_authorized("Basic not-base64!", self.username, self.password))
        self.assertFalse(_authorized("Bearer anything", self.username, self.password))

    def test_parse_authority(self):
        self.assertEqual(_parse_authority("example.com:443"), ("example.com", 443))
        self.assertEqual(_parse_authority("[2001:db8::1]:8443"), ("2001:db8::1", 8443))
        with self.assertRaises(ValueError):
            _parse_authority("example.com")
        with self.assertRaises(ValueError):
            _parse_authority("user@example.com:443")

    def test_private_destinations_are_always_blocked(self):
        self.assertTrue(_destination_allowed("8.8.8.8"))
        self.assertFalse(_destination_allowed("127.0.0.1"))
        self.assertFalse(_destination_allowed("10.1.2.3"))


class ProxyIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.username = "integration-random-user"
        self.password = "integration-random-password"
        self.origin_requests = []
        self.origin = await asyncio.start_server(self._origin_handler, "127.0.0.1", 0)
        self.origin_port = self.origin.sockets[0].getsockname()[1]
        self.proxy = await asyncio.start_server(
            lambda reader, writer: _handle(reader, writer, self.username, self.password, 3),
            "127.0.0.1",
            0,
        )
        self.proxy_port = self.proxy.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.proxy.close()
        self.origin.close()
        await self.proxy.wait_closed()
        await self.origin.wait_closed()

    async def _origin_handler(self, reader, writer):
        try:
            headers = await reader.readuntil(b"\r\n\r\n")
            body = await reader.readexactly(4)
            self.origin_requests.append((headers, body))
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def test_expect_100_continue_does_not_deadlock(self):
        async def local_test_destination(host, port):
            return await asyncio.open_connection("127.0.0.1", self.origin_port)

        reader, writer = await asyncio.open_connection("127.0.0.1", self.proxy_port)
        encoded = base64.b64encode((self.username + ":" + self.password).encode()).decode()
        request = (
            f"POST http://127.0.0.1:{self.origin_port}/upload HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.origin_port}\r\n"
            f"Proxy-Authorization: Basic {encoded}\r\n"
            "Content-Length: 4\r\n"
            "Expect: 100-continue\r\n\r\n"
        )
        with patch.object(proxy, "_open_destination", local_test_destination):
            writer.write(request.encode())
            await writer.drain()

            interim = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 2)
            self.assertEqual(interim, b"HTTP/1.1 100 Continue\r\n\r\n")
            writer.write(b"data")
            await writer.drain()
            response = await asyncio.wait_for(reader.read(), 2)
        writer.close()
        await writer.wait_closed()

        self.assertIn(b"200 OK", response)
        self.assertTrue(response.endswith(b"ok"))
        self.assertEqual(len(self.origin_requests), 1)
        headers, body = self.origin_requests[0]
        self.assertNotIn(b"Expect:", headers)
        self.assertEqual(body, b"data")

    async def test_destination_connect_timeout_returns_504(self):
        async def slow_open_destination(host, port):
            await asyncio.sleep(1)

        encoded = base64.b64encode((self.username + ":" + self.password).encode()).decode()
        timeout_server = await asyncio.start_server(
            lambda reader, writer: _handle(reader, writer, self.username, self.password, 0.05),
            "127.0.0.1",
            0,
        )
        timeout_port = timeout_server.sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection("127.0.0.1", timeout_port)
        request = (
            "CONNECT example.com:443 HTTP/1.1\r\n"
            f"Proxy-Authorization: Basic {encoded}\r\n\r\n"
        )
        with patch.object(proxy, "_open_destination", slow_open_destination):
            writer.write(request.encode())
            await writer.drain()
            response = await asyncio.wait_for(reader.read(), 2)
        writer.close()
        await writer.wait_closed()
        timeout_server.close()
        await timeout_server.wait_closed()
        self.assertIn(b"504 Gateway Timeout", response)
        self.assertNotIn(b"502 Bad Gateway", response)


if __name__ == "__main__":
    unittest.main()
