# Aşama 3: Web sistemi planı

Dayanak: ders notları (bölüm 2–5), araştırma raporu (`reports/`), `docs/kararlar.md`. Denetim motoru (`staj_denetim`) olduğu gibi kullanılır. Web katmanı yeni kural yazmaz.

## Teknoloji (araştırma raporundan)
- **Uygulama:** Django ve Django admin. Akademisyen paneli için önce admin kullanılır, sonra özelleştirilir.
- **Arayüz:** Sunucu tarafında üretilen şablonlar ve HTMX. Ayrı bir React projesi kurulmaz.
- **Veritabanı:** Geliştirmede SQLite, üretimde PostgreSQL. Kod aynı kalır.
- **Arka plan işi:** Yükleme sonrası denetim, modele bağlı olduğu için onlarca saniye sürebilir. Bu iş veritabanı tabanlı bir iş kuyruğunda çalışır. Kuyruğun hangisi olacağına W-01 karar verir; Redis gerektirmeyen bir kuyruk tercih edilir.
- **Başvuru durumu:** `django-fsm-2` ile durum makinesi. Değişiklik geçmişi `django-simple-history` ile tutulur.
- **Dosyalar:** Web kökünün dışında, yetki kontrollü bir görünüm üzerinden sunulur.
- **PDF görüntüleme:** Tarayıcıda PDF.js. Sayfa bazında ret seçeneği vardır.
- **Bildirim:** Önce e-posta (SMTP). Telegram/WhatsApp sonraya kalır.
- **Excel:** `openpyxl`. Microsoft Graph ile çevrim içi Excel'e "Aktar", SSO'dan sonra yapılır.

## Başvuru durumları
```
TASLAK → ON_KONTROLDE → DUZELTME_BEKLIYOR ⇄ INCELEMEDE → ONAYLANDI → BUROYA_GONDERILDI
  → KABUL_BELGESI_YUKLENDI → STAJDA → DEFTER_YUKLENDI ⇄ DEFTER_DUZELTME → SICIL_YUKLENDI
  → TAMAMLANDI → AKTARILDI
```

## K-22 değişikliği (22.12.2026)
EK-1 artık web formuyla doldurulur; sistem PDF üretir, öğrenci imzalı/kaşeli nüshayı taratıp yükler, imza-kaşeyi hoca gözle kontrol eder. Bilgi maddeleri formda kesin denetlenir. W-10 bu akışı kurar; W-03'teki model tabanlı ön kontrol web akışında varsayılan olarak kapalıdır.

## Görevler (MVP sırası)
| Görev | İş | Bağımlı |
|---|---|---|
| W-01 | Django iskeleti, roller (öğrenci, komisyon üyesi, yönetici), giriş (geliştirmede e-posta + şifre), `Basvuru` modeli ve durum makinesi, geçmiş kaydı | G-10 |
| W-02 | Öğrenci başvurusu: bilgiler, belge yükleme (EK-1 PDF, Excel, isteğe bağlı EK-2), dosya tipi/boyut kontrolü, aydınlatma metni "okudum" (açık rıza değil, kanuni yükümlülük dayanağı; araştırma raporu) | W-01 |
| W-03 | Otomatik ön kontrol: yükleme sonrası arka plan işi, `belge_denetle`, madde bazında öğrenci mesajları (Gönderimi durdur / Yeniden tara / Uyarı / Kuralı karşılıyor), "imza var" itirazı | W-02 |
| W-10 | **K-22:** EK-1 web formu, anlık kural denetimi, şablondan PDF üretimi, imzalı nüsha yükleme | W-03 |
| W-04 | Komisyon paneli (imza/kaşe/onay tarihi için hoca kontrol listesi dahil): liste ve filtre, PDF ile denetim sonuçları yan yana, onayla / not ile düzeltme iste, geçmiş | W-03 |
| W-05 | Staj bürosuna toplu gönderim: seçme, birleşik Excel, e-posta (adres ayarlardan); kabul belgesinin geri yüklenmesi | W-04 |
| W-06 | Staj sonu: defter yükleme, sayfa bazında ret, sicil fişi geldi işareti (K-25, dosya yok), onay, "Aktar" (önce Excel indirme) | W-05 |
| W-07 | E-posta bildirimleri: öğrencinin bir şey yapması ya da bir sonucu öğrenmesi gereken durumlarda (W-41: her durum değişiminde değil) | W-03 |
| W-09 | Soru-cevap botu (RAG, yerel model) | W-01 |
| W-08 | **En son:** Microsoft (üniversite) hesabıyla giriş ve çevrim içi Excel'e Graph ile "Aktar" (bilgi işlem başvurusu da o zaman yapılır) | K-18 |

## Kişisel veri (KVKK) kuralları
- Gerçek belgeler yalnızca sunucuda tutulur. Geliştirmede sentetik veri kullanılır.
- T.C. kimlik numarası veritabanında alan düzeyinde şifrelenir.
- Bütün indirme ve görüntülemeler kaydedilir.
- Silme süresi kararla belirlenecek.
