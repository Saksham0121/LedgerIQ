#!/bin/sh
# Backups of the database and the app's files (uploads, Parquet, models), run in the backup
# container of docker-compose.prod.yml. Each run writes two files to /backups:
#   db-<stamp>.dump       pg_dump custom format
#   files-<stamp>.tar.gz  everything under /data except exports (those are rebuilt on request)
#
#   sh backup.sh nightly        every day at BACKUP_HOUR (UTC), keeping BACKUP_KEEP_DAYS days
#   sh backup.sh now            one backup now
#   sh backup.sh restore STAMP  put a backup back (stop api, workers and demo first)
set -eu
KEEP_DAYS=${BACKUP_KEEP_DAYS:-7}
HOUR=${BACKUP_HOUR:-2}

backup() {
    stamp=$(date -u +%Y%m%d-%H%M%S)
    # Write to .part first, so a half-written backup never looks like a good one. Each step
    # checks itself: `set -e` is off inside a function called as `backup || ...`.
    pg_dump --format=custom --file="/backups/db-$stamp.dump.part" || return 1
    tar -czf "/backups/files-$stamp.tar.gz.part" -C /data --exclude=./exports . || return 1
    mv "/backups/db-$stamp.dump.part" "/backups/db-$stamp.dump" || return 1
    mv "/backups/files-$stamp.tar.gz.part" "/backups/files-$stamp.tar.gz" || return 1
    rm -f /backups/*.part
    find /backups -maxdepth 1 \( -name 'db-*' -o -name 'files-*' \) -mtime "+$KEEP_DAYS" -delete
    echo "backup $stamp done ($(du -ch /backups/*-"$stamp".* | tail -1 | cut -f1))"
}

restore() {
    db="/backups/db-$1.dump"
    files="/backups/files-$1.tar.gz"
    [ -f "$db" ] && [ -f "$files" ] || { echo "no backup $1 in /backups" >&2; exit 1; }
    pg_restore --clean --if-exists --no-owner --single-transaction --dbname="$PGDATABASE" "$db"
    find /data -mindepth 1 -delete
    tar -xzf "$files" -C /data
    echo "restored backup $1"
}

case "${1:-}" in
    now) backup ;;
    restore) restore "${2:?usage: backup.sh restore STAMP (e.g. 20261218-020000)}" ;;
    nightly)
        trap 'exit 0' TERM INT
        while :; do
            now=$(date -u +%s)
            due=$((now - now % 86400 + HOUR * 3600))
            [ "$due" -gt "$now" ] || due=$((due + 86400))
            echo "next backup at $(date -u -d "@$due" '+%Y-%m-%d %H:%M') UTC"
            sleep $((due - now)) &
            wait $! # so docker stop ends the sleep at once
            backup || echo "backup failed, trying again tomorrow" >&2
        done
        ;;
    *) echo "usage: backup.sh nightly | now | restore STAMP" >&2; exit 2 ;;
esac
