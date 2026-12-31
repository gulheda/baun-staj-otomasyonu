# Karar kaydı

Biçim: K-NN, tarih, karar, gerekçe. "AÇIK" olanlar kullanıcı/komisyon kararı bekler; ajanlar bunları kendileri karara bağlamaz.

## Alınan kararlar

**K-01 (17.12.2026) Rol dağılımı.** Planlama ve kabulü Claude yapar. Kodu Codex (ChatGPT) yazar. Uzun belge okuma ve sentetik veri üretimini Gemini yapar. *Gerekçe:* Claude kotasını korumak ve verimlilik.

**K-02 (17.12.2026) Öncelik makale.** Aşama 1, EK-1 denetim motoru ile değerlendirme düzeneğidir. Web sistemi Aşama 3'e kalır.

**K-03 (17.12.2026) Gerçek veri bulut ajanlara gitmez.** Gerçek belgeler yalnızca `veri/gercek/` klasöründe durur ve yalnızca yerel model çalıştıran makinede işlenir. Ajanlar şablonlarla ve sentetik veriyle çalışır. Bu kural, git kancası ve `scripts/gizlilik_kontrol.py` ile zorlanır.

**K-04 (17.12.2026) Lisans.** AGPL/GPL lisanslı bağımlılık kullanılmaz (PyMuPDF, Ultralytics YOLO). Gerekçe için `reports/` altındaki araştırma raporuna bakılabilir.

**K-05 (17.12.2026) Hibrit karar yapısı.** "Kuralla karar" maddelerinde model yalnızca alandaki değeri okur, kararı deterministik kod verir. "Modelle karar" ve "Model ve PDF incelemesi" maddelerinde yerel VLM karar verir; PDF iç yapısı incelemesi koddur.

**K-06 (17.12.2026) Teslim süresi.** *(K-38 ile değişti.)* Makalede yalnızca formdaki kural geçerlidir: yükleme tarihi staj başlangıcından en az 20 gün önce olmalı (madde 21). Başvuru penceresi (1 Haziran–15 Temmuz) web sisteminde ayrı bir uyarı olarak gösterilir.

**K-07 (17.12.2026) Cumartesi.** *(K-38 ile değişti.)* Cumartesi, ancak komisyon kabul ederse iş günü sayılır.
- Makalede (madde 13 ve 26) formdaki "E" değeri komisyonun bu kabulünü temsil eder, çünkü değerlendirmeyi komisyon üyeleri yapar.
- Sistem iş gününü iki ayrı senaryoyla hesaplar ve gerekçede ikisini de yazar: cumartesi sayılırsa ve sayılmazsa.
- Web sisteminde form "E" ise cumartesi, komisyon onayı kaydedilene kadar sayılmaz.

**K-08 (17.12.2026) Faaliyet alanı.** Makalede madde 6 yalnızca alanın dolu olup olmadığına bakar. Faaliyetin bilgisayar mühendisliğine uygunluğu web sisteminde "uyarı" olarak gösterilir.

**K-09 (17.12.2026) Kabul edilen mühendislik alanları.** Staj ancak bölümün kabul ettiği mühendislik alanlarından bir mühendisin yanında yapılabilir.
- Madde 10'a bir koşul eklenir: formda belirtilen mühendis alanlarından en az biri kabul listesinde olmalıdır.
- Liste kodda değil, `src/staj_denetim/veri/kabul_muhendislik_alanlari.yaml` dosyasında tutulur.
- **Makale notu:** Bu koşul HTML sürüm 1'de yok. Kural belgesine madde 10 değişikliği olarak işlenmeli (sürüm 2).

**K-10 (17.12.2026) Değerlendirme verisinin ayrılması.** İstem optimizasyonu yapılırsa (DSPy benzeri) yalnızca sentetik veri ya da ayrı bir geliştirme kümesi kullanılır. Makaledeki değerlendirmede kullanılan 19 gerçek belge istem ayarlamaya hiç katılmaz.

