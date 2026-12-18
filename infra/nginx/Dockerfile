# syntax=docker/dockerfile:1.7
# The "web" image: builds the React app, then serves it with Nginx, which also
# reverse-proxies /api to the FastAPI service. Build context is the repo root.

FROM node:24-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# A self-signed placeholder so Nginx can start with HTTPS before Let's Encrypt has issued
# the real certificate (`make tls`). Only production (tls.conf) uses it.
FROM alpine:3.24 AS placeholder-cert
RUN apk add --no-cache openssl \
 && mkdir /tls \
 && openssl req -x509 -nodes -newkey rsa:2048 -days 365 -subj /CN=ledgeriq.invalid \
      -keyout /tls/privkey.pem -out /tls/fullchain.pem \
 && chmod 600 /tls/privkey.pem

# Runs as a non-root user (uid 101) and listens on 8080 (and 8443 with tls.conf).
FROM nginxinc/nginx-unprivileged:1.30-alpine AS runtime
COPY infra/nginx/ledgeriq.conf infra/nginx/default.conf /etc/nginx/conf.d/
COPY infra/nginx/app.conf /etc/nginx/ledgeriq/app.conf
COPY infra/nginx/90-reload-certs.sh /docker-entrypoint.d/
COPY --from=placeholder-cert --chown=101:101 /tls /etc/nginx/tls
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080 8443
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD wget -q --spider http://127.0.0.1:8080/nginx-health || exit 1
