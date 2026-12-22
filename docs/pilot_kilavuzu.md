# EK-1 yerel pilot kılavuzu

Önce sentetik belgelerle pilotu tamamlayın. 19 gerçek belgeyi makale için değerlendirmeye ancak hocanız bu Mac’te yerel işlemeye onay verdikten sonra başlayın (K-A4). İstem ayarlamalarında sentetik belgeleri veya ayrı bir geliştirme kümesini kullanın. Makale değerlendirmesindeki 19 belgeyi istem ayarlamaya katmayın (K-10).

## Gereksinimler

- Apple M5 ve 16 GB birleşik bellek. En fazla 8B parametreli, 4-bit bir model kullanın. Model çalışırken tarayıcı, sanal makine ve diğer ağır uygulamaları kapatın.
- Sistem Ayarları → Gizlilik ve Güvenlik → FileVault bölümünde FileVault açık olmalı.
- Python 3.12, `uv` ve DOCX dönüştürmek için LibreOffice veya Microsoft Word hazır olmalı. Terminali proje kökünde açın. Proje ortamını ilk kullanımda `uv sync --locked` ile hazırlayın.
- Araçlar ve proje ortamı hazır olduğunda internet yalnızca model indirmek için gerekir. Pilot betiği kurulum yapmadan, hazır proje ortamını kullanır.

## Yerel model kurulumu

### Ollama

Ollama’yı kurun. Uygulama zaten bir sunucu çalıştırıyorsa kapatın ve ayrı bir Terminal penceresinde yerel sunucuyu başlatın.

```bash
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 ollama serve
```

Pilot komutlarını çalıştıracağınız Terminal’de yer tutucunun yerine Qwen3-VL-8B Instruct modelinin **4-bit yerel** Ollama etiketini yazın. Modeli indirin ve etiketi listede kontrol edin.

```bash
export STAJ_MODEL_URL=http://localhost:11434
export STAJ_MODEL_ADI='<QWEN3_VL_8B_4_BIT_ETIKETI>'
export STAJ_ZAMAN_ASIMI=180
ollama pull "$STAJ_MODEL_ADI"
ollama list
```

### LM Studio (MLX)

LM Studio’da Qwen3-VL-8B Instruct modelinin 4-bit MLX sürümünü indirin ve yükleyin. Developer ekranından yerel API sunucusunu 1234 numaralı bağlantı noktasında başlatın. Sunucuyu yalnızca loopback üzerinden erişilebilir tutun ve API anahtarı zorunluluğu kapalıyken çalıştırın. Uygulamanın API için gösterdiği model kimliğini aşağıdaki yer tutucuya yazın.

```bash
export STAJ_MODEL_URL=http://localhost:1234
export STAJ_MODEL_ADI='<LM_STUDIO_MODEL_KIMLIGI>'
export STAJ_ZAMAN_ASIMI=180
```

Pilot betiği, seçilen kimliği sunucunun `/v1/models` listesinde doğrular. İndirdiğiniz sürümün 8B, 4-bit ve görsel girdi destekli olduğunu model bilgisinden kontrol edin. İndirme tamamlanınca pilotu çevrimdışı yürütebilirsiniz.

## Aşama A · Sentetik pilot (3–5 saat)

Bu aşama hocanızın istediği ön çalışmadır. Etkinlik Monitörü’nde Bellek sekmesini açın. Model denetimi boyunca **Bellek Basıncı** grafiğini ve model sunucusunun gördüğünüz en yüksek bellek kullanımını kaydedin.

```bash
bash scripts/pilot.sh --yardim
bash scripts/pilot.sh a
```

Betiğin her adımını `evet` yazarak başlatın. Betik aşağıdaki sırayı izler. Önceki sentetik üretim ve pilot çıktıları aynı dizinlerde yenilenir.

1. `uv run python scripts/sentetik_uret.py --adet 40 --tohum 42` ile sentetik DOCX’leri ve etiketleri üretir.
2. `bash scripts/docx_pdf.sh` ile DOCX’leri `veri/sentetik/uretilen/` altında PDF’e dönüştürür. Word izin isterse dönüşüm için Terminal’den gelen otomasyon isteğini onaylayın.
3. Etiket JSON’larındaki `yukleme_tarihi` alanlarından `belge,tarih` başlıklı `yukleme_tarihleri.csv` dosyasını hazırlar. Ardından aynı belge kümesini model ve etiket kiplerinde çalıştırır.

   ```bash
   STAJ_SENTETIK_MOD=1 uv run staj-denetim denetle veri/sentetik/uretilen --alan-kaynagi model \
     --yukleme-tarihleri veri/sentetik/uretilen/yukleme_tarihleri.csv \
     --cikti veri/sentetik/deneme_cikti/model
   STAJ_SENTETIK_MOD=1 uv run staj-denetim denetle veri/sentetik/uretilen --alan-kaynagi etiket \
     --cikti veri/sentetik/deneme_cikti/etiket
   ```

4. İki `sonuclar.csv` dosyasını karşılaştırır. Eşikleri değiştirmek isterseniz oluşan çıktılarla ölçüm komutunu yeniden çalıştırabilirsiniz.

   ```bash
   STAJ_SENTETIK_MOD=1 uv run staj-denetim pilot-karsilastir --model veri/sentetik/deneme_cikti/model \
     --etiket veri/sentetik/deneme_cikti/etiket --cikti veri/sentetik/deneme_cikti/olcum \
     --guvenilir-esik 0.95 --dikkat-esik 0.80
   ```

