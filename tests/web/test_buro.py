from contextlib import closing
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from random import Random

import pytest
from basvurular.models import (
    Basvuru,
    Belge,
    BelgeErisimKaydi,
    Bildirim,
    Ek1Formu,
    GonderimPaketi,
    Kullanici,
    OtomatikIslem,
    StajBaslatmaKontrolu,
)
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.mail import EmailMessage
from django.core.management import call_command
from django.db import IntegrityError
from django.http import HttpResponse
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from staj_denetim.sentetik.uretici import _kimlik_numarasi

pytestmark = pytest.mark.django_db
Durum = Basvuru.Durum


@pytest.fixture(autouse=True)
def ayarlar(settings, tmp_path: Path) -> None:
    settings.MEDIA_ROOT = tmp_path
    settings.BURO_EPOSTA = ""
    settings.BURO_IZINLI_ALAN_ADI = "balikesir.edu.tr"
    settings.DEFAULT_FROM_EMAIL = "staj@ornek.test"


def _basvuru(
    ogrenci: Kullanici,
    durum: Durum = Durum.ONAYLANDI,
    *,
    ilk: date = date(2026, 8, 3),
    tur: Basvuru.StajTuru = Basvuru.StajTuru.ZORUNLU_1,
) -> Basvuru:
    return Basvuru.objects.create(
        ogrenci=ogrenci, durum=durum, staj_turu=tur,
        baslangic_tarihi=ilk, bitis_tarihi=ilk + timedelta(days=4),
    )


def _ek1_formu(basvuru: Basvuru, **alanlar: str) -> Ek1Formu:
    numara = _kimlik_numarasi(Random(502), yabanci=False, onuncu_hane_bozuk=False)
    alanlar.setdefault("tc_kimlik", numara)
    return Ek1Formu.objects.create(
        basvuru=basvuru, calisan_sayisi=2, muhendis_sayisi=1, **alanlar
    )


def _sec(client: Client, islem: str, *basvurular: Basvuru) -> HttpResponse:
    return client.post(
        reverse("buro_secim"), {"islem": islem, "basvurular": [b.pk for b in basvurular]}
    )


def _indir(client: Client, paket: GonderimPaketi) -> bytes:
    with closing(client.get(reverse("buro_paket_indir", args=[paket.pk]))) as yanit:
        assert yanit.status_code == 200
        assert yanit["Content-Disposition"] == f'attachment; filename="{paket.dosya_adi}"'
        assert "no-store" in yanit["Cache-Control"]
        return b"".join(yanit.streaming_content)


