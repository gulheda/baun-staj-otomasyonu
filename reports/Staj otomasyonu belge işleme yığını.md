# Önce kurallar, sonra yapay zekâ: staj otomasyonu yığını

Sorunun kısa cevabı şu: Bu proje büyük bir "her şeyi okuyan" model gerektirmiyor. Gereken şey, şablona dayalı, kurallarla çalışan ve tamamen CPU'da dönebilen bir çekirdek. Çekirdeğin yapısı şöyle: **pypdfium2** ile PDF okunur, **OpenCV** ile tarama boş şablona hizalanır, alanlar sabit koordinatlardan kırpılır, **PaddleOCR** ve Tesseract `tur` ile okunur, **python-stdnum / phonenumbers** ile doğrulanır, imza ve kaşe de mürekkep yoğunluğu ve renk maskesiyle kontrol edilir. Bunun üstüne tek bir 16 GB GPU'da (RTX 5060 Ti) **Qwen3-VL-8B** (Apache-2.0) eklenir. Bu model defter özetini ve Türkçe sohbet botunun cevap üretimini yapar. Sohbet botunda tarih hesabını LLM yapmaz, deterministik bir Python fonksiyonu yapar. Bu yığının tamamı izin verici lisanslarla kurulabiliyor ve bir iş istasyonuyla birlikte **100.000 TL bütçeye sığıyor**. Yıllık iş yükü küçük: yaklaşık 4.000 defter sayfası ve 300 form, 16 GB'lık bir kartta 1–2 günlük GPU zamanı ediyor. Bu yüzden 400–500 bin TL'lik bir kart gereksiz. En büyük teknik risk **Türkçe el yazısı**. Modern Türkçe el yazısı için ne yayımlanmış bir doğruluk ölçümü ne de ticari kullanıma uygun hazır bir model var. Bu yüzden sistem el yazısını sadece kısa ve sağlaması yapılabilen alanlarda (T.C. no, telefon, tarih) okumalı, emin olmadığı her durumu "manuel inceleme" olarak akademisyene bırakmalı ve hiçbir başvuruyu kendiliğinden reddetmemeli. İki lisans tuzağı baştan bilinmeli: **PyMuPDF** ve **Ultralytics YOLO** AGPL-3.0 lisanslı. Bu ikisi kullanılırsa sistemin tüm kaynak kodunu açmak ya da ücretli lisans almak gerekir. İki haftalık plan, ilk gün yapılacak 3–5 saatlik bir pilotla başlıyor: Bu pilot el yazısı ve imza tespitinin gerçek belgelerde ne kadar işe yaradığını ölçüyor, kapsamı da bu ölçüme göre kesinleşiyor.

## Sabit şablon sayesinde 24 kontrolün çoğu kural koduna dönüşüyor

Başvuru formu, Ek-2 ve sicil fişi sabit şablonlu belgeler. Doğru teknik, genel amaçlı bir "belge anlama" modeli değil, **şablon hizalama**. Taranmış ya da telefonla çekilmiş sayfa ORB/SIFT anahtar noktaları ve RANSAC homografisi ile boş şablonun üzerine oturtulur. Bundan sonra T.C. no, telefon, tarihler, imza kutusu ve kaşe alanı birer sabit dikdörtgen olarak kırpılabilir. Bu yöntem OpenCV'nin resmî eğitiminde ve tam bu kullanım için (telefonla çekilmiş bir formu boş şablona hizalama) yazılmış uygulamalı rehberlerde anlatılıyor ([OpenCV](https://docs.opencv.org/4.x/d1/de0/tutorial_py_feature_homography.html), [LearnOpenCV](https://learnopencv.com/feature-based-image-alignment-using-opencv-c-python), [PyImageSearch](https://pyimagesearch.com/2020/08/31/image-alignment-and-registration-with-opencv/)). Hizalamanın ek bir faydası da var: Formun hangi sürüme ait olduğu sorusu, "hangi sürüm şablonuyla en çok inlier eşleşmesi çıkıyor?" sorusuna indirgeniyor. Bu, 23–24 kontrol noktasından birini neredeyse bedavaya çözüyor. Gelecek form revizyonuna sürüm kodunu taşıyan bir **QR kod** ve dört köşe işareti eklenirse sürüm tespiti kesinleşir ve hizalama çok daha sağlam olur. Ancak eski formlar dolaşımda kaldığı sürece eşleştirmeye dayalı yedek yöntem şart.

