# Staj belgeleri otomatik kontrol analizi (kullanıcı analizi, 17.12.2026)

> Kaynak: Kullanıcının sohbette paylaştığı analiz, kaynak bağlantıları kısaltılmıştır. EK-1 için asıl kaynak `ek1_denetim_kurallari.html` dosyasıdır; bu belge onu tamamlar. Bu dosya ile HTML arasındaki çelişkiler `docs/kararlar.md` dosyasında açık soru olarak duruyor (K-A1, K-A2, K-A3).

Sistem her hatada belgeyi, sayfayı, alanı ve düzeltilecek bilgiyi göstermeli.

| Sistem sonucu | Ne zaman kullanılır? |
|---|---|
| Gönderimi durdur | Kesin hata: zorunlu alan boş, yanlış form, geçersiz tarih ya da onaylı kayıtla çelişki. Öğrenci düzeltip yeniden gönderir. |
| Yeniden tara | Alan kesilmiş, görüntü bulanık ya da imza, kaşe veya yazı güvenilir biçimde okunamıyor. |
| Uyarı göster | Olası tekrar, belirsiz içerik ya da henüz kesinleşmemiş bir kural var. |
| Bu aşamada bekleniyor | Komisyon imzası, sonradan sunulacak dekont, elden sicil fişi teslimi. |
| Kuralı karşılıyor | Otomatik kontrol başarılı. Resmî sonuç komisyon kaydından gelir. |

Örnek mesaj: "EK-1 · Staj gün sayısı: 20 yazılmış. Seçilen tarihlerde 19 geçerli iş günü var. 1 Ocak resmî tatil olduğu için sayılmadı."

## 1. Bütün belgelerde ortak kontroller
1. **Doğru belge ve sürüm.** Belge adı, doküman kodu, revizyon numarası ve sayfa düzeni şablonla eşleşmeli. Yanlış form yüklenirse sistem doğru şablonu göstermeli.
2. **Dosya açılabilmeli.** Bozuk, boş, parola korumalı ya da türü uyuşmayan dosya yeniden istenmeli.
3. **Sayfalar tam olmalı.** Şu durumlarda "yeniden tara" sonucu verilmeli: eksik sayfa, ters tarama, kırpık kenar, kapalı imza alanı ya da düşük görüntü kalitesi.
4. **Zorunlu alanlar gerçekten dolu olmalı.** Noktalı çizgi, boş kutu ya da `[Tarihi Giriniz]` gibi şablon metni dolu sayılmaz.
5. **Öğrenci bilgileri başvuru kaydıyla eşleşmeli.** Karşılaştırmadan önce boşluk ve büyük/küçük harf farkları temizlenmeli.
6. **Tarih, telefon ve e-posta biçimi geçerli olmalı.** Telefon kontrolü ülke kodunu desteklemeli.
7. **Belgeler kendi içinde ve birbirleriyle tutarlı olmalı.** Öğrenci, firma, staj türü, tarihler ve iş günü belgeler arasında uyuşmalı.
8. **İmza ve kaşe ayrı alanlar olarak okunmalı.** Sonuç üç durumdan biridir: görünüyor, boş ya da okunamadı. İmzanın kime ait olduğu ya da belgede oynama olup olmadığı hakkında kesin hüküm verilmez. Öğrenci "imza var" beyanıyla başvuruyu incelemeye gönderebilir.

