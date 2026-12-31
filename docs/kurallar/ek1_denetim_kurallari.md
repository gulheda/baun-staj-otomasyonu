Balıkesir Üniversitesi Mühendislik Fakültesi, Bilgisayar Mühendisliği Staj Komisyonu

# EK-1 Zorunlu Staj Kabul Formu Denetim Kuralları

Komisyon üyelerinin ve yapay zekâ tabanlı belge denetim sisteminin aynı ölçütlerle karar vermesi için her maddenin "doğru" sayılma koşulunu tanımlar.

|  |  |
| --- | --- |
| Denetlenen form | KDYS.FR.0296 |
| Kapsam | Yaz stajı (EK-1) |
| Kural sayısı | 25 |
| Hazırlanma | 17.10.2026 |
| Sürüm | 1 |

<details>
<summary>Kurallar listesi</summary>

- [Değerlendirme yöntemi](#yontem)
- [Ortak tanımlar](#tanimlar)
- [0. Belge türü](#m0)
- [1. Öğrenci numarası](#m1)
- [2. Ad soyad](#m2)
- [3. TC kimlik numarası](#m3)
- [4. E-posta ve telefon](#m4)
- [5. Firma adı](#m5)
- [6. Faaliyet alanı](#m6)
- [7. Firma telefonu](#m7)
- [8. Firma e-postası](#m8)
- [9. Çalışan sayısı](#m9)
- [10. Mühendis sayısı](#m10)
- [11. Yurt dışı stajı](#m11)
- [12. Staj tarihleri](#m12)
- [13. Cumartesi](#m13)
- [14. Ücret](#m14)
- [15. Yetkili ad soyad](#m15)
- [16. Görev unvanı](#m16)
- [17. Yetkili e-postası](#m17)
- [18. Yetkili telefonu](#m18)
- [19. Kaşe](#m19)
- [20. Yetkili imzası](#m20)
- [21. Onay tarihi ve teslim](#m21)
- [22. Öğrenci imzası](#m22)
- [25. Form başlık kutusu](#m25)
- [26. Staj tarihlerinin uygunluğu](#m26)
- [Akademik takvim](#takvim)

</details>

## İçindekiler

- [Değerlendirme yöntemi](#yontem)
- [Ortak tanımlar](#tanimlar)

**Belge**

- [0 Belge türü](#m0)

**Öğrencinin**

- [1 Öğrenci numarası](#m1)
- [2 Ad soyad](#m2)
- [3 TC kimlik numarası](#m3)
- [4 E-posta ve telefon](#m4)

**Staj yapılan yerin**

- [5 Firma adı](#m5)
- [6 Faaliyet alanı](#m6)
- [7 Firma telefonu](#m7)
- [8 Firma e-postası](#m8)
- [9 Çalışan sayısı](#m9)
- [10 Mühendis sayısı](#m10)
- [11 Yurt dışı stajı](#m11)
- [12 Başlama ve bitiş tarihi](#m12)
- [13 Cumartesi çalışma](#m13)
- [14 Ücret](#m14)

**İşveren veya yetkilinin**

- [15 Ad soyad](#m15)
- [16 Görev unvanı](#m16)
- [17 E-posta](#m17)
- [18 Telefon](#m18)
- [19 Kaşe](#m19)
- [20 İmza](#m20)

**Öğrencinin onayı**

- [21 Onay tarihi ve teslim](#m21)
- [22 Öğrenci imzası](#m22)

**Form ve tarihler**

- [25 Form başlık kutusu](#m25)
- [26 Staj tarihlerinin uygunluğu](#m26)
- ~~[23 İlgili makama](#kaldirilan)~~
- ~~[24 Belge türü](#kaldirilan)~~

**Ek**

- [Akademik takvim](#takvim)

<a id="yontem"></a>

## Değerlendirme yöntemi

Çalışmada komisyonun kararları ile sistemin kararları madde madde karşılaştırılır.

1. İki komisyon üyesi bütün belgeleri birbirinden bağımsız olarak bu kurallara göre denetler.
2. Aynı belgeleri yapay zekâ tabanlı sistem denetler. Sistem yerel olarak çalışan görsel dil modelleriyle çalışır; belgeler ve kişisel veriler kurum dışına çıkmaz.
3. Her madde için karar "doğru" ya da "yanlış" olarak verilir; sistem kararının gerekçesini de yazar.
4. Karşılaştırma yalnızca iki komisyon üyesinin tam uzlaştığı maddelerde yapılır. Uzlaşılmayan madde, yalnızca o madde, değerlendirme dışında kalır; belgenin diğer maddeleri değerlendirilir.

- **Kuralla karar** Model alandaki değeri okur, karar kesin bir kuralla (kodla) verilir.
- **Modelle karar** Görsel dil modeli belgeye bakarak ve mantıksal değerlendirme yaparak karar verir.
- **Model ve PDF incelemesi** Model kararına ek olarak PDF dosyasının iç yapısı da incelenir.

<a id="tanimlar"></a>

## Ortak tanımlar

Birden fazla kuralda geçen tanımlar. Kurallarda bu adlarla anılır.

### Boş sayılan değer

Hiçbir şey yazılmamışsa ya da yalnızca `-`, `—` veya `yok` yazılmışsa alan boş sayılır.

### E/H alanı

`E`, `H`, `Evet` ve `Hayır` doğrudur. Alan boşsa yanlıştır.

### Tarih biçimi

- Sıra gün, ay, yıl olmalıdır.
- Ayraç nokta, eğik çizgi ya da tire olabilir: `03.08.2026` `03/08/2026` `03-08-2026`
- Ay yazıyla da yazılabilir: `3 Ağustos 2026`
- Tarih takvimde gerçekten var olmalıdır.

### E-posta biçimi

- Tek bir `@` işareti bulunur.
- "@" işaretinden önceki kısım boş değildir.
- Alan adında en az bir nokta vardır (`gmail.com`).
- Adreste boşluk yoktur.

### Telefon biçimi

- Boşluk, tire, parantez atılır; baştaki `+90`, `90` ya da `0` atılır.
- Kalan kısım 10 hanedir: sabit hat 2, 3 ya da 4 ile; cep telefonu 5 ile; ya da 850 ile başlar.
- Ya da 444 ile başlayan 7 haneli numaradır.

### Kaşe istisnası

İlgili bölüme kaşe basılmışsa ve kaşede o bilgi (telefon, e-posta) yazıyorsa alan boş kalabilir. Alan doluysa yazılan değer yine kurala uymalıdır.

### Islak

Kaşe ya da imza kâğıda mürekkeple basılmış veya atılmıştır: mürekkep koyuluğu ve çizgi kalınlığı yer yer değişir, kenarlar hafif dağınıktır, kalemin bastırıldığı yerler belirgindir, altındaki matbu yazı ve çizgilerle üst üste biner.

### Resim olarak yapıştırılmamış

- Çevresinde düz renkli dikdörtgen bir zemin yoktur.
- Kenarları keskin değildir; çözünürlüğü belgenin geri kalanıyla aynıdır.
- PDF içinde ayrı bir resim olarak eklenmemiştir.
- Aynı görüntü başka belgelerde birebir tekrar etmez.

<a id="kurallar"></a>

## Kurallar

Kurallar formdaki bölümlerin sırasıyla verilmiştir. Madde numaraları, belgede dikkat edilecekler listesindeki numaralardır. Örneklerdeki belge numaraları, 19 örnek belgelik inceleme kümesine aittir.

### Belge

<a id="m0"></a>

#### 0. Belge EK-1 yaz stajı formu mu?

**Modelle karar**

- Sağ üst köşede `EK-1` yazar.
- Başlıkta `ZORUNLU STAJ KABUL FORMU (Yaz stajı)` yazar.
- Belgede `EK-1A` ya da "Dönem İçi" yazıyorsa belge çalışmaya alınmaz.
- Bu iki ibare birbiriyle çelişiyorsa (sağ üstte EK-1, başlıkta Dönem İçi) madde yanlıştır.

**Not:** EK-1 yaz stajı, EK-1A dönem içi stajı formudur. Form yapısında başka farklar da vardır, ama temel ayırt edici bu ibaredir. Eski madde 24 (belge türü) bu maddeyle birleştirilmiştir.

### Öğrencinin

<a id="m1"></a>

#### 1. Öğrenci numarası doğru biçimde girilmiş mi?

**Kuralla karar**

- 12 hanedir ve yalnızca rakamdan oluşur.
- `YYYY13709NNN` düzenine uyar.
- Giriş yılı (YYYY) 2015 ile içinde bulunulan yıl arasındadır. Bölüm 2015'te öğrenci almaya başlamıştır.

| Hane | Değer | Anlamı |
| --- | --- | --- |
| 1–4 | YYYY | Giriş yılı |
| 5 | 1 | Birinci öğretim |
| 6–7 | 37 | Mühendislik Fakültesi |
| 8–9 | 09 | Bilgisayar Mühendisliği Bölümü |
| 10–12 | NNN | Öğrencinin sıra numarası |

* **Doğru** `202313709045`
* **Yanlış** `201213709045` (yıl 2015'ten önce), `20231370904` (11 hane)

<a id="m2"></a>

#### 2. Ad ve soyad yalnızca harflerden mi oluşuyor?

**Kuralla karar**

- Alan boş değildir.
- Yalnızca harf (Türkçe harfler dahil) ve boşluk içerir; rakam ya da işaret yoktur.
- En az iki sözcükten (ad ve soyad) oluşur.
- Her sözcük en az iki harftir; Türkçede tek harfli ad yoktur.

<a id="m3"></a>

#### 3. TC kimlik numarası geçerli mi?

**Kuralla karar**

- 11 hanedir ve yalnızca rakamdan oluşur.
- İlk hane 0 değildir.
- **10. hane:** 1., 3., 5., 7. ve 9. hanelerin toplamı 7 ile çarpılır; bundan 2., 4., 6. ve 8. hanelerin toplamı çıkarılır. Sonucun 10'a bölümünden kalan 10. haneye eşittir.
- **11. hane:** İlk 10 hanenin toplamının 10'a bölümünden kalan 11. haneye eşittir.
- Numara `99` ile başlıyorsa (yabancı kimlik numarası) uyruk da yazılmıştır.

**Not:** Uyruk, 99 ile başlayan numaralar dışında denetlenmez. Numaranın yanına yazılan "/ T.C." ya da "/ Türk" gibi ekler kabul edilir. Yabancı kimlik numaraları da aynı doğrulama kurallarına uyar.

* **Yanlış** Örnek 01: numara 99 ile başlıyor, uyruk yazılmamış.

<a id="m4"></a>

#### 4. Öğrencinin e-posta adresi ve telefonu girilmiş mi, biçimleri doğru mu?

**Kuralla karar**

- E-posta ve telefon ikisi de yazılmıştır.
- E-posta, e-posta biçimine uyar.
- Telefon yalnızca cep telefonu olabilir: işaretler ve baştaki +90, 90 ya da 0 atıldıktan sonra 10 hanedir ve 5 ile başlar.

* **Yanlış** Örnek 03 ve 16: telefon yazılmamış, yalnızca e-posta var.

### Staj yapılan yerin

<a id="m5"></a>

#### 5. Firma adı girilmiş mi?

**Kuralla karar**

- Alan boş değildir.
- Bilgisayarla, elle ya da doğrudan o alana basılan kaşeyle yazılmış olabilir; kaşede firmanın adı yazar.

* **Doğru** Örnek 07: firma adı alanına kaşe basılmış.

<a id="m6"></a>

#### 6. Faaliyet alanı girilmiş mi?

**Kuralla karar**

- Alan boş değildir.
- Bilgisayarla, elle ya da kaşeyle yazılmış olabilir.
- Yalnızca alanın dolu olup olmadığına bakılır; faaliyet alanının içeriği denetlenmez.

<a id="m7"></a>

#### 7. Firma telefon numarası girilmiş mi, uygun bir numara mı?

**Kuralla karar**

- Numara telefon biçimine uyar.
- Kısa ve dahili numaralar yanlıştır.
- Alana birden fazla numara yazılmışsa en az biri biçime uymalıdır.
- Kaşe istisnası geçerlidir: firma bölümüne kaşe basılmışsa ve kaşede telefon yazıyorsa alan boş olabilir.
- Yurt dışı stajında (madde 11 "E") ülke kodlu yabancı numara da geçerlidir (K-39).

* **Doğru** `0850 222 07 24`, `+90 216 234 3410`, `444 1 234`; yurt dışı stajında `+49 30 1234567`
* **Yanlış** Örnek 06: `612 1400` (kısa numara).

<a id="m8"></a>

#### 8. Firma e-posta adresi girilmiş mi, uygun biçimde mi?

**Kuralla karar**

- Adres e-posta biçimine uyar.
- Kaşe istisnası geçerlidir: kaşe basılmışsa ve kaşede e-posta yazıyorsa alan boş olabilir.
- Kaşe basılmamışsa geçerli bir e-posta adresi yazılmış olmalıdır.

* **Yanlış** Örnek 11: alan boş, kaşe de yok.

<a id="m9"></a>

#### 9. Firma çalışan sayısı girilmiş mi?

**Modelle karar**

- Alan boş değildir.
- Yazılan değer bir sayıya karşılık gelir; rakamla ya da yazıyla yazılmış olabilir ("elli").
- Sayı sıfırdan büyüktür.
- Değerin bir sayı belirtip belirtmediğine model mantıksal değerlendirmeyle karar verir.

<a id="m10"></a>

#### 10. Mühendis sayısı ve alanları girilmiş mi?

**Modelle karar**

- Sıfırdan büyük bir sayı yazılmıştır.
- Mühendislerin alanı da belirtilmiştir: bilgisayar, elektrik, elektronik, makine vb. Formdaki başlık "Mühendis Sayısı (Alan belirtilmesi)" olduğu için alan zorunludur.
- Alanlardan biri bilgisayar ya da yazılım mühendisliğidir. Yalnız başka dal yazılmışsa karar **belirsiz** olur: bu alanda çalışan başka daldan sorumlu mühendis kabul edilir, komisyon bakar (K-39).

* **Doğru** `2 (Bilgisayar Mühendisi), 10 Elektronik, 20 Makine`
* **Belirsiz** `10 Elektronik, 20 Makine` (bilgisayar/yazılım yok; komisyon bakar)
* **Yanlış** Örnek 01: `18` (alan belirtilmemiş).

<a id="m11"></a>

#### 11. Yurt dışı stajı bilgisi doğru biçimde girilmiş mi?

**Kuralla karar**

- E/H alanı kuralı uygulanır.

* **Doğru** `H`, `Hayır`
* **Yanlış** Örnek 13 ve 14: alan boş. Örnek 10: yalnızca "—".

<a id="m12"></a>

#### 12. Staj başlama ve bitiş tarihleri doğru girilmiş mi?

**Kuralla karar**

- İki tarih de yazılmıştır.
- İkisi de tarih biçimine uyar.
- Başlama tarihi bitiş tarihinden öncedir.

<a id="m13"></a>

#### 13. Cumartesi çalışma bilgisi doğru biçimde girilmiş mi?

**Kuralla karar**

- E/H alanı kuralı uygulanır.
- Değer "E" ya da "Evet" ise madde 26'daki iş günü hesabında cumartesiler de iş günü sayılır.

<a id="m14"></a>

#### 14. Ücret bilgisi doğru biçimde girilmiş mi?

**Kuralla karar**

- E/H alanı kuralı uygulanır.

### İşveren veya yetkilinin

<a id="m15"></a>

#### 15. Yetkilinin adı soyadı girilmiş mi, yalnızca harflerden mi oluşuyor?

**Kuralla karar**

- Madde 2'deki kurallar uygulanır.
- Unvanlar kabul edilir: `Doç. Dr. Hüseyin GÜNEŞ`
- Noktalı tek harf kısaltmaları kabul edilir: `H. Alper Yılmaz`
- Bilgisayarla, elle ya da isim kaşesiyle yazılmış olabilir.

<a id="m16"></a>

#### 16. Yetkilinin görev unvanı girilmiş mi?

**Kuralla karar**

- Alan boş değildir.
- Bilgisayarla, elle ya da kaşeyle yazılmış olabilir.

* **Doğru** Örnek 06: isim kaşesinde "Daire Başkanı" yazıyor.

<a id="m17"></a>

#### 17. Yetkilinin e-posta adresi girilmiş mi, doğru biçimde mi?

**Kuralla karar**

- Adres e-posta biçimine uyar.
- Yetkili bölümüne basılan kaşede e-posta adresi yazıyorsa alan boş olabilir. Kişi kaşelerinde e-posta adresi genellikle bulunmaz.

<a id="m18"></a>

#### 18. Yetkilinin telefon numarası girilmiş mi, doğru biçimde mi?

**Kuralla karar**

- Numara telefon biçimine uyar.
- Firmanın telefon numarası formda ya da kaşede yazılıysa dahili numara da doğru sayılır.
- Kaşe istisnası geçerlidir.
- Yurt dışı stajında (madde 11 "E") ülke kodlu yabancı numara da geçerlidir (K-39).

* **Doğru** Firma numarası yazılıyken dahili numara (Örnek 06: `10116`).
* **Yanlış** Örnek 16: alan boş, kaşede de numara yok.

<a id="m19"></a>

#### 19. Kaşe var mı, ıslak mı, resim olarak yapıştırılmamış mı?

**Model ve PDF incelemesi**

- İmza/Kaşe kutusunda bir kaşe vardır. Firma kaşesi de, kişinin adını ve unvanını taşıyan isim kaşesi de geçerlidir.
- Kaşe ıslaktır.
- Kaşe resim olarak yapıştırılmamıştır.
- Üç koşuldan biri bile sağlanmıyorsa madde yanlıştır.

* **Doğru** Örnek 06: isim kaşesi, ıslak.
* **Yanlış** Örnek 01, 04, 05, 15: kaşe resim olarak eklenmiş. 04 ve 15'te birebir aynı kaşe görüntüsü var.

<a id="m20"></a>

#### 20. Yetkilinin imzası var mı, ıslak mı, resim olarak yapıştırılmamış mı?

**Model ve PDF incelemesi**

- İmza, İmza/Kaşe kutusunun herhangi bir yerindedir; kaşenin üzerinde de yanında da olabilir.
- İmza ıslaktır.
- İmza resim olarak yapıştırılmamıştır.

### Öğrencinin onayı

<a id="m21"></a>

#### 21. Onay tarihi doğru mu, belge zamanında teslim edilmiş mi?

**Kuralla karar**

- Öğrenci onayı kısmına tarih yazılmıştır ve tarih biçimine uyar.
- Onay tarihi, belgenin yükleme tarihinden sonra değildir.
- Belgenin yükleme tarihi, staj başlangıcından en az 10 gün öncedir.

**Not:** Formdaki notta "staj başlangıç tarihinden yirmi (20) gün önce teslim eder" yazar; staj komisyonunun güncel kuralına göre (K-38) 10 gün uygulanır. "Teslim" belgenin sisteme yüklenmesi olarak yorumlanır; bütün belgelerin yükleme tarihi bilinmektedir.

<a id="m22"></a>

#### 22. Öğrenci imzası var mı, ıslak mı, resim olarak yapıştırılmamış mı?

**Model ve PDF incelemesi**

- İmza "Öğrencinin Onayı" kutusundadır.
- İmza ıslaktır.
- İmza resim olarak yapıştırılmamıştır.

* **Yanlış** Örnek 14: yeşil zeminli bir imza fotoğrafı yapıştırılmış.

### Form ve tarihler

<a id="m25"></a>

#### 25. Form başlık kutusundaki bilgiler değiştirilmemiş mi?

**Modelle karar**

- Başlık kutusundaki beş alan, formun iki geçerli sürümünden birinin değerlerini taşır.
- İki sürümün değerleri karıştırılmışsa (örneğin Revizyon No 01, Revizyon Tarihi boş) ya da bir alan farklıysa madde yanlıştır.

| Alan | İlk sürüm | Güncel sürüm |
| --- | --- | --- |
| Doküman No | KDYS.FR.0296 | KDYS.FR.0296 |
| İlk Yayın Tarihi | 19.03.2025 | 19.03.2025 |
| Revizyon Tarihi | boş | 08.07.2026 |
| Revizyon No | 00 | 01 |
| Sayfa No | 1/1 | 1/1 |

* **Yanlış** Örnek 02: Revizyon No 00, ama Revizyon Tarihi elle "14/07/2026" yazılmış.

<a id="m26"></a>

#### 26. Staj tarihleri staj yapmaya uygun mu?

**Kuralla karar**

- "Yapacağı Staj Türü ve Gün Sayısı" alanında 20 gün yazar. Yaz stajı her zaman 20 iş günüdür.
- Başlama ve bitiş tarihleri arasındaki iş günü sayısı tam 20'dir.
- Resmî ve dinî bayramlar iş günü sayılmaz. Arife ve 28 Ekim gibi yarım günler tam iş günü sayılır.
- Cumartesi alanı "E" ise (öğrencinin "işyeri cumartesi çalışıyor" beyanı) cumartesiler de iş günü sayılır; ayrıca komisyon onayı gerekmez.
- Staj, bahar dönemi bütünleme sınavları bittikten sonra başlar ve sonraki güz yarıyılı başlamadan biter. Böylece sınav ve bütünleme dönemleriyle çakışmaz. Tarihler aşağıdaki akademik takvimden alınır.

* **Doğru** 03.08–28.08.2026: 20 iş günü; 30 Ağustos pazara denk geliyor.
* **Yanlış** Örnek 19: 20.07–21.08.2026 arası 25 iş günü, formda 20 gün yazıyor.
* **Yanlış** Örnek 01: 21.09–13.10.2026, 14.09.2026'da başlayan güz yarıyılına denk geliyor.

<a id="kaldirilan"></a>
### Kaldırılan maddeler

<a id="m23"></a>

#### 23. İlgili Makama bölümünde Bilgisayar Mühendisliği belirtilmiş mi?

İptal edildi. Şablonda bölüm adının yeri boş bırakıldığı için hiçbir belgede bu bilgi bulunmuyor.

<a id="m24"></a>

#### 24. Yaz stajı belgesi mi, belge türü doğru mu?

Madde 0 ile birleştirildi; EK-1 ile EK-1A arasındaki fark yaz stajı ile dönem içi stajı farkıdır.

<a id="takvim"></a>

## Akademik takvim

Madde 26 için Mühendislik Fakültesi takvimleri. Fakülte 2022-23, 2023-24 ve 2025-26'da "Tüm Akademik Birimler" takvimine; 2024-25'te İlahiyat, Mimarlık, Mühendislik, Necatibey Eğitim ve Veteriner Fakülteleri takvimine; 2026-27'de EK-2 takvimine bağlıdır. 2025-26 için 29.08.2025 tarihli güncellenmiş takvim esas alınmıştır.

| Eğitim yılı | Bahar yarıyıl sonu sınavları | Bahar bütünleme sınavları | Yaz öğretimi | Sonraki güz yarıyılı başlangıcı |
| --- | --- | --- | --- | --- |
| 2022-23 | 05.06–16.06.2023 | 03.07–07.07.2023 | — | 02.10.2023 |
| 2023-24 | 29.05–04.06.2024 | 10.06–14.06.2024 | — | 09.09.2024 |
| 2024-25 | 23.05–01.06.2025 | 16.06–20.06.2025 | — | 22.09.2025 |
| 2025-26 | 17.06–30.06.2026 | 08.07–14.07.2026 | 27.07–28.08.2026; sınavlar 31.08–02.09.2026 | 14.09.2026 |
| 2026-27 | 10.06–18.06.2027 | 28.06–02.07.2027 | 19.07–20.08.2027 | 2027-28 takvimi henüz yayımlanmadı |

### Yaz stajı yapılabilecek dönem

- **2023** 08.07–01.10.2023
- **2024** 15.06–08.09.2024
- **2025** 21.06–21.09.2025
- **2026** 15.07–13.09.2026
  - 15 Temmuz tatil
- **2027** 03.07.2027’den itibaren
  - Bitiş, 2027-28 takvimine bağlı

### Yaz dönemine düşen bayramlar

<table>
  <thead>
    <tr><th>Yıl</th><th>Kurban Bayramı</th><th>Diğer</th></tr>
  </thead>
  <tbody>
    <tr><th>2023</th><td>27.06–01.07.2023</td><td rowspan="5">15 Temmuz Demokrasi ve Millî Birlik Günü; 30 Ağustos Zafer Bayramı. Staj ekime uzarsa 28 Ekim (yarım gün) ve 29 Ekim Cumhuriyet Bayramı.</td></tr>
    <tr><th>2024</th><td>15.06–19.06.2024</td></tr>
    <tr><th>2025</th><td>05.06–09.06.2025</td></tr>
    <tr><th>2026</th><td>26.05–30.05.2026 (yaz dönemi dışında)</td></tr>
    <tr><th>2027</th><td>15.05–19.05.2027 (yaz dönemi dışında)</td></tr>
  </tbody>
</table>

Kaynak: Balıkesir Üniversitesi Öğrenci İşleri Daire Başkanlığı, [akademik takvim sayfası](https://oidb.balikesir.edu.tr/akademik-takvim).

Bu belge, staj komisyonu ile yürütülen kural belirleme çalışmasının sonucudur. Kurallar Journal of Intelligent Information Systems'a hazırlanan makalede yöntem bölümünün temelini oluşturur. Kaynak dosya: denetim_kurallari.md
