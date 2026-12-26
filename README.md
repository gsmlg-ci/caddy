# caddy

[![Build](https://github.com/gsmlg-ci/caddy/actions/workflows/build.yml/badge.svg)](https://github.com/gsmlg-ci/caddy/actions/workflows/build.yml)

**[中文配置指南与示例](examples/README.md)** · [Download all example configurations](https://github.com/gsmlg-ci/caddy/releases/download/v2.11.9/caddy-config.tar.gz)

Docker image published to:
- `docker.io/gsmlg/caddy`
- `ghcr.io/gsmlg-dev/caddy`

## Usage

> [!WARNING]
> **Breaking change in v2.11.9** — this build replaces `caddyserver/forwardproxy`
> with the GSMLG handler. [Migrate your proxy configuration](#forward-proxy)
> before upgrading. If you downloaded an earlier build with the same tag,
> pull the image again or download the binaries and verify the new checksums.
> Update any pinned file hashes or image digests.

```bash
# From Docker Hub
docker pull gsmlg/caddy:latest

# From GitHub Container Registry
docker pull ghcr.io/gsmlg-dev/caddy:latest
```

## SecretHub authentication

The `v2.11.9` image and binaries include SecretHub support. The
[Linux example](examples/Caddyfile.secrethub) uses separate Agent sockets
for HTTP Basic and proxy authentication.
The proxy delegates only after TLS SNI and protocol selection. A denied
request receives a challenge, and an unavailable Agent returns 503.
Existing authenticated tunnels stay open until their normal end.

The client certificate verifier supports signed CA and CRL bundles.
Follow the [Agent setup and client PKI guide](https://github.com/gsmlg-dev/secrethub/blob/b3e1780965e18fb42fac339c881d56b5e463f82f/docs/deployment/caddy-authentication.md)
before activating a site. Keep management interfaces behind mandatory mTLS.
Check the assembled binary with `python3 scripts/check-secrethub-auth.py ./caddy`
on Linux with OpenSSL installed.

## Forward proxy

The binary and image include GSMLG's `forward_proxy`, `proxy_server`,
`proxy_client` and `proxy_pac` handlers. The standalone `forward_proxy`
requires a TLS domain and either static `basic_auth` accounts or a single
Linux `secrethub_auth` delegate. It accepts
HTTP/3 and HTTP/2 by default.

The [build manifest](xcaddy.args) pins all GSMLG modules to the same revision.
Check the module version with `caddy list-modules --skip-standard --packages --versions`.
Both `forward_proxy` and `proxy_server` default to `hide_via true` and
`hide_ip true`. Ordinary HTTP forwarding removes Via and common client IP
headers. The two settings can be disabled independently. A bare `hide_via`
or `hide_ip` also enables that setting.

The [workstation relay](examples/Caddyfile.proxy-client) still accepts only loopback peers.
To share it with approved LAN or VPN clients, use the [gateway relay](examples/Caddyfile.proxy-shared)
and set `trusted_clients` to the permitted source CIDRs. The list replaces the
loopback default. The gateway example also limits HTTP to port 80 and CONNECT
to 443 and denies loopback destinations. These [destination controls](https://github.com/gsmlg-dev/caddy-plugins/tree/54eea8849426050987ba87ef7b64c0af9a08ca1e/proxy-server#destination-policy)
are optional. For proxied hostnames the upstream resolves and checks the
destination address. Review the [access rules](examples/README.md#trusted-clients)
before changing the listener.

When upgrading from `caddyserver/forwardproxy`, migrate the Caddyfile before
switching binaries. The GSMLG handler dials destinations directly and
rejects the legacy `upstream` and `acl` options. Review any access controls
previously enforced by an upstream proxy. Upgrade the local relay first so it
supplies `Proxy-Target-Scheme: http` for ordinary HTTP over H2 and H3.
Standard HTTPS CONNECT is unchanged.
See the [standalone proxy](examples/Caddyfile.forward-proxy), [remote server](examples/Caddyfile.proxy-server),
[local relay and PAC](examples/Caddyfile.proxy-client) and [combined VPN gateway](examples/Caddyfile.gateway).

### PAC and rule subscriptions

The [workstation example](examples/Caddyfile.proxy-client) serves all three
formats directly on the `proxy_client` port. Use `http://localhost:3128/pac`
for browser PAC, `http://localhost:3128/auto-proxy` for AutoProxy domain rules
or `http://localhost:3128/yellow-dogxy` for YellowDogxy domain and IP/CIDR
rules. Select the proxy separately in clients using either text list.

Downloads follow `trusted_clients` and work with or without `pac_routing`.
The PAC advertises the local IP and port unless you set `pac_proxy`. Existing
standalone `proxy_pac` listeners still work and need their own access controls.
See the [subscription and migration guide](examples/README.md#rule-lists).

## VPN

The [VPN plugin](https://github.com/gsmlg-dev/caddy-plugins/tree/54eea8849426050987ba87ef7b64c0af9a08ca1e/vpn)
adds a server and a Go client. It registers `vpn`, `http.handlers.vpn` and
`caddy.packetconns.vpn`. A dedicated VPN hostname can share TCP and UDP
port 443 with ordinary sites. VPN stays inactive until configured.

The [two-node mTLS example](examples/vpn-mtls/Caddyfile) and
[Go client JSON](examples/vpn-mtls/client.json) use separate node certificates
and permissions on a single VPN hostname. The gateway selects the service by
SNI and authorizes the verified client certificate. Existing Token clients
keep working on Token endpoints. Discovery now requires authentication in
both modes. Unauthenticated requests reaching the VPN handler receive HTTP 400.
See the [migration and CA guide](examples/README.md#vpn-mtls) before upgrading.

This v2.11.9 build includes [caddy-plugins v0.7.1-0.20261226095117-54eea8849426](https://github.com/gsmlg-dev/caddy-plugins/commit/54eea8849426050987ba87ef7b64c0af9a08ca1e).
The [HTTP request observer](https://github.com/gsmlg-dev/caddy-plugins/blob/54eea8849426050987ba87ef7b64c0af9a08ca1e/rust/README.md#observing-http-proxy-requests)
is an opt-in API for applications embedding the separate Rust client.
The Go gateway restores the previous trust roots on reload failure. The Go client validates local listener ports before startup and can use a healthy VPN fallback when another TUN endpoint fails DNS resolution.
Earlier v2.11.9 binaries with plugin v0.5.0 only support Token. Download the
new checksums and binaries together or pull the image again, then check the
plugin version with `caddy list-modules --skip-standard --packages --versions`.

Each embedded VPN client starts independently in the background. Caddy can
serve websites and reload while a gateway is offline. Clients retry transient
failures with backoff and reconnect an idle primary tunnel. Invalid local
configuration can still prevent a load. See [startup and recovery](examples/README.md#vpn-recovery)
for readiness checks, terminal failures and how to keep web traffic off the TUN.

For HTTP/2 IP and UDP tunnels, start the binary with
`GODEBUG=http2xconnect=1 caddy run --config Caddyfile`. Reloading an
existing process cannot enable Extended CONNECT. The image sets this flag
and includes `iproute2`. Only Linux TUN mode needs `--device=/dev/net/tun`
and `--cap-add=NET_ADMIN`. Manage interface DNS externally on Alpine, which
does not include `resolvectl` or systemd-resolved.

The [FreeBSD amd64 binary](https://github.com/gsmlg-ci/caddy/releases/download/v2.11.9/caddy_freebsd_amd64)
supports native split tunnels on FreeBSD and OPNsense. Use the
[static TUN client](examples/vpn-client-tun.json) with a Linux gateway.
The client creates a transient `tun(4)` device and preserves the default
route. Manage DNS and firewall rules on the host. To let the gateway
initiate ping, set `allow_ping_from` to its tunnel IP and permit the same
ICMP traffic in PF. See the [setup and checks](examples/README.md#freebsd-tun)
and [client requirements](https://github.com/gsmlg-dev/caddy-plugins/blob/54eea8849426050987ba87ef7b64c0af9a08ca1e/vpn/CLIENTS.md#freebsd-and-opnsense).

## Build

The release binaries and Docker image use the same [plugin list](xcaddy.args).
The default Go 1.27 build supports VPN CONNECT-IP and CONNECT-UDP without
extra build tags. Include `h2` in the client's protocol list to allow
reliable `h2-capsule` fallback when UDP is unavailable. The client verifies
the gateway's Extended CONNECT setting before sending credentials. It
does not replay an authenticated request if the reply is lost.

The default Caddy version is v2.11.9. These builds fetch the GSMLG packages
from the public `github.com/gsmlg-dev/caddy-plugins` module. New plugin
packages must be available there before running the release workflow.
The manifest replaces the [retracted lz4 v4.1.29](https://github.com/pierrec/lz4/pull/251)
pulled in by the cache handler with v4.1.35.

The manual workflow takes an upstream version without the `v` prefix.
Append `-gsmlg.N` to publish a numbered distribution prerelease built
against that upstream version. This leaves stable tags and both
`latest` images untouched. Use a new number for each distribution build.
Leave `replace_from` empty for new releases. An explicitly authorized reissue
requires the current lightweight tag's full SHA and a descendant commit.
The workflow checks modules, proxy behavior, two-node VPN mTLS on port 443, H2 fallback,
independent TUN recovery, reload and [configuration examples](examples/)
before packaging the Linux binaries in the images. GitHub releases include `SHA256SUMS` for all six binaries and
`caddy-config.tar.gz`.

```bash
docker build -t gsmlg/caddy .
docker run --rm --entrypoint caddy gsmlg/caddy list-modules --packages
```

To build from the public module revision in `xcaddy.args`, run these commands
with Go 1.27.3 or newer, jq, OpenSSL and a working race detector.

```bash
go install github.com/caddyserver/xcaddy/cmd/xcaddy@v0.4.7
export XCADDY_GO_BUILD_FLAGS="-trimpath -ldflags '-w -s'"
CGO_ENABLED=0 xargs xcaddy build v2.11.9 --output ./caddy < xcaddy.args
./caddy list-modules --skip-standard --packages --versions
./scripts/check-configs.sh ./caddy
plugin=$(./caddy list-modules --skip-standard --packages --versions | awk '$1 == "vpn" {print $3 "@" $2}')
CADDY_PLUGINS_DIR=$(go mod download -json "$plugin" | jq -er .Dir)
export CADDY_PLUGINS_DIR
./scripts/check-vpn-mtls.sh ./caddy
```

For changes in a local checkout, export `CADDY_PLUGINS_DIR` with its absolute
path. Add `--replace "github.com/gsmlg-dev/caddy-plugins=$CADDY_PLUGINS_DIR"`
to the xcaddy command, before `< xcaddy.args`. Check the replacement path
after `=>` in `go version -m ./caddy` and run the same verification scripts.

For a real Linux port 443 and TUN check, warm the Go build cache with the
command above, then use an isolated user and network namespace:

```bash
unshare -Urn sh -ec '
  ip link set lo up
  export VPN_TEST_PORT_443=1 VPN_PRIVILEGED_TUN=1
  exec ./scripts/check-vpn-mtls.sh ./caddy
'
```

Local builds leave the public release, image tags and `xcaddy.args` pins
unchanged.
