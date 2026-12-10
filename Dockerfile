ARG CADDY_VERSION=v2.11.9
FROM caddy:builder-alpine AS builder

ARG CADDY_VERSION
ARG CADDY_WITH
ARG CGO_ENABLED=0
ARG XCADDY_DEBUG=1

COPY xcaddy.args /tmp/xcaddy.args
RUN if [ -n "$CADDY_WITH" ]; then printf '%s\n' "$CADDY_WITH" > /tmp/xcaddy.args; fi \
    && xargs xcaddy build "$CADDY_VERSION" --output /usr/bin/caddy < /tmp/xcaddy.args

FROM caddy:alpine
ARG CADDY_VERSION

LABEL org.opencontainers.image.source="https://github.com/gsmlg-ci/caddy"
COPY --from=builder /usr/bin/caddy /usr/bin/caddy

LABEL maintainer="Jonathan Gao <gsmlg.com@gmail.com>"
LABEL caddy_version=${CADDY_VERSION}

WORKDIR "/srv"

VOLUME ["/data", "/config", "/srv"]
