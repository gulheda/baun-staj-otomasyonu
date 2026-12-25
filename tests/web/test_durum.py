import pytest
from basvurular.models import Basvuru, Kullanici, OtomatikIslem
from django.core.exceptions import PermissionDenied
from django_fsm import ConcurrentTransition, TransitionNotAllowed, has_transition_perm

Durum = Basvuru.Durum
ON_KONTROL = OtomatikIslem.ON_KONTROL
IS_AKISI = OtomatikIslem.IS_AKISI


def _basvuru(ogrenci: Kullanici, durum: Durum = Durum.TASLAK) -> Basvuru:
    return Basvuru.objects.create(
        ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_1, durum=durum
    )


@pytest.mark.parametrize(
    ("kaynak", "metod", "hedef", "aktor"),
    [
        (Durum.TASLAK, "gonder", Durum.ON_KONTROLDE, "ogrenci"),
        (Durum.ON_KONTROLDE, "on_kontrol_duzeltme", Durum.DUZELTME_BEKLIYOR, ON_KONTROL),
        (Durum.ON_KONTROLDE, "on_kontrol_temiz", Durum.INCELEMEDE, ON_KONTROL),
        (Durum.DUZELTME_BEKLIYOR, "yeniden_gonder", Durum.ON_KONTROLDE, "ogrenci"),
        (Durum.DUZELTME_BEKLIYOR, "incelemeye_al", Durum.INCELEMEDE, "komisyon"),
        (Durum.INCELEMEDE, "duzeltme_iste", Durum.DUZELTME_BEKLIYOR, "komisyon"),
        (Durum.INCELEMEDE, "onayla", Durum.ONAYLANDI, "komisyon"),
        (Durum.ONAYLANDI, "buroya_gonder", Durum.BUROYA_GONDERILDI, "komisyon"),
        (
            Durum.BUROYA_GONDERILDI, "kabul_belgesi_yuklendi", Durum.KABUL_BELGESI_YUKLENDI,
            "ogrenci",
        ),
        (Durum.KABUL_BELGESI_YUKLENDI, "staji_baslat", Durum.STAJDA, IS_AKISI),
        (Durum.STAJDA, "defter_yukle", Durum.DEFTER_YUKLENDI, "ogrenci"),
        (Durum.DEFTER_YUKLENDI, "defter_duzeltme_iste", Durum.DEFTER_DUZELTME, "komisyon"),
        (Durum.DEFTER_DUZELTME, "defteri_yeniden_yukle", Durum.DEFTER_YUKLENDI, "ogrenci"),
        (Durum.DEFTER_YUKLENDI, "defteri_onayla", Durum.SICIL_YUKLENDI, "komisyon"),
        (Durum.SICIL_YUKLENDI, "tamamla", Durum.TAMAMLANDI, "komisyon"),
        (Durum.TAMAMLANDI, "aktar", Durum.AKTARILDI, "komisyon"),
    ],
)
def test_gecerli_gecisler_aktor_ve_gecmisle_kaydedilir(
    ogrenci: Kullanici,
    request: pytest.FixtureRequest,
    kaynak: Durum,
    metod: str,
    hedef: Durum,
    aktor: str | OtomatikIslem,
) -> None:
    yapan = request.getfixturevalue(aktor) if isinstance(aktor, str) else aktor
    basvuru = _basvuru(ogrenci, kaynak)
    if metod == "tamamla":
        basvuru.sicil_fisini_isaretle(yapan)
    gecis = getattr(basvuru, metod)

    assert has_transition_perm(gecis, yapan)
    gecis(yapan)
    basvuru.save(update_fields=["durum"])
    basvuru.refresh_from_db()

    assert basvuru.durum == hedef
    yeni, eski = basvuru.history.all()[:2]
    degisim = yeni.diff_against(eski).changes[0]
    assert (degisim.field, degisim.old, degisim.new) == ("durum", kaynak, hedef)
    gerekce = f"{kaynak} → {hedef}"
    if isinstance(yapan, OtomatikIslem):
        assert yeni.history_user is None
        assert yeni.islem_yapan_eposta == ""
        gerekce += f" ({yapan.value})"
    else:
        assert yeni.history_user == yapan
        assert yeni.islem_yapan_eposta == yapan.email
    assert yeni.history_change_reason == gerekce


@pytest.mark.parametrize(
    ("kaynak", "metod"),
    [
        (Durum.TASLAK, "onayla"),
        (Durum.INCELEMEDE, "buroya_gonder"),
        (Durum.AKTARILDI, "duzeltme_iste"),
        (Durum.DEFTER_DUZELTME, "defteri_onayla"),
        (Durum.SICIL_YUKLENDI, "tamamla"),
    ],
)
def test_gecersiz_gecisler_reddedilir(
    ogrenci: Kullanici, komisyon: Kullanici, kaynak: Durum, metod: str
) -> None:
    basvuru = _basvuru(ogrenci, kaynak)
    with pytest.raises(TransitionNotAllowed):
        getattr(basvuru, metod)(komisyon)
    assert basvuru.durum == kaynak
    assert basvuru.history.count() == 1