`pilot_madde.csv` her madde için birebir karar uyumunu ve modelin `BELIRSIZ` oranını verir. Her iki oran da o maddedeki belge sayısına bölünür. `KAPSAM_DISI` dahil tüm karar değerleri karşılaştırılır. `uyusmazliklar` sütununda belge kimliği, madde, iki karar ve iki gerekçe JSON listesi olarak yer alır. `pilot_ozet.md` en düşük uyumlu beş maddeyi ve model denetiminin ortalama belge süresini gösterir. Her belgenin süresi `model/<belge>.json` dosyasındaki `iz.sure_saniye` alanındadır. Özette kullanılabilen sürelerin sayısı da yer alır.

Sonuçları kaydetmek için aşağıdaki tabloları doldurun. Madde satırını gerektiği kadar çoğaltın.

| Model kimliği ve sunucu | Belge sayısı | Ort. süre (sn/belge) | Gözlenen tepe bellek (GB) | Bellek basıncı |
| --- | ---: | ---: | ---: | --- |
| … | … | … | … | … |

| Madde | Çift sayısı | Uyum (%) | Model BELIRSIZ (%) | Sınıf | İncelenecek uyuşmazlık |
| --- | ---: | ---: | ---: | --- | --- |
| … | … | … | … | … | … |

Varsayılan sınıflar %95 ve üzerinde **güvenilir**, %80 ile %95 arasında **dikkat**, %80’in altında **güvenilmez**. Bu sınıflar sentetik kümedeki gözlemleri özetler.

## Aşama B · Gerçek belgeler (K-A4)

1. Hocanızın 19 gerçek belgeyi bu Mac’te yerel olarak işleme onayını alın. FileVault açıkken ve ağ bağlantısı kesikken çalışın. Tamamen yerel olarak indirdiğiniz modeli kullanın.
2. PDF’leri yalnızca `veri/gercek/` altına koyun. Kimlik olarak dosya adının uzantısız kısmı kullanılır. `001.pdf` gibi kişisel bilgi içermeyen benzersiz kimlikler kullanın. Aynı klasörde `belge,tarih` başlıklı `yukleme_tarihleri.csv` hazırlayın. Her PDF için gerçek yükleme tarihini `YYYY-AA-GG` biçiminde girin. Bütün çıktılar `veri/gercek/cikti/` altında kalır. Bu klasörleri ve içeriklerini Claude, Codex veya Gemini’ye göstermeyin.
3. Yukarıdaki yerel sunucu ayarlarını aynı Terminal’de yapın. `STAJ_MODEL_URL` için `localhost` yazımını kullanın. Betiği başlatın ve `Hoca onayı alındı (K-A4)` sorusuna yalnızca onay alındıysa `evet` yazın.

   ```bash
   bash scripts/pilot.sh b
   ```

4. Betik her PDF adını ayrı bir `--belge` seçeneğiyle `sablon` komutuna verir ve `veri/gercek/cikti/` altında `uye1.csv` ve `uye2.csv` dosyalarını üretir. Kimlik virgül içeriyorsa yükleme tarihleri CSV’sinde belge alanını çift tırnak içine alın. Her üye kendi CSV’sini diğer üyenin ve sistemin kararlarını görmeden `DOGRU` veya `YANLIS` ile doldurur. İki dosya da hazır olduğunda Terminal’de `evet` yazın. Daha sonra devam etmek için betiği yeniden başlatabilirsiniz. Mevcut iki üye dosyası kullanılır.
5. Betik PDF’leri model kipinde denetler. Son onayınızdan sonra aşağıdaki değerlendirmeyi çalıştırır. `genel.json` ile madde ve karar türü tabloları aynı klasöre yazılır.

   ```bash
   uv run staj-denetim degerlendir --uye1 veri/gercek/cikti/uye1.csv \
     --uye2 veri/gercek/cikti/uye2.csv --sonuclar veri/gercek/cikti/sonuclar.csv \
     --cikti veri/gercek/cikti
   ```

6. İş bitince gerçek PDF’leri, yükleme tarihlerini, üye CSV’lerini ve belge bazlı JSON/CSV çıktılarını silin. Silinen belgeleri Çöp Sepeti’nden de kaldırın. Makale için yalnızca kişisel bilgi içermeyen toplu sonuçları saklayın.

## Sorun giderme

| Belirti | Yapılacak işlem |
| --- | --- |
| Bellek yetmiyor veya bellek basıncı yüksek | Ağır uygulamaları ve diğer modelleri kapatın. 8B modelin 4-bit sürümünü seçtiğinizi kontrol edin. Gerekirse daha küçük bir yerel görsel modelle sentetik pilotu tekrarlayıp kullanılan modeli tabloya yazın. |
| Model adı bulunamıyor veya sunucuya ulaşılamıyor | Seçtiğiniz yerel sunucuyu başlatın, adresi ve bağlantı noktasını kontrol edin. `STAJ_MODEL_ADI` değerini sunucunun gösterdiği kimlikle eşleştirin. |
| Model hatalı ya da bozuk yanıt veriyor | İlgili yerel JSON dosyasındaki `iz.hata` ve `iz.ham_yanitlar` alanlarına bakın. Instruct modelin görsel girdi ve JSON yanıt desteğini kontrol edin. Zaman aşımı varsa `STAJ_ZAMAN_ASIMI` değerini artırıp önce sentetik kümede yeniden deneyin. |
| Dış adres koruması işlemi durduruyor | `STAJ_MODEL_URL` değerini kullandığınız sunucuya göre `http://localhost:11434` veya `http://localhost:1234` yapıp yerel sunucunun çalıştığını doğrulayın. Dış adres izni eklemeyin. |
