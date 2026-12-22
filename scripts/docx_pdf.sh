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
elif [[ "$(uname -s)" == Darwin ]] && command -v osascript >/dev/null; then
  for belge in "${belgeler[@]}"; do
    ad="${belge##*/}"
    osascript - "$belge" "$gecici/${ad%.docx}.pdf" <<'APPLESCRIPT'
on run argv
    set docxFile to POSIX file (item 1 of argv)
    set pdfFile to POSIX file (item 2 of argv)
    tell application "Microsoft Word"
        open docxFile
        set convertedDocument to active document
        try
            save as convertedDocument file name (pdfFile as text) file format format PDF
        on error errorMessage number errorNumber
            close convertedDocument saving no
            error errorMessage number errorNumber
        end try
        close convertedDocument saving no
    end tell
end run
APPLESCRIPT
  done
else
  echo "PDF dönüşümü için LibreOffice veya macOS üzerinde Microsoft Word gerekir." >&2
  exit 1
fi

uv run python scripts/sentetik_uret.py --pdf-dizini "$gecici"
