# AGENTS.md — Kodlayıcı ajanlar için kurallar

These rules apply to every coding agent working in this repository: Codex (ChatGPT), Gemini CLI and Claude subagents. Read them in full before every task.

## Project

BAÜN Bilgisayar Mühendisliği staj otomasyonu. The current priority is the **EK-1 checking engine** for an academic paper (Journal of Intelligent Information Systems).
- The source of truth for the rules is `docs/kurallar/ek1_denetim_kurallari.md`; the HTML version is the original.
- The rules for the other documents (EK-2, defter, sicil fişi) are in `docs/kurallar/diger_belgeler_analizi.md`. They are not in scope yet.
- Decisions are in `docs/kararlar.md`. Do not decide something that a rule or decision there leaves open: write it as an open question in your report instead.

## How you work

1. You work on exactly one task file: `docs/gorevler/G-XX.md`. Do not go outside its scope. Do not refactor or "improve" anything else.
2. Only change files allowed by the task's "Dokunulacak dosyalar" section. If you have to touch another file, write down why in your report.
3. Every behaviour change comes with a test. Before you finish, run `uv run pytest -q` and `uv run ruff check .`; both must pass.
4. Do not commit and do not create branches; the orchestrator handles git. You only change files in your working directory.
5. When you finish, write the report in the format below as your **final message**. Keep it short; the orchestrator does not read the code, it reads this report.

```
DURUM: TAMAM | KISMEN | BAŞARISIZ
TESTLER: <passed>/<total>, ruff: temiz|<n hata>
DEĞİŞEN DOSYALAR: <list>
KABUL ÖLÇÜTLERİ: <one line per criterion: ✓ / ✗ + short note>
AÇIK SORULAR: <questions not answered by the rules/decisions, or "yok">
NOTLAR: <at most 3 lines>
```

## Technical standards

- Python 3.12, package management with `uv`. Source code goes in `src/staj_denetim/`, tests in `tests/`.
- Use type hints. Use `pydantic` v2 or dataclasses for data models.
- Rules with "Kuralla karar" are **deterministic**: plain Python, no model calls. Each rule is a separate function or class and returns `KuralSonucu(madde, karar: DOGRU|YANLIS|BELIRSIZ, gerekce: str, kanit: dict)`.
- Explanation text (gerekce) is in Turkish and specific, e.g. "Telefon 7 haneli (612 1400); en az 10 hane gerekir."
- Dates use `datetime.date`; do not depend on time zones. Public holidays come from the `holidays` package (TR). The academic calendar comes from a data file, never hard-coded.
- Model calls only go through the `ModelIstemcisi` interface: an OpenAI-compatible client whose address is configurable. Tests use a fake client.

## Prohibited (KVKK and license)

- **Never read, open or put in a prompt** anything under `veri/gercek/`. Use only `veri/sentetik/` and `tests/fixtures/` for test data.
- Do not write real-looking personal data in code or tests. Exception: examples copied verbatim from the rule documents (`docs/kurallar/`), which are already public, may be carried over to the rule data as they are. Do not invent new ones. Clearly made-up, generic test values in tests (common placeholder names such as "Ayşe Yılmaz", phones such as "0532 123 45 67", student numbers following the pattern) are allowed; what is prohibited is copying a real person's data or taking it from a real document. A synthetic T.C. kimlik number may have a valid checksum, but it must be generated, and those files are kept only under `tests/`.
- Do not add libraries with AGPL/GPL licences: PyMuPDF/fitz, ultralytics, etc. Use pypdfium2, pdfplumber, pypdf, opencv-python-headless, paddleocr and python-docx instead. Ask before adding any new dependency (in the AÇIK SORULAR section).
- Do not send data to external AI APIs from code. Model addresses come only from configuration.
