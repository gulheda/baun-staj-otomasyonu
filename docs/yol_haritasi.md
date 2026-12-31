# Yol haritası

Durum: ⬜ bekliyor · 🔄 ajanda · 👀 incelemede · ✅ birleşti

## Aşama 0: Çalışma düzeni (✅ 17.12.2026)
Bu aşamada şunlar kuruldu: depo, AGENTS.md ve CLAUDE.md, ajan, inceleme ve birleştirme betikleri, gizlilik kancası ve ajan-yurutucu alt ajanı.

## Aşama 1: EK-1 denetim motoru ve makale değerlendirmesi

| Görev | İş | Ajan | Bağımlı | Madde | Durum |
|---|---|---|---|---|---|
| G-00 | Proje iskeleti, `KuralSonucu`, `ModelIstemcisi` arayüzü | codex sol | — | — | ✅ |
| G-01 | Kuralları ve akademik takvimi makine okunur hâle getirmek (md + YAML) | gemini / codex | — | hepsi | ✅ |
| G-02 | Ortak doğrulayıcılar: boş değer, E/H, tarih, e-posta, telefon, TC, öğrenci no, ad soyad | codex sol | G-00 | 1, 2, 3, 4, 11, 13, 14, 15 | ✅ |
| G-03 | İş günü hesaplayıcı, akademik takvim, teslim süresi | codex astra | G-01, G-02 | 12, 21, 26 | ✅ |
| G-04 | Firma ve yetkili kuralları, kaşe istisnası | codex sol | G-02 | 5, 6, 7, 8, 16, 17, 18 | ✅ |
| G-05 | Alan çıkarım şeması (VLM → JSON), istem şablonları, model maddeleri | codex astra | G-00 | 0, 9, 10, 25 | ✅ |
| G-06 | PDF iç yapısı: gömülü resim, imza/kaşe bölgesi, belgeler arası aynı görüntü | codex astra | G-00 | 19, 20, 22 | ✅ |
| G-07 | Sentetik EK-1 üretici: şablondan doğru/yanlış etiketli varyantlar | gemini | G-01 | — | ✅ |
| G-08 | Denetim hattı ve CLI: belge → alanlar → 25 karar → JSON/CSV | codex sol | G-02..G-06 | — | ✅ |
| G-09 | Değerlendirme: iki komisyon üyesi ve sistem, uzlaşı filtresi, madde bazında metrikler, kappa, makale tabloları | codex astra | G-08 | — | ✅ |
| G-10 | Yerel pilot kılavuzu: Qwen3-VL-8B ile vLLM/Ollama kurulumu ve gerçek veride çalıştırma (kullanıcı yerelde yapar) | gemini | G-08 | — | ✅ |

Paralel yürütülebilecek gruplar: {G-00, G-01}, ardından {G-02, G-05, G-06, G-07}, ardından {G-03, G-04}, en son G-08, G-09 ve G-10.

## Aşama 2: Diğer belgeler (EK-2, defter, sicil fişi, zorunluluk belgesi)
`diger_belgeler_analizi.md` dosyasından EK-1'deki gibi kural belgeleri çıkarılacak.

## Aşama 3: Web sistemi
Django, iş akışı durum makinesi, bildirimler, soru-cevap botu. Ayrıntılar araştırma raporunda.

Plan: `docs/web_plani.md`. Aşama 2 web'den sonraya ertelendi (K-17).

