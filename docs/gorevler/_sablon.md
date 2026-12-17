# G-XX: <kısa başlık>

- **Aşama:** 1
- **Ajan:** codex (gpt-6.2-sol) | codex (gpt-6.3-astra) | gemini
- **Bağımlılık:** G-YY
- **Dayanak:** docs/kurallar/ek1_denetim_kurallari.md, madde N; docs/kararlar.md K-ZZ

## Amaç
<1–3 cümle: ne yapılacak, neden>

## Kapsam
- Yapılacak: ...
- Yapılmayacak: ...

## Dokunulacak dosyalar
- `src/staj_denetim/...`
- `tests/...`

## Arayüz / veri sözleşmesi
<fonksiyon imzaları, girdi/çıktı örnekleri>

## Kabul ölçütleri
1. ...
2. `uv run pytest -q` ve `uv run ruff check .` temiz.

## Test vakaları (sahte veri)
| Girdi | Beklenen karar | Gerekçe parçası |
|---|---|---|
