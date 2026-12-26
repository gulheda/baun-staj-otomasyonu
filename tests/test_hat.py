import json
from datetime import date
from unittest.mock import Mock

import pytest
from test_pdf_yapisi import _pdf

from staj_denetim import hat
from staj_denetim.alanlar import Ek1Alanlari
from staj_denetim.imza_kase import ImzaKaseOkumasi
from staj_denetim.kurallar.model_maddeleri import EK1A_BASLIK_KUTUSU
from staj_denetim.model_istemcisi import SahteIstemci
from staj_denetim.sentetik import uret
from staj_denetim.sonuc import Karar

_BUGUN = date(2026, 12, 22)
_YUKLEME = date(2026, 7, 10)


@pytest.fixture(scope="module")
def okumalar(tmp_path_factory: pytest.TempPathFactory) -> tuple[Ek1Alanlari, ImzaKaseOkumasi]:
    (yol,) = uret(1, 8, tmp_path_factory.mktemp("hat"))
    etiket = json.loads(yol.with_suffix(".etiket.json").read_bytes())
    return (
        Ek1Alanlari.model_validate(etiket["alanlar"]),
        ImzaKaseOkumasi.model_validate(etiket["imza_kase"]),
    )


def test_iki_pdf_uctan_uca(okumalar: tuple[Ek1Alanlari, ImzaKaseOkumasi]) -> None:
    alan, imza = okumalar
    alan_yaniti = alan.model_dump_json()
    imza_yaniti = imza.model_dump_json()
    istemci = SahteIstemci(
        [
            alan_yaniti,
            imza_yaniti,
            alan.model_copy(update={"telefon": ""}).model_dump_json(),
            imza_yaniti,
        ]
    )
    belgeler = [
        hat.BelgeGirdisi(_pdf(), "dogru", _YUKLEME),
        hat.BelgeGirdisi(_pdf(ogrenci_konumu=(200, 310)), "bozuk", _YUKLEME),
    ]
    dogru, bozuk = hat.toplu_denetle(belgeler, istemci, _BUGUN)

    for belge in (dogru, bozuk):
        assert [s.madde for s in belge.sonuclar] == [*range(23), 25, 26]
        assert belge.iz.sure_saniye > 0
        assert belge.iz.hata is None
    assert dogru.belge_kimligi == "dogru" and bozuk.belge_kimligi == "bozuk"
    assert dogru.ozet()["DOGRU"] == 25
    assert bozuk.ozet()["DOGRU"] == 24 and bozuk.madde(4).karar is Karar.YANLIS
    assert dogru.iz.model_adi == "SahteIstemci"
    assert dogru.iz.ham_yanitlar == {"alanlar": alan_yaniti, "imza_kase": imza_yaniti}


