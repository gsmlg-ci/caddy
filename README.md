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

## Build

The release binaries and Docker image use the same [plugin list](xcaddy.args).
The default Caddy version is v2.11.9. These builds fetch the GSMLG packages
from the public `github.com/gsmlg-dev/caddy-plugins` module. New plugin
packages must be available there before running the release workflow.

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