**K-11 (17.12.2026) Pilot makinesi.** Pilot, kullanıcının MacBook'unda (Apple M5, 16 GB birleşik bellek, FileVault açık) yapılır. Bu makineden çıkan kurallar:
- Model en fazla 8B olabilir, 4-bit nicemlenmiş hâliyle. Ana aday Qwen3-VL-8B (yaklaşık 6 GB). 30B ve üstü modeller bu makineye sığmaz.
- Sunucu olarak Ollama ya da LM Studio (MLX motoru) kullanılır. İkisi de OpenAI uyumlu `/v1/chat/completions` uç noktası verdiği için `OpenAIUyumluIstemci` değişmeden çalışır. Adres `http://localhost:11434` (Ollama) ya da `:1234` (LM Studio) olur.
- Model çalışırken başka ağır uygulama açılmaz, çünkü 16 GB sınırı belirleyicidir.
- **KVKK riski:** Gerçek öğrenci belgelerinin kişisel bir dizüstünde işlenmesi için bölümün/hocanın onayı alınmalıdır. Bu yapılırken FileVault açık kalır ve belgeler yalnızca `veri/gercek/` klasöründe tutulur. Çalışma bitince belgeler silinir.

**K-12 (18.12.2026) Madde 18, yetkili kaşesindeki dahili numara.** Kaşe zorunludur, ama yetkili kaşesindeki numara kaşe istisnası için yeterli değildir. Yetkili telefonu alanı boşsa ve yetkili kaşesinde yalnızca dahili numara varsa madde 18 YANLIŞ olur. Firma telefonunun geçerli olması bu sonucu değiştirmez. *Kullanıcının ifadesi:* "b için kaşe zorunlu, kaşe istisnası yok."

**K-13 (22.12.2026) Madde 18, birden fazla numara.** Yetkili telefonu alanında birden fazla numara varsa birinin geçerli olması yeterli değildir: yazılan numaraların **hepsi** geçerli olmalıdır. Dahili numara, K-12 ve madde 18'e göre yalnızca formda ya da firma kaşesinde geçerli bir firma telefonu varsa geçerli sayılır. Bu kural madde 7'den farklıdır; madde 7'de en az bir geçerli numara yeterlidir. *Kullanıcının ifadesi:* "yeterli sayılmasın."

**K-14 (22.12.2026) İki haneli yıl.** "03.08.26" gibi iki haneli bir yıl 20YY olarak yorumlanır (26 → 2026). Tarih biçimi doğru sayılır. *Kullanıcının ifadesi:* "iki haneli yıl 2026 sayılsın."

**K-15 (22.12.2026) Yarım günler.** *(K-38 ile değişti.)* Ramazan ve Kurban arifeleri ile 28 Ekim öğleden sonra, madde 26'daki iş günü hesabında iş günü sayılmaz (`yarim_gun_sayilir=False`). *Kullanıcının ifadesi:* "yarım gün iş günü sayılmasın."

**K-16 (22.12.2026) Kabul edilen mühendislik alanları.** *(K-38/K-39 ile değişti: bu alanda çalışan başka daldan sorumlu mühendis de kabul; taranmış formda BELIRSIZ, komisyon karar verir.)* Yalnızca **Bilgisayar** ve **Yazılım** mühendisliği kabul edilir. Madde 10'da formda belirtilen alanlardan en az biri bu ikisinden biri olmalıdır. Başka bir alan (Elektronik, Makine vb.) tek başına yeterli değildir. Kısaltmalar eş anlamlı sayılır: "Bilg. Müh.", "Bilgisayar Mühendisi", "Yazılım Mühendisi". *Kullanıcının ifadesi:* "bilgisayar ya da yazılım sadece." (K-A5 ve K-A6 bu kararla kapandı.)

**K-17 (22.12.2026) Aşama 2 ertelendi.** Web'in ilk sürümünde EK-2, defter, sicil fişi ve zorunluluk belgesi yalnızca yüklenir ve elle incelenir. Bu belgelerin otomatik kontrolleri web çalıştıktan sonra eklenir.