@pytest.mark.parametrize(("telefon", "karar"), [(None, Karar.BELIRSIZ), ("", Karar.YANLIS)])
def test_okunamayan_ve_bos_alan(
    telefon: str | None,
    karar: Karar,
    okumalar: tuple[Ek1Alanlari, ImzaKaseOkumasi],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    alan, imza = okumalar
    islev, adlar = hat._ALAN_MADDELERI[4]
    cagrilar = Mock(wraps=islev)
    monkeypatch.setitem(hat._ALAN_MADDELERI, 4, (cagrilar, adlar))

    alan = alan.model_copy(update={"telefon": telefon, "uyruk": None, "cumartesi": telefon})
    istemci = SahteIstemci([alan.model_dump_json(), imza.model_dump_json()])
    belge = hat.belge_denetle(_pdf(), "001", _YUKLEME, istemci, _BUGUN)
    assert belge.madde(4).karar is karar
    assert belge.madde(3).karar is Karar.DOGRU
    assert belge.madde(13).karar is karar
    if telefon is None:
        cagrilar.assert_not_called()
        assert belge.madde(4).gerekce == "telefon okunamadı."
        assert belge.madde(26).karar is Karar.BELIRSIZ
    else:
        cagrilar.assert_called_once_with(alan.eposta, "")
        assert belge.madde(26).karar is Karar.DOGRU


def test_kosullu_alanlar_ve_sayi_yorumu(okumalar: tuple[Ek1Alanlari, ImzaKaseOkumasi]) -> None:
    alan, imza = okumalar
    alan = alan.model_copy(
        update={
            "calisan_sayisi": "çok",
            "calisan_sayisi_deger": None,
            "yetkili_telefon": "10116",
            "firma_telefonu": None,
            "baslik_kutusu": alan.baslik_kutusu.model_copy(update={"revizyon_no": None}),
        }
    )
    istemci = SahteIstemci([alan.model_dump_json(), imza.model_dump_json()])
    belge = hat.belge_denetle(_pdf(), "001", _YUKLEME, istemci, _BUGUN)
    assert belge.madde(9).karar is Karar.YANLIS
    assert belge.madde(18).karar is Karar.BELIRSIZ
    assert belge.madde(18).gerekce == "firma_telefonu okunamadı."
    assert belge.madde(25).karar is Karar.BELIRSIZ
    assert belge.madde(25).gerekce == "baslik_kutusu.revizyon_no okunamadı."


def test_madde_26_cumartesi_bilgisini_kullanir(
    okumalar: tuple[Ek1Alanlari, ImzaKaseOkumasi],
) -> None:
    alan, imza = okumalar
    alan = alan.model_copy(update={"cumartesi": "Evet"})
    istemci = SahteIstemci([alan.model_dump_json(), imza.model_dump_json()])
    belge = hat.belge_denetle(_pdf(), "001", _YUKLEME, istemci, _BUGUN)
    assert belge.madde(13).kanit["cumartesi_sayilir"] is True
    assert belge.madde(26).karar is Karar.YANLIS
    assert belge.madde(26).kanit["is_gunu_cumartesili"] == 23
    assert belge.madde(26).kanit["is_gunu_cumartesisiz"] == 20


def test_kapsam_disi_belgenin_tum_maddeleri_atlanir(
    okumalar: tuple[Ek1Alanlari, ImzaKaseOkumasi],
) -> None:
    alan, imza = okumalar
    donem_ici = alan.model_copy(
        update={
            "sag_ust_ibare": "EK-1A",
            "baslik_metni": "ZORUNLU STAJ KABUL FORMU (Dönem İçi)",
        }
    )
    istemci = SahteIstemci([donem_ici.model_dump_json(), imza.model_dump_json()])
    belge = hat.belge_denetle(_pdf(), "001", _YUKLEME, istemci, _BUGUN)
    assert belge.ozet()["KAPSAM_DISI"] == 25
    assert {s.gerekce for s in belge.sonuclar if s.madde != 0} == {
        "Belge EK-1 yaz stajı formu değil"
    }


def test_donem_stajinda_ek1a_denetlenir(okumalar: tuple[Ek1Alanlari, ImzaKaseOkumasi]) -> None:
    """W-21: dönem stajında EK-1A beklenir; günler başvurudan gelir, belgeden okunmaz."""
    alan, imza = okumalar
    ek1a = alan.model_copy(
        update={
            "sag_ust_ibare": "EK-1A",
            "baslik_metni": "ZORUNLU STAJ KABUL FORMU (Dönem İçi)",
            "baslik_kutusu": EK1A_BASLIK_KUTUSU,
            "baslangic": "02.11.2026",
            "bitis": "16.12.2026",
            "onay_tarihi": "01.10.2026",
        }
    )
    yanitlar = [ek1a.model_dump_json(), imza.model_dump_json()] * 2 + [
        alan.model_dump_json(),
        imza.model_dump_json(),
    ]
    istemci = SahteIstemci(yanitlar)
    belgeler = [
        hat.BelgeGirdisi(_pdf(), "dogru", date(2026, 10, 5), True, (0, 2, 4)),
        hat.BelgeGirdisi(_pdf(), "iki_gun", date(2026, 10, 5), True, (0, 2)),
        hat.BelgeGirdisi(_pdf(), "yaz_formu", _YUKLEME, True, (0, 2, 4)),
    ]
    dogru, iki_gun, yaz_formu = hat.toplu_denetle(belgeler, istemci, _BUGUN)
    assert dogru.madde(0).karar is Karar.DOGRU
    assert dogru.madde(25).karar is Karar.DOGRU
    assert dogru.madde(26).karar is Karar.DOGRU, dogru.madde(26).gerekce
    assert dogru.madde(26).kanit["staj_gunleri"] == [0, 2, 4]
    assert iki_gun.madde(26).karar is Karar.YANLIS
    assert "en az 3 gün" in iki_gun.madde(26).gerekce
    # Tür uyuşmazlığı: dönem başvurusunda yaz stajı formu uygun değil (kapsam dışı değil).
    assert yaz_formu.madde(0).karar is Karar.YANLIS
    assert yaz_formu.madde(25).karar is Karar.YANLIS
    assert yaz_formu.ozet().get("KAPSAM_DISI", 0) == 0


@pytest.mark.parametrize("gecerli_alanlar", [True, False])
def test_model_yaniti_bozukken_de_en_fazla_iki_cagri(
    gecerli_alanlar: bool, okumalar: tuple[Ek1Alanlari, ImzaKaseOkumasi]
) -> None:
    alan, _ = okumalar
    alan_yaniti = alan.model_dump_json() if gecerli_alanlar else "{"
    istemci = SahteIstemci([alan_yaniti, "bozuk"])
    istemci.tamamla = Mock(wraps=istemci.tamamla)

    belge = hat.belge_denetle(_pdf(), "001", _YUKLEME, istemci, _BUGUN)

    assert istemci.tamamla.call_count == 2
    assert belge.iz.ham_yanitlar == {"alanlar": alan_yaniti, "imza_kase": "bozuk"}
    assert belge.iz.hata and "imza/kaşe" in belge.iz.hata
    if gecerli_alanlar:
        assert belge.ozet()["DOGRU"] == 22
        assert all(belge.madde(m).karar is Karar.BELIRSIZ for m in (19, 20, 22))
    else:
        assert belge.ozet()["BELIRSIZ"] == 25
        assert all(s.gerekce.startswith("alan çıkarımı başarısız:") for s in belge.sonuclar[1:])


@pytest.mark.parametrize(
    ("kase", "imza", "imza_karari"),
    [(True, False, Karar.DOGRU), (None, None, Karar.YANLIS)],
)
def test_yetkili_kutusundaki_pdf_kaniti_oge_bazinda_uygulanir(
    kase: bool | None,
    imza: bool | None,
    imza_karari: Karar,
    okumalar: tuple[Ek1Alanlari, ImzaKaseOkumasi],
) -> None:
    alan, okuma = okumalar
    okuma = okuma.model_copy(
        update={
            "yetkili_kase": okuma.yetkili_kase.model_copy(update={"yapistirilmis_gorunum": kase}),
            "yetkili_imza": okuma.yetkili_imza.model_copy(update={"yapistirilmis_gorunum": imza}),
        }
    )
    istemci = SahteIstemci([alan.model_dump_json(), okuma.model_dump_json()])
    belge = hat.belge_denetle(_pdf(konum=(120, 352)), "001", _YUKLEME, istemci, _BUGUN)
    assert belge.madde(19).karar is Karar.YANLIS
    assert belge.madde(20).karar is imza_karari
    assert belge.madde(22).karar is Karar.DOGRU
    assert belge.madde(19).kanit["yapistirilmamis"]["kaynaklar"]["pdf_yapistirma"] is True


@pytest.mark.parametrize(
    ("konum", "tekrarli_madde"),
    [((120, 352), 19), ((120, 275), 22), ((120, 50), None)],
)
def test_toplu_tekrar_yalniz_ilgili_kutuda_kanit_olur(
    konum: tuple[int, int],
    tekrarli_madde: int | None,
    okumalar: tuple[Ek1Alanlari, ImzaKaseOkumasi],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    alan, okuma = okumalar
    okuma = okuma.model_copy(
        update={
            "yetkili_kase": okuma.yetkili_kase.model_copy(update={"yapistirilmis_gorunum": None}),
        }
    )
    belgeler = [
        hat.BelgeGirdisi(_pdf(konum=konum, ogrenci_konumu=(120, y)), kimlik, _YUKLEME)
        for kimlik, y in (("001", 320), ("002", 325))
    ]
    olaylar = []
    asil_inceleme = hat.pdf_incele

    def izle(pdf: bytes) -> hat.PdfIncelemesi:
        olaylar.append("pdf")
        return asil_inceleme(pdf)

    class IzlenenIstemci(SahteIstemci):
        def tamamla(self, *args, **kwargs) -> str:
            olaylar.append("model")
            return super().tamamla(*args, **kwargs)

    monkeypatch.setattr(hat, "pdf_incele", izle)
    istemci = IzlenenIstemci([alan.model_dump_json(), okuma.model_dump_json()] * 2)
    denetimler = hat.toplu_denetle(belgeler, istemci, _BUGUN)

    assert olaylar == ["pdf", "pdf", "model", "model", "model", "model"]
    for belge in denetimler:
        for madde in (19, 20, 22):
            kanit = belge.madde(madde).kanit["yapistirilmamis"]["kaynaklar"]
            assert kanit["tekrar_var"] is (madde == tekrarli_madde)
        assert belge.madde(20).karar is Karar.DOGRU
        if tekrarli_madde is not None:
            assert belge.madde(tekrarli_madde).karar is Karar.YANLIS


@pytest.mark.parametrize(
    ("kase", "imza", "tekrarli_madde"),
    [(False, False, 19), (True, False, 19), (False, True, 20), (None, None, 19)],
)
def test_yetkili_kutusundaki_tekrar_kaniti_tek_ogeye_uygulanir(
    kase: bool | None,
    imza: bool | None,
    tekrarli_madde: int,
    okumalar: tuple[Ek1Alanlari, ImzaKaseOkumasi],
) -> None:
    alan, okuma = okumalar
    okuma = okuma.model_copy(
        update={
            "yetkili_kase": okuma.yetkili_kase.model_copy(update={"yapistirilmis_gorunum": kase}),
            "yetkili_imza": okuma.yetkili_imza.model_copy(update={"yapistirilmis_gorunum": imza}),
        }
    )
    belgeler = [
        hat.BelgeGirdisi(_pdf(konum=(120, 352)), kimlik, _YUKLEME) for kimlik in ("001", "002")
    ]
    istemci = SahteIstemci([alan.model_dump_json(), okuma.model_dump_json()] * 2)
    for belge in hat.toplu_denetle(belgeler, istemci, _BUGUN):
        for madde, gorunum in ((19, kase), (20, imza)):
            tekrar_var = madde == tekrarli_madde
            pdf_kaniti = gorunum is not False
            sonuc = belge.madde(madde)
            assert sonuc.karar is (Karar.YANLIS if tekrar_var or pdf_kaniti else Karar.DOGRU)
            kaynaklar = sonuc.kanit["yapistirilmamis"]["kaynaklar"]
            assert kaynaklar["tekrar_var"] is tekrar_var
            assert kaynaklar["pdf_yapistirma"] is pdf_kaniti


def test_bozuk_pdf_toplu_denetimi_durdurmaz(okumalar: tuple[Ek1Alanlari, ImzaKaseOkumasi]) -> None:
    alan, imza = okumalar
    istemci = SahteIstemci([alan.model_dump_json(), imza.model_dump_json()])
    bozuk, saglam = hat.toplu_denetle(
        [
            hat.BelgeGirdisi(b"PDF degil", "bozuk", _YUKLEME),
            hat.BelgeGirdisi(_pdf(), "saglam", _YUKLEME),
        ],
        istemci,
        _BUGUN,
    )
    assert bozuk.ozet()["BELIRSIZ"] == 25
    assert bozuk.iz.hata and "PDF incelenemedi" in bozuk.iz.hata
    assert not bozuk.iz.ham_yanitlar
    assert saglam.ozet()["DOGRU"] == 25
