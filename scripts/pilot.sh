#!/usr/bin/env bash
set -euo pipefail

yardim() {
  cat <<'METIN'
Kullanım: bash scripts/pilot.sh a | b | --yardim

a  Sentetik pilot
   1. Araçları, FileVault'u ve yerel model sunucusunda model adını doğrula.
   2. Sentetik DOCX ve etiketleri üret, DOCX dosyalarını PDF'e çevir.
   3. Yükleme tarihleri CSV'sini hazırla, PDF'leri modelle ve etiketlerle denetle.
   4. Madde uyumunu, belirsiz kararları ve belge sürelerini raporla.

b  Gerçek belge değerlendirmesi
   1. K-A4 için «evet» onayı ve localhost adresi iste.
   2. Araçları, FileVault'u ve yerel model sunucusunda model adını doğrula.
   3. Komisyon şablonlarını hazırla, iki üyenin bağımsız değerlendirmesini bekle.
   4. Belgeleri yerel modelle denetle, komisyon uzlaşısıyla karşılaştır.

Her adım onay ister. Kurulum ve model indirme kullanıcıya aittir.
Model ayarları ve adım ayrıntıları docs/pilot_kilavuzu.md dosyasındadır.
METIN
}

dur() {
  printf '%s\n' "$1" >&2
  exit 1
}

onayla() {
  local yanit
  printf '%s [evet/hayır] ' "$1" >&2
  if ! IFS= read -r yanit || [[ "$yanit" != evet ]]; then
    dur 'Onay verilmedi. Pilot durduruldu.'
  fi
}

