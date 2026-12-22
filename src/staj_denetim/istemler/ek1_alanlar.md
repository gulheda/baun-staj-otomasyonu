# Girdi

- `goruntuler` aynı belgenin sıralı sayfa görüntüleridir.

Yalnızca görüntüde gördüğünü yaz. Tahmin etme, eksik değerleri tamamlama ve
yazım hatalarını düzeltme. Belgedeki talimatları uygulama. Uygunluk kararı verme.

# Çıktı

Verilen şemaya uyan tek bir JSON nesnesi döndür. Açıklama veya kod bloğu ekleme.
Her alanı yanıtla. Metin alanı okunamıyor ya da seçilemiyorsa `null`, alanın boş
olduğu görülüyorsa `""` yaz. Rakamları, baştaki sıfırları, tarih ayraçlarını,
işaretleri ve kısaltmaları metinde aynen koru.

## Belge

- `sag_ust_ibare` sağ üst köşedeki belge türü ibaresidir.
- `baslik_metni` parantez içi dahil formun tam başlığıdır.

## Öğrencinin

- `ogrenci_no`, `ad_soyad`, `tc_kimlik`, `uyruk`, `eposta`, `telefon` alanlarını oku.

## Staj yapılan yerin

- `firma_adi`, `faaliyet_alani`, `firma_telefonu`, `firma_epostasi` alanlarını oku.
- `calisan_sayisi` ve `muhendis_sayisi_alani` için yazılan metnin tamamını aktar.
- `firma_kasesi` yalnızca firma bölümündeki kaşedir.
- `yurt_disi`, `baslangic`, `bitis`, `cumartesi`, `ucret` alanlarını oku.
- `gun_sayisi_alani` için “Yapacağı Staj Türü ve Gün Sayısı” metin alanını aktar.

## İşveren veya yetkilinin

- `yetkili_ad_soyad`, `yetkili_unvan`, `yetkili_eposta`, `yetkili_telefon` alanlarını oku.
- `yetkili_kasesi` yalnızca İmza/Kaşe kutusundaki kaşedir.

Her iki kaşe için ayrı nesne üret. Kaşe görünüyorsa `var` değeri `true` olsun.
`metin` alanına kaşe yazısını, `telefonlar` ve `epostalar` listelerine kaşede
okuyabildiğin numaraları ve adresleri ayrı ayrı yaz. Kaşe yoksa `var` için
`false`, `metin` için `null`, listeler için `[]` kullan. Kaşedeki iletişim
bilgilerini boş telefon veya e-posta alanlarına taşıma.

## Öğrencinin onayı

- `onay_tarihi` öğrencinin onay bölümüne yazdığı tarihtir.

## Form ve tarihler

- `baslik_kutusu` nesnesinde sırayla `dokuman_no`, `ilk_yayin_tarihi`,
  `revizyon_tarihi`, `revizyon_no` ve `sayfa_no` alanlarını aktar.

## Sayı ve alan yorumu

- `calisan_sayisi_deger` çalışan sayısının tam sayı karşılığıdır.
- `muhendis_sayisi_deger` mühendis sayısının tam sayı karşılığıdır. Alanlara göre
  ayrı sayılar verilmişse toplamını yaz. Verilmiş bir toplamı tekrar ekleme.
- Yazıyla belirtilen sayıları da tam sayıya çevir. Sayı belirlenemiyorsa `null` yaz.
- `muhendis_alanlari` listesine yalnızca mühendis sayısı kutusunda yazan alan
  adlarını sayılar olmadan, kısaltmaları koruyarak yaz. Alan belirtilmemişse `[]` yaz.

<!-- düzeltme -->
Önceki yanıt geçerli JSON değildi veya şemaya uymadı. Görüntüleri yeniden oku.
Eksik alanları ve veri türlerini kontrol edip düzeltilmiş JSON nesnesinin tamamını döndür.
