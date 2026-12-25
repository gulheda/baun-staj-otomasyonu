from contextlib import closing
from datetime import date
from html import unescape
from io import BytesIO
from pathlib import Path
from random import Random

import pytest
from basvurular.bildirimler import bekleyen_bildirimi_gonder
from basvurular.models import (
    Basvuru,
    Belge,
    BelgeErisimKaydi,
    DefterSayfaNotu,
    DenetimIsi,
    Ek1Formu,
    GonderimPaketi,
    Kullanici,
)
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.mail import EmailMessage
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from staj_denetim.sentetik.uretici import _kimlik_numarasi

pytestmark = pytest.mark.django_db
Durum = Basvuru.Durum


@pytest.fixture(autouse=True)
def medya_dizini(settings, tmp_path: Path) -> None:
    settings.MEDIA_ROOT = tmp_path


def _basvuru(ogrenci: Kullanici, durum: Durum = Durum.STAJDA) -> Basvuru:
    return Basvuru.objects.create(
        ogrenci=ogrenci, durum=durum, staj_turu=Basvuru.StajTuru.ZORUNLU_1,
        baslangic_tarihi=date(2026, 8, 3), bitis_tarihi=date(2026, 8, 8), firma_adi="Örnek Firma",
    )


def _pdf(sayfa_sayisi: int) -> bytes:
    cikti = BytesIO()
    belge = Canvas(cikti)
    for no in range(1, sayfa_sayisi + 1):
        belge.setPageSize((500, 300) if no == 2 else (300, 500))
        belge.drawString(20, 20, f"Sentetik defter sayfası {no}")
        belge.showPage()
    belge.save()
    return cikti.getvalue()


def _yukle(client: Client, basvuru: Basvuru, sayfa_sayisi: int = 3) -> Belge:
    yanit = client.post(reverse("belge_yukle", args=[basvuru.pk]), {
        "tur": Belge.Tur.DEFTER,
        "dosya": SimpleUploadedFile(f"defter-{sayfa_sayisi}.pdf", _pdf(sayfa_sayisi)),
    })
    assert yanit.status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.DEFTER_YUKLENDI
    return basvuru.belgeler.get(tur=Belge.Tur.DEFTER, etkin=True)


def test_defter_yukleme_sahibe_acik(client: Client, ogrenci: Kullanici) -> None:
    basvuru = _basvuru(ogrenci)
    client.force_login(Kullanici.objects.create_user("baska-ogrenci@ornek.test"))
    yanit = client.post(reverse("belge_yukle", args=[basvuru.pk]), {
        "tur": Belge.Tur.DEFTER, "dosya": SimpleUploadedFile("defter.pdf", _pdf(3)),
    })
    assert yanit.status_code == 404
    assert not basvuru.belgeler.exists()

    client.force_login(ogrenci)
    assert "Defteri yükle" in client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).text
    belge = _yukle(client, basvuru)
    assert belge.yukleyen == ogrenci
    assert not DenetimIsi.objects.exists()
    assert client.get(f"/medya/{belge.dosya.name}").status_code == 404
    assert client.post(reverse("belge_yukle", args=[basvuru.pk]), {
        "tur": Belge.Tur.DEFTER, "dosya": SimpleUploadedFile("baska.pdf", _pdf(3)),
    }).status_code == 403


@pytest.mark.parametrize(("dosya_adi", "icerik", "mesaj"), [
    ("defter.docx", b"PK", "uzantılı dosya yükleyin"),
    ("defter.pdf", b"metin", "biçimiyle uyuşmuyor"),
    ("defter.pdf", b"%PDF-1.4\n", "PDF'i açılamadı"),
    ("defter.pdf", _pdf(0), "PDF'i açılamadı"),
    ("defter.pdf", b"%PDF-" + b" " * (10 * 1024 * 1024), "10 MB olabilir"),
    ("defter.pdf", _pdf(201), "en fazla 200 sayfa olabilir"),
])
def test_defter_yukleme_pdf_kontrolleri(
    client: Client, ogrenci: Kullanici, dosya_adi: str, icerik: bytes, mesaj: str
) -> None:
    basvuru = _basvuru(ogrenci)
    client.force_login(ogrenci)
    yanit = client.post(reverse("belge_yukle", args=[basvuru.pk]), {
        "tur": Belge.Tur.DEFTER, "dosya": SimpleUploadedFile(dosya_adi, icerik),
    })
    assert yanit.status_code == 400
    assert mesaj in unescape(yanit.text)
    assert not basvuru.belgeler.exists()
    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.STAJDA