@pytest.mark.parametrize(
    ("kaynak", "metod", "aktor"),
    [
        (Durum.TASLAK, "gonder", "baskasi"),
        (Durum.TASLAK, "gonder", "komisyon"),
        (Durum.DUZELTME_BEKLIYOR, "yeniden_gonder", "komisyon"),
        (Durum.STAJDA, "defter_yukle", "baskasi"),
        (Durum.DEFTER_DUZELTME, "defteri_yeniden_yukle", "komisyon"),
        (Durum.INCELEMEDE, "onayla", "ogrenci"),
        (Durum.ON_KONTROLDE, "on_kontrol_temiz", "ogrenci"),
        (Durum.ON_KONTROLDE, "on_kontrol_duzeltme", "komisyon"),
        (Durum.ON_KONTROLDE, "on_kontrol_temiz", IS_AKISI),
        (Durum.BUROYA_GONDERILDI, "kabul_belgesi_yuklendi", "baskasi"),
        (Durum.BUROYA_GONDERILDI, "kabul_belgesi_yuklendi", IS_AKISI),
        (Durum.SICIL_YUKLENDI, "tamamla", "ogrenci"),
        (Durum.TAMAMLANDI, "aktar", "ogrenci"),
    ],
)
def test_gecis_yetkisi_dogrudan_cagrida_da_denetlenir(
    ogrenci: Kullanici,
    request: pytest.FixtureRequest,
    kaynak: Durum,
    metod: str,
    aktor: str | OtomatikIslem,
) -> None:
    if aktor == "baskasi":
        yapan = Kullanici.objects.create_user("baska-ogrenci@ornek.test")
    else:
        yapan = request.getfixturevalue(aktor) if isinstance(aktor, str) else aktor
    basvuru = _basvuru(ogrenci, kaynak)
    if metod == "tamamla":
        basvuru.sicil_fisini_isaretle(request.getfixturevalue("komisyon"))
    gecmis_sayisi = basvuru.history.count()
    gecis = getattr(basvuru, metod)

    assert not has_transition_perm(gecis, yapan)
    with pytest.raises(PermissionDenied):
        gecis(yapan)
    assert basvuru.durum == kaynak
    assert basvuru.history.count() == gecmis_sayisi


def test_eski_durum_uzerine_yazilamaz(ogrenci: Kullanici, komisyon: Kullanici) -> None:
    basvuru = _basvuru(ogrenci, Durum.INCELEMEDE)
    eski_kopya = Basvuru.objects.get(pk=basvuru.pk)
    basvuru.onayla(komisyon)
    basvuru.save()

    eski_kopya.duzeltme_iste(komisyon)
    with pytest.raises(ConcurrentTransition):
        eski_kopya.save()
    eski_kopya.refresh_from_db()
    assert eski_kopya.durum == Durum.ONAYLANDI
    assert eski_kopya.history.count() == 2
    eski_kopya.buroya_gonder(komisyon)
    eski_kopya.save()
    assert eski_kopya.history.count() == 3


@pytest.mark.parametrize("gecis_devirden_once", [False, True])
def test_devredilen_basvuruda_eski_ogrencinin_gecisi_reddedilir(
    ogrenci: Kullanici, gecis_devirden_once: bool
) -> None:
    eski_kopya = _basvuru(ogrenci)
    guncel = Basvuru.objects.get(pk=eski_kopya.pk)
    yeni_ogrenci = Kullanici.objects.create_user("yeni-ogrenci@ornek.test")
    if gecis_devirden_once:
        eski_kopya.gonder(ogrenci)

    guncel.ogrenci = yeni_ogrenci
    guncel.save(update_fields=["ogrenci"])
    gecmis = list(guncel.history.values_list("pk", "durum", "ogrenci_id"))

    with pytest.raises(PermissionDenied):
        if gecis_devirden_once:
            eski_kopya.save()
        else:
            eski_kopya.gonder(ogrenci)

    guncel.refresh_from_db()
    assert guncel.ogrenci == yeni_ogrenci
    assert guncel.durum == Durum.TASLAK
    assert list(guncel.history.values_list("pk", "durum", "ogrenci_id")) == gecmis


def test_durumu_dogrudan_atama_reddedilir(ogrenci: Kullanici) -> None:
    basvuru = _basvuru(ogrenci)
    with pytest.raises(AttributeError):
        basvuru.durum = Durum.ONAYLANDI


def test_gecisler_arasinda_gecmis_kaydi_zorunlu(ogrenci: Kullanici) -> None:
    basvuru = _basvuru(ogrenci)
    basvuru.gonder(ogrenci)
    with pytest.raises(ValueError, match="önce başvuruyu kaydedin"):
        basvuru.on_kontrol_temiz(ON_KONTROL)
    basvuru.save()
    assert basvuru.history.first().history_user == ogrenci

    basvuru.on_kontrol_temiz(ON_KONTROL)
    basvuru.save()
    assert basvuru.history.count() == 3