## 2. EK-1 Yaz stajı kabul formu (KDYS.FR.0296, Rev. 01, 08.07.2026)
1. Yaz stajı seçildiyse EK-1 beklenir, dönem içi seçildiyse EK-1A. İki tür birden seçilmişse düzeltme istenir.
2. Bölüm alanı dolu olmalı ve öğrenci kaydıyla eşleşmeli.
3. T.C. kimlik numarasının biçimi ve kayıtla eşleşmesi kontrol edilir. Yabancı uyruklu öğrenci için kurumun tanımladığı kimlik alanı kullanılır.
4. Ad soyad, doğum tarihi ve öğrenci numarası ayrı ayrı kontrol edilir.
5. Öğrencinin telefonu ve e-postası geçerli olmalı.
6. Önceden kabul edilmiş staj resmî kayıtla karşılaştırılır. Aynı türde yeni başvuru mükerrer sayılır; tamamlama ve muafiyet kayıtları hesaba katılır.
7. Firma adı ve faaliyet alanı dolu olmalı. Firmada yazılım ya da donanım alanında bilgisayar mühendisliği faaliyeti aranır; açıklama belirsizse ek bilgi istenir. (Bkz. K-A3.)
8. Firma telefonu, faksı ve e-postası kendi alanlarında kontrol edilir. Öğrenci telefonu firma telefonuyla aynıysa doğrulama istenir.
9. Çalışan ve mühendis sayısı negatif, kesirli ya da metin olmamalı. Mühendis sayısı çalışan sayısını aşmamalı ve mühendislik alanları yazılmalı. "Sorumlu mühendis yok" beyanı varsa staj yeri koşulu karşılanmaz.
10. Yetkilinin ad soyadı, unvanı, e-postası ve telefonu kontrol edilir. İmza ve kaşe kendi kutularında aranır.
11. Başlangıç ve bitiş tarihleri geçerli olmalı, bitiş başlangıçtan sonra olmalı ve başvuru ekranındaki tarihlerle uyuşmalı.
12. İş günü yeniden hesaplanır. Pazar ve resmî tatiller sayılmaz. Cumartesi, işyeri o gün çalışıyorsa sayılır; öğrencinin beyanı yeterlidir (K-38). Arife ve 28 Ekim gibi yarım günler tam iş günü sayılır (K-38).
13. Staj-I ve Staj-II 20'şer iş günüdür. Yazılan gün sayısı hesaplanan gün sayısıyla eşleşmeli. Fark varsa hangi tarihin sayılmadığı gösterilir.
14. Dönem içi stajda ders ve sınav günleri sayılmaz. Haftada en az 3 gün koşulu aranır. Takvim verisi eksikse hangi kontrolün yapılamadığı gösterilir.
15. Cumartesi, ücret ve yurt dışı sorularının her birinde tek cevap olmalı. Yurt dışı seçilirse sigorta akışı açılır.
16. Öğrenci taahhüdünün tarihi ve imzası kontrol edilir.
17. Komisyon onayı ilk yüklemede beklemede sayılır. Onaylı belgede komisyon yetkilisinin adı, tarih ve imzası kontrol edilir.
18. Başvuru dönemi ve başlangıca göre teslim süresi ayrı ayrı hesaplanır (bkz. K-A1). Onaydan sonraki tarih değişikliği ya da iptal kayda geçer; en az 5 gün önceden bildirim gerekir.

## 3. EK-2 Ücret ve İşsizlik Fonu katkısı (KDYS.FR.0298, Rev. 02, 08.07.2026, 2 sayfa)
1. EK-2'nin gerekip gerekmediği üç soruyla belirlenir: kurum kamu kurumu mu, öğrenci ücret alacak mı, firma devlet katkısı isteyecek mi? Belge, kamu dışındaki bir işletme ücret ödeyecek ve katkı isteyecekse gerekir.
2. Doğru şablon kullanılmalı ve iki sayfa da yüklenmeli.
3. Öğrenci alanları kontrol edilir; EK-1 ile çelişen alanlar gösterilir.
4. Firma kimliği kontrol edilir: ad, vergi numarası ve dairesi, SGK işyeri numarası, çalışan sayısı, iletişim ve adres. EK-1'den farklı olan alanlar gösterilir.
5. Banka ve şube bilgisi ile firma IBAN'ı kontrol edilir. TR IBAN'ın uzunluğu ve kontrol toplamı doğrulanır.
6. Ücret TL cinsinden, sayısal ve pozitif olmalı.
7. Tarihler ve toplam iş günü onaylı stajla eşleşmeli.
8. Üst ve alt bölümdeki imza, kaşe ve tarih alanları ayrı ayrı aranır.
9. Staj sonunda dekont eklenir; tutar, alıcı, gönderen ve tarih karşılaştırılır. Dekont yoksa durum "katkı dosyası eksik" olarak kalır.

## 4. Staj defteri kapağı
1. Kapak ve günlük sayfalar tek bir PDF'te olmalı.
2. Bölüm, ad soyad, T.C. kimlik numarası ve öğrenci numarası kayıtla eşleşmeli.
3. Staj türü ve işletme onaylı başvuruyla aynı olmalı.
4. Tarih, teslim tarihi, öğrenci imzası ve akademik danışman alanları ayrı ayrı kontrol edilir. Süre için yükleme zamanı esas alınır.
5. Şablonda kalmış `[Tarihi Giriniz]`, boş imza ya da başka öğrenciye ait bilgi tespit edilir.