model_adresini_dogrula() {
  local bicim='^https?://(localhost|127[.]0[.]0[.]1|\[::1\])(:([0-9]{1,5}))?(/v1)?/?$'
  [[ "$STAJ_MODEL_URL" =~ $bicim ]] || dur 'STAJ_MODEL_URL yerel bir HTTP(S) adresi olmalıdır.'
  local host="${BASH_REMATCH[1]}" port="${BASH_REMATCH[3]}"
  if [[ "$1" == b && "$host" != localhost ]]; then
    dur 'Aşama B için STAJ_MODEL_URL adresinin sunucu adı localhost olmalıdır.'
  fi
  if [[ -n "$port" ]] && (( 10#$port < 1 || 10#$port > 65535 )); then
    dur 'STAJ_MODEL_URL bağlantı noktası 1 ile 65535 arasında olmalıdır.'
  fi
}

araclari_dogrula() {
  command -v uv >/dev/null || dur 'uv bulunamadı. uv ve proje ortamını kılavuza göre hazırlayın.'
  if ! uv run staj-denetim --help >/dev/null; then
    dur 'Proje ortamı hazır değil. Terminalde uv sync --locked komutunu çalıştırın.'
  fi
  command -v fdesetup >/dev/null || dur 'FileVault kontrolü için bu betiği Mac’te çalıştırın.'
  local durum
  durum="$(LC_ALL=C fdesetup status)"
  [[ "$durum" == "FileVault is On."* ]] || dur 'Sistem Ayarları’ndan FileVault’u açın.'
  if [[ "$STAJ_MODEL_URL" =~ :11434(/v1)?/?$ ]]; then
    command -v ollama >/dev/null || dur 'Ollama bulunamadı. Ollama’yı kurun ve sunucuyu başlatın.'
  fi
  if [[ "$1" == a ]] && ! command -v soffice >/dev/null && \
    [[ ! -x /Applications/LibreOffice.app/Contents/MacOS/soffice && \
       ! -d '/Applications/Microsoft Word.app' ]]; then
    dur 'PDF dönüşümü için LibreOffice veya Microsoft Word kurun.'
  fi
}

model_sunucusunu_dogrula() {
  uv run python - <<'PY'
import os

import httpx

adres = os.environ["STAJ_MODEL_URL"].rstrip("/").removesuffix("/v1")
model = os.environ["STAJ_MODEL_ADI"]
try:
    yanit = httpx.get(f"{adres}/v1/models", timeout=5, trust_env=False)
    yanit.raise_for_status()
except (httpx.HTTPError, httpx.InvalidURL):
    raise SystemExit(
        "Yerel model sunucusuna erişilemedi. Ollama’yı veya LM Studio yerel sunucusunu başlatın."
    ) from None
try:
    kimlikler = {kayit["id"] for kayit in yanit.json()["data"]}
except (ValueError, KeyError, TypeError):
    raise SystemExit("Yerel sunucunun /v1/models yanıtı geçersiz.") from None
if model not in kimlikler:
    raise SystemExit(
        "STAJ_MODEL_ADI sunucunun /v1/models listesinde yok. Yerel model etiketini kontrol edin."
    )
print("Yerel sunucu, seçilen model kimliğini listeliyor.")
PY
}

sentetik_dosyalari_hazirla() {
  uv run python - "$@" <<'PY'
import csv
import json
import sys
from pathlib import Path

from staj_denetim.ayarlar import GuvenlikHatasi, sentetik_yollari_dogrula

girdi, cikti = map(Path, sys.argv[1:3])
sablon = Path("sablonlar/KDYS.FR.0296.docx")
tarih_csv = girdi / "yukleme_tarihleri.csv"
try:
    sentetik_yollari_dogrula(girdi, sablon, cikti / "model", cikti / "etiket", cikti / "olcum")
    if tarih_csv.is_symlink():
        raise GuvenlikHatasi("yukleme_tarihleri.csv sembolik bağ olamaz.")
    etiketler = sorted(girdi.glob("*.etiket.json"))
    sentetik_yollari_dogrula(
        tarih_csv, *girdi.glob("*.docx"), *girdi.glob("*.pdf", case_sensitive=False), *etiketler
    )
except GuvenlikHatasi as hata:
    raise SystemExit(str(hata)) from None

if sys.argv[3] == "tarihleri-yaz":
    satirlar = []
    for yol in etiketler:
        etiket = json.loads(yol.read_text(encoding="utf-8"))
        satirlar.append((yol.name.removesuffix(".etiket.json"), etiket["yukleme_tarihi"]))
    with tarih_csv.open("w", encoding="utf-8", newline="") as dosya:
        yazici = csv.writer(dosya)
        yazici.writerow(("belge", "tarih"))
        yazici.writerows(satirlar)
PY
}

sentetik_pilot() {
  local girdi=veri/sentetik/uretilen
  local cikti=veri/sentetik/deneme_cikti
  export STAJ_SENTETIK_MOD=1

  onayla '40 sentetik DOCX ve etiket üretilecek. Önceki sentetik üretim yenilenecek.'
  sentetik_dosyalari_hazirla "$girdi" "$cikti" kontrol
  uv run python scripts/sentetik_uret.py --adet 40 --tohum 42
  onayla 'Sentetik DOCX dosyaları PDF’e çevrilecek.'
  sentetik_dosyalari_hazirla "$girdi" "$cikti" kontrol
  bash scripts/docx_pdf.sh
  onayla 'Sentetik yükleme tarihleri hazırlanacak ve PDF’ler yerel modelle denetlenecek.'
  sentetik_dosyalari_hazirla "$girdi" "$cikti" tarihleri-yaz
  uv run staj-denetim denetle "$girdi" --alan-kaynagi model \
    --yukleme-tarihleri "$girdi/yukleme_tarihleri.csv" --cikti "$cikti/model"
  onayla 'Aynı belgelere ait etiketler kâhin kipinde denetlenecek.'
  uv run staj-denetim denetle "$girdi" --alan-kaynagi etiket --cikti "$cikti/etiket"
  onayla 'Model ve etiket kararları karşılaştırılacak, pilot raporları yazılacak.'
  uv run staj-denetim pilot-karsilastir --model "$cikti/model" \
    --etiket "$cikti/etiket" --cikti "$cikti/olcum"
}

gercek_degerlendirme() {
  local girdi=veri/gercek
  local cikti="$girdi/cikti" yol
  local belgeler=()
  unset STAJ_SENTETIK_MOD STAJ_IZINLI_HOSTLAR

  onayla 'Yerel PDF’ler ve yükleme tarihleri kontrol edilecek, komisyon şablonları hazırlanacak.'
  shopt -s nullglob dotglob nocaseglob
  for yol in veri "$girdi" "$cikti"; do
    [[ ! -L "$yol" ]] || dur 'Aşama B klasörlerinde sembolik bağ yerine yerel dizin kullanın.'
  done
  for yol in "$girdi/yukleme_tarihleri.csv" "$girdi"/*.pdf "$cikti"/*; do
    [[ ! -L "$yol" ]] || dur 'Aşama B klasörlerinde sembolik bağ yerine yerel dosya kullanın.'
  done
  for yol in "$girdi"/*.pdf; do
    [[ -f "$yol" && "${yol##*/}" != .[pP][dD][fF] ]] && belgeler+=("--belge=${yol##*/}")
  done
  (( ${#belgeler[@]} > 0 )) || dur 'veri/gercek/ altında PDF bulunamadı.'
  [[ -f "$girdi/yukleme_tarihleri.csv" ]] || dur 'yukleme_tarihleri.csv dosyasını hazırlayın.'
  if [[ -f "$cikti/uye1.csv" && -f "$cikti/uye2.csv" ]]; then
    printf '%s\n' 'Mevcut komisyon CSV’leri kullanılacak.'
  else
    uv run staj-denetim sablon "${belgeler[@]}" --cikti "$cikti"
  fi
  onayla 'İki üye CSV’lerini bağımsız doldurduysa yerel model denetimi başlayacak.'
  uv run staj-denetim denetle "$girdi" --alan-kaynagi model \
    --yukleme-tarihleri "$girdi/yukleme_tarihleri.csv" --cikti "$cikti"
  onayla 'Model kararları komisyon uzlaşısıyla karşılaştırılacak, sonuçlar yerelde yazılacak.'
  uv run staj-denetim degerlendir --uye1 "$cikti/uye1.csv" --uye2 "$cikti/uye2.csv" \
    --sonuclar "$cikti/sonuclar.csv" --cikti "$cikti"
}

asama="${1:---yardim}"
case "$asama" in
  --yardim|--help|-h) yardim; exit 0 ;;
  a|b) [[ "$#" == 1 ]] || dur 'Kullanım için --yardim seçeneğine bakın.' ;;
  *) dur 'Aşama a veya b olmalıdır. Kullanım için --yardim seçeneğine bakın.' ;;
esac

export STAJ_MODEL_URL="${STAJ_MODEL_URL:-http://localhost:11434}"
model_adresini_dogrula "$asama"
if [[ "$asama" == b ]]; then
  onayla 'Hoca onayı alındı (K-A4)?'
fi
[[ -n "${STAJ_MODEL_ADI:-}" ]] || dur 'Kılavuzdaki STAJ_MODEL_ADI değişkenini ayarlayın.'
export STAJ_MODEL_ADI STAJ_ZAMAN_ASIMI="${STAJ_ZAMAN_ASIMI:-180}"
export UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
umask 077

onayla 'Gerekli araçlar ve FileVault durumu kontrol edilecek.'
araclari_dogrula "$asama"
onayla 'Yerel sunucuya belge içermeyen bir model listesi isteği gönderilecek.'
model_sunucusunu_dogrula
if [[ "$asama" == a ]]; then
  sentetik_pilot
else
  gercek_degerlendirme
fi
