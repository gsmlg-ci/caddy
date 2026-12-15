# caddy

[![Build](https://github.com/gsmlg-ci/caddy/actions/workflows/build.yml/badge.svg)](https://github.com/gsmlg-ci/caddy/actions/workflows/build.yml)

Docker image published to:
- `docker.io/gsmlg/caddy`
- `ghcr.io/gsmlg-dev/caddy`

## Usage

```bash
# From Docker Hub
docker pull gsmlg/caddy:latest

# From GitHub Container Registry
docker pull ghcr.io/gsmlg-dev/caddy:latest
```

## VPN

The [VPN plugin](https://github.com/gsmlg-dev/caddy-plugins/tree/63e30bd5074e2d7daee5fe96b6cc29b0ea1f70c4/vpn)
adds a server and a Go client. It registers `vpn`, `http.handlers.vpn` and
`caddy.packetconns.vpn`. A dedicated VPN hostname can share TCP and UDP
port 443 with ordinary sites. VPN stays inactive until configured.

For HTTP/2 IP and UDP tunnels, start the binary with
`GODEBUG=http2xconnect=1 caddy run --config Caddyfile`. Reloading an
existing process cannot enable Extended CONNECT. The image sets this flag
and includes `iproute2`. Only Linux TUN mode needs `--device=/dev/net/tun`
and `--cap-add=NET_ADMIN`. Manage interface DNS externally on Alpine, which
does not include `resolvectl` or systemd-resolved.

## Build

The release binaries and Docker image use the same [plugin list](xcaddy.args).
The default Caddy version is v2.11.9. These builds fetch the GSMLG packages
from the public `github.com/gsmlg-dev/caddy-plugins` module. New plugin
packages must be available there before running the release workflow.
The manifest replaces the [retracted lz4 v4.1.29](https://github.com/pierrec/lz4/pull/251)
pulled in by the cache handler with v4.1.35.

The manual release workflow takes a stable version without the `v` prefix.
It verifies the registered modules and exercises VPN port sharing and reload
before packaging the Linux binaries in the images. GitHub releases include
`SHA256SUMS` for all six binaries.

```bash
docker build -t gsmlg/caddy .
docker run --rm --entrypoint caddy gsmlg/caddy list-modules --packages
```

For local development, set `CADDY_PLUGINS_DIR` to the absolute path of the
`gsmlg-dev/caddy-plugins` checkout. Build and inspect the binary from this
directory with Go 1.26.9 or newer and xcaddy v0.4.7.

```bash
go install github.com/caddyserver/xcaddy/cmd/xcaddy@v0.4.7
xargs xcaddy build v2.11.9 --output ./caddy \
  --replace "github.com/gsmlg-dev/caddy-plugins=${CADDY_PLUGINS_DIR:?set the plugin checkout path}" < xcaddy.args
./caddy list-modules --packages
```
