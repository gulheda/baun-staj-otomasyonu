#!/usr/bin/env bash
# Veritabanı (pg_dump) ve yüklenen belgeleri (medya) tarihli dosyalara yedekler,
# SAKLAMA_GUN günden eski yedekleri siler. Geri yükleme: docs/kurulum.md.
#
# Docker kurulumu (depo kökünde, root ya da docker grubu):
#   deploy/yedekle.sh
#   cron: 30 2 * * * cd /opt/staj && deploy/yedekle.sh
# systemd kurulumu (root; ortam dosyası yalnız okunur, kabukta çalıştırılmaz):
#   ORTAM_DOSYASI=/etc/staj/staj.env MEDYA_DIZINI=/opt/staj/web/medya deploy/yedekle.sh
#   cron: 30 2 * * * ORTAM_DOSYASI=/etc/staj/staj.env MEDYA_DIZINI=/opt/staj/web/medya /opt/staj/deploy/yedekle.sh
set -euo pipefail

YEDEK_DIZINI="${YEDEK_DIZINI:-/var/backups/staj}"
SAKLAMA_GUN="${SAKLAMA_GUN:-14}"
COMPOSE_DOSYASI="${COMPOSE_DOSYASI:-$(dirname "$0")/compose.yaml}"
damga="$(date +%Y%m%d-%H%M%S)"
vt="$YEDEK_DIZINI/veritabani-$damga.dump"
md="$YEDEK_DIZINI/medya-$damga.tar.gz"

umask 077
mkdir -p "$YEDEK_DIZINI"
# Yarıda kalan yedek geçerli adla kalmasın: önce .tmp, başarıda yeniden adlandır.
trap 'rm -f "$vt.tmp" "$md.tmp"' EXIT

if [[ -n "${ORTAM_DOSYASI:-}" ]]; then
    # DATABASE_URL'i PG* değişkenlerine çevir: parola komut satırında (ps) görünmez.
    # Atama, ayrıştırma hatasında set -e ile durdurur (eval "$(...)" durdurmazdı).
    pg_ortam="$(python3 - "$ORTAM_DOSYASI" <<'PY'
import shlex, sys
from urllib.parse import unquote, urlsplit
adres = ""
for satir in open(sys.argv[1], encoding="utf-8"):
    if satir.startswith("DATABASE_URL="):
        adres = satir.split("=", 1)[1].strip()
if not adres:
    sys.exit("DATABASE_URL ortam dosyasında yok.")
try:  # hata iletisi adresi (parolayı) yazmasın
    p = urlsplit(adres)
    degerler = {
        "PGHOST": p.hostname or "", "PGPORT": str(p.port or 5432),
        "PGUSER": unquote(p.username or ""), "PGPASSWORD": unquote(p.password or ""),
        "PGDATABASE": unquote(p.path.lstrip("/")),
    }
except ValueError:
    sys.exit("DATABASE_URL ayrıştırılamadı.")
print("\n".join(f"export {k}={shlex.quote(v)}" for k, v in degerler.items()))
PY
)"
    eval "$pg_ortam"
    pg_dump --format=custom --no-owner --file="$vt.tmp"
    tar -C "$(dirname "${MEDYA_DIZINI:?MEDYA_DIZINI gerekli}")" -czf "$md.tmp" \
        "$(basename "$MEDYA_DIZINI")"
else
    docker compose -f "$COMPOSE_DOSYASI" exec -T db \
        sh -c 'pg_dump --format=custom --no-owner -U "$POSTGRES_USER" "$POSTGRES_DB"' \
        > "$vt.tmp"
    docker compose -f "$COMPOSE_DOSYASI" exec -T web tar -C /app/web -czf - medya > "$md.tmp"
fi

# Boş ya da bozuk arşiv yedek sayılmaz.
[[ -s "$vt.tmp" && -s "$md.tmp" ]] || { echo "Yedek boş." >&2; exit 1; }
tar -tzf "$md.tmp" > /dev/null
mv "$vt.tmp" "$vt"
mv "$md.tmp" "$md"

find "$YEDEK_DIZINI" -maxdepth 1 -type f \( -name 'veritabani-*.dump' -o -name 'medya-*.tar.gz' \) \
    -mtime +"$SAKLAMA_GUN" -delete
echo "Yedek tamam: $YEDEK_DIZINI ($damga)"
