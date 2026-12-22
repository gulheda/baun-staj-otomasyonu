import json
from unittest.mock import patch

import pytest

from staj_denetim.alanlar import BaslikKutusu, Ek1Alanlari, ek1_json_semasi
from staj_denetim.cikarici import alanlari_cikar
from staj_denetim.kurallar.kase import KaseOkumasi
from staj_denetim.model_istemcisi import SahteIstemci


@pytest.fixture
def gecerli_yanit() -> str:
    veri = dict.fromkeys(Ek1Alanlari.model_fields)
    veri.update(
        telefon="",
        calisan_sayisi="elli",
        calisan_sayisi_deger=50,
        muhendis_sayisi_alani="2 Yazılım",
        muhendis_sayisi_deger=2,
        muhendis_alanlari=["Yazılım"],
        firma_kasesi={"var": True, "metin": "Örnek Firma", "telefonlar": ["444 1 234"]},
        yetkili_kasesi={"var": False, "metin": None},
        baslik_kutusu=dict.fromkeys(BaslikKutusu.model_fields, ""),
    )
    return json.dumps(veri, ensure_ascii=False)


def test_gecerli_yanit_tek_istekte_dogrulanir(gecerli_yanit: str) -> None:
    istemci = SahteIstemci([gecerli_yanit])
    goruntuler = [b"sayfa-1", b"sayfa-2"]
    with patch.object(istemci, "tamamla", wraps=istemci.tamamla) as tamamla:
        sonuc = alanlari_cikar(istemci, goruntuler)

    tamamla.assert_called_once()
    assert tamamla.call_args.kwargs == {"goruntuler": goruntuler, "json_semasi": ek1_json_semasi()}
    istem = tamamla.call_args.args[0]
    assert "# Girdi" in istem and "# Çıktı" in istem
    assert '""' in istem and "null" in istem and "Tahmin etme" in istem
    assert sonuc.ham_yanit == gecerli_yanit
    assert sonuc.ilk_ham_yanit is None and sonuc.hata is None
    assert isinstance(sonuc.alanlar, Ek1Alanlari)
    assert sonuc.alanlar.telefon == "" and sonuc.alanlar.eposta is None
    assert sonuc.alanlar.calisan_sayisi_deger == 50
    assert sonuc.alanlar.muhendis_alanlari == ["Yazılım"]
    assert sonuc.alanlar.firma_kasesi.telefonlar == ["444 1 234"]
    assert sonuc.alanlar.yetkili_kasesi == KaseOkumasi.yok()
    assert sonuc.alanlar.baslik_kutusu.revizyon_tarihi == ""


@pytest.mark.parametrize("bozuk", ["{", "{}", ""])
def test_duzeltmede_ayni_goruntuler_ve_sema_gonderilir(bozuk: str, gecerli_yanit: str) -> None:
    istemci = SahteIstemci([bozuk, gecerli_yanit])
    goruntuler = [b"sayfa-1"]
    with patch.object(istemci, "tamamla", wraps=istemci.tamamla) as tamamla:
        sonuc = alanlari_cikar(istemci, goruntuler)

    ilk, ikinci = tamamla.call_args_list
    assert (
        ilk.kwargs == ikinci.kwargs == {"goruntuler": goruntuler, "json_semasi": ek1_json_semasi()}
    )
    assert "Önceki yanıt" not in ilk.args[0]
    assert "Önceki yanıt" in ikinci.args[0]
    assert sonuc.hata is None
    assert sonuc.alanlar == Ek1Alanlari.model_validate_json(gecerli_yanit)
    assert sonuc.ilk_ham_yanit == bozuk and sonuc.ham_yanit == gecerli_yanit


@pytest.mark.parametrize("ikinci", ["yine bozuk", '{"telefon": 123}'])
def test_iki_gecersiz_yanitta_hata_ve_ham_yanitlar_doner(ikinci: str) -> None:
    istemci = SahteIstemci(["bozuk", ikinci])
    sonuc = alanlari_cikar(istemci, [b"sayfa-1"])

    assert sonuc.alanlar is None
    assert sonuc.hata and ikinci not in sonuc.hata
    assert sonuc.ilk_ham_yanit == "bozuk" and sonuc.ham_yanit == ikinci
