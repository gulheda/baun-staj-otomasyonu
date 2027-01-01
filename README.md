# BAÜN Staj Otomasyonu

**Staj başvurusunu kâğıt yığınından çıkarıp tek ekrana taşıyan sistem.** Balıkesir Üniversitesi Bilgisayar Mühendisliği için yapıldı. Öğrenci formu doldurur. Sistem 21 kuralı saniyeler içinde denetler, 4'ü komisyonda kalır. Komisyon yalnızca insan gözü isteyen işe bakar: imzaya, kaşeye, onaya.

### [▶ Canlı tanıtımı aç](https://gulheda.github.io/baun-staj-otomasyonu/)

Kurulum gerekmez. Komisyon ya da öğrenci olarak gezebilirsin. Tanıtımdaki bütün kişiler, firmalar ve belgeler uydurmadır ve işlem düğmeleri kapalıdır.

![Komisyonun ana masası: incelemeyi bekleyen başvurular ve 3B dosya](docs/gorseller/ana-masa.png)

---

## Hangi sorunu çözüyor?

Her yaz yüzlerce öğrenci staja başvuruyor. Her başvuru bir EK-1 formu demek. Formda yirmiden fazla alan, iki imza, bir kaşe ve birkaç tarih kuralı var. Komisyon üyeleri bu formları tek tek elle kontrol ediyor:

- Öğrenci numarası doğru mu?
- Staj 20 iş günü mü?
- Tarihler akademik takvimle çakışıyor mu?
- Cumartesi sayılmış mı?
- Başvuru başlangıçtan en az 10 gün önce mi?

Bir hata gözden kaçarsa öğrencinin stajı sonradan sayılmayabiliyor. Bulunan hata ise e-posta trafiğiyle haftalara yayılıyor.

Bu sistem işi ikiye ayırır:

| Makine yapar | İnsan yapar |
|---|---|
| Alanlar dolu mu, biçimi doğru mu | İmza ıslak mı, kaşe gerçek mi |
| İş günü sayımı (resmî tatiller, cumartesi) | Onay tarihinin el yazısı |
| Akademik takvim ve staj penceresi | Son karar: onay ya da düzeltme |
| Dönem stajında başvuru süresi | Yaz stajında 10 gün kuralı (el yazısı onay tarihi) |

İmza ve kaşeye hiçbir yapay zekâ karar vermez. Bunlar her zaman hocanın gözünden geçer.

---

## Nasıl çalışır?

```
Öğrenci formu doldurur ──► Sistem 21 kuralı denetler ──► Hata varsa alanın yanında söyler
        │
        ▼
Sistem resmî EK-1'i (dönem stajında EK-1A) PDF olarak üretir
        │
        ▼
Öğrenci yazdırır, firmaya imzalatıp kaşeletir, taratıp yükler
        │
        ▼
Komisyon taranmış belgeyi ve kontrol listesini yan yana görür ──► Onayla / Düzeltme iste
        │
        ▼
Büroya toplu Excel ──► Staj ──► Defter ──► Tamamlandı
```

Öğrenci hiçbir zaman "ne yapmam gerekiyor?" diye sormaz. Ekranında her an yapacağı **tek bir iş** görünür.

<p align="center">
  <img src="docs/gorseller/ogrenci-masa.png" width="300" alt="Öğrencinin telefon ekranı: komisyonun düzeltme notu ve tek eylem">
</p>

Komisyon tarafında ise taranmış belge solda, kontrol listesi sağda durur. Gerekirse sistemin ürettiği orijinal formla karşılaştırılır.

![Komisyon inceleme ekranı: imzalı nüsha ve hoca kontrol listesi](docs/gorseller/inceleme.png)

---

## Öne çıkanlar

- **Üç staj türü.** Yaz stajı 1, Yaz stajı 2 ve Dönem stajı. Dönem stajının kendi formu (EK-1A) ve kendi kuralları vardır: haftada en az 3 gün, yalnız işaretlenen günler sayılır, başvuru stajdan önceki ayın 10'una kadar yapılır.
- **Takvim bilen kurallar.** Resmî tatiller ve akademik takvim (güz başlangıcı, finaller, bütünlemeler) hesaba katılır. Cumartesi, işyeri çalışıyorsa öğrencinin beyanıyla iş günü sayılır; arife ve 28 Ekim tam gün sayılır (K-38).
- **Hata kaynağında yakalanır.** Kâğıt formu taratıp yüklemek yerine öğrenci web formunu doldurur. Yanlış bilgi daha form gönderilmeden düzeltilir.
- **Uçtan uca süreç.** Başvuru, düzeltme turu, büroya toplu gönderim (Excel ve e-posta), kabul belgesi, staj, defter incelemesi, tamamlandı ve aktarım. Her adım durum makinesiyle yönetilir, her değişiklik geçmişe yazılır.
- **Defterin ön kontrolü.** Yüklenen defterde eksik sayfa ve sayfası olmayan iş günleri komisyon açmadan bulunur. İmza ve kaşeye yine hoca bakar.
- **Talepler.** Onaydan sonra tarih ya da işyeri değişikliği, iptal ve sağlık raporu sistemden istenir, komisyon tek ekranda karar verir.
- **Denetimli soru botu.** Öğrencinin sorusuna bot staj kurallarından yanıt önerir. Komisyon yanıtı onaylar, düzeltir ya da siler; iyi yanıtlar sık sorulanlara girer.
- **Staj bilgileri ve üyelik.** Kurallar, süreç ve belgeler giriş yapmadan okunur. Öğrenci okul e-postasıyla hesap açar.
- **Bildirimler.** Komisyona ulaşma, düzeltme, onay, büroya gönderim, defter düzeltmesi, tamamlanma, ret, iptal ve talep sonucunda öğrenciye e-posta gider.
- **Koyu, sade arayüz.** Masaüstünde komisyon için, telefonda öğrenci için tasarlandı. Açık tema da var.