**K-18 (22.12.2026) Giriş yöntemi.** İlk sürümde e-posta ve şifreyle giriş yapılır. Üniversite Microsoft hesabıyla giriş (SSO) ve çevrim içi Excel'e Graph ile "Aktar" W-08'de eklenir. Bilgi işlem başvurusu ve SSO en sona bırakıldı (kullanıcı kararı, 22.12.2026). W-08 en son yapılır.

**K-19 (22.12.2026) Sunucu.** Geliştirme kullanıcının Mac'inde yapılır. Sunucu kararı W-06'dan önce verilir.

**K-20 (22.12.2026) Sayfa No 1/1.** Kullanıcı "elimizdeki belgeye göre yap" dedi. Şablonda "Sayfa No" değeri sabit metin değil; Word'ün `PAGE/NUMPAGES` alanından geliyor. Şablon tek sayfa olduğu için (docProps: Pages=1) Word'de "1/1" görünür. python-docx'in okuduğu "1/3" eski bir alan önbelleğiydi. Kural belgesi doğrudur: madde 25'te iki sürüm için de 1/1 geçerlidir. Kod değişmez.

**K-28 (26.12.2026) Komisyon ekranında T.C. ve telefon.** Kullanıcı kararı: komisyon başvuru ayrıntısındaki maskeli T.C. no ve telefonlar olduğu gibi kalır; kaldırılmaz. (K-A15 kapandı.)

**K-29 (26.12.2026) Staj türleri.** BAÜN Bilgisayar Mühendisliği'nde staj türleri: **Yaz stajı 1**, **Yaz stajı 2** ve **Dönem stajı**. Düzeltme (aynı gün): kullanıcı bölüm belgelerinin doğru olduğunu teyit etti — dönem içi stajın ayrı formu **EK-1A** ve ayrı kuralları vardır (haftada en az 3 gün, ders ve sınav günleri sayılmaz, başvuru her ayın 10'una kadar; bkz. `docs/kurallar/diger_belgeler_analizi.md`). EK-1A desteği gelene kadar öğrenci Dönem stajı seçemez. Dönem penceresi: güz başlangıcı – bahar finalleri sonu (bkz. K-A16).

**K-30 (26.12.2026) Dönem stajında başvuru süresi.** *(20 gün K-38 ile 10 gün oldu.)* Kullanıcı öneriyi kabul etti (eski K-A18): dönem içi staj başvurusu, stajın başlayacağı aydan bir önceki ayın 10'una kadar (10 dahil) yapılır. Formdaki "başlangıçtan 20 gün önce teslim" kuralı dönem stajında da geçerlidir; ikisi birlikte denetlenir.

**K-31 (26.12.2026) Dönem stajında ders/sınav günleri.** Kullanıcı öneriyi kabul etti (eski K-A19): öğrenci "işaretlediğim günlerde dersim/sınavım yok" beyanını işaretler; hocanın kontrol listesinde elle kontrol maddesi bulunur. Otomatik karar yok.

**K-32 (26.12.2026) Dönem stajında onaysız cumartesi.** *(K-38 ile değişti.)* Kullanıcı öneriyi kabul etti (eski K-A20): komisyon cumartesiyi kabul etmedikçe "haftada en az 3 gün" şartında cumartesisiz gün sayısına bakılır; kabul ederse cumartesi dahil edilir.

**K-33 (26.12.2026) EK-1A form numarası.** Kullanıcı kararı (eski K-A21): fakülte sitesindeki formdaki KDYS.FR.0398 kullanılır. Denetim eski KDYS.FR.0297 yazımını da kabul etmeye devam eder.

