# Deploying LedgerIQ

One small VM runs everything with Docker Compose: `docker-compose.yml` plus the server overrides in `docker-compose.prod.yml`. Those add:

- **HTTPS**: Nginx serves 443 with a Let's Encrypt certificate, and port 80 only answers Let's Encrypt's challenge and redirects to HTTPS. A `certbot` container renews the certificate, and Nginx reloads every 6 hours to pick it up.
- **Limits**: memory and CPU caps sized for 4 GB and 2 vCPUs. The analysis worker gets the most (2.5 GB): a 1M-row analysis peaks near 1.9 GB.
- **Backups**: a `backup` container dumps Postgres and archives the app's files every night.
- **Login always on**, whatever `AUTH_REQUIRED` says in `.env`.

## 1. The server

- A VM with **4 GB RAM, 2 vCPUs and 40 GB disk**, Ubuntu 24.04 LTS (any provider).
- A domain name (or a subdomain) with an **A record pointing at the VM's IP**.
- Firewall: allow 22, 80 and 443 only.
- [Docker Engine with the Compose plugin](https://docs.docker.com/engine/install/ubuntu/), with your user in the `docker` group.

## 2. First deploy

```bash
git clone https://github.com/Saksham0121/LedgerIQ.git ledgeriq && cd ledgeriq
cp .env.example .env
```

In `.env`:
- Replace every `CHANGE_ME`. `openssl rand -hex 32` makes a good secret.
- Set `DOMAIN` (e.g. `ledgeriq.example.com`) and `ACME_EMAIL`.
- Optionally, set an LLM key.

Then:

```bash
make deploy        # build, migrate, create the admin, start everything
make tls STAGING=1 # optional dry run against Let's Encrypt's test server
make tls           # the real certificate
```

Until `make tls` runs, HTTPS uses a self-signed placeholder, so the browser warns. After it, open `https://DOMAIN` and sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD`.

## 3. Updates and rollback

`make deploy` again: it pulls `main` and builds images tagged with the release (`git describe`, e.g. `v1.0` or `v1.0-3-g1a2b3c4`). It then runs the migrations and restarts the app. It keeps the images of the last two releases. To go back:

```bash
git checkout v1.0 && LEDGERIQ_VERSION=v1.0 docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --wait
```

This only works if the newer release added no database migration. Otherwise, restore the backup taken before the update. Run `git checkout main` before the next `make deploy`.

## 4. Backups

Every night at `BACKUP_HOUR` (UTC), two files go into the `backups` volume:
- `db-<stamp>.dump`, a pg_dump;
- `files-<stamp>.tar.gz`, the uploads, Parquet files and models.

They are kept for `BACKUP_KEEP_DAYS` days.

```bash
make backup                       # one now
make backups                      # list them
make backup-copy                  # copy them to ./backups, then off the server (scp, rsync)
make restore at=20261218-020000   # stop the app, restore that backup, start again
```

The backups live on the same disk as the data. Copy them somewhere else regularly; object storage is on the roadmap.

## 5. Public demo mode

For a public demo on synthetic data only, add to `.env`:

```bash
DEMO_MODE=true
DEMO_EMAIL=demo@ledgeriq.local
DEMO_PASSWORD=<at least 12 characters; it is shown publicly>
COMPOSE_PROFILES=demo
```

and run `make deploy`. Then:
- The sign-in page shows the demo account with a **Sign in to the demo** button. It is a viewer: it can read everything and export, but not upload, analyse, review or change rules.
- The `demo` service **deletes all data** every night at `DEMO_RESET_HOUR` (UTC) and loads and analyses the demo company again. That covers datasets, files, reviews, suppressions, custom rules and learned weights. The demo login always comes back; the audit log and the LLM cache are kept, so the write-ups cost nothing after the first night. `make demo-reset` does the same at once.
- Shared visitors share Ask's limit of 20 questions an hour per account, and your LLM key's quota.

The reset refuses to run unless `DEMO_MODE=true`. Never turn demo mode on for a server with real data.

## Useful commands

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml ps          # status
docker compose -f docker-compose.yml -f docker-compose.prod.yml logs -f api # logs of one service
make sizes                                                                  # image sizes
```