| | |
|---|---|
| ![Defter ön kontrolü: eksik sayfa ve sayfası olmayan iş günü](docs/gorseller/defter.png) | ![Komisyonun soru ekranı: bot yanıtları, onay ve puan](docs/gorseller/sorular.png) |
| ![Tarih değişikliği talebi: gerekçe, belge, kabul ya da ret](docs/gorseller/talep.png) | ![Herkese açık staj bilgileri sayfası](docs/gorseller/bilgi.png) |

---

## Kişisel veriler (KVKK)

Bu projede gizlilik bir özellik değil, başlangıç şartı:

- T.C. kimlik numarası veritabanında **şifreli** durur. Ekranlarda maskeli görünür (`259••••••60`).
- Belgeler web kökünün dışında saklanır. Yalnız yetkili kişiye açılır ve her açılış kayda geçer.
- Gerçek öğrenci belgeleri depoya hiç girmez. Hiçbir bulut yapay zekâ servisine gönderilmez.
- Her commit öncesinde otomatik bir gizlilik denetimi çalışır.
- Bu depodaki ve tanıtımdaki bütün veriler sentetiktir.

---

## Bir de makale var

Sistemin çekirdeği olan **EK-1 denetim motoru** (`src/staj_denetim/`) aynı zamanda bir araştırma çalışması. Taranmış Türkçe resmî formlardan alan çıkarma, kural tabanlı denetim ve imza/kaşe gibi görsel öğelerde insanın rolü üzerine, JIIS'e gönderilmek üzere bir makale hazırlanıyor. Kuralların tam metni [docs/kurallar/](docs/kurallar/) altında.

---

## Teknoloji

| Katman | Seçim |
|---|---|
| Uygulama | Python 3.12, Django 6 |
| Durum makinesi ve geçmiş | django-fsm-2, django-simple-history |
| Belge | python-docx (form üretimi), pdfplumber, Pillow |
| Excel | openpyxl |
| Arayüz | Sunucu tarafı şablonlar, sade CSS/JS, three.js (yerel, CDN yok) |
| Arka plan işleri | Veritabanı tabanlı iş kuyruğu (Redis gerekmez) |
| Test | pytest: 1000'i aşkın test |

---

## Kendi bilgisayarında çalıştır

[uv](https://docs.astral.sh/uv/) kurulu olsun:

```sh
git clone https://github.com/gulheda/baun-staj-otomasyonu.git
cd baun-staj-otomasyonu
uv sync

DEBUG=1 uv run python web/manage.py migrate
DEBUG=1 DEMO_GIRIS=1 uv run python web/manage.py ornek_veri --tanitim   # 21 sentetik başvuru
make demo                                                              # http://127.0.0.1:8000
```

- **Komisyon girişi:** `komisyon@ornek.test`. Şifre ilk çalıştırmada ekrana yazılır.
- **Öğrenci girişi:** `202313709901` – `202313709921` arası bir numara. Tanıtım modunda şifre sorulmaz. Bu yüzden `DEMO_GIRIS` yayında asla açılmamalı.
- **PDF üretimi:** EK-1'leri PDF'e çevirmek için LibreOffice kullanılır. macOS'ta LibreOffice yoksa Microsoft Word kullanılır.

Statik tanıtımı kendin üretmek için:

```sh
DEBUG=1 uv run python web/manage.py statik_tanitim --cikti _site
```

Testler ve kod denetimi: `make test` · `make lint`

---

## Depoda neler var?

| Yol | İçerik |
|---|---|
| `src/staj_denetim/` | EK-1 denetim motoru: kurallar, takvim, sentetik belge üreticisi |
| `web/` | Django uygulaması (öğrenci, komisyon, büro, yönetici) |
| `docs/kararlar.md` | Her kural kararı, tarihiyle ve gerekçesiyle |
| `docs/yol_haritasi.md` | Yapılan ve bekleyen işler |
| `docs/kurallar/` | EK-1 denetim kuralları ve diğer belgelerin analizi |
| `docs/gorevler/` | Her geliştirme görevinin tanımı ve kabul ölçütleri |

Proje, planlamayı ve kod incelemesini yapan bir yapay zekâ "orkestratörü" ile görev görev geliştirildi. Çalışma düzeni `CLAUDE.md` ve `AGENTS.md` dosyalarında anlatılıyor.
