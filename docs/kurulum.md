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
cp deploy/.env.ornek deploy/.env && chmod 600 deploy/.env          # Docker
sudo install -D -o root -g staj -m 640 deploy/.env.ornek /etc/staj/staj.env   # systemd
```

Zorunlu olanlar: `SECRET_KEY`, `TC_KIMLIK_ANAHTARI`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`,
`POSTGRES_PASSWORD` (Docker) ya da `DATABASE_URL` (systemd). Anahtarlar dosyadaki komutlarla
üretilir. `SECRET_KEY` yoksa uygulama açılmaz.

- `ALLOWED_HOSTS` içinde site adının yanında `localhost` **kalmalı**: konteyner sağlık denetimi
  bu adla gelir; yoksa web "unhealthy" görünür ve işçi hiç başlamaz.
- `SECURE_SSL_REDIRECT` tek anahtardır: HTTPS yönlendirmesi, `Secure` çerezler ve HSTS birlikte
  açılır/kapanır. Varsayılan `1`; yalnız HTTPS'siz kurum içi denemede `0` yapın.
- Parolada yalnız harf ve rakam kullanın (`openssl rand -hex 24`).

> `TC_KIMLIK_ANAHTARI` kaybolursa şifreli T.C. kimlik numaraları geri gelmez. Bir kopyasını
> yedeklerden ayrı, güvenli bir yerde saklayın. `DEMO_GIRIS` üretimde `0` kalır.

### E-posta, üye olma ve şifre sıfırlama

Öğrenci hesabını kendisi açar (`/uye-ol/`): hesap pasif açılır, e-postadaki bağlantıyla etkinleşir.
Şifremi unuttum da e-postayla çalışır. Bu yüzden canlıda **SMTP ayarları zorunludur**
(`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`,
`DEFAULT_FROM_EMAIL`) ve bağlantılar `SITE_URL` ile kurulur. Hoca ve komisyon hesaplarını yine
yönetici `/admin/` üzerinden açar.

- `OGRENCI_EPOSTA_ALAN_ADLARI`: üye olunabilecek alan adları, virgülle
  (varsayılan `ogr.balikesir.edu.tr`). Başka adresle kayıt reddedilir.
- Bağlantılar 24 saat geçerlidir; kayıt, sıfırlama ve giriş için IP ve e-posta başına 15 dakikalık
  deneme sınırı vardır (aşılınca 429).
- Sınır sayaçları üretimde veritabanı önbelleğinde tutulur; böylece gunicorn işçileri (ayrı
  süreçler) aynı sayacı görür. Tablo açılışta `createcachetable` ile kurulur (Docker ve systemd
  bunu kendisi yapar).
- Uygulama nginx arkasında olduğundan istemci IP'si `ISTEMCI_IP_BASLIGI=X-Real-IP` ile okunur.
  **Sıra önemli (mevcut kurulumu güncellerken de):** önce nginx'e
  `proxy_set_header X-Real-IP $remote_addr;` ekleyip nginx'i yeniden yükleyin, sonra `.env`'e
  `ISTEMCI_IP_BASLIGI=X-Real-IP` yazın. nginx başlığı yazmadan ayar açılırsa istemcinin gönderdiği
  değer aynen geçer ve IP sınırı aşılır. Ayar hiç yapılmazsa bütün istekler vekilin IP'sinden
  gelmiş sayılır: 20 hatalı deneme sitenin tüm girişini 15 dakika kilitler.
- E-posta başına sınır bilinçli bir ödünleşimdir: başkasının adresiyle 5 hatalı giriş o hesabı
  (komisyon ve yönetici hesapları dahil) 15 dakika bekletir; şifre denemeyi yavaşlatmanın bedeli
  budur. `/admin/login/` da aynı sınıra tabidir.

## Docker ile kurulum

Depo kökünde:

```sh
docker compose -f deploy/compose.yaml up -d --build
```

Üç servis açılır: `db` (PostgreSQL), `web` (gunicorn; açılışta `migrate`, `collectstatic` ve
`bot_dizinle` çalışır) ve `isci` (arka plan işleri). Veriler üç kalıcı hacimde durur:
`veritabani`, `medya` (yüklenen belgeler, yalnız uygulama kullanıcısına açık), `bot-dizini`
(soru botu dizini).
İmaj, PDF'lerin şablondaki gibi çıkması için Arial/Times/Calibri/Cambria ile ölçüsü aynı
serbest yazı tiplerini (Liberation, Carlito, Caladea) içerir. Uygulama hataları (izlemeyle
birlikte) `docker compose -f deploy/compose.yaml logs web` içinde görünür.

nginx örneği (yalnız gerekli kısım):

```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;   # istemcinin gönderdiğinin üzerine yazar
    proxy_set_header X-Real-IP $remote_addr;      # deneme sınırı için gerçek istemci IP'si
    client_max_body_size 50m;
}
```

