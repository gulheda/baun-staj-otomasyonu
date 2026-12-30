#!/usr/bin/env bash
# Veritabanı (pg_dump) ve yüklenen belgeleri (medya) tarihli dosyalara yedekler,
# SAKLAMA_GUN günden eski yedekleri siler. Geri yükleme: docs/kurulum.md.
#
# Docker kurulumu (depo kökünde):  deploy/yedekle.sh
# systemd kurulumu:                DATABASE_URL=... MEDYA_DIZINI=/opt/staj/web/medya deploy/yedekle.sh
# Günlük çalıştırma (cron):        30 2 * * * /opt/staj/deploy/yedekle.sh
set -euo pipefail

YEDEK_DIZINI="${YEDEK_DIZINI:-/var/backups/staj}"
SAKLAMA_GUN="${SAKLAMA_GUN:-14}"
COMPOSE_DOSYASI="${COMPOSE_DOSYASI:-$(dirname "$0")/compose.yaml}"
damga="$(date +%Y%m%d-%H%M%S)"

umask 077
mkdir -p "$YEDEK_DIZINI"

if [[ -n "${DATABASE_URL:-}" ]]; then
    pg_dump --format=custom --no-owner --dbname="$DATABASE_URL" \
        --file="$YEDEK_DIZINI/veritabani-$damga.dump"
    tar -C "$(dirname "${MEDYA_DIZINI:?MEDYA_DIZINI gerekli}")" -czf \
        "$YEDEK_DIZINI/medya-$damga.tar.gz" "$(basename "$MEDYA_DIZINI")"
else
    docker compose -f "$COMPOSE_DOSYASI" exec -T db \
        sh -c 'pg_dump --format=custom --no-owner -U "$POSTGRES_USER" "$POSTGRES_DB"' \
        > "$YEDEK_DIZINI/veritabani-$damga.dump"
    docker compose -f "$COMPOSE_DOSYASI" exec -T web tar -C /app/web -czf - medya \
        > "$YEDEK_DIZINI/medya-$damga.tar.gz"
fi

# Boş dosya yedek sayılmaz: hata varsa set -e zaten durdurur, bu ikinci güvence.
for dosya in "$YEDEK_DIZINI/veritabani-$damga.dump" "$YEDEK_DIZINI/medya-$damga.tar.gz"; do
    [[ -s "$dosya" ]] || { echo "Yedek boş: $dosya" >&2; exit 1; }
done

find "$YEDEK_DIZINI" -maxdepth 1 -type f \( -name 'veritabani-*.dump' -o -name 'medya-*.tar.gz' \) \
    -mtime +"$SAKLAMA_GUN" -delete
echo "Yedek tamam: $YEDEK_DIZINI ($damga)"
