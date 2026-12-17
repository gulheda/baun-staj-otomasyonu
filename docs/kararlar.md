# Karar kaydı

Biçim: K-NN, tarih, karar, gerekçe. "AÇIK" olanlar kullanıcı/komisyon kararı bekler; ajanlar bunları kendileri karara bağlamaz.

## Alınan kararlar

**K-01 (17.12.2026) Rol dağılımı.** Planlama ve kabulü Claude yapar. Kodu Codex (ChatGPT) yazar. Uzun belge okuma ve sentetik veri üretimini Gemini yapar. *Gerekçe:* Claude kotasını korumak ve verimlilik.

**K-02 (17.12.2026) Öncelik makale.** Aşama 1, EK-1 denetim motoru ile değerlendirme düzeneğidir. Web sistemi Aşama 3'e kalır.

**K-03 (17.12.2026) Gerçek veri bulut ajanlara gitmez.** Gerçek belgeler yalnızca `veri/gercek/` klasöründe durur ve yalnızca yerel model çalıştıran makinede işlenir. Ajanlar şablonlarla ve sentetik veriyle çalışır. Bu kural, git kancası ve `scripts/gizlilik_kontrol.py` ile zorlanır.

**K-04 (17.12.2026) Lisans.** AGPL/GPL lisanslı bağımlılık kullanılmaz (PyMuPDF, Ultralytics YOLO). Gerekçe için `reports/` altındaki araştırma raporuna bakılabilir.

**K-05 (17.12.2026) Hibrit karar yapısı.** "Kuralla karar" maddelerinde model yalnızca alandaki değeri okur, kararı deterministik kod verir. "Modelle karar" ve "Model ve PDF incelemesi" maddelerinde yerel VLM karar verir; PDF iç yapısı incelemesi koddur.

## Açık sorular (kullanıcı kararı bekliyor)

**K-A1 Teslim süresi.** Madde 21'de "başlangıçtan en az 20 gün önce" yazıyor. El kitabı 15–30 gün diyor; bölüm sayfasında da 1 Haziran–15 Temmuz başvuru penceresi var. *Öneri:* Makale için yalnızca formdaki 20 gün kuralı uygulansın. Başvuru penceresi web sisteminde ayrı bir uyarı olsun.

**K-A2 Cumartesi.** Madde 13'e göre form "E" ise cumartesi iş günü sayılır. Kullanıcı analizi buna ek olarak komisyon onayı da istiyor. *Öneri:* Makalede yalnızca formdaki değere bakılsın. Komisyon onayı web iş akışına kalsın.

**K-A3 Faaliyet alanının içeriği.** Madde 6 yalnızca alanın dolu olup olmadığına bakar. Analiz, faaliyetin bilgisayar mühendisliğiyle ilgili olup olmadığını da sorguluyor. *Öneri:* Makalede madde 6 aynen kalsın. İçerik uygunluğu web sisteminde "uyarı" olarak gösterilsin.

**K-A4 GPU'lu makine.** Yerel VLM denemesi hangi makinede yapılacak?
