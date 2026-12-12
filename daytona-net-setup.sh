#!/usr/bin/env bash
# Download, then run with: source ./daytona-net-setup.sh

_daytona_setup_sourced=0
if [[ "${BASH_SOURCE[0]}" != "$0" ]]; then
  _daytona_setup_sourced=1
fi

daytona_net_setup() {
  local host port proxy_username proxy_password proxy_url current_user current_group tmp_file backup_file

  printf '%s\n' 'Daytona outbound proxy setup (Railway TCP Proxy)'
  read -r -p 'Railway TCP proxy host (hostname only): ' host || return 1
  read -r -p 'Railway TCP proxy port: ' port || return 1
  read -r -p 'Proxy username from Railway logs: ' proxy_username || return 1
  read -r -s -p 'Proxy password from Railway logs: ' proxy_password || return 1
  printf '\n'

  if [[ -z "$host" || -z "$port" || -z "$proxy_username" || -z "$proxy_password" ]]; then
    printf '%s\n' 'Error: host, port, username, and password are all required.' >&2
    return 1
  fi

  if ! command -v python3 >/dev/null 2>&1; then
    printf '%s\n' 'Error: python3 is required to safely encode proxy credentials.' >&2
    return 1
  fi

  proxy_url=$(python3 - "$host" "$port" "$proxy_username" "$proxy_password" <<'PY'
import ipaddress
import re
import sys
from urllib.parse import quote

host, port_text, username, password = sys.argv[1:]
if not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
    raise SystemExit("Invalid TCP port; enter a number from 1 to 65535.")

if host.startswith("[") and host.endswith("]"):
    try:
        host = f"[{ipaddress.IPv6Address(host[1:-1]).compressed}]"
    except ValueError:
        raise SystemExit("Invalid bracketed IPv6 address.")
else:
    if ":" in host or not re.fullmatch(r"[A-Za-z0-9.-]+", host):
        raise SystemExit("Enter a hostname only (no scheme, port, path, or credentials).")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        raise SystemExit("Invalid proxy hostname.")
    if len(host) > 253 or host.startswith(".") or host.endswith(".") or ".." in host:
        raise SystemExit("Invalid proxy hostname.")

user_part = quote(username, safe="")
password_part = quote(password, safe="")
print(f"http://{user_part}:{password_part}@{host}:{int(port_text)}")
PY
  ) || return 1

  current_user=$(id -un) || return 1
  current_group=$(id -gn) || return 1
  tmp_file=$(mktemp) || return 1
  chmod 600 "$tmp_file" || { rm -f "$tmp_file"; return 1; }

  cat > "$tmp_file" <<EOF
# Proxy environment configured by Daytona-Proxy setup.
# Credentials are stored in this file; keep it restricted to this Unix user.
export HTTP_PROXY='$proxy_url'
export HTTPS_PROXY='$proxy_url'
export http_proxy='$proxy_url'
export https_proxy='$proxy_url'
export NO_PROXY="\${NO_PROXY:-localhost,127.0.0.1,::1}"
export no_proxy="\$NO_PROXY"
EOF

  if [[ -e /etc/profile.d/daytona-net.sh ]]; then
    backup_file="/etc/profile.d/daytona-net.sh.bak.$(date +%Y%m%d%H%M%S)"
    if [[ "$EUID" -eq 0 ]]; then
      cp -p /etc/profile.d/daytona-net.sh "$backup_file" && chmod 600 "$backup_file" || { rm -f "$tmp_file"; return 1; }
    elif command -v sudo >/dev/null 2>&1; then
      sudo cp -p /etc/profile.d/daytona-net.sh "$backup_file" && sudo chmod 600 "$backup_file" || { rm -f "$tmp_file"; return 1; }
    else
      printf '%s\n' 'Error: root/sudo is required to back up the existing profile file.' >&2
      rm -f "$tmp_file"
      return 1
    fi
    printf 'Existing profile file backed up to %s\n' "$backup_file"
  fi

  if [[ "$EUID" -eq 0 ]]; then
    install -d -m 755 /etc/profile.d || { rm -f "$tmp_file"; return 1; }
    install -o "$current_user" -g "$current_group" -m 600 "$tmp_file" /etc/profile.d/daytona-net.sh || { rm -f "$tmp_file"; return 1; }
  elif command -v sudo >/dev/null 2>&1; then
    sudo -v || { rm -f "$tmp_file"; return 1; }
    sudo install -d -m 755 /etc/profile.d || { rm -f "$tmp_file"; return 1; }
    sudo install -o "$current_user" -g "$current_group" -m 600 "$tmp_file" /etc/profile.d/daytona-net.sh || { rm -f "$tmp_file"; return 1; }
  else
    printf '%s\n' 'Error: root or sudo is required to write /etc/profile.d/daytona-net.sh.' >&2
    rm -f "$tmp_file"
    return 1
  fi

  rm -f "$tmp_file"
  # shellcheck disable=SC1091
  source /etc/profile.d/daytona-net.sh || return 1
  printf '%s\n' 'Proxy variables are now active in this shell and saved for future login shells.'
  printf 'Configured proxy endpoint: %s:%s\n' "$host" "$port"
  printf '%s\n' 'Credentials were not displayed by this setup script.'
}

daytona_net_setup
_daytona_setup_status=$?
unset -f daytona_net_setup

if [[ "$_daytona_setup_sourced" -eq 0 ]]; then
  if [[ "$_daytona_setup_status" -eq 0 ]]; then
    printf '%s\n' 'Note: this script ran as a child process. For immediate access in your current shell, run:'
    printf '%s\n' '  source /etc/profile.d/daytona-net.sh'
  fi
  exit "$_daytona_setup_status"
fi

unset _daytona_setup_sourced
return "$_daytona_setup_status"
