#!/bin/sh
# certbot runs in its own container and can't signal Nginx, so reload every 6 hours to pick
# up a renewed certificate (Let's Encrypt renews about 30 days before expiry).
(while sleep 21600; do nginx -s reload; done) &
