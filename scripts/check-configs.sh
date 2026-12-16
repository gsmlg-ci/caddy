#!/usr/bin/env bash
set -euo pipefail

binary=$(realpath "${1:?usage: check-configs.sh /path/to/caddy}")
cd "$(dirname "$0")/../examples"
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
export XDG_CONFIG_HOME="$scratch/config" XDG_DATA_HOME="$scratch/data"
export GODEBUG=http2xconnect=1 PROXY_USER=example
PROXY_PASSWORD=$(openssl rand -hex 32)
VPN_TOKEN=$(openssl rand -hex 32)
VPN_BACKUP_TOKEN=$(openssl rand -hex 32)
export PROXY_PASSWORD VPN_TOKEN VPN_BACKUP_TOKEN
unset VPN_CLIENT_CONFIG

for file in Caddyfile.*; do
  echo "Checking $file"
  "$binary" fmt "$file" | diff -u "$file" -
  "$binary" validate --adapter caddyfile --config "$file"
done
for config in vpn-client*.json; do
  echo "Checking $config"
  export VPN_CLIENT_CONFIG="./$config"
  "$binary" validate --adapter caddyfile --config Caddyfile.vpn-client
  "$binary" adapt --adapter caddyfile --config Caddyfile.vpn-client |
    jq -e --slurpfile example "$config" '.apps.vpn.clients.workstation | contains($example[0])' > /dev/null
done

check_privacy() {
  local handler=$1 config=$2 via=$3 ip=$4
  "$binary" adapt --validate --adapter caddyfile --config "$config" |
    jq -e --arg handler "$handler" --argjson via "$via" --argjson ip "$ip" '
      [.. | objects | select(.handler == $handler)] |
      length == 1 and .[0].hide_via == $via and .[0].hide_ip == $ip
    ' > /dev/null
}

for handler in forward_proxy proxy_server; do
  example="Caddyfile.${handler/_/-}"
  check_privacy "$handler" "$example" true true
  sed 's/hide_via true/hide_via/; s/hide_ip true/hide_ip false/' "$example" > "$scratch/privacy"
  check_privacy "$handler" "$scratch/privacy" true false
  sed 's/hide_via true/hide_via false/; s/hide_ip true/hide_ip/' "$example" > "$scratch/privacy"
  check_privacy "$handler" "$scratch/privacy" false true
done

reject_config() {
  if "$binary" adapt --adapter caddyfile --config "$scratch/legacy" > /dev/null 2>"$scratch/err"; then
    echo "Expected configuration error: $1" >&2
    exit 1
  fi
  jq -er '.msg' "$scratch/err" | grep -F "$1"
}

sed '/basic_auth/d' Caddyfile.forward-proxy > "$scratch/legacy"
reject_config 'forward proxy requires basic_auth'
sed 's/forward_proxy proxy.example.com/forward_proxy/' Caddyfile.forward-proxy > "$scratch/legacy"
reject_config 'forward proxy requires its TLS domain name'
for option in upstream acl; do
  awk -v opt="$option" '{ print } /basic_auth/ { print opt }' Caddyfile.forward-proxy > "$scratch/legacy"
  reject_config "unknown forward proxy option \"$option\""
done
for option in hide_ip hide_via; do
  sed "s/$option true/$option invalid/" Caddyfile.forward-proxy > "$scratch/legacy"
  reject_config "$option expects true or false"
  awk -v opt="$option" '{ print } /basic_auth/ { print opt }' Caddyfile.forward-proxy > "$scratch/legacy"
  reject_config "$option can only be specified once"
done
