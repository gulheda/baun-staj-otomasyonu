# Kurulum: docs/kurulum.md. Bağlam depo köküdür: docker compose -f deploy/compose.yaml build
FROM python:3.12-slim

# soffice: oluşturulan EK-1/EK-2 DOCX dosyalarını PDF'e çevirir; yoksa yalnız DOCX iner.
# Şablonlar Arial/Times/Calibri/Cambria kullanır: ölçüsü aynı serbest lisanslı yazı tipleri
# (Liberation: OFL, Carlito/Caladea: OFL/Apache) olmadan PDF'te satırlar kayar.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libreoffice-writer-nogui fonts-dejavu-core \
       fonts-liberation2 fonts-crosextra-carlito fonts-crosextra-caladea \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH

WORKDIR /app
# KVKK: yalnız uygulamanın çalışması için gereken dosyalar; veri/ hiçbir zaman kopyalanmaz.
COPY pyproject.toml uv.lock ./
COPY src/ src/
RUN uv sync --frozen --no-dev --group uretim
COPY web/ web/
COPY docs/kurallar/ docs/kurallar/
COPY sablonlar/KDYS.FR.0296.docx sablonlar/KDYS.FR.0298.docx sablonlar/

RUN useradd --system --uid 1000 --home-dir /home/staj --create-home staj \
    && mkdir -p web/medya web/statik /app/dizin \
    && chown staj:staj web/medya web/statik /app/dizin \
    && chmod 0750 web/medya /app/dizin
USER staj

# bot_dizini 'veri' adlı yolları KVKK gereği reddeder: dizin /app/dizin altında.
ENV BOT_DIZIN_YOLU=/app/dizin/bot_dizini.sqlite3
EXPOSE 8000
CMD ["sh", "-c", "umask 027 && python web/manage.py migrate --noinput && python web/manage.py createcachetable && python web/manage.py collectstatic --noinput && (python web/manage.py bot_dizinle || echo 'bot dizini kurulamadi') && exec gunicorn --chdir web --bind 0.0.0.0:8000 --workers ${GUNICORN_WORKERS:-3} --timeout 120 --access-logfile - --access-logformat '%(h)s %(t)s %(m)s %(U)s %(s)s %(b)s %(L)s' config.wsgi"]
