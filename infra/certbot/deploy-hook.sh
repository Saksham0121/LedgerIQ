#!/bin/sh
# Run by certbot after it gets or renews a certificate: copy it where Nginx (uid 101) reads it.
# Nginx picks it up at its next reload (make tls reloads at once, renewals within 6 hours).
set -eu
cp -L "$RENEWED_LINEAGE/fullchain.pem" "$RENEWED_LINEAGE/privkey.pem" /tls/
chown 101:101 /tls/fullchain.pem /tls/privkey.pem
chmod 600 /tls/privkey.pem
echo "installed certificate for $RENEWED_DOMAINS"
