#!/usr/bin/env bash
set -euo pipefail
umask 077
cd /opt/xinji

# In the xinji user's crontab (crontab -e):
# 15 3 * * * /opt/xinji/deploy/vps/backup_and_cleanup.sh
backup_root=backups
mkdir -p "$backup_root"
exec 9>"$backup_root/.lock"
flock -n 9 || exit 0

stamp=$(date -u +%Y%m%dT%H%M%SZ)
partial=$(mktemp -d "$backup_root/.partial.XXXXXX")
trap 'rm -f -- "$partial/states.sqlite3" "$partial/auth.sqlite3"; rmdir -- "$partial"' EXIT
for database in states auth; do
    source="mental_health_memory/$database.sqlite3"
    if [[ ! -f "$source" ]]; then
        echo "Backup source is missing: $source" >&2
        exit 1
    fi
    sqlite3 -readonly -bail -cmd '.timeout 10000' "$source" ".backup '$partial/$database.sqlite3'"
done
mv -T -- "$partial" "$backup_root/xinji-$stamp"
trap - EXIT

find "$backup_root" -mindepth 1 -maxdepth 1 -type d -name 'xinji-????????T??????Z' -mmin +20160 -exec rm -rf -- {} +
if [[ -d cache ]]; then
    find cache -type f \( -iname '*.wav' -o -iname '*.mp3' -o -iname '*.ogg' -o -iname '*.flac' -o -iname '*.m4a' -o -iname '*.opus' -o -iname '*.aac' \) -mmin +1440 -delete
fi