Born-digital PDF ile taranmış PDF'i ayırmak kolay. Sayfada anlamlı bir metin katmanı varsa (yaklaşık 20–50 karakterden fazla) alanlar doğrudan metinden ve koordinatlardan okunur. Bunun için **pdfplumber** (MIT) kelimeleri x/y koordinatlarıyla veriyor ([pdfplumber](https://github.com/jsvine/pdfplumber)). Metin katmanı yoksa OCR'a gidilir. PDF'i görüntüye çevirmek için **pypdfium2** (Apache-2.0 / BSD-3) önerilir ([pypdfium2](https://github.com/pypdfium2-team/pypdfium2)). Popüler PyMuPDF'ten kaçınılmalı, çünkü PyMuPDF ve altındaki MuPDF motoru **AGPL ya da ticari lisans** ile dağıtılıyor ([PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html), [MuPDF](https://mupdf.readthedocs.io/en/1.27.0/license.html)). Araştırma notlarındaki web ve RAG bölümleri sayfa bölme ve yönetmelik okuma için PyMuPDF'i öneriyor. Bu rapor o önerileri bilerek pypdfium2, pypdf ve Docling ile değiştiriyor.

Doğrulama tarafında T.C. kimlik no için iki kural var: 10. hane = ((1,3,5,7,9. hanelerin toplamı × 7) − (2,4,6,8. hanelerin toplamı)) mod 10, 11. hane = ilk 10 hanenin toplamı mod 10. Bu sağlama, OCR'ın tek hanede yaptığı hataların neredeyse hepsini yakalar ([python-stdnum tckimlik](https://sources.debian.org/src/python-stdnum/2.2-1/stdnum/tr/tckimlik.py)). Sağlamanın tuttuğu bir numaranın o kişiye ait olduğu ise kanıtlanmış olmaz. Telefon numarası `phonenumbers.parse(s, "TR")` ile doğrulanır ([python-phonenumbers](https://github.com/daviddrysdale/python-phonenumbers)). Formdaki tarihler sabit `gg.aa.yyyy` biçiminde olduğu için katı bir regex yeterli. Belgeler arası isim tutarlılığı rapidfuzz ile kontrol edilir. Bu "akıllı" görünen kontrollerin hiçbiri yapay zekâ gerektirmiyor. Hepsi test edilebilir ve açıklanabilir kurallar.

### Önerilen yığın

| Katman | Öneri | Lisans | Uyarı / alternatif |
|---|---|---|---|
| PDF okuma, render | pypdfium2 (300 DPI), pdfplumber (koordinat), pypdf (sayfa bölme/birleştirme) | Apache-2.0/BSD-3, MIT, BSD | **PyMuPDF kullanmayın (AGPL)**. pdf2image da olur ama Poppler gerektiriyor |
| Ön işleme, hizalama | OpenCV: EXIF döndürme, perspektif düzeltme, bulanıklık kontrolü (Laplacian), ORB/SIFT + RANSAC | Apache-2.0 | Alan koordinatları her form sürümü için bir JSON dosyasında |
| Basılı Türkçe OCR | PaddleOCR 3.x (PP-OCRv5 `lang="tr"` / PP-OCRv6), yedek olarak Tesseract 5 `tur` (tessdata_best) | Apache-2.0 | OCRTurk testinde Türkçe'de en iyi sonucu PaddleOCR verdi |
| El yazısı rakam alanları | PaddleOCR veya Tesseract, rakam beyaz listesiyle + sağlama/regex | Apache-2.0 | Serbest el yazısı metni okumaya çalışmayın |
| İmza / kaşe / onay kutusu | Mürekkep oranı ve bağlı bileşen analizi, HSV renk maskesi (mavi/mor/kırmızı) | Apache-2.0 (OpenCV) | YOLO dedektörleri **AGPL**. Alternatif: RF-DETR N/S/M (Apache-2.0) ile ince ayar |
| Doğrulama | python-stdnum, phonenumbers, rapidfuzz, dateparser | LGPL-2.1+, Apache-2.0, MIT, BSD-3 | python-stdnum yerine 5 satırlık kendi fonksiyonunuzu da yazabilirsiniz |
| VLM / LLM (defter özeti, sohbet) | Qwen3-VL-8B-Instruct (FP8 veya 4-bit) | Apache-2.0 | Qwen2.5-VL-3B **araştırma lisanslı**. Kumru-2B'nin bağlamı 8K ile sınırlı |
| Model sunucusu | Prototip için Ollama / LM Studio, üretim için vLLM | Açık kaynak | OpenAI uyumlu API sayesinde yerel ve bulut arasında `base_url` değiştirerek geçilir |
| Embedding, reranker | bge-m3 + bge-reranker-v2-m3 veya ytu-ce-cosmos/modernbert-tr-reranker | MIT / Apache | Qwen3-Embedding-0.6B Türkçe'de zayıf |
| Veritabanı, arama | PostgreSQL + pgvector + yerleşik `turkish` tam metin araması | PostgreSQL / açık | Ayrı bir vektör veritabanına gerek yok |
| Tarih hesabı | `holidays` (TR, PUBLIC + HALF_DAY) + numpy busday + YAML kurallar | MIT | İdari izinler elle eklenir |
| Web uygulaması | Django + admin + HTMX, django-fsm-2, django-simple-history, django-allauth (Entra) | BSD / MIT | Yapay zekâ servisi ayrı bir FastAPI süreci olarak çalışır |
| Sohbet arayüzü | Deep Chat web bileşeni | MIT | |
| Etiketleme (gerekirse) | CVAT veya Label Studio, yerel kurulum | MIT / Apache (doğrulanmalı) | Gerçek veri **asla** Roboflow bulutuna yüklenmemeli |

## AGPL ve kısıtlı model lisansları sessizce projeyi bağlıyor

Lisans konusunun en sinsi tarafı, sorunun koda değil **model ağırlıklarına** gömülü olabilmesi. Ultralytics açıkça şunu söylüyor: "Ultralytics ile eğitilmiş tüm YOLO modelleri varsayılan olarak AGPL-3.0 kapsamındadır", buna kendi verinizle ince ayar yaptığınız modeller de dahil. Uyumlu kalmanın yolu ya tüm projeyi AGPL ile açmak ya da ücretli Enterprise lisans almak ([Ultralytics lisans](https://www.ultralytics.com/license)). Hugging Face'teki en iyi hazır imza dedektörü `tech4humans/yolov8s-signature-detector` bunun somut bir örneği. Kodu ve verisi Apache-2.0 olsa da **ağırlıkları AGPL-3.0**. Model, testte %94,5 mAP@50 ve CPU'da yaklaşık 170 ms ile güçlü bir sonuç veriyor ([HF model kartı](https://huggingface.co/tech4humans/yolov8s-signature-detector)). AGPL'in ağ maddesi, modeli ağ üzerinden sunan bir uygulamanın da kaynak kodunu açmasını gerektirebilir ([Roboflow](https://roboflow.com/blog/why-agpl-3-0-is-a-risk-for-computer-vision-teams)). Üniversite içinde kalan ve satılmayan bir araç için bu kabul edilebilir olabilir, ama kararı ekip değil üniversitenin hukuk birimi ya da Bilgi İşlem vermeli. Daha güvenli yol Apache-2.0 lisanslı **RF-DETR Nano/Small/Medium**. Ancak RF-DETR'ın Atto/Femto/Pico/XL boyutları ayrı bir platform lisansı altında ([RF-DETR lisans](https://roboflow.com/model-licenses/rf-detr)). Aynı model kartındaki karşılaştırmaya göre conditional-DETR ve RT-DETR gibi transformer tabanlı dedektörler, imza tespitinde mAP50 açısından YOLO'yu yakalıyor ya da geçiyor.

Belge ayrıştırma araçlarında da benzer tuzaklar var. **Docling MIT lisanslı** ve en temiz seçenek ([Docling](https://docling-project.github.io/docling/)). Marker'ın kodu Apache-2.0'a geçmiş görünse de kullandığı Surya ağırlıkları gelir eşiği içeren değiştirilmiş bir OpenRAIL-M lisansı altında. Kaynaklar eşik tutarında anlaşamıyor ([particula.tech](https://particula.tech/blog/docling-vs-mineru-vs-marker-pdf-parser)). El yazısında güçlü görünen **Chandra OCR 2** de aynı türden bir lisans taşıyor ([Docsumo](https://www.docsumo.com/blog/best-ocr-models)). Türk dillerinde el yazısı için eğitilmiş tek model olan `treoa/turkic-ocr-ppocrv6-medium` ise **CC BY-NC-SA**, yani yalnızca ticari olmayan araştırmada kullanılabiliyor ([HF](https://huggingface.co/treoa/turkic-ocr-ppocrv6-medium)). Qwen ailesinde de bir ayrım var: Qwen3-VL-8B ve Qwen2.5-VL-7B Apache-2.0 lisanslı, ama Qwen2.5-VL-3B'nin Hugging Face kartı ticari olmayan "Qwen Research License"a yönlendiriyor ([HF tartışma](https://huggingface.co/Qwen/Qwen2.5-VL-3B-Instruct/discussions/12)). Pratik kural şu: Her bağımlılığın hem kod hem de ağırlık lisansı, `pip install` yapılmadan önce bir `LISANSLAR.md` dosyasına yazılmalı.

## Türkçe el yazısı hâlâ çözülmemiş, bu yüzden insan onayı tasarımın parçası

Basılı Türkçe metin için kanıt güçlü. 180 Türkçe belge üzerinde yapılan **OCRTurk** karşılaştırmasında PaddleOCR en düşük ham metin hatasını (NED 0,08) ve zor belgelerde en iyi sonucu verdi. Bütün sistemlerde aynı tipik hatalar görüldü: "Ş" ve "ğ" harfinin temel harf ile işarete ayrılması, "İ" harfinin "Ì" olarak okunması ([OCRTurk](https://arxiv.org/html/2602.03693v1)). Bu yüzden her OCR çıktısından sonra Unicode NFC normalizasyonu ve Türkçe'ye uygun büyük/küçük harf dönüşümü (İ→i, I→ı) zorunlu. Python'un `str.lower()` fonksiyonu bunu doğru yapmıyor. Ancak OCRTurk yalnızca dijital belgelerden oluşuyor ve el yazısı içermiyor. Sentetik verilerle yapılan bir Türkçe değerlendirme, el yazısı tanımanın "değerlendirilen tüm sistemlerde süregelen bir zorluk" olduğunu söylüyor ([Research Square](https://sciety.org/articles/activity/10.21203/rs.3.rs-7797886/v1)). İngilizce için ön eğitilmiş TrOCR bu değerlendirmede sonuncu oldu, CER yaklaşık 0,38 ([ResearchGate](https://www.researchgate.net/publication/396538194_Benchmarking_OCR_and_Vision-Language_Models_for_Turkish_Text_Recognition_A_Comprehensive_Evaluation_Using_Synthetic_Data)). Aralık 2026'da yayımlanan MFHD-TR ilk büyük Türkçe el yazısı veri setiymiş gibi sunuluyor, ama satır düzeyinde değil karakter düzeyinde ([arXiv](https://arxiv.org/html/2612.07856)). Kısacası iki haftada çalışan bir Türkçe el yazısı tanıyıcı kurmak gerçekçi değil.

Büyük görsel-dil modelleri (VLM) bu boşluğu dolduruyor gibi görünse de ciddi bir yan etkileri var: **halüsinasyon**. Bir çalışmada Qwen, okunabilir metin içermeyen görsellerin **%94'ünde yine de metin üretti** ([ResearchGate](https://www.researchgate.net/publication/415106353_Hallucination-aware_evaluation_and_confidence-guided_selective_routing_for_hybrid_VLM-OCR_an_empirical_study_on_scene_text_and_receipt_documents)). İmza doğrulama çalışmaları da sıfır-atış VLM'lerin sahte imzayı "doğal varyasyon" diye gerekçelendirdiğini gösteriyor ([ScienceDirect](https://www.sciencedirect.com/science/article/pii/S0167865526003570)). Bunun pratik sonucu şu: "Boş imza kutusuna imza var mı diye sorulduğunda VLM 'var' der mi?" sorusu, VLM kullanılacaksa ölçülmesi gereken ilk risk. Bu nedenle ıslak imza ve kaşe kararında asıl karar verici her zaman deterministik kontrol olmalı. Hizalanmış kutuda boş şablon çıkarıldıktan sonra mürekkep oranına bakılır. Kaşe için mavi/mor/kırmızı HSV maskesi ve şekil analizi kullanılır. Patent literatüründe ve akademik çalışmalarda tarif edilen yöntem de tam olarak bu ([USPTO 12657937](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/12657937), [UMCS](https://reshistorica.journals.umcs.pl/ai/article/download/3268/2462)). VLM yalnızca sınırda kalan durumlarda, sadece kırpılmış alanla, sıcaklık 0'da ve JSON evet/hayır cevabıyla ikinci görüş olarak devreye girmeli. Siyah mürekkepli kaşe ya da siyah-beyaz fotokopi renk maskesini atlatır, bu durumlar da insan incelemesine gitmeli.

"El yazısı mı, daktilo mu?" kontrolü için hazır bir sınıflandırıcı mevcut. Transkribus'un DenseNet-121 modeli kendi verisinde %97,5 doğruluk raporluyor ([Transkribus](https://www.transkribus.org/blog/printed-vs-handwritten-text-lines-automatically-separated)), fakat Türkçe form alanlarındaki başarısı bilinmiyor. Daha ucuz bir yol, birkaç sinyali oylamaya sokmak: OCR güven skoru (basılı metinde yüksek çıkar), mürekkep rengi, çizgi kalınlığının tekdüzeliği, born-digital PDF'te de alanda metin katmanı olup olmaması. Staj defterinin tamamını transkripsiyona çevirmek yerine iki hafta için yapısal kontroller yeterli: sayfa sayısı, her sayfada tarih, imza ve kaşe alanlarının dolu olup olmadığı. Defter basılıysa Qwen3-VL-8B ile özet çıkarılabilir. El yazısıysa özet "taslak" etiketiyle ve düşük güvenli sayfalar işaretlenmiş olarak akademisyene gösterilmeli.

### Belge işleme hattı

```
[Öğrenci yükler: PDF/JPG/XLSX]
        │  magic-byte kontrolü, boyut sınırı, ClamAV, rastgele dosya adı
        ▼
[Django: Basvuru FSM → AI_KONTROLDE] ──► iş kuyruğu (django-tasks DB / Celery)
        │                                   │ HTTP
        ▼                                   ▼
                     [Yerel YZ servisi (FastAPI, GPU kutusu)]
  1. pypdfium2: 300 DPI render + metin katmanı + metadata
       ├─ metin var → born-digital → pdfplumber koordinatlarıyla alan okuma
       └─ metin yok → taranmış ↓
  2. OpenCV: EXIF/perspektif/bulanıklık → ORB/SIFT+RANSAC ile şablona hizalama
       └─ inlier düşükse → "Okunamadı, tekrar yükleyin"
  3. Sürüm tespiti: QR varsa QR, yoksa en çok inlier veren şablon + altbilgi OCR
  4. Alan kırpma (sürüm JSON'u) → PaddleOCR / Tesseract tur → NFC + TR harf dönüşümü
  5. Kurallar: T.C. sağlama, telefon TR, tarih regex + iş günü, belgeler arası
     isim/tarih tutarlılığı (rapidfuzz), Excel (openpyxl) çapraz kontrolü
  6. İmza: mürekkep oranı − boş şablon | Kaşe: HSV maske + şekil | El yazısı/basılı oylaması
  7. (Opsiyonel) Sınırdaki kırpıntılar → Qwen3-VL-8B evet/hayır JSON
  8. Defter: sayfa bölme → sayfa başına yapısal kontrol → Qwen3-VL-8B özet (taslak)
        ▼
[Kontrol listesi: 24 madde × {✓ | ✗ | manuel inceleme} + güven + kanıt kırpıntısı]
        ▼
[Akademisyen paneli: onay / düzeltme iste; asla otomatik ret]  → karar kaydı = gelecekteki etiketli veri
```

## Sohbet botunda tarih hesabını kod yapmalı, LLM değil

Türkçe soru-cevap kalitesini büyük ölçüde üretici model değil, geri getirme (retrieval) adımı belirliyor. TÜBİTAK BİLGEM'in 45 modeli karşılaştırdığı **TR-TEB** çalışmasında **bge-m3** (568M parametre, 8K bağlam) 59,30 geri getirme skoru aldı. Bu, kendisinden 13 kat büyük Qwen3-Embedding-8B'nin skorundan (59,62) sadece 0,32 puan düşük. bge-m3 ayrıca "bu soru onaylı bir SSS sorusunun tekrarı mı?" sorusuna en yakın görev olan çift sınıflandırmada en iyi sonucu (72,04) verdi. Qwen3-Embedding-0.6B ise Türkçe'de 50,81 ile belirgin biçimde zayıf kaldı ([TR-TEB](https://aclanthology.org/2026.lrec-1.862.pdf)). PostgreSQL'in yerleşik `turkish` Snowball kök bulucusu sayesinde yoğun (dense) ve sözcüksel (lexical) arama aynı veritabanında birleştirilebiliyor ([PostgreSQL](https://www.postgresql.org/docs/19/textsearch-dictionaries.html)). Yönerge metni **madde** bazında parçalanmalı ve cevaplar "Staj Yönergesi Madde 7/2" gibi kaynak göstermeli. Turkish reranker için `ytu-ce-cosmos/modernbert-tr-reranker` 150M parametreyle NDCG@10'da +9,2 kazanç raporluyor ([HF](https://huggingface.co/ytu-ce-cosmos/modernbert-tr-reranker)). bge-reranker-v2-m3 ile 50–100 gerçek soru üzerinde A/B testi yapılmalı.

Hocanın onayladığı cevaplar önce bir SSS önbelleğinde aranmalı. Endüstrideki varsayılan kosinüs eşiği 0,85–0,88 civarında ([Redis](https://redis.io/blog/10-techniques-for-semantic-cache-optimization/)). Ancak araştırmalar en iyi eşiğin embedding modeline bağlı olduğunu gösteriyor ([MeanCache](https://arxiv.org/pdf/2403.02694)). Bu yüzden eşik, Türkçe soru çiftleri üzerinde yanlış pozitif oranı %3–5'in altında kalacak şekilde kalibre edilmeli ([Portkey](https://portkey.ai/blog/semantic-caching-thresholds/)). Kişisel değişken içeren sorular ("15 Temmuz'da başlarsam ne zaman biter?") önbellekten cevaplanmamalı, tarih aracına yönlendirilmeli. Tarih aracının temeli `holidays` paketinin Türkiye modülü olabilir. Bu modül Ramazan ve Kurban Bayramı arifelerini ve 28 Ekim'i 13:00'ten başlayan yarım gün olarak tanıyor, dinî bayram tarihlerini de 2032'ye kadar sabit olarak içeriyor. İdari izinleri ise içermiyor ([holidays turkey.py](https://raw.githubusercontent.com/vacanza/holidays/dev/holidays/countries/turkey.py)). Gün sayma kuralı üniversiteden üniversiteye değişiyor. Marmara Fen Fakültesi'nde "Cumartesi ve pazar iş gününden sayılamaz" ([Marmara](https://marmara.edu.tr/dosya/oidb/Mevzuat/Fen%20Fakultesi%20Staj%20Yonergesi%20(1).pdf)). Necmettin Erbakan'da yalnızca pazar ve resmî tatiller sayılmıyor ([NEÜ](https://www.erbakan.edu.tr/storage/images/department/turizmrehberligi/Turizm%20Rehberli%C4%9Fi%20b%C3%B6l%C3%BCm%C3%BC%20staj%20y%C3%B6netmeli%C4%9Fi.pdf)). Bu yüzden cumartesinin sayılıp sayılmadığı, arifenin 0/0,5/1 gün sayılıp sayılmadığı ve akademik takvim pencereleri kodda değil, admin panelinden düzenlenebilen bir YAML dosyasında ya da tabloda durmalı. Henüz açıklanmamış sınav tarihleri `announced: false` ile işaretlenmeli ve bot bu durumda kullanıcıyı uyarmalı.

Kapsam dışı sorulara "bu konu dışı" ve cevabı olmayan sorulara "cevap bulunamadı" demek LLM'in iyi niyetine bırakılmamalı, kodda kapı olarak tanımlanmalı. Reranker skoru eşiğin altındaysa LLM hiç çağrılmaz ve soru hocanın kuyruğuna düşer. LLM'den numaralı pasajlardan alıntı yapması istenir, kaynak göstermeyen cevap reddedilir. Üretici model için aynı Qwen3-VL-8B yeterli. CETVEL değerlendirmesi, Türkçe'ye özel ince ayarlı modellerin genelde çok dilli modellerin gerisinde kaldığını gösteriyor ([CETVEL](https://arxiv.org/pdf/2508.16431)). Kumru-2B Apache-2.0 lisanslı, ama 8K'lık bağlamı 20 sayfalık bir defteri tek seferde almaya yetmiyor ([Kumru-2B](https://huggingface.co/vngrs-ai/Kumru-2B/blob/main/README.md)). Bu notlardaki çerçeve tercihi (düz FastAPI ya da LlamaIndex) ve koruma katmanı tasarımı kaynakla doğrulanmış değil, mühendislik çıkarımıdır.

## 16 GB'lık tek bir GPU bütçeye de iş yüküne de yetiyor

İş yükü hesabı donanım kararını belirliyor. Yılda yaklaşık 4.000 defter sayfası, sayfa başına dakikada 2 sayfa gibi kötümser bir hızla bile **yılda yaklaşık 33 GPU saati** demek. Bu hız bir tahmin, pilotta ölçülmeli. Qwen3-VL-8B'nin resmî FP8 sürümü ağırlık belleğini yaklaşık yarıya indiriyor ([HF FP8](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct-FP8)), bu da modeli 16 GB'lık bir karta sığdırıyor. Türkiye'de 2026 yılında RTX 5060 Ti 16 GB yaklaşık 32–46 bin TL ([Epey](https://www.epey.com/ekran-karti/zotac-gaming-geforce-rtx-5060-ti-twin-edge-16gb.html), [Yandex](https://yandex.com/shopping/t/rtx-5060-ti-pc)). Hocanın bahsettiği 400–500 bin TL'lik kart, 2026'daki üst segment RTX 5090 fiyatlarına karşılık geliyor. RTX 5090 Cimri'de en düşük 300 bin TL, forumlarda 426 bin TL'ye kadar görülüyor ([Cimri](https://www.cimri.com/ekran-kartlari/en-ucuz-asus-tuf-gaming-geforce-rtx-5090-tuf-rtx5090-32g-32gb-gddr7-ekran-karti-fiyatlari,2431811982), [DonanımArşivi](https://forum.donanimarsivi.com/posts/11535874/)). RTX 5090 yalnızca 32B modeller ya da yüksek eşzamanlılık gerekirse anlamlı. Kiralama da hesap tutmuyor: SistemDC İstanbul'da RTX 5060 Ti sunucusunu ayda 26.000 TL'ye kiralıyor ([SistemDC](https://www.sistemdc.com/en/category/ekran-kartli-sunucu)). Bu yılda yaklaşık 312 bin TL eder ve tek seferlik iş istasyonu alımının üç katından fazla.

| Kalem | Tahmini tutar (Aralık 2026, KDV dahil, oynak) |
|---|---|
| RTX 5060 Ti 16 GB | 35.000–46.000 TL |
| Orta seviye CPU, 64 GB RAM, 1–2 TB NVMe, 750W+ PSU, kasa | 40.000–55.000 TL |
| **Toplam iş istasyonu** | **≈ 80.000–100.000 TL** |
| Bulut API (yalnızca sahte veriyle geliştirme): Qwen3-VL-8B (OpenRouter) | Toplamda birkaç dolar ([OpenRouter](https://openrouter.ai/qwen/qwen3-vl-8b-instruct)) |
| Alternatif: mevcut bölüm sunucusuna yalnızca 16 GB kart takmak | ≈ 35.000–46.000 TL |

RAM fiyatları 2026'da yükseldiği için bütçe sıkışık. Fiyatlar satın alma günü yeniden kontrol edilmeli. Geliştirme aşamasında bulut kullanmanın en mantıklı yolu, üretimdekiyle **aynı modeli** (Qwen3-VL-8B) OpenRouter üzerinden kullanmak. Böylece geliştirme ve üretim davranışı aynı kalır. Kodda `base_url` değişkenine ek olarak bir ortam bayrağı tanımlanmalı: gerçek veri yüklendiğinde bulut backend'i kodun kendisi kilitlemeli. Bir not daha: TRUBA (ULAKBİM) araştırma amaçlı bir HPC kaynağı. Sentetik veriyle deney ve ince ayar için uygun, ancak öğrenci kişisel verisinin rutin olarak işlenmesi için ULAKBİM ve KVKK irtibat kişisiyle netleştirilmeden kullanılmamalı. Bu bir çıkarımdır.

## KVKK işin hukuki temelini ve sınırlarını belirliyor

Veri sorumlusu üniversite. Staj ve SGK işlemleri için hukuki dayanak açık rıza değil, "kanunlarda açıkça öngörülme" ve "hukuki yükümlülük" (m. 5/2). Kurum, başka bir işleme şartı varken açık rıza istemeyi "aldatıcı" sayıyor ([KVKK rehberi](https://www.kvkk.gov.tr/SharedFolderServer/CMSFiles/9feefe58-9b0f-49c9-a0c7-2b2eb8c012bb.pdf)). Yurt dışına aktarım 1 Haziran 2024'ten beri katmanlı bir rejime bağlı. Yeterlilik kararı yoksa standart sözleşme imzalanması ve **imzadan sonraki 5 iş günü içinde Kuruma bildirilmesi** gerekiyor ([KVKK Bildirim Modülü](https://www.kvkk.gov.tr/Icerik/8043/Standart-Sozlesme-Bildirim-Modulu-Hakkinda-Kamuoyu-Duyurusu)). Bir öğrenci projesi için bu yük, gerçek veriyi yurt dışındaki bir bulut yapay zekâ servisine göndermeyi fiilen imkânsız kılıyor. Sahte veriyle bulut kullanmak ise sorun değil. Periyodik imha aralığı **6 ayı geçemez** ve imha kayıtları en az 3 yıl saklanmalı ([KVKK Yönetmelik](https://www.kvkk.gov.tr/Icerik/5441/KISISEL-VERILERIN-SILINMESI-YOK-EDILMESI-VEYA-ANONIM-HALE-GETIRILMESI-HAKKINDA-YONETMELIK)). KVKK Başkanı Aralık 2026'da yapay zekâ kullanımının veri koruma yükümlülüğünü ortadan kaldırmadığını tekrar vurguladı ([Foreks/AA](https://www.foreks.com/haber/detay/6b1d1f8a5623134edb2db34c/AA/tr/kvkk-baskani-bilir-yapay-zeka-kullanimi-veri-koruma-yukumlulugunu-ortadan-kaldirmaz-uyarisi-yapti-12-12-26/)).

| # | KVKK kontrol maddesi | Sorumlu |
|---|---|---|
| 1 | Üniversitenin KVKK irtibat kişisini belirleyin. VERBİS envanterine "staj süreç yönetimi" faaliyetini ekletin | Hoca + irtibat kişisi |
| 2 | Aydınlatma metni ilk girişte ve yüklemeden önce gösterilsin. "Okudum" kutusu bir bilgilendirme teyididir, **açık rıza değildir** | Ekip + hukuk |
| 3 | Gerçek belgeler, OCR, VLM, embedding ve veritabanı yalnızca kurum içinde işlensin. Yurt dışı API ve GPU yalnızca sahte veriyle kullanılsın, kodda kilit olsun | Ekip |
| 4 | Geliştirmede yalnızca Faker `tr_TR` ile üretilmiş sentetik belgeler kullanılsın. Gerçek dosyalar dizüstü bilgisayarlara ve GitHub'a girmesin | Ekip |
| 5 | T.C. no alan düzeyinde şifrelensin, arayüzde maskelensin, log ve bildirimlerde hiç yer almasın | Ekip |
| 6 | Yapay zekâ çıktısı yalnızca tavsiye niteliğinde olsun, kararı akademisyen versin (m. 11/1-g). Model sürümü ve çıktılar kaydedilsin | Ekip |
| 7 | TLS, disk şifreleme, şifreli yedek, rol tabanlı erişim, görüntüleme/indirme logu (AccessLog), Entra SSO + MFA | Ekip + BİDB |
| 8 | Saklama süresi tanımlansın. En fazla 6 ayda bir çalışan imha işi ve 3 yıl saklanan imha kaydı olsun. Ara çıktılar (sayfa görüntüsü, OCR metni) daha erken silinsin | Hoca + ekip |
| 9 | Telegram/WhatsApp kullanılacaksa yalnızca isteğe bağlı olsun ve mesajda kişisel veri bulunmasın ("Başvurunuzda güncelleme var") | Ekip |
| 10 | Sağlık raporu gibi özel nitelikli veri, gerekmedikçe istenmesin | Hoca |

### Riskler

| Risk | Etki | Önlem |
|---|---|---|
| Türkçe el yazısı OCR'ı | Yüksek | Yalnızca rakam alanları okunsun ve sağlamayla doğrulansın. Serbest metin "manuel inceleme"ye gitsin. Defter özeti "taslak" olarak gösterilsin |
| VLM halüsinasyonu (boş kutuya "imza var" demesi) | Yüksek | VLM yalnızca ikinci görüş olsun. Boş kutu testi pilotta ölçülsün |
| Az gerçek örnek (8–10 form) | Orta | Doğruluk iddiası yapılmasın. Sentetik veri üreteciyle eşik kalibrasyonu yapılsın, gerçek formlar yalnızca test için kullanılsın |
| Kötü telefon fotoğrafı | Orta | Bulanıklık ve inlier eşiği altında anında "tekrar yükle" uyarısı. Model kalitesi fotoğraf koşullarında düşüyor ([Docsumo](https://www.docsumo.com/blog/best-ocr-models)) |
| Siyah kaşe / fotokopi | Orta | Renk maskesi devre dışı kalır. Mürekkep yoğunluğu yedeği + insan incelemesi |
| AGPL bulaşması | Orta | Bağımlılık lisans listesi. PyMuPDF ve Ultralytics hiç kurulmasın |
| BİDB onayı gecikmesi (Entra, SMTP, VM) | Orta | 0. gün talep edilsin. Yerel giriş ve .xlsx indirme yedeği hazır olsun |

## İki haftalık başlangıç planı ve 3–5 saatlik pilot

Notlar, hocanın istediği pilotun tam kapsamını tanımlamıyor. Aşağıdaki pilot, iki haftalık kapsamı belirleyecek üç bilinmeyeni ölçecek şekilde tasarlandı: el yazısı rakam okuma, imza/kaşe tespiti ve VLM'in defter sayfasındaki davranışı. Pilot gerçek belgelerle yapılacaksa yalnızca kurum içindeki makinede ve internete veri gönderilmeden yapılmalı.

**Pilot (3–5 saat, 1. gün):**

| Süre | İş | Çıktı / başarı ölçütü |
|---|---|---|
| 0:00–0:30 | Hoca 8–10 gerçek form ve 3–5 defter sayfasını kurum içi makineye koyar. Ekip her form sürümünün boş PDF'ini alır | Örnek seti + boş şablonlar |
| 0:30–1:30 | Tek bir Jupyter defteri: pypdfium2 render → ORB+RANSAC hizalama → T.C./telefon/tarih kırpma → PaddleOCR (`lang="tr"`) ve Tesseract `tur` (rakam listesi) | Kaç formda hizalama tuttu? T.C. sağlaması kaç formda geçti? |
| 1:30–2:30 | İmza kutusunda mürekkep oranı (boş şablon çıkarılmış), kaşe alanında HSV maskesi. Aynı kutular boş şablon üzerinde de çalıştırılır | Dolu ve boş kutu ayrışıyor mu? Kaba eşik değeri |
| 2:30–3:30 | Ollama + Qwen3-VL-8B (4-bit) ile defter sayfası transkripsiyonu ve özet, artı boş imza kutusu sorusu | Sayfa başına süre, göz kararı CER, boş kutuya "var" deyip demediği |
| 3:30–4:30 | Sonuçlar tek sayfalık bir tabloda: hangi kontrol otomatik, hangisi yarı otomatik, hangisi manuel | 24 kontrol noktasının sınıflandırması = sprint kapsamı |

**İki haftalık plan** (3–4 kişilik ekip varsayılıyor: A = web/Django, B = belge işleme, C = sohbet botu; dördüncü kişi varsa B'ye destek veriyor):

| Gün | A: Web + iş akışı | B: Belge işleme | C: Sohbet botu |
|---|---|---|---|
| 0 (öncesi) | BİDB'den Entra uygulama kaydı, SMTP rölesi ve VM talep edilir. KVKK irtibat kişisi belirlenir | Boş şablonların tüm sürümleri toplanır | Yönerge PDF'leri ve mevcut SSS toplanır |
| 1 | Repo, Docker Compose, Django, yerel giriş | **Pilot (3–5 saat)** + `LISANSLAR.md` | Pilotta B'ye yardım, sonra gün sayma kurallarını hocayla netleştirme |
| 2 | Modeller (Basvuru FSM, Document, AIPrecheck, NotebookPage), simple-history, admin | Sürüm başına alan JSON'u, hizalama + bulanıklık modülü | Yönergeyi madde bazında parçalama, pgvector + `turkish` tsvector |
| 3 | Öğrenci yükleme ekranı (HTMX), dosya doğrulama, aydınlatma metni | Sahte veri üreteci (Faker `tr_TR`, imza/kaşe yapıştırma, bozulma efektleri) | bge-m3 embedding + hibrit arama + RRF |
| 4 | İş kuyruğu + worker, sahte YZ servisi, durum sorgulama | OCR + doğrulayıcılar (T.C., telefon, tarih, rapidfuzz) | `holidays` + YAML ile `count_internship_days` / `compute_end_date` + birim testleri |
| 5 | Akademisyen kuyruğu ve detay sayfası, e-posta bildirimleri | İmza/kaşe/onay kutusu/el yazısı kontrolleri, sentetik veriyle eşik ayarı | Reranker A/B testi, "cevap bulunamadı" ve kapsam dışı kapıları |
| 6 | Toplu SGK Excel birleştirme (openpyxl) + e-posta | Born-digital yolu (pdfplumber), Excel çapraz kontrolü | SSS önbelleği, eşik kalibrasyonu (yanlış pozitif ≤ %3–5) |
| 7 | Defter yükleme, sayfa bölme (pypdf), sayfa bazında ret arayüzü | Defter yapısal kontrolleri + Qwen3-VL özet (taslak etiketiyle) | LLM araç çağrısı / yapılandırılmış çıktı ile tarih aracı, Deep Chat arayüzü |
| 8 | Sicil fişi, son onay, "Aktar" = .xlsx indirme (Graph özellik bayrağı arkasında) | 24 maddelik kontrol listesi JSON'u + kanıt kırpıntıları, FastAPI servisi | Hoca paneli: bekleyen sorular, Doğru/Düzelt/Yanlış, SSS'ye ekleme |
| 9 | Entra SSO, yetki testleri, AccessLog, imha işi iskeleti, yedekleme | Gerçek 8–10 formla test seti üzerinde karmaşıklık matrisi | 100 soruluk altın set ile değerlendirme (kapsam dışı ve cevapsız sorular dahil) |
| 10 | Entegrasyon, kurum içi GPU'ya bağlanma, demo (sentetik veriyle), dokümantasyon | Hata düzeltme | Hata düzeltme |

Verimli çalışmanın anahtarı, ilk günden itibaren ekipler arasında **sözleşmeleri sabitlemek**. YZ servisinin girdi/çıktı JSON şeması ve 24 maddelik kontrol listesinin alan adları 1. günün sonunda yazılı hâle gelmeli. Böylece A sahte servisle, B gerçek servisle paralel ilerleyebilir. Tüm model çağrıları OpenAI uyumlu tek bir istemci üzerinden yapılmalı. Akademisyenin her onay ya da düzeltme kararı kaydedilmeli, çünkü bu kayıtlar ileride gerçek bir dedektör eğitmek için gereken etiketli veriyi bedavaya üretiyor.

## Sonuç

Bu projenin zor kısmı model seçmek değil, **neyin otomatik yapılmayacağına karar vermek**. 24 kontrol noktası üç gruba ayrılıyor. Sürüm, T.C. sağlaması, telefon, tarih mantığı ve belgeler arası tutarlılık kural koduyla neredeyse kesin çözülüyor. Islak imza, kaşe ve el yazısı/basılı ayrımı sezgisel yöntemlerle "işaretleme" düzeyinde çözülüyor. Serbest el yazısı ve imzanın kime ait olduğu ise bugün hiçbir açık modelin güvenilir biçimde çözemediği işler. Pilotun asıl değeri, bu üç grubun sınırını gerçek belgeler üzerinde bir günde çizmesi. Bunu yapan bir ekip, 100.000 TL'nin altında, AGPL'siz ve KVKK uyumlu bir sistemle akademisyenin yükünü belirgin biçimde azaltabilir. Ayrıca her insan kararını kaydederek sistemi her dönem kendi etiketli verisiyle iyileştirebilir.

Kurumsal açıdan en yüksek getirili tek hamle teknik değil, idari: bir sonraki form revizyonuna sürüm QR'ı, köşe işaretleri ve kenar boşluklu ayrı bir kaşe kutusu eklemek. Bu değişikliğin maliyeti sıfıra yakın, ama sürüm tespitini ve hizalamayı sezgisel bir sorundan kesin bir sorun hâline getiriyor. Belirsizliğini koruyan noktalar şunlar: Türkçe el yazısındaki gerçek hata oranları, 16 GB'lık kartta ölçülmüş sayfa/dakika hızı ve Qwen3-VL'in Türkçe'yi "güçlü OCR dilleri" arasında sayıp saymadığı. Bunların hiçbiri literatürde yok, hepsi pilotta ölçülmeli.
