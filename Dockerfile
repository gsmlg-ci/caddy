ARG CADDY_VERSION=v2.11.9
FROM caddy:builder-alpine AS builder

ARG CADDY_VERSION
ARG CADDY_WITH
ARG CGO_ENABLED=0
ARG XCADDY_GO_BUILD_FLAGS="-tags=http2legacy -trimpath -ldflags '-w -s'"

COPY xcaddy.args /tmp/xcaddy.args
RUN if [ -n "$CADDY_WITH" ]; then printf '%s\n' "$CADDY_WITH" > /tmp/xcaddy.args; fi \
    && xargs xcaddy build "$CADDY_VERSION" --output /usr/bin/caddy < /tmp/xcaddy.args

FROM caddy:alpine AS runtime
ARG CADDY_VERSION

# HTTP/2 CONNECT-IP and CONNECT-UDP require this at process startup.
ENV GODEBUG=http2xconnect=1
RUN apk add --no-cache iproute2

LABEL org.opencontainers.image.source="https://github.com/gsmlg-ci/caddy"

LABEL maintainer="Jonathan Gao <gsmlg.com@gmail.com>"
LABEL caddy_version=${CADDY_VERSION}

WORKDIR "/srv"

VOLUME ["/data", "/config", "/srv"]

# Package the exact Linux binaries tested and published by the release workflow.
FROM runtime AS release
ARG TARGETARCH
RUN --mount=type=bind,source=.,target=/release \
    install -m 755 "/release/caddy_linux_${TARGETARCH}" /usr/bin/caddy \
    && setcap cap_net_bind_service=+ep /usr/bin/caddy

# A regular docker build still compiles from xcaddy.args.
FROM runtime
COPY --from=builder /usr/bin/caddy /usr/bin/caddy
