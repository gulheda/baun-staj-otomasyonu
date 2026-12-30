# Sunucu kurulumu

Uygulama okulun kendi sunucusunda (kurum içi) çalışır. İki yol var: **Docker** (önerilen) ya da
**systemd**. İkisinde de önde HTTPS veren bir ters vekil (nginx) bulunur; uygulama yalnız
`127.0.0.1:8000` üzerinden dinler.

## Gereksinim

- Linux sunucu, 2 çekirdek, 4 GB bellek, belgeler için en az 20 GB disk.
- Docker yolu: Docker Engine ve `docker compose`.
- systemd yolu: Python 3.12, [uv](https://docs.astral.sh/uv/), PostgreSQL 15+, LibreOffice
  (`libreoffice-writer-nogui`; EK-1/EK-2 PDF'i için, yoksa yalnız DOCX iner).
- Kurumun SSL sertifikası ve bir alan adı (ör. `staj.ornek.edu.tr`).

## Ortam dosyası (.env)

`deploy/.env.ornek` dosyasını kopyalayın, değerleri doldurun, iznini kısın:

```sh
cp deploy/.env.ornek deploy/.env      # systemd için: /etc/staj/staj.env
chmod 600 deploy/.env
```

Zorunlu olanlar: `SECRET_KEY`, `TC_KIMLIK_ANAHTARI`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`,
`POSTGRES_PASSWORD` (Docker) ya da `DATABASE_URL` (systemd). Anahtarlar dosyadaki komutlarla
üretilir. `SECRET_KEY` yoksa uygulama açılmaz.

> `TC_KIMLIK_ANAHTARI` kaybolursa şifreli T.C. kimlik numaraları geri gelmez. Bir kopyasını
> yedeklerden ayrı, güvenli bir yerde saklayın. `DEMO_GIRIS` üretimde `0` kalır.

## Docker ile kurulum

Depo kökünde:

```sh
docker compose -f deploy/compose.yaml up -d --build
```

Üç servis açılır: `db` (PostgreSQL), `web` (gunicorn; açılışta `migrate` ve `collectstatic`
çalışır) ve `isci` (arka plan işleri). Veriler üç kalıcı hacimde durur: `veritabani`, `medya`
(yüklenen belgeler), `uygulama-verisi` (soru botu dizini).

nginx örneği (yalnız gerekli kısım):

```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;   # istemcinin gönderdiğinin üzerine yazar
    client_max_body_size 50m;
}
```

`/medya/` için nginx'te ayrı bir `location` **tanımlamayın**: belgeler yalnız uygulamanın yetki
denetleyen indirme adreslerinden iner.

## systemd ile kurulum (Docker'sız)

```sh
sudo useradd --system --create-home staj
sudo git clone <depo> /opt/staj && sudo chown -R staj:staj /opt/staj
cd /opt/staj && sudo -u staj uv sync --frozen --no-dev --group uretim
sudo cp deploy/systemd/staj-*.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now staj-web staj-isci
```

## İlk yönetici hesabı

```sh
docker compose -f deploy/compose.yaml exec web python web/manage.py createsuperuser
# systemd: cd /opt/staj && sudo -u staj sh -c \
#   'set -a; . /etc/staj/staj.env; set +a; .venv/bin/python web/manage.py createsuperuser'
```

Komisyon üyeleri ve roller `/admin/` üzerinden eklenir. Soru botunun dizini için bir kez
`python web/manage.py bot_dizinle` çalıştırın.

## Güncelleme

```sh
git pull
docker compose -f deploy/compose.yaml up -d --build      # göçler açılışta uygulanır
# systemd: uv sync --frozen --no-dev --group uretim && sudo systemctl restart staj-web staj-isci
```

Güncellemeden önce yedek alın.

## İşçinin çalıştığını görme

```sh
docker compose -f deploy/compose.yaml ps                 # web "healthy" olmalı
docker compose -f deploy/compose.yaml logs -f isci
curl -H 'Host: localhost' http://127.0.0.1:8000/saglik/  # "tamam" (200); veritabanı yoksa 503
# systemd: systemctl status staj-isci; journalctl -u staj-isci -f
```

Bekleyen ve hatalı işler `/admin/` içindeki denetim işi ve bildirim listelerinde görünür.

## Yedek

```sh
deploy/yedekle.sh                                        # Docker
DATABASE_URL=... MEDYA_DIZINI=/opt/staj/web/medya deploy/yedekle.sh   # systemd
```

Yedekler `/var/backups/staj` altına (`YEDEK_DIZINI`) tarihli yazılır; `SAKLAMA_GUN` (varsayılan
14) günden eskiler silinir. Günlük çalıştırma için cron: `30 2 * * * /opt/staj/deploy/yedekle.sh`.
Yedekleri sunucu dışında, kurum içi bir diske de kopyalayın.

## Geri yükleme

```sh
docker compose -f deploy/compose.yaml stop web isci
docker compose -f deploy/compose.yaml exec -T db sh -c \
  'pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < /var/backups/staj/veritabani-TARIH.dump
docker compose -f deploy/compose.yaml run --rm --no-deps -T web \
  sh -c 'rm -rf /app/web/medya/* && tar -C /app/web -xzf -' \
  < /var/backups/staj/medya-TARIH.tar.gz
docker compose -f deploy/compose.yaml start web isci
```

systemd: `pg_restore --clean --if-exists --no-owner -d "$DATABASE_URL" veritabani-TARIH.dump` ve
`tar -C /opt/staj/web -xzf medya-TARIH.tar.gz`, ardından servisleri yeniden başlatın.
Aynı `TC_KIMLIK_ANAHTARI` kullanılmalıdır.