## 5. Staj defteri günlük sayfaları ve vlog
1. Defter tek, eksiksiz ve okunaklı bir PDF olmalı. Boş, kırpılmış ya da tekrarlanan sayfalar sayfa numarasıyla gösterilir.
2. Her iş günü için en az bir dolu sayfa olmalı; eksik günler gösterilir.
3. Her sayfanın tarihi staj aralığında ve geçerli bir staj gününde olmalı.
4. Konu ve içerik dolu olmalı. Şablon metni bırakılmış ya da birebir kopyalanmış içerik tespit edilir. Konunun staj alanıyla ilgisi yalnızca uyarı olarak verilir.
5. Eksik, tekrarlanan ya da sırası bozuk sayfa numaraları işaretlenir.
6. Her sayfada işyeri sorumlusunun imzası ve kaşesi aranır. Örnek çıktı: "8. sayfa: imza görülüyor, kaşe alanı boş".
7. Yazı biçimi (12 punto, belirli yazı tipleri) metin katmanı olan PDF'te ölçülür, taramada yalnızca uyarı verilir.
8. Son sayfada vlog bağlantısı ve QR kodu olmalı ve ikisi aynı videoya gitmeli.
9. Vlog en az 10 dakika olmalı. Süre okunamıyorsa hangi kontrolün yapılamadığı gösterilir.
10. Vlog içeriği için ilk, orta ve son günlerden üç zaman damgası istenebilir.
11. Yükleme zamanı dönemin son teslim tarihiyle karşılaştırılır.

## 6. Staj sicil fişi
1. Bilgisayar Mühendisliği şablonu kullanılmalı. Öğrenci, işletme, konu, birimler ve tarih alanları dolu olmalı.
2. Fotoğraf ve öğrenci işleri mührü aranır; hangi dönem kuralının uygulanacağı önce doğrulanmalı.
3. Beş değerlendirme ölçütünün her birinde tek bir A, B, C ya da D notu olmalı. D geçerli bir nottur.
4. Amirin ad soyadı, unvanı, imzası ve kaşesi kontrol edilir.
5. Kapalı zarfın üzerindeki bilgiler kontrol edilir ve zarfın elden teslimi kayda geçer.
6. Defter teslim edilmeden fiş kabul edilmez; durum "defter teslimi bekleniyor" olur.
7. Komisyon alanında kabul ve ret iş günleri pozitif tam sayı olmalı ve toplamları değerlendirilen günü aşmamalı. İlk teslimde durum "komisyon sonucu bekleniyor" olur.

## 7. Staj zorunluluk belgesi
1. Dekanlığın e-imzalı PDF'i sitede indirmeye sunulur; öğrencinin dolduracağı bir alan yoktur.
2. Bu belge SGK işe giriş bildirgesinden ayrı bir belge türüdür.
3. Yanlış alana yüklenirse "yanlış belge türü" uyarısı verilir ve bu yükleme sigortayı tamamlanmış saymaz.

## Otomatik ret kuralı yapılmadan önce kesinleştirilecekler
- **Başvuru süresi.** K-38 ile kesinleşti: başlangıçtan en az 10 gün önce (formdaki 20 gün notu uygulanmaz). Başvuru pencereleri (yaz için 1 Haziran'dan komisyonun belirlediği son güne, dönem içi için ayın 10'u) ayrı kontroldür ve henüz uygulanmıyor.
- **Defter son teslim tarihi ve teslim yolu.** Kaynaklar çelişiyor: şablona göre 1 ay içinde sekreterliğe, el kitabına göre 2 ay, 2026 duyurusuna göre 30 Ekim 2026'ya kadar Teams'e. Hangisinin geçerli olduğu dönem kaydında belirlenmeli.
- **EK-2** K-38 ile kesinleşti: yalnız işyeri ücretin bir kısmını devletten isteyecekse (kamu kurumu değilse) doldurulur; başvurunun onayını beklemez, staj bitince dekontla mfstaj@balikesir.edu.tr adresine gönderilir. EK-1A ve EK-3 (Excel) alanları henüz çıkarılmadı.