**K-34 (26.12.2026) Düzeltme sonrası süre.** Kullanıcı kararı (eski K-A22): dönem stajında K-30 süresi (önceki ayın 10'u ve 20 gün) ilk gönderim tarihine göre denetlenir; komisyon düzeltme isteyince yeniden gönderimde süre yeniden başlamaz. Uygulama notu: ilk gönderim tarihi yalnız staj başlangıcı ilk gönderimdekiyle aynıysa esas alınır; düzeltmede başlangıç değiştirilirse süre gönderim gününe göre denetlenir (tarihi geriye çekip kuralı atlatmayı önler).

## Açık sorular (kullanıcı kararı bekliyor)

**K-A23 Aydınlatma metninin hukuki gözden geçirilmesi.** Metin taslaktır: veri sorumlusu, saklama süreleri (K-A14), büroya T.C. kimlik numaralı aktarım ve sağlık raporu (özel nitelikli veri) için üniversitenin KVKK birimi ya da hocanın onayı gerekir. Yazılımcı bu metni kesinleştirmez.

**K-A4 Gerçek veri onayı.** Hoca, 19 gerçek belgenin bu Mac'te yerel olarak işlenmesine onay veriyor mu? Bu onay yazılı olursa makalenin etik bölümü için de iyi olur.

**K-A8 Yetkili telefonu (madde 18) belirsizlikleri.**
- (a) Karara bağlandı, bkz. K-13.
- (b) Karara bağlandı, bkz. K-12.
- Şu anki kodda dolu alanda tek bir numara denetleniyor. Boş alanda ise yetkili kaşesinde genel biçime uyan bir numara aranıyor.

**K-A14 Belge saklama ve silme süresi.** Yüklenen başvuru belgeleri (EK-1, Excel, EK-2, defter, ders programı, talep belgeleri, sağlık raporları — sonuncusu KVKK'da özel nitelikli veri, daha kısa süre önerilir), bot soruları ve erişim kayıtları ne kadar saklanacak? Öneri: mezuniyetten sonra mevzuatın öngördüğü süre (staj belgeleri öğrenci dosyasının parçası sayılır); web sistemi yalnızca iş akışı kopyasını tutar ve AKTARILDI durumundan N ay sonra siler. N için bölüm/staj komisyonunun görüşü gerekir.

**K-A16 Dönem stajında yarıyıl tatili.** Dönem stajı güz başlangıcı – bahar finalleri sonu arasında kabul ediliyor (K-29). Güz finalleri ile bahar başlangıcı arasındaki yarıyıl tatili de bu pencereye dahil mi? Takvimde güz bitişi ve bahar başlangıcı tarihleri ayrıca tanımlı değil. Öneri: şimdilik dahil; hoca aksini söylerse takvime iki tarih eklenir.

**K-A17 (kapandı 26.12.2026).** Boş EK-1A fakülte sitesinden alındı (staj-evraklari; bölüm sayfası KDYS.FR.0297 diyor, indirilen dosyanın başlık kutusu KDYS.FR.0398 — bkz. K-33): EK-1 ile aynı alanlar + "Dönem içi stajlarda staj günlerini işaretleyiniz" (Pzt–Cmt) bölümü; başlıkta "(Dönem İçi)".



**K-35 (29.12.2026) EK-2 zorunluluğu.** *(K-38 ile değişti.)* Kullanıcı kararı (eski K-A22): öğrenci ücret alacaksa EK-2 zorunludur. Kamu kurumları şablonun notu gereği kapsam dışıdır; "devlet katkısı" sorusu sorulmaz. EK-2 gerekiyorsa EK-2 formu doldurulmadan ve imzalı nüsha yüklenmeden hoca başvuruyu onaylayamaz.

**K-36 (30.12.2026) Sicil fişi ve zorunluluk belgesi.** Kullanıcı kararı: sicil fişi sisteme yüklenmez ve notları girilmez; komisyon elden teslim alır ve sistemde tek düğmeyle teslim alındığını kaydeder, bu staj tamamlanmasıdır. Zorunluluk belgesi sisteme eklenmez (öğrenci fakülte sitesinden indirir).

**K-37 (30.12.2026) Soru botu komisyon denetimli.** Kullanıcı kararı, K-27'nin yerini alır: öğrenci soru yazınca bot belgelerden, komisyonun onayladığı sık sorulanlardan ve öğrencinin yalnız kendi başvuru özetinden (maskeli) yanıt verir. Komisyon sonradan yanıtı onaylar, düzenler ya da siler ve yapay zekâ yanıtını 1–5 puanlar; onaylanan/düzenlenen yanıtlar sık sorulanlara eklenir. Model yalnız yerel çalışır. Soru metni maskelenip saklanır (W-09'daki saklamama kuralı kalkar).

**K-38 (30.12.2026) Komisyonun güncel kuralları (staj.civa.gen.tr/bilgi).** Kullanıcı kararı: o sayfadaki kurallar geçerlidir; tasarım bizim kalır, işleyiş ve içerik oradan alınır. K-06, K-07, K-15, K-32 ve K-35'in çelişen kısımlarının yerini alır:
- Başvuru staj başlangıcından en az **10 gün** önce yapılır (formda 20 yazsa da). Dönem stajında ayrıca her ayın 10'una kadar başvuru kuralı (K-30) sürer, ama "20 gün" yerine 10 gün.
- Arife ve 28 Ekim gibi yarım günler **tam iş günü** sayılır.
- Cumartesi: işyeri cumartesi çalışıyorsa öğrencinin beyanı yeterlidir, **komisyon onayı gerekmez** (sicil fişinde işyeri de belirtir).
- EK-2: yalnız işyeri ücret ödeyecek **ve** ücretin bir kısmını devletten (İşsizlik Fonu) isteyecekse doldurulur; kamu kurumları doldurmaz. EK-2 staj bitince dekontla birlikte mfstaj@balikesir.edu.tr'ye gönderilir, bu yüzden **başvuru onayını engellemez**.
- Bilgi sayfasındaki 8 sık sorulan soru komisyonun yayımladığı yanıtlar olarak kabul edilir.

**K-39 (31.12.2026) Denetim sonrası kurallar.** Kullanıcı kararları:
- Aktarım/büro Excel'inde kabul edilen gün = staj iş günleri − komisyonun onayladığı rapor günleri; eski Staj I'in kabul edilen günü ayrı sütunda.
- Aynı staj türünde paralel açık başvuru sınırsız kalır.
- Komisyon; taslak, düzeltme bekliyor ve defter düzeltmede kalan başvuruyu gerekçe yazarak kapatabilir (iptal), öğrenciye e-posta gider.
- Sicil fişine fotoğraf ve öğrenci işleri mührü **gerekmez**; işyeri doldurur, zarfı kaşe/mühürle kapatır.
Ana oturumun K-38 kapsamında verdiği uygulama kararları: başka daldan sorumlu mühendis kabul edilir (komisyon sitesi); yönerge ile komisyon sitesi çelişirse site geçerlidir (defter biçimi, teslim süreleri); defterde vlog/QR şartı yoktur; 2027 yaz başvuru penceresi 1 Haziran–15 Temmuz; EK-1A için K-33 (KDYS.FR.0398) sürer, 0297 de kabul edilir; komisyonun düzeltme istediği başvuruda EK-1 alanları değiştiyse yeni imzalı nüsha zorunludur, değişmediyse eski nüsha geçerlidir. Komisyon imza/kaşe için "uygun değil" dediyse form değişmese de yeni imzalı nüsha zorunludur. Yaz başvurusunun son günü (takvimdeki pencere sonu) zorlanır; sonrasında yaz stajı başvurusu gönderilemez (komisyon sitesi). Yalnız stajı kalmış öğrenci beyanla (transkript yükleyerek) yaz/dönem pencerelerinden bağımsız, yıl boyunca başvurabilir; komisyon transkripte elle bakar.

**K-21 (22.12.2026) Ön kontrolde otomatik geri çevirme.** Kullanıcı onayladı: yalnız KURAL türü YANLIS kararlar (ve madde 0 KAPSAM_DISI) başvuruyu DUZELTME_BEKLIYOR'a döndürür. MODEL/MODEL_PDF türü YANLIS ve BELIRSIZ kararlar başvuruyu durdurmaz; "Uyarı"/"Yeniden tara" olarak komisyona gider. Öğrenci 19/20/22 uyarılarına "imza var" itirazı bırakabilir; itiraz durumu değiştirmez.

**K-22 (22.12.2026) EK-1 web formuyla doldurulur.** Kullanıcı kararı: öğrenci EK-1'i kâğıttan taratıp yüklemez; web formunda doldurur. Sistem bilgileri EK-1 şablonuna (KDYS.FR.0296) yerleştirip PDF üretir. Öğrenci PDF'i yazdırır, firmaya imzalatıp kaşeletir, imzalı nüshayı taratıp yükler.
- Bilgi maddeleri (1–8, 11–18, 23, 24, 26) formdaki veriler üzerinde mevcut kural işlevleriyle kesin denetlenir; KURAL hatası varsa form gönderilemez ve hata alanın yanında gösterilir.
- Belgeyi sistem ürettiği için 0, 9, 10, 25 (belge türü, çalışan/mühendis sayısı alanları, başlık kutusu) form doğrulamasına dönüşür ya da kendiliğinden sağlanır.
- İmza ve kaşe maddeleri (19, 20, 22) ile elle yazılan onay tarihi (21) taranmış nüshada **komisyon üyesi (hoca) tarafından gözle** kontrol edilir. Web akışında taranmış nüsha varsayılan olarak modele gönderilmez.
- Makale (JIIS) etkilenmez: Aşama 1'deki taranmış belge denetimi araştırma katkısı olarak kalır; web sistemi pratik uygulamadır. Makalede "form tabanlı giriş, hatayı kaynağında önler" diye tartışılabilir.

**K-23 (24.12.2026) Büro gönderimi ve sonraki adımlar.** Kullanıcı önerileri kabul etti:
- Staj bürosunun e-posta adresi şimdilik boş; yönetici ayarlardan girer. Adres yoksa gönderim yapılmaz, Excel yalnız indirilir.
- Büroya giden Excel form bilgilerinden standart bir listeyle üretilir (büro başka bir biçim isterse sonra uyarlanır).
- Kabul belgesini öğrenci yükler; "staja başladı" staj başlangıç tarihinde sistem tarafından işaretlenir; "tamamlandı" ve "aktarıldı" adımlarını komisyon üyesi (hoca) yapar.

**K-24 (24.12.2026) Büro Excel'inde T.C. no.** Kullanıcı öneriyi kabul etti: büroya giden birleşik Excel'de T.C. kimlik no bulunur (SGK girişi için gerekli). Sistem bu Excel'i e-postayla yalnız izin verilen üniversite alan adındaki (ayar: `BURO_IZINLI_ALAN_ADI`, varsayılan `balikesir.edu.tr`) bir adrese gönderir; başka adrese gönderim reddedilir. Dosya komisyon tarafından ayrıca indirilebilir; her indirme erişim kaydına yazılır.

**K-25 (25.12.2026) Sicil fişi sitede yer almaz.** Kullanıcı kararı: sicil fişi sisteme yüklenmez, kâğıt olarak bölümde kalır. Hoca, fiş eline geçince başvuruda "Sicil fişi geldi" diye işaretler; sistem yalnız bu işareti, işaretleyeni ve tarihini tutar. Öğrenci ve sistem fişin içeriğini görmez.

**K-26 (25.12.2026) W-08 ertelendi; tanıtım girişi.** Kullanıcı kararı: Microsoft girişi (W-08) şimdilik yapılmaz. Sistem hocaya tanıtılırken öğrenci, şifresiz olarak yalnız öğrenci numarasıyla girer (hesap yoksa oluşturulur). Bu giriş yalnız `DEMO_GIRIS=1` ayarıyla açılır, varsayılan kapalıdır. Hoca/komisyon e-posta ve şifreyle girmeye devam eder. Hoca beğenirse W-08 sonra yapılır.

**K-27 (25.12.2026) Soru-cevap botu bekletiliyor.** Kullanıcı kararı: hoca kendi yaptığı botu verecek, sistemde o geliştirilecek. W-09'daki bot (FTS5 arama, isteğe bağlı yerel model) şimdilik olduğu gibi kalır; yerel model kurulmaz, bot yalnız ilgili belge bölümlerini gösterir. Hocanın botu gelince entegrasyon için yeni görev açılır.
