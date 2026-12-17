# Karar kaydı

Biçim: K-NN, tarih, karar, gerekçe. "AÇIK" olanlar kullanıcı/komisyon kararı bekler; ajanlar bunları kendileri karara bağlamaz.

## Alınan kararlar

**K-01 (17.12.2026) Rol dağılımı.** Planlama ve kabulü Claude yapar. Kodu Codex (ChatGPT) yazar. Uzun belge okuma ve sentetik veri üretimini Gemini yapar. *Gerekçe:* Claude kotasını korumak ve verimlilik.

**K-02 (17.12.2026) Öncelik makale.** Aşama 1, EK-1 denetim motoru ile değerlendirme düzeneğidir. Web sistemi Aşama 3'e kalır.

**K-03 (17.12.2026) Gerçek veri bulut ajanlara gitmez.** Gerçek belgeler yalnızca `veri/gercek/` klasöründe durur ve yalnızca yerel model çalıştıran makinede işlenir. Ajanlar şablonlarla ve sentetik veriyle çalışır. Bu kural, git kancası ve `scripts/gizlilik_kontrol.py` ile zorlanır.

**K-04 (17.12.2026) Lisans.** AGPL/GPL lisanslı bağımlılık kullanılmaz (PyMuPDF, Ultralytics YOLO). Gerekçe için `reports/` altındaki araştırma raporuna bakılabilir.

**K-05 (17.12.2026) Hibrit karar yapısı.** "Kuralla karar" maddelerinde model yalnızca alandaki değeri okur, kararı deterministik kod verir. "Modelle karar" ve "Model ve PDF incelemesi" maddelerinde yerel VLM karar verir; PDF iç yapısı incelemesi koddur.

**K-06 (17.12.2026) Teslim süresi.** Makalede yalnızca formdaki kural geçerlidir: yükleme tarihi staj başlangıcından en az 20 gün önce olmalı (madde 21). Başvuru penceresi (1 Haziran–15 Temmuz) web sisteminde ayrı bir uyarı olarak gösterilir.

**K-07 (17.12.2026) Cumartesi.** Cumartesi, ancak komisyon kabul ederse iş günü sayılır.
- Makalede (madde 13 ve 26) formdaki "E" değeri komisyonun bu kabulünü temsil eder, çünkü değerlendirmeyi komisyon üyeleri yapar.
- Sistem iş gününü iki ayrı senaryoyla hesaplar ve gerekçede ikisini de yazar: cumartesi sayılırsa ve sayılmazsa.
- Web sisteminde form "E" ise cumartesi, komisyon onayı kaydedilene kadar sayılmaz.

**K-08 (17.12.2026) Faaliyet alanı.** Makalede madde 6 yalnızca alanın dolu olup olmadığına bakar. Faaliyetin bilgisayar mühendisliğine uygunluğu web sisteminde "uyarı" olarak gösterilir.

**K-09 (17.12.2026) Kabul edilen mühendislik alanları.** Staj ancak bölümün kabul ettiği mühendislik alanlarından bir mühendisin yanında yapılabilir.
- Madde 10'a bir koşul eklenir: formda belirtilen mühendis alanlarından en az biri kabul listesinde olmalıdır.
- Liste kodda değil, `src/staj_denetim/veri/kabul_muhendislik_alanlari.yaml` dosyasında tutulur.
- **Makale notu:** Bu koşul HTML sürüm 1'de yok. Kural belgesine madde 10 değişikliği olarak işlenmeli (sürüm 2).

**K-10 (17.12.2026) Değerlendirme verisinin ayrılması.** İstem optimizasyonu yapılırsa (DSPy benzeri) yalnızca sentetik veri ya da ayrı bir geliştirme kümesi kullanılır. Makaledeki değerlendirmede kullanılan 19 gerçek belge istem ayarlamaya hiç katılmaz.

## Açık sorular (kullanıcı kararı bekliyor)

**K-A4 GPU'lu makine.** Yerel VLM denemesi hangi makinede yapılacak?

**K-A5 Kabul listesi.** Hangi mühendislik alanları kabul ediliyor? Örnek: Bilgisayar, Yazılım, Elektrik-Elektronik, Elektronik ve Haberleşme, Kontrol ve Otomasyon, Mekatronik. Bu liste ve yazım farkları (ör. "Bilg. Müh.") için eşleştirme kuralı netleşmeli.

**K-A6 Bilgisayar mühendisi şartı.** Bilgisayar mühendisinin bulunması şart mı? Yoksa listedeki alanlardan herhangi biri yeterli mi?
