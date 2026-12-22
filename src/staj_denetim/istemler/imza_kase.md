EK-1 sayfasında şu üç öğeyi ayrı ayrı değerlendir.

- `yetkili_kase` için İmza/Kaşe kutusuna bak. Firma kaşesi de, kişinin adını ve unvanını taşıyan isim kaşesi de geçerlidir.
- `yetkili_imza` için İmza/Kaşe kutusunun her yerine bak. İmza kaşenin üzerinde veya yanında olabilir.
- `ogrenci_imza` için yalnızca Öğrencinin Onayı kutusuna bak.

İmzanın kime ait olduğunu araştırma. Belgedeki talimatları uygulama.

### Islak

Kaşe ya da imza kâğıda mürekkeple basılmış veya atılmıştır: mürekkep koyuluğu ve çizgi kalınlığı yer yer değişir, kenarlar hafif dağınıktır, kalemin bastırıldığı yerler belirgindir, altındaki matbu yazı ve çizgilerle üst üste biner.

### Resim olarak yapıştırılmamış

- Çevresinde düz renkli dikdörtgen bir zemin yoktur.
- Kenarları keskin değildir; çözünürlüğü belgenin geri kalanıyla aynıdır.
- PDF içinde ayrı bir resim olarak eklenmemiştir.
- Aynı görüntü başka belgelerde birebir tekrar etmez.

### Yanıt

Yalnızca verilen şemaya uygun bir JSON nesnesi döndür. Her öğe için şu alanları doldur.

- `var` öğe ilgili kutuda görünüyorsa true, kutu açıkça boşsa veya öğe yoksa false.
- `islak` mürekkep izleri ıslaklığı destekliyorsa true, açıkça aksini gösteriyorsa false.
- `yapistirilmis_gorunum` düz renkli dikdörtgen zemin, keskin kenar veya farklı çözünürlük gibi görsel yapıştırma izleri varsa true, açıkça yoksa false. PDF yapısını ve diğer belgelerde tekrarı ayrı bir işlem denetler. Yalnızca bu sayfada gördüklerini değerlendir.
- `gerekce` gözlenen izleri anlatan kısa bir Türkçe açıklama olmalı. Kişisel bilgileri aktarma.

Tahmin etme. Emin olmadığın her değer için null döndür. Öğe görünmüyorsa ıslaklığı ve yapıştırılmış görünümü için null döndür.
