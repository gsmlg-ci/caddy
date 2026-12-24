#!/usr/bin/env bash
# Check a local build against its matching caddy-plugins checkout.
set -euo pipefail
binary=$(realpath "${1:?usage: check-vpn-mtls.sh /path/to/caddy}")
plugins=$(realpath "${CADDY_PLUGINS_DIR:?set CADDY_PLUGINS_DIR to the plugin checkout}")
cd "$(dirname "$0")/../examples"
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
export XDG_CONFIG_HOME="$scratch/config" XDG_DATA_HOME="$scratch/data"
export GODEBUG=http2xconnect=1 VPN_CADDY_BINARY="$binary" VPN_GO_CLIENT="$scratch/client"

# Use temporary material for validation only. The integration tests generate
# their own independent server and node chains for the real handshakes.
export VPN_CLIENT_CA_FILE="$scratch/ca.pem"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 1 \
  -subj '/CN=local test CA' -addext basicConstraints=critical,CA:TRUE \
  -keyout "$scratch/ca.key" -out "$VPN_CLIENT_CA_FILE"
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
  -subj '/CN=laptop' -keyout "$scratch/laptop.key" -out "$scratch/laptop.csr"
openssl x509 -req -in "$scratch/laptop.csr" -days 1 -CA "$VPN_CLIENT_CA_FILE" \
  -CAkey "$scratch/ca.key" -set_serial 2 -out "$scratch/laptop-chain.pem" \
  -extfile <(printf 'subjectAltName=DNS:laptop.nodes.example.com\nextendedKeyUsage=clientAuth\n')
"$binary" fmt vpn-mtls/Caddyfile | diff -u vpn-mtls/Caddyfile -
"$binary" validate --adapter caddyfile --config vpn-mtls/Caddyfile
export VPN_CLIENT_CONFIG="$scratch/client.json"
sed "s|/etc/caddy/vpn/|$scratch/|g" vpn-mtls/client.json > "$VPN_CLIENT_CONFIG"
"$binary" validate --adapter caddyfile --config Caddyfile.vpn-client
go build -C "$plugins" -mod=readonly -o "$VPN_GO_CLIENT" ./cmd/caddy-vpn-client
"$VPN_GO_CLIENT" --config "$VPN_CLIENT_CONFIG" validate

go test -C "$plugins" -count=1 -mod=readonly -race ./vpn/integration \
  -run '^TestCaddyBinaryMTLS' -v | tee "$scratch/mtls.log"
for name in SharedPortAndReload ManagedCertificate; do
  grep -q "^--- PASS: TestCaddyBinaryMTLS$name " "$scratch/mtls.log"
done
grep -q 'forward_proxy=true, Go CLI=true' "$scratch/mtls.log"