def test_defter_sayfa_siniri_ayarlanabilir(client: Client, ogrenci: Kullanici, settings) -> None:
    settings.DEFTER_AZAMI_SAYFA = 2
    basvuru = _basvuru(ogrenci)
    client.force_login(ogrenci)
    yanit = client.post(reverse("belge_yukle", args=[basvuru.pk]), {
        "tur": Belge.Tur.DEFTER, "dosya": SimpleUploadedFile("defter.pdf", _pdf(3)),
    })
    assert yanit.status_code == 400
    assert "en fazla 2 sayfa olabilir" in yanit.text
    assert not basvuru.belgeler.exists()


def test_200_sayfalik_defterin_tum_inceleme_alanlari_gonderilebilir(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    basvuru = _basvuru(ogrenci)
    client.force_login(ogrenci)
    belge = _yukle(client, basvuru, 200)
    inceleme = reverse("defter_incele", args=[basvuru.pk])
    hoca = Client(enforce_csrf_checks=True)
    hoca.force_login(komisyon)
    sayfa = hoca.get(inceleme)
    assert sayfa.status_code == 200
    assert list(sayfa.context["form"].fields)[-1] == "not_200"

    sayfalar = list(range(1, 201))
    yanit = hoca.post(inceleme, {
        "csrfmiddlewaretoken": hoca.cookies["csrftoken"].value,
        "islem": "duzeltme_iste",
        "belge": belge.pk,
        "sayfalar": sayfalar,
        **{f"not_{no}": f"Sentetik not {no}" for no in sayfalar},
    })
    assert yanit.status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.DEFTER_DUZELTME
    assert belge.sayfa_notlari.count() == 200
    assert belge.sayfa_notlari.get(sayfa_no=200).not_metni == "Sentetik not 200"


def test_defter_duzeltme_notu_eposta_ve_yeni_surum(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, mailoutbox: list[EmailMessage]
) -> None:
    basvuru = _basvuru(ogrenci)
    client.force_login(ogrenci)
    ilk_defter = _yukle(client, basvuru)
    inceleme = reverse("defter_incele", args=[basvuru.pk])
    ayrinti = reverse("basvuru_ayrinti", args=[basvuru.pk])
    client.force_login(komisyon)
    sayfa_adresleri = [reverse("defter_sayfa", args=[ilk_defter.pk, no]) for no in (1, 2, 3)]
    assert all(adres in client.get(inceleme).text for adres in sayfa_adresleri)
    post = {"islem": "duzeltme_iste", "belge": ilk_defter.pk}
    assert client.post(inceleme, post).status_code == 400
    assert client.post(inceleme, post | {"sayfalar": [2, 4]}).status_code == 400
    assert not DefterSayfaNotu.objects.exists()
    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.DEFTER_YUKLENDI

    kimlik = _kimlik_numarasi(Random(806), yabanci=False, onuncu_hane_bozuk=False)
    telefon = "0532 123 45 67"
    not_metni = f"Taramayı yenileyin. {kimlik} {telefon}"
    assert client.post(inceleme, post | {"sayfalar": [2], "not_2": not_metni}).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.DEFTER_DUZELTME
    not_kaydi = DefterSayfaNotu.objects.get()
    assert not_kaydi.basvuru == basvuru and not_kaydi.belge == ilk_defter
    assert (not_kaydi.sayfa_no, not_kaydi.not_metni) == (2, not_metni)
    assert not_kaydi.yazan == komisyon and not_kaydi.olusturma is not None
    assert client.post(inceleme, post | {"islem": "onayla"}).status_code == 409
    assert bekleyen_bildirimi_gonder()
    (eposta,) = mailoutbox
    assert "Sayfa 2: Taramayı yenileyin." in eposta.body
    assert kimlik not in eposta.body and telefon not in eposta.body
    assert not eposta.attachments

    client.force_login(ogrenci)
    ogrenci_sayfasi = client.get(ayrinti).text
    assert sayfa_adresleri[1] in ogrenci_sayfasi and not_metni in ogrenci_sayfasi
    son_defter = _yukle(client, basvuru, 2)
    ilk_defter.refresh_from_db()
    assert not ilk_defter.etkin and ilk_defter.dosya.storage.exists(ilk_defter.dosya.name)
    assert basvuru.belgeler.count() == 2

    client.force_login(komisyon)
    hoca_sayfasi = client.get(inceleme).text
    assert son_defter.ozgun_ad in hoca_sayfasi and ilk_defter.ozgun_ad not in hoca_sayfasi
    assert reverse("defter_sayfa", args=[son_defter.pk, 2]) in hoca_sayfasi
    assert client.post(inceleme, post | {"islem": "onayla"}).status_code == 409
    assert client.post(inceleme, {
        "islem": "duzeltme_iste", "belge": son_defter.pk, "sayfalar": [1], "not_1": "Yeni not",
    }).status_code == 302
    client.force_login(ogrenci)
    son_notlar = client.get(ayrinti).text
    assert "Yeni not" in son_notlar and "Taramayı yenileyin." not in son_notlar
    assert DefterSayfaNotu.objects.count() == 2


def test_defter_epostasi_bolunmus_numaralari_maskeler(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, mailoutbox: list[EmailMessage]
) -> None:
    basvuru = _basvuru(ogrenci)
    client.force_login(ogrenci)
    belge = _yukle(client, basvuru)
    client.force_login(komisyon)
    ilk_not = "Kimlik:\t\t1234\n5678901\n\nKontrol   edin."
    ikinci_not = "Kimlik: 1234-567.8901, telefon: 0532.123-45\n\t67."
    yanit = client.post(reverse("defter_incele", args=[basvuru.pk]), {
        "islem": "duzeltme_iste", "belge": belge.pk,
        "sayfalar": [1, 2], "not_1": ilk_not, "not_2": ikinci_not,
    })
    assert yanit.status_code == 302
    assert belge.sayfa_notlari.get(sayfa_no=1).not_metni == ilk_not
    assert belge.sayfa_notlari.get(sayfa_no=2).not_metni == ikinci_not
    assert bekleyen_bildirimi_gonder()
    (eposta,) = mailoutbox
    assert "Sayfa 1: Kimlik: [numara gizlendi] Kontrol edin." in eposta.body
    assert "Sayfa 2: Kimlik: [numara gizlendi], telefon: [numara gizlendi]." in eposta.body
    assert all(parca not in eposta.body for parca in ("1234", "5678901", "0532"))


def test_defter_sayfa_resmi_yetki_ve_erisim_kaydi(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    basvuru = _basvuru(ogrenci)
    client.force_login(ogrenci)
    belge = _yukle(client, basvuru)
    adres = reverse("defter_sayfa", args=[belge.pk, 2])
    for kullanici in (ogrenci, komisyon):
        client.force_login(kullanici)
        yanit = client.get(adres)
        assert yanit.status_code == 200 and yanit["Content-Type"] == "image/png"
        assert "no-store" in yanit["Cache-Control"]
        with Image.open(BytesIO(yanit.content)) as resim:
            assert resim.width > resim.height
        assert BelgeErisimKaydi.objects.filter(belge=belge, kullanici=kullanici).count() == 1
    assert client.get(reverse("defter_sayfa", args=[belge.pk, 4])).status_code == 404
    client.force_login(Kullanici.objects.create_user("diger@ornek.test"))
    assert client.get(adres).status_code == 404
    client.logout()
    assert client.get(adres).status_code == 404
    assert BelgeErisimKaydi.objects.count() == 2


def test_sicil_isareti_ve_tamamlama(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    basvuru = _basvuru(ogrenci)
    client.force_login(ogrenci)
    belge = _yukle(client, basvuru)
    inceleme = reverse("defter_incele", args=[basvuru.pk])
    client.force_login(komisyon)
    assert client.post(inceleme, {"islem": "sicil_isaretle"}).status_code == 409
    assert client.post(inceleme, {"islem": "onayla", "belge": belge.pk}).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.SICIL_YUKLENDI
    sayfa = client.get(inceleme).text
    assert "Defter onaylandı, sicil fişi bekleniyor" in sayfa
    assert "Sicil fişi kâğıt olarak geldi" in sayfa and "Stajı tamamla" not in sayfa
    assert 'type="file"' not in sayfa
    assert client.post(inceleme, {"islem": "tamamla"}).status_code == 409

    assert client.post(inceleme, {"islem": "sicil_isaretle"}).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.SICIL_YUKLENDI
    assert basvuru.sicil_fisi_geldi_tarihi is not None
    assert basvuru.sicil_fisini_isaretleyen == komisyon
    gecmis = basvuru.history.first()
    assert gecmis.history_user == komisyon and gecmis.sicil_fisini_isaretleyen == komisyon
    assert gecmis.sicil_fisi_geldi_tarihi == basvuru.sicil_fisi_geldi_tarihi
    assert client.post(inceleme, {"islem": "sicil_isaretle"}).status_code == 302
    assert basvuru.history.first().pk == gecmis.pk
    assert "Stajı tamamla" in client.get(inceleme).text
    assert client.post(inceleme, {"islem": "tamamla"}).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.TAMAMLANDI

    client.force_login(ogrenci)
    taslak = _basvuru(ogrenci, Durum.TASLAK)
    assert client.post(reverse("belge_yukle", args=[taslak.pk]), {
        "tur": "SICIL_FISI", "dosya": SimpleUploadedFile("sicil.pdf", _pdf(1)),
    }).status_code == 400
    assert Belge.objects.count() == 1


def test_aktar_excel_ve_toplu_isaretleme(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings
) -> None:
    settings.BURO_EPOSTA = ""
    adres = reverse("aktar_secim")
    ilk, ikinci = [_basvuru(ogrenci, Durum.SICIL_YUKLENDI) for _ in range(2)]
    for basvuru in ilk, ikinci:
        basvuru.sicil_fisini_isaretle(komisyon)
        basvuru.tamamla(komisyon)
        basvuru.save(update_fields=["durum"])
    kimlik = _kimlik_numarasi(Random(807), yabanci=False, onuncu_hane_bozuk=False)
    Ek1Formu.objects.create(
        basvuru=ilk, ogrenci_no="000123", ad_soyad="Ayşe Yılmaz", tc_kimlik=kimlik,
        calisan_sayisi=3, muhendis_sayisi=2, firma_adi="=1+1", cumartesi="E",
    )
    uygun_olmayan = _basvuru(ogrenci)
    secilenler = [ilk.pk, ikinci.pk]
    client.force_login(komisyon)
    assert [b.pk for b in client.get(adres).context["basvurular"]] == secilenler
    for islem in ("excel", "aktar"):
        assert client.post(adres, {
            "islem": islem, "basvurular": [*secilenler, uygun_olmayan.pk],
        }).status_code == 400
    assert Basvuru.objects.filter(durum=Durum.TAMAMLANDI).count() == 2
    assert not GonderimPaketi.objects.exists()

    assert client.post(adres, {"islem": "excel", "basvurular": secilenler}).status_code == 302
    paket = GonderimPaketi.objects.get(tur=GonderimPaketi.Tur.AKTARIM)
    assert set(paket.basvurular.values_list("pk", flat=True)) == set(secilenler)
    indirme_adresi = reverse("aktar_paket_indir", args=[paket.pk])
    paket_islemi = {"islem": "aktar", "paket": paket.pk}
    sayfa = client.get(adres).text
    assert indirme_adresi in sayfa
    assert "Aktarıldı olarak işaretle" not in sayfa
    with closing(client.head(indirme_adresi)) as yanit:
        assert yanit.status_code == 200
    assert not paket.erisim_kayitlari.exists()
    assert client.post(adres, paket_islemi).status_code == 400
    assert Basvuru.objects.filter(pk__in=secilenler, durum=Durum.TAMAMLANDI).count() == 2
    with closing(client.get(indirme_adresi)) as yanit:
        assert yanit.status_code == 200
        kitap = load_workbook(BytesIO(b"".join(yanit.streaming_content)))
    sayfa = kitap.active
    basliklar, ilk_satir, ikinci_satir = list(sayfa.values)
    assert basliklar == (
        "Sıra", "Öğrenci No", "Ad Soyad", "Staj Türü", "Başlangıç", "Bitiş", "İş Günü",
        "Firma Adı", "Tamamlanma Tarihi",
    )
    tamamlanma = timezone.localdate(ilk.history.first().history_date).strftime("%d.%m.%Y")
    assert ilk_satir == (
        1, "000123", "Ayşe Yılmaz", "Zorunlu staj 1", "03.08.2026", "08.08.2026", 5,
        "=1+1", tamamlanma,
    )
    assert sayfa["H2"].data_type == "s" and kimlik not in ilk_satir
    assert ikinci_satir[7] == "Örnek Firma"
    kitap.close()
    assert paket.erisim_kayitlari.get().kullanici == komisyon
    assert indirme_adresi not in client.get(reverse("buro_secim")).text
    assert client.get(reverse("buro_paket_indir", args=[paket.pk])).status_code == 404
    assert client.post(reverse("buro_elle_isaretle", args=[paket.pk])).status_code == 404

    assert "Aktarıldı olarak işaretle" in client.get(adres).text
    assert client.post(adres, {"islem": "aktar", "basvurular": secilenler}).status_code == 400
    assert client.post(adres, paket_islemi).status_code == 302
    assert Basvuru.objects.filter(pk__in=secilenler, durum=Durum.AKTARILDI).count() == 2
    assert not client.get(adres).context["basvurular"]
    assert "Aktarıldı olarak işaretle" not in client.get(adres).text
    assert client.post(adres, paket_islemi).status_code == 409
    assert client.post(adres, {"islem": "excel", "basvurular": secilenler}).status_code == 400
    client.force_login(ogrenci)
    assert client.get(indirme_adresi).status_code == 404


def test_aktarimda_paket_disindakiler_ve_indirilmemis_paket_reddedilir(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    ilk, ikinci, disarida = [_basvuru(ogrenci, Durum.TAMAMLANDI) for _ in range(3)]
    client.force_login(komisyon)
    adres = reverse("aktar_secim")
    secim = [ilk.pk, ikinci.pk]
    assert client.post(adres, {"islem": "excel", "basvurular": secim}).status_code == 302
    paket = GonderimPaketi.objects.get()
    with closing(client.get(reverse("aktar_paket_indir", args=[paket.pk]))) as yanit:
        assert yanit.status_code == 200
    assert client.post(adres, {"islem": "excel", "basvurular": [ilk.pk]}).status_code == 302
    indirilmemis = GonderimPaketi.objects.exclude(pk=paket.pk).get()
    buro = GonderimPaketi.objects.create(
        olusturan=komisyon, tur=GonderimPaketi.Tur.BURO, dosya=paket.dosya.name
    )
    buro.basvurular.add(disarida)
    with closing(client.get(reverse("buro_paket_indir", args=[buro.pk]))) as yanit:
        assert yanit.status_code == 200
    for istek in (
        {"paket": paket.pk, "basvurular": [*secim, disarida.pk]},
        {"paket": indirilmemis.pk, "basvurular": [ilk.pk]},
        {"paket": buro.pk, "basvurular": [disarida.pk]},
    ):
        assert client.post(adres, {"islem": "aktar", **istek}).status_code == 400
        assert Basvuru.objects.filter(durum=Durum.TAMAMLANDI).count() == 3
    assert client.post(adres, {"islem": "aktar", "paket": paket.pk}).status_code == 302
    assert Basvuru.objects.filter(durum=Durum.AKTARILDI).count() == 2
    disarida.refresh_from_db()
    assert disarida.durum == Durum.TAMAMLANDI


def test_aktarimda_bir_kayit_yazilamazsa_toplu_gecis_geri_alinir(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, monkeypatch: pytest.MonkeyPatch
) -> None:
    ilk, ikinci = [_basvuru(ogrenci, Durum.TAMAMLANDI) for _ in range(2)]
    adres = reverse("aktar_secim")
    client.force_login(komisyon)
    assert client.post(adres, {
        "islem": "excel", "basvurular": [ilk.pk, ikinci.pk],
    }).status_code == 302
    paket = GonderimPaketi.objects.get()
    with closing(client.get(reverse("aktar_paket_indir", args=[paket.pk]))) as yanit:
        assert yanit.status_code == 200
    asil_save = Basvuru.save

    def save(basvuru: Basvuru, **kwargs: object) -> None:
        if basvuru.pk == ikinci.pk:
            raise RuntimeError("Sentetik kayıt hatası")
        asil_save(basvuru, **kwargs)

    monkeypatch.setattr(Basvuru, "save", save)
    with pytest.raises(RuntimeError, match="Sentetik kayıt hatası"):
        client.post(adres, {"islem": "aktar", "paket": paket.pk})

    ilk.refresh_from_db()
    ikinci.refresh_from_db()
    assert ilk.durum == ikinci.durum == Durum.TAMAMLANDI
    assert ilk.history.count() == 1


def test_ogrenci_komisyon_staj_sonu_sayfalarina_giremez(client: Client, ogrenci: Kullanici) -> None:
    basvuru = _basvuru(ogrenci, Durum.SICIL_YUKLENDI)
    client.force_login(ogrenci)
    for adres in (reverse("defter_incele", args=[basvuru.pk]), reverse("aktar_secim")):
        assert client.get(adres).status_code == 403
        assert client.post(adres, {"islem": "sicil_isaretle"}).status_code == 403