| Görev | İş | Ajan | Bağımlı | Durum |
|---|---|---|---|---|
| W-01 | Django iskeleti, roller, giriş, Basvuru durum makinesi, geçmiş | codex astra | G-10 | ✅ |
| W-02 | Öğrenci başvurusu ve belge yükleme | codex | W-01 | ✅ |
| W-03 | Otomatik ön kontrol (arka plan işi, belge_denetle) | codex | W-02 | ✅ |
| W-10 | K-22: EK-1 web formu, anlık kural denetimi, PDF üretimi, imzalı nüsha | codex astra | W-03 | ✅ |
| W-04 | Hoca paneli: kontrol listesi (imza/kaşe/onay tarihi gözle), onay/düzeltme | codex | W-10 | ✅ |
| W-05 | Staj bürosuna toplu gönderim | codex | W-04 | ✅ |
| W-06 | Staj sonu: defter, sicil fişi işareti (K-25), Aktar | codex | W-05 | ✅ |
| W-07 | E-posta bildirimleri | codex | W-04 | ✅ |
| W-09 | Soru-cevap botu (yerel model) | codex | W-01 | ✅ (bekletiliyor, K-27) |
| W-11 | Tanıtım: öğrenci numarasıyla giriş (K-26) | claude-sonnet | W-01 | ✅ |
| W-12 | Arayüz: grafit koyu tema, dosya sarısı vurgu, EK-1 kâğıdı | claude-opus | W-11 | ✅ |
| W-13 | Arayüz: hareket, staj takvimi, öğrenci yol çizgisi | claude-opus | W-12 | ✅ |
| W-16 | Arayüz: 3B dosyalı ana masa ve inceleme ekranı | claude-opus | W-13 | ✅ |
| W-17 | Tanıtım verisi ve statik önbellek kırma | claude-sonnet | W-16 | ✅ |
| W-19 | Öğrenci ekranı: 3B dosya ve kolay kullanım | claude-opus | W-17 | ✅ |
| W-20 | Staj türleri: Yaz stajı 1-2 (Dönem stajı EK-1A görevini bekliyor) | claude-opus | K-29 | ✅ |
| W-21 | Dönem stajı (EK-1A) desteği | claude-opus | W-20 | ✅ |
| W-22 | Dönem stajında başvuru süresi (K-30) | claude-sonnet | W-21 | ✅ |
| W-23 | Düzeltme sonrası süre ilk gönderime göre (K-34) | claude-sonnet | W-22 | ✅ |
| W-24 | Komisyon incelemesinde gerçek belge | claude-sonnet | W-23 | ✅ |
| W-25 | GitHub Pages statik tanıtım + küçük eksikler | claude-opus | W-24 | ✅ |
| W-26 | Üst menü + mor gece / mercan kimlik | claude-opus | W-25 | ✅ |
| W-27 | Fuşya gece kimliği + 3B dosya (iki rol) | claude-opus | W-26 | ✅ |
| W-28 | Tanıtım giriş sayfası yeniden tasarım | claude-sonnet | W-27 | ✅ |
| W-29 | Tanıtım: ana sayfa renkleri, kolay geçiş, sıfır hata | claude-sonnet | W-28 | ✅ |
| W-30 | Öğrenci sadeleştirme + tanıtımda yeni başvuru | claude-opus | W-29 | ✅ |
| W-31 | Uçtan uca arayüz denetimi ve düzeltme | claude-opus | W-30 | ✅ |
| W-32 | Öğrenci masası 3B dosya ölçüsü | claude-sonnet | W-31 | ✅ |
| W-33 | EK-2 web formu, IBAN/VKN denetimi | claude-opus | W-32 | ✅ |
| W-34 | Staj defteri otomatik ön kontrolü | claude-sonnet | W-32 | ✅ |
| W-35 | Sicil fişi tek adım (K-36) | claude-sonnet | W-34 | ✅ |
| W-36 | Soru botu: komisyon denetimi, puan, sık sorulanlar (K-37) | claude-opus | W-35 | ✅ |
| W-37 | Üretime hazırlık: PostgreSQL, kurulum, güvenlik | claude-opus | W-36 | ✅ |
| W-38 | Güncel kurallar (K-38) ve Staj bilgileri sayfası | claude-opus | W-36 | ✅ |
| W-37b | PostgreSQL CI hataları | claude-opus | W-37 | ✅ |
| W-39 | İşleyiş eksikleri: geri çekme, ret, değişiklik/iptal, rapor, Staj I, ders programı | claude-opus | W-38 | ✅ |
| W-40 | Öğrenci üye olma ve şifre sıfırlama | claude-opus | W-39 | ✅ |
| W-41 | Denetim düzeltmeleri (bilgi, mimari, canlı akış) | claude-opus | W-40 | 🔄 |
| W-08 | Microsoft girişi ve Graph ile Aktar — **ertelendi (K-26)** | — | K-18 | ⏸ |