`/medya/` için nginx'te ayrı bir `location` **tanımlamayın**: belgeler yalnız uygulamanın yetki
denetleyen indirme adreslerinden iner.

## systemd ile kurulum (Docker'sız)

Birimler `ProtectHome=true` ile çalışır; bu yüzden Python `/home` altına değil `/opt/staj/.python`
altına kurulur (`UV_PYTHON_INSTALL_DIR`). Belgeler yalnız `staj` kullanıcısına ve grubuna açıktır.

```sh
sudo useradd --system --create-home staj
sudo git clone <depo> /opt/staj
sudo mkdir -p /opt/staj/web/medya && sudo chown -R staj:staj /opt/staj
sudo chmod 750 /opt/staj /opt/staj/web/medya
cd /opt/staj && sudo -u staj env UV_PYTHON_INSTALL_DIR=/opt/staj/.python \
  uv sync --frozen --no-dev --group uretim
sudo cp deploy/systemd/staj-*.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now staj-web staj-isci
```

## İlk yönetici hesabı

```sh
docker compose -f deploy/compose.yaml exec web python web/manage.py createsuperuser
# systemd (ortam dosyasını systemd okur; kabukta çalıştırılmaz):
sudo systemd-run --pty --wait -p User=staj -p WorkingDirectory=/opt/staj \
  -p EnvironmentFile=/etc/staj/staj.env /opt/staj/.venv/bin/python web/manage.py createsuperuser
```

Komisyon üyeleri ve roller `/admin/` üzerinden eklenir. Soru botunun dizini (bilgi dosyaları
ve sık sorulanlar) her açılışta `bot_dizinle` ile yeniden kurulur; elle de çalıştırılabilir
(yukarıdaki komutlarda `createsuperuser` yerine).

## Güncelleme

```sh
git pull
docker compose -f deploy/compose.yaml up -d --build      # göçler açılışta uygulanır
# systemd:
sudo -u staj env UV_PYTHON_INSTALL_DIR=/opt/staj/.python uv sync --frozen --no-dev --group uretim
sudo systemctl restart staj-web staj-isci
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
sudo deploy/yedekle.sh                                   # Docker (depo kökünde)
sudo ORTAM_DOSYASI=/etc/staj/staj.env MEDYA_DIZINI=/opt/staj/web/medya \
  /opt/staj/deploy/yedekle.sh                            # systemd
```

Günlük çalıştırma için root'un crontab'ına (`sudo crontab -e`) kurulumunuza uyan satırı ekleyin:

```
30 2 * * * cd /opt/staj && deploy/yedekle.sh
30 2 * * * ORTAM_DOSYASI=/etc/staj/staj.env MEDYA_DIZINI=/opt/staj/web/medya /opt/staj/deploy/yedekle.sh
```

Yedekler `/var/backups/staj` altına (`YEDEK_DIZINI`) tarihli, yalnız root'a açık yazılır; yarıda
kalan yedek geçerli adla bırakılmaz. `SAKLAMA_GUN` (varsayılan 14) günden eskiler silinir.
Veritabanı parolası komut satırına yazılmaz. Yedekleri kurum içi ikinci bir diske de kopyalayın.

## Geri yükleme

Önce medya arşivinin sağlam olduğunu doğrulayın; bozuksa hiçbir şeyi silmeyin:

```sh
tar -tzf /var/backups/staj/medya-TARIH.tar.gz > /dev/null && echo arşiv sağlam
```

Docker:

```sh
docker compose -f deploy/compose.yaml stop web isci
docker compose -f deploy/compose.yaml exec -T db sh -c \
  'pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < /var/backups/staj/veritabani-TARIH.dump
docker compose -f deploy/compose.yaml run --rm --no-deps -T web sh -c \
  'mkdir /tmp/geri && tar -C /tmp/geri -xzf - && rm -rf /app/web/medya/* \
   && cp -a /tmp/geri/medya/. /app/web/medya/' \
  < /var/backups/staj/medya-TARIH.tar.gz
docker compose -f deploy/compose.yaml start web isci
```

systemd:

```sh
sudo systemctl stop staj-web staj-isci
sudo -u postgres pg_restore --clean --if-exists --no-owner --role=staj -d staj \
  /var/backups/staj/veritabani-TARIH.dump
sudo mkdir /tmp/geri && sudo tar -C /tmp/geri -xzf /var/backups/staj/medya-TARIH.tar.gz \
  && sudo rm -rf /opt/staj/web/medya && sudo mv /tmp/geri/medya /opt/staj/web/medya \
  && sudo chown -R staj:staj /opt/staj/web/medya && sudo chmod 750 /opt/staj/web/medya
sudo systemctl start staj-web staj-isci
```

Aynı `TC_KIMLIK_ANAHTARI` kullanılmalıdır.
