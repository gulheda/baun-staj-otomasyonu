from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from staj_denetim.sonuc import Karar

_MODEL_MADDELERI = (0, 9, 10, 19, 20, 22, 25)


@dataclass(frozen=True)
class Varyant:
    ad: str
    aciklama: str
    bozuk_madde: int | None = None
    alanlar: dict[str, str | int | list[str]] = field(default_factory=dict)
    yabanci_kimlik: bool = False
    kimlik_hanesi_bozuk: bool = False
    ogrenci_sabit_hat: bool = False
    yukleme_kalan_gun: int = 24
    tarihler: tuple[date, date] = (date(2026, 8, 3), date(2026, 8, 28))
    firma_kasesi: Literal["yok", "telefonlu"] = "yok"
    donem_staji: bool = False
    staj_gunleri: tuple[int, ...] | None = None

    def model_kararlari(self) -> dict[int, Karar]:
        return {
            madde: Karar.YANLIS if madde == self.bozuk_madde else Karar.DOGRU
            for madde in _MODEL_MADDELERI
        }


varyantlar = (
    Varyant("dogru", "Yaz stajı formunun bütün maddeleri doğru."),
    Varyant("01_eski_giris", "Öğrenci numarası 2012 girişli.", 1, {"ogrenci_no": "201213709045"}),
    Varyant("01_eksik_hane", "Öğrenci numarası 11 haneli.", 1, {"ogrenci_no": "20231370904"}),
    Varyant("03_uyruk_bos", "Yabancı kimlik numarası geçerli, uyruk boş.", 3, yabanci_kimlik=True),
    Varyant(
        "03_saglama_hatasi", "Kimlik numarasının 10. hanesi bozuk.", 3, kimlik_hanesi_bozuk=True
    ),
    Varyant("04_telefon_bos", "Öğrenci telefonu boş.", 4, {"telefon": ""}),
    Varyant("04_sabit_hat", "Öğrenci telefonu alanında sabit hat var.", 4, ogrenci_sabit_hat=True),
    Varyant("07_kisa_telefon", "Firma telefonu yedi haneli.", 7, {"firma_telefonu": "612 1400"}),
    Varyant(
        "07_telefon_bos",
        "Firma telefonu boş ve firma bölümünde kaşe yok.",
        7,
        {"firma_telefonu": ""},
    ),
    Varyant(
        "07_kase_istisnasi",
        "Firma telefonu boş, firma kaşesinde geçerli telefon var.",
        alanlar={"firma_telefonu": ""},
        firma_kasesi="telefonlu",
    ),
    Varyant(
        "10_alan_bos",
        "Mühendis sayısı yazılmış, alanı belirtilmemiş.",
        10,
        {"muhendis_sayisi_alani": "18", "muhendis_sayisi_deger": 18, "muhendis_alanlari": []},
    ),
    # K-39: başka daldan mühendis artık YANLIS değil (komisyon bakar); "10_makine" yerine.
    Varyant(
        "10_sifir",
        "Mühendis sayısı sıfır.",
        10,
        {
            "muhendis_sayisi_alani": "0 (Bilgisayar)",
            "muhendis_sayisi_deger": 0,
            "muhendis_alanlari": ["Bilgisayar"],
        },
    ),
    Varyant("11_bos", "Yurt dışı stajı alanı boş.", 11, {"yurt_disi": ""}),
    Varyant("11_cizgi", "Yurt dışı stajı alanında uzun çizgi var.", 11, {"yurt_disi": "—"}),
    Varyant("13_bos", "Cumartesi çalışma alanı boş.", 13, {"cumartesi": ""}),
    Varyant("13_cizgi", "Cumartesi çalışma alanında uzun çizgi var.", 13, {"cumartesi": "—"}),
    Varyant("14_bos", "Ücret alanı boş.", 14, {"ucret": ""}),
    Varyant("14_cizgi", "Ücret alanında uzun çizgi var.", 14, {"ucret": "—"}),
    Varyant("19_yapistirma", "Yetkili kutusunda beyaz zeminli yapıştırılmış kaşe var.", 19),
    Varyant("19_tekrar", "Önceki belgedeki yapıştırılmış kaşe aynen kullanılmış.", 19),
    Varyant("22_yesil_imza", "Öğrencinin imzası yeşil zeminli bir görüntü.", 22),
    Varyant("25_revizyon_tarihi", "Revizyon No 00 ve el yazısı biçiminde revizyon tarihi var.", 25),
    Varyant(
        "26_25_is_gunu",
        "Staj 25 iş günü sürüyor.",
        26,
        tarihler=(date(2026, 7, 20), date(2026, 8, 21)),
    ),
    Varyant(
        "26_guz_cakismasi",
        "Staj, güz yarıyılı başladıktan sonra yapılıyor.",
        26,
        tarihler=(date(2026, 9, 21), date(2026, 10, 13)),
    ),
    Varyant(
        "21_gec_yukleme", "Belge başlangıçtan 9 gün önce yüklenmiş.", 21, yukleme_kalan_gun=9
    ),
)

# Dönem stajı (EK-1A) varyantları; pilot yaz setini değiştirmemek için yalnız donem=True ile.
_PZT_CAR_CUM = (0, 2, 4)
donem_varyantlari = (
    Varyant(
        "donem_dogru",
        "Dönem stajı güz yarıyılında, Pzt-Çar-Cum, 20 staj günü; bütün maddeler doğru.",
        tarihler=(date(2026, 11, 2), date(2026, 12, 16)),
        donem_staji=True,
        staj_gunleri=_PZT_CAR_CUM,
    ),
    Varyant(
        "26_donem_yaz_tarihi",
        "Dönem stajı yaz tatilindeki tarihlerle yapılıyor.",
        26,
        donem_staji=True,
        staj_gunleri=(0, 1, 2, 3, 4),
    ),
    Varyant(
        "26_donem_iki_gun",
        "Dönem stajında haftada yalnız 2 gün (Salı, Perşembe) işaretli.",
        26,
        tarihler=(date(2026, 11, 3), date(2027, 1, 7)),
        donem_staji=True,
        staj_gunleri=(1, 3),
    ),
    Varyant(
        "26_donem_sure",
        "Dönem stajı seçili günlerde 20 değil 15 staj günü.",
        26,
        tarihler=(date(2026, 11, 2), date(2026, 12, 4)),
        donem_staji=True,
        staj_gunleri=_PZT_CAR_CUM,
    ),
    Varyant(
        "00_donem_yaz_basligi",
        "Dönem stajı başvurusunda yaz stajı başlığı (EK-1) kullanılmış.",
        0,
        {"sag_ust_ibare": "EK-1", "baslik_metni": "ZORUNLU STAJ KABUL  FORMU (Yaz stajı)"},
        tarihler=(date(2026, 11, 2), date(2026, 12, 16)),
        donem_staji=True,
        staj_gunleri=_PZT_CAR_CUM,
    ),
)
