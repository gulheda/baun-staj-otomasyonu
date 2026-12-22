#!/usr/bin/env bash
# Bu betiği LibreOffice veya Microsoft Word bulunan bir ortamda çalıştırın.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
kok="$PWD"

shopt -s nullglob
belgeler=("$kok"/veri/sentetik/uretilen/*.docx)
if (( ${#belgeler[@]} == 0 )); then
  echo "Dönüştürülecek sentetik DOCX bulunamadı." >&2
  exit 1
fi

gecici="$(mktemp -d /tmp/staj-docx-pdf.XXXXXXXX)"
trap 'rm -rf -- "$gecici"' EXIT

soffice_yolu="$(command -v soffice || true)"
if [[ -z "$soffice_yolu" && -x /Applications/LibreOffice.app/Contents/MacOS/soffice ]]; then
  soffice_yolu=/Applications/LibreOffice.app/Contents/MacOS/soffice
fi

if [[ -n "$soffice_yolu" ]]; then
  "$soffice_yolu" "-env:UserInstallation=file://$gecici/profil" \
    --headless --convert-to pdf --outdir "$gecici" "${belgeler[@]}"
  uv run python scripts/sentetik_uret.py --pdf-dizini "$gecici"
elif [[ "$(uname -s)" == Darwin ]] && command -v osascript >/dev/null; then
  durum=0
  for belge in "${belgeler[@]}"; do
    ad="${belge##*/}"
    if ! osascript - "$belge" "$gecici/${ad%.docx}.pdf" <<'APPLESCRIPT'
on run argv
    set p to item 1 of argv
    set cikti to item 2 of argv
    -- Word'de kaydetme ve kapatma için open komutunun döndürdüğü belgeyi kullan.
    tell application "Microsoft Word"
        set doc to open file name (POSIX file p as text)
        try
            save as doc file name (POSIX file cikti as text) file format format PDF
        on error errorMessage number errorNumber
            try
                close doc saving no
            end try
            error errorMessage number errorNumber
        end try
        close doc saving no
    end tell
end run
APPLESCRIPT
    then
      printf 'Word PDF dönüşümü başarısız: %s\n' "$belge" >&2
      durum=1
      continue
    fi
    if ! uv run python scripts/sentetik_uret.py --pdf-dizini "$gecici" --pdf-belge "$ad"; then
      printf 'Dönüştürülen PDF işlenemedi: %s\n' "$belge" >&2
      durum=1
    fi
  done
  exit "$durum"
else
  echo "PDF dönüşümü için LibreOffice veya macOS üzerinde Microsoft Word gerekir." >&2
  exit 1
fi