def test_excel_birlesik_ve_indirmeler_kayitli(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    client.force_login(komisyon)
    basvurular, numaralar = [], []
    rastgele = Random(501)
    for sira in range(3):
        basvuru = _basvuru(ogrenci)
        basvurular.append(basvuru)
        kimlik = _kimlik_numarasi(rastgele, yabanci=False, onuncu_hane_bozuk=False)
        numaralar.append(kimlik)
        Ek1Formu.objects.create(
            basvuru=basvuru, ogrenci_no=f"202613000{sira}", ad_soyad="Ayşe Yılmaz",
            tc_kimlik=f"{kimlik} / T.C.", uyruk="T.C.", eposta=ogrenci.email,
            telefon="0532 123 45 67", firma_adi="=1+1", firma_telefonu="0266 123 45 67",
            firma_epostasi="firma@ornek.test", yetkili_ad_soyad="Deniz Yılmaz",
            yetkili_unvan="Bilgisayar Mühendisi", cumartesi="E", ucret="H", yurt_disi="H",
            calisan_sayisi=2, muhendis_sayisi=1,
            baslangic=basvuru.baslangic_tarihi, bitis=basvuru.bitis_tarihi,
        )
    assert _sec(client, "excel", *reversed(basvurular)).status_code == 302
    paket = GonderimPaketi.objects.get()
    assert paket.olusturan == komisyon
    assert paket.durum == GonderimPaketi.Durum.HAZIR
    assert set(paket.basvurular.all()) == set(basvurular)
    assert set(paket.basvurular.values_list("durum", flat=True)) == {Durum.ONAYLANDI}
    indirilen = _indir(client, paket)
    assert indirilen == _indir(client, paket)
    assert list(paket.erisim_kayitlari.values_list("kullanici_id", flat=True)) == [komisyon.pk] * 2

    kitap = load_workbook(BytesIO(indirilen))
    assert len(kitap.sheetnames) == 1
    sayfa = kitap.active
    assert sayfa.freeze_panes == "A2"
    assert all(hucre.font.bold for hucre in sayfa[1])
    assert tuple(hucre.value for hucre in sayfa[1]) == (
        "Sıra", "Öğrenci No", "Ad Soyad", "T.C. Kimlik No", "Uyruk", "E-posta", "Telefon",
        "Staj Türü", "Başlangıç", "Bitiş", "İş Günü", "Firma Adı", "Firma Telefonu",
        "Firma E-postası", "Yetkili Ad Soyad", "Yetkili Unvan", "Cumartesi", "Ücret", "Yurt Dışı",
    )
    satirlar = list(sayfa.values)[1:]
    assert len(satirlar) == 3
    assert [satir[3] for satir in satirlar] == numaralar
    assert satirlar[0] == (
        1, "2026130000", "Ayşe Yılmaz", numaralar[0], "T.C.", ogrenci.email, "0532 123 45 67",
        "Yaz stajı 1", "03.08.2026", "07.08.2026", 5, "=1+1", "0266 123 45 67",
        "firma@ornek.test", "Deniz Yılmaz", "Bilgisayar Mühendisi", "E", "H", "H",
    )
    assert sayfa["L2"].data_type == "s"

    client.force_login(ogrenci)
    assert client.get(reverse("buro_secim")).status_code == 403
    assert _sec(client, "excel", *basvurular).status_code == 403
    assert client.get(reverse("buro_paket_indir", args=[paket.pk])).status_code == 404
    assert paket.erisim_kayitlari.count() == 2


def test_secim_durum_ve_filtreleri_denetler(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings
) -> None:
    client.force_login(komisyon)
    settings.BURO_EPOSTA = "buro@balikesir.edu.tr"
    uygun = _basvuru(ogrenci)
    baska_tarih = _basvuru(ogrenci, ilk=date(2026, 8, 10))
    baska_tur = _basvuru(ogrenci, tur=Basvuru.StajTuru.ZORUNLU_2)
    onaysiz = _basvuru(ogrenci, Durum.INCELEMEDE)
    for basvuru in (uygun, baska_tarih, baska_tur, onaysiz):
        _ek1_formu(basvuru)
    yanit = client.get(
        reverse("buro_secim"), {"staj_turu": uygun.staj_turu, "baslangic_tarihi": "2026-08-03"}
    )
    assert list(yanit.context["basvurular"]) == [uygun]
    assert list(client.get(reverse("buro_secim")).context["basvurular"]) == [
        uygun, baska_tur, baska_tarih,
    ]
    for islem in ("excel", "gonder"):
        assert _sec(client, islem, uygun, onaysiz).status_code == 400
    assert not GonderimPaketi.objects.exists()
    assert not Bildirim.objects.exists()
    uygun.refresh_from_db()
    assert uygun.durum == Durum.ONAYLANDI


@pytest.mark.parametrize("kimlik", [None, "", " \t ", " / T.C."])
def test_ek1_eksikse_secilemez_ve_post_reddedilir(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings, kimlik: str | None,
) -> None:
    client.force_login(komisyon)
    settings.BURO_EPOSTA = "buro@balikesir.edu.tr"
    uygun, eksik = _basvuru(ogrenci), _basvuru(ogrenci)
    _ek1_formu(uygun)
    if kimlik is not None:
        _ek1_formu(eksik, tc_kimlik=kimlik)

    sayfa = client.get(reverse("buro_secim")).content.decode()
    assert f"Başvuru {eksik.pk} · EK-1 formu eksik" in sayfa
    assert f'name="basvurular" value="{eksik.pk}"' not in sayfa
    assert f'name="basvurular" value="{uygun.pk}"' in sayfa
    for islem in ("excel", "gonder"):
        yanit = _sec(client, islem, uygun, eksik)
        assert yanit.status_code == 400
        assert yanit.context["hata"] == "EK-1 formu eksik."
    assert not GonderimPaketi.objects.exists()
    assert not Bildirim.objects.exists()
    assert set(Basvuru.objects.values_list("durum", flat=True)) == {Durum.ONAYLANDI}


def test_excel_metinlerinden_desteklenmeyen_kontrol_karakterleri_temizlenir(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici,
) -> None:
    client.force_login(komisyon)
    basvuru = _basvuru(ogrenci)
    _ek1_formu(basvuru, firma_adi="Ör\x00nek\tFirma\x0b", yetkili_unvan="Mü\x1fhendis")

    assert _sec(client, "excel", basvuru).status_code == 302
    sayfa = load_workbook(BytesIO(_indir(client, GonderimPaketi.objects.get()))).active
    assert sayfa["L2"].value == "Örnek\tFirma"
    assert sayfa["P2"].value == "Mühendis"


@pytest.mark.parametrize(
    "adres", ["buro@sahtebalikesir.edu.tr", "buro@balikesir.edu.tr.ornek.test"]
)
def test_izinsiz_adres_paket_ve_gecis_olusturmaz(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings, adres: str
) -> None:
    client.force_login(komisyon)
    settings.BURO_EPOSTA = adres
    basvuru = _basvuru(ogrenci)
    _ek1_formu(basvuru)
    assert _sec(client, "gonder", basvuru).status_code == 400
    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.ONAYLANDI
    assert not GonderimPaketi.objects.exists()
    assert not Bildirim.objects.exists()


def test_buro_adresi_bosken_once_indir_sonra_elle_isaretle(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    client.force_login(komisyon)
    basvuru = _basvuru(ogrenci)
    _ek1_formu(basvuru)
    yanit = client.get(reverse("buro_secim"))
    assert b'value="gonder" disabled' in yanit.content
    assert "Büro adresi ayarlanmamış".encode() in yanit.content
    assert _sec(client, "gonder", basvuru).status_code == 400
    assert _sec(client, "excel", basvuru).status_code == 302
    paket = GonderimPaketi.objects.get()
    url = reverse("buro_elle_isaretle", args=[paket.pk])
    assert client.head(reverse("buro_paket_indir", args=[paket.pk])).status_code == 200
    assert client.post(url).status_code == 400
    _indir(client, paket)
    assert client.post(url).status_code == 302
    assert client.post(url).status_code == 409
    paket.refresh_from_db()
    basvuru.refresh_from_db()
    assert paket.durum == GonderimPaketi.Durum.ELLE_GONDERILDI
    assert basvuru.durum == Durum.BUROYA_GONDERILDI
    assert basvuru.history.first().history_user == komisyon
    assert Bildirim.objects.get().alici_eposta == ogrenci.email


def test_buro_epostasi_ve_ogrenci_bildirimleri(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings,
    mailoutbox: list[EmailMessage],
) -> None:
    client.force_login(komisyon)
    settings.BURO_EPOSTA = "buro@BALIKESIR.EDU.TR"
    basvurular = [_basvuru(ogrenci) for _ in range(3)]
    for basvuru in basvurular:
        _ek1_formu(basvuru)
    assert _sec(client, "gonder", *basvurular).status_code == 302
    assert not mailoutbox
    paket = GonderimPaketi.objects.get()
    assert paket.durum == GonderimPaketi.Durum.KUYRUGA_ALINDI
    assert paket.alici_eposta == settings.BURO_EPOSTA
    assert paket.bildirim.ek_dosya.name == paket.dosya.name
    assert paket.bildirim.durum == Bildirim.Durum.BEKLIYOR
    assert set(paket.basvurular.values_list("durum", flat=True)) == {Durum.BUROYA_GONDERILDI}
    assert _sec(client, "gonder", *basvurular).status_code == 400

    call_command("denetim_iscisi", "--bir-kez")
    assert len(mailoutbox) == 4
    buro_epostasi, *ogrenci_epostalari = mailoutbox
    assert buro_epostasi.to == [settings.BURO_EPOSTA]
    (ek,) = buro_epostasi.attachments
    assert ek.filename == paket.dosya_adi
    with paket.dosya.open("rb") as dosya:
        assert ek.content == dosya.read()
    assert ek.mimetype.endswith("spreadsheetml.sheet")
    assert all(e.to == [ogrenci.email] and not e.attachments for e in ogrenci_epostalari)
    bildirim = Bildirim.objects.get(paket=paket)
    assert bildirim.durum == Bildirim.Durum.GONDERILDI


def test_kuyrukta_iken_izin_degisirse_excel_gonderilmez(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings,
    mailoutbox: list[EmailMessage],
) -> None:
    client.force_login(komisyon)
    settings.BURO_EPOSTA = "buro@balikesir.edu.tr"
    basvuru = _basvuru(ogrenci)
    _ek1_formu(basvuru)
    assert _sec(client, "gonder", basvuru).status_code == 302
    settings.BURO_IZINLI_ALAN_ADI = "ornek.test"
    call_command("denetim_iscisi", "--bir-kez")
    assert Bildirim.objects.get(paket__isnull=False).durum == Bildirim.Durum.HATA
    assert [eposta.to for eposta in mailoutbox] == [[ogrenci.email]]


def _admin_yeniden_kuyruga_al(client: Client, bildirim: Bildirim) -> HttpResponse:
    client.force_login(Kullanici.objects.create_superuser("yonetici@ornek.test"))
    return client.post(
        reverse("admin:basvurular_bildirim_changelist"),
        {"action": "yeniden_kuyruga_al", "_selected_action": [bildirim.pk]},
        follow=True,
    )


def test_admin_buro_bildirimini_guncel_adrese_yeniden_kuyruklar(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings,
    mailoutbox: list[EmailMessage],
) -> None:
    client.force_login(komisyon)
    settings.BURO_EPOSTA = "eski-buro@balikesir.edu.tr"
    basvuru = _basvuru(ogrenci)
    _ek1_formu(basvuru)
    assert _sec(client, "gonder", basvuru).status_code == 302
    paket = GonderimPaketi.objects.get()
    bildirim = paket.bildirim

    yeni_adres = "yeni-buro@balikesir.edu.tr"
    settings.BURO_EPOSTA = yeni_adres
    call_command("denetim_iscisi", "--bir-kez")
    bildirim.refresh_from_db()
    assert bildirim.durum == Bildirim.Durum.HATA
    assert [eposta.to for eposta in mailoutbox] == [[ogrenci.email]]

    yanit = _admin_yeniden_kuyruga_al(client, bildirim)
    assert "1 bildirim yeniden kuyruğa alındı." in yanit.content.decode()
    bildirim.refresh_from_db()
    paket.refresh_from_db()
    assert paket.alici_eposta == bildirim.alici_eposta == yeni_adres
    assert bildirim.durum == Bildirim.Durum.BEKLIYOR
    assert bildirim.deneme_sayisi == 0 and not bildirim.hata_metni

    call_command("denetim_iscisi", "--bir-kez")
    bildirim.refresh_from_db()
    assert bildirim.durum == Bildirim.Durum.GONDERILDI
    assert [eposta.to for eposta in mailoutbox] == [[ogrenci.email], [yeni_adres]]
    (ek,) = mailoutbox[-1].attachments
    assert ek.filename == paket.dosya_adi


@pytest.mark.parametrize(
    ("adres", "hata"),
    [
        ("", "Büro e-posta adresi ayarlanmamış"),
        ("buro@ornek.test", "Büro e-posta adresi izin verilen üniversite alan adında olmalıdır"),
    ],
)
def test_admin_bos_veya_izinsiz_adrese_buro_bildirimini_yeniden_kuyruklamaz(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings, adres: str, hata: str,
    mailoutbox: list[EmailMessage],
) -> None:
    client.force_login(komisyon)
    eski_adres = "eski-buro@balikesir.edu.tr"
    settings.BURO_EPOSTA = eski_adres
    basvuru = _basvuru(ogrenci)
    _ek1_formu(basvuru)
    assert _sec(client, "gonder", basvuru).status_code == 302
    paket = GonderimPaketi.objects.get()
    bildirim = paket.bildirim

    settings.BURO_EPOSTA = adres
    call_command("denetim_iscisi", "--bir-kez")
    bildirim.refresh_from_db()
    assert bildirim.durum == Bildirim.Durum.HATA
    deneme_sayisi, hata_metni = bildirim.deneme_sayisi, bildirim.hata_metni

    yanit = _admin_yeniden_kuyruga_al(client, bildirim)
    assert hata in yanit.content.decode()
    bildirim.refresh_from_db()
    paket.refresh_from_db()
    assert bildirim.durum == Bildirim.Durum.HATA
    assert (bildirim.deneme_sayisi, bildirim.hata_metni) == (deneme_sayisi, hata_metni)
    assert paket.alici_eposta == bildirim.alici_eposta == eski_adres
    assert [eposta.to for eposta in mailoutbox] == [[ogrenci.email]]


def test_gecis_hatasi_tum_paketi_ve_dosyayi_geri_alir(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.force_login(komisyon)
    settings.BURO_EPOSTA = "buro@balikesir.edu.tr"
    ilk, ikinci = _basvuru(ogrenci), _basvuru(ogrenci)
    _ek1_formu(ilk)
    _ek1_formu(ikinci)
    asil_kaydet = Basvuru.save

    def kaydet(basvuru: Basvuru, **kwargs: object) -> None:
        if basvuru.pk == ikinci.pk and basvuru.durum == Durum.BUROYA_GONDERILDI:
            raise IntegrityError("İkinci geçiş başarısız")
        asil_kaydet(basvuru, **kwargs)

    monkeypatch.setattr(Basvuru, "save", kaydet)
    with pytest.raises(IntegrityError, match="İkinci geçiş başarısız"):
        _sec(client, "gonder", ilk, ikinci)
    assert not GonderimPaketi.objects.exists()
    assert not Bildirim.objects.exists()
    assert not list(tmp_path.rglob("*.xlsx"))
    assert set(Basvuru.objects.values_list("durum", flat=True)) == {Durum.ONAYLANDI}
    assert ilk.history.count() == ikinci.history.count() == 1


def test_kabul_belgesi_yalniz_basvuru_sahibi_ve_dogru_durumda_yukler(
    client: Client, ogrenci: Kullanici
) -> None:
    basvuru = _basvuru(ogrenci, Durum.BUROYA_GONDERILDI)
    # Başlangıç ileride: yükleme stajı hemen başlatmaz (K2 ayrı testte).
    Basvuru.objects.filter(pk=basvuru.pk).update(
        baslangic_tarihi=timezone.localdate() + timedelta(days=30)
    )
    ayrinti = reverse("basvuru_ayrinti", args=[basvuru.pk])
    url = reverse("belge_yukle", args=[basvuru.pk])

    def yukle(ad: str, veri: bytes) -> HttpResponse:
        return client.post(url, {
            "tur": Belge.Tur.KABUL_BELGESI, "dosya": SimpleUploadedFile(ad, veri),
        })

    baska = Kullanici.objects.create_user("baska-ogrenci@ornek.test")
    client.force_login(baska)
    assert yukle("kabul.pdf", b"%PDF-1.4").status_code == 404
    client.force_login(ogrenci)
    assert "Kabul belgesini yükle".encode() in client.get(ayrinti).content
    assert yukle("kabul.pdf", b"PDF degil").status_code == 400
    assert yukle("kabul.docx", b"%PDF-1.4").status_code == 400
    assert yukle("kabul.pdf", b"%PDF-" + bytes(10 * 1024 * 1024)).status_code == 400
    assert not basvuru.belgeler.exists()
    assert yukle("kabul.pdf", b"%PDF-1.4").status_code == 302
    assert yukle("yeni.pdf", b"%PDF-1.4").status_code == 403
    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.KABUL_BELGESI_YUKLENDI
    assert basvuru.history.first().history_user == ogrenci
    belge = basvuru.belgeler.get(tur=Belge.Tur.KABUL_BELGESI)
    assert belge.yukleyen == ogrenci and belge.etkin
    with closing(client.get(reverse("belge_indir", args=[belge.pk]))) as yanit:
        assert b"".join(yanit.streaming_content) == b"%PDF-1.4"
    assert BelgeErisimKaydi.objects.filter(belge=belge, kullanici=ogrenci).exists()


def test_staj_baslat_komutu_baslangic_tarihine_bakar(ogrenci: Kullanici) -> None:
    bugun = timezone.localdate()
    durum = Durum.KABUL_BELGESI_YUKLENDI
    bugunku = _basvuru(ogrenci, durum, ilk=bugun)
    gecmis = _basvuru(ogrenci, durum, ilk=bugun - timedelta(days=2))
    gelecek = _basvuru(ogrenci, durum, ilk=bugun + timedelta(days=2))
    belgesiz = _basvuru(ogrenci, Durum.BUROYA_GONDERILDI, ilk=bugun)

    call_command("staj_baslat_kontrol")
    call_command("staj_baslat_kontrol")
    for basvuru in (bugunku, gecmis):
        basvuru.refresh_from_db()
        assert basvuru.durum == Durum.STAJDA
        assert basvuru.history.count() == 2
        gecis = basvuru.history.first()
        assert gecis.history_user is None
        assert OtomatikIslem.IS_AKISI.value in gecis.history_change_reason
    gelecek.refresh_from_db()
    belgesiz.refresh_from_db()
    assert gelecek.durum == durum
    assert belgesiz.durum == Durum.BUROYA_GONDERILDI


def test_isci_gunluk_kontrolu_yeniden_baslatinca_da_tekrarlamaz(
    ogrenci: Kullanici, monkeypatch: pytest.MonkeyPatch
) -> None:
    simdi = timezone.now()
    bugun = timezone.localdate(simdi)
    durum = Durum.KABUL_BELGESI_YUKLENDI
    ilk = _basvuru(ogrenci, durum, ilk=bugun)
    call_command("denetim_iscisi", "--bir-kez")
    ilk.refresh_from_db()
    assert ilk.durum == Durum.STAJDA
    ilk_calisma = StajBaslatmaKontrolu.objects.get().son_calisma
    gec_kabul = _basvuru(ogrenci, durum, ilk=bugun)
    call_command("denetim_iscisi", "--bir-kez")
    gec_kabul.refresh_from_db()
    assert gec_kabul.durum == durum
    assert StajBaslatmaKontrolu.objects.get().son_calisma == ilk_calisma

    yarin = simdi + timedelta(days=1)
    monkeypatch.setattr(timezone, "now", lambda: yarin)
    call_command("denetim_iscisi", "--bir-kez")
    gec_kabul.refresh_from_db()
    assert gec_kabul.durum == Durum.STAJDA
    assert StajBaslatmaKontrolu.objects.get().son_calisma == yarin
