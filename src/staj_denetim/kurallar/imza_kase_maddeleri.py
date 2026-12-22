from staj_denetim.imza_kase import KutuOkumasi
from staj_denetim.kurallar.temel import sonuc
from staj_denetim.sonuc import Karar, KuralSonucu


def _degerlendir(
    madde: int, oge: str, okuma: KutuOkumasi, pdf_yapistirma: bool | None, tekrar_var: bool
) -> KuralSonucu:
    kaynaklar = {
        "pdf_yapistirma": pdf_yapistirma,
        "tekrar_var": tekrar_var,
        "yapistirilmis_gorunum": okuma.yapistirilmis_gorunum,
    }
    if True in kaynaklar.values():
        yapistirilmamis = False
    elif None in kaynaklar.values():
        yapistirilmamis = None
    else:
        yapistirilmamis = True

    kosullar = (okuma.var, okuma.islak, yapistirilmamis)
    if False in kosullar:
        karar = Karar.YANLIS
    elif None in kosullar:
        karar = Karar.BELIRSIZ
    else:
        karar = Karar.DOGRU

    varlik = {True: "var", False: "yok", None: "varlığı belirsiz"}[okuma.var]
    islaklik = {True: "ıslak", False: "ıslak değil", None: "ıslaklığı belirsiz"}[okuma.islak]
    yapi = {
        True: "kutuda ayrı gömülü görüntü var",
        False: "kutuda ayrı gömülü görüntü yok",
        None: "konum belirlenemedi",
    }[pdf_yapistirma]
    tekrar = "görüntü tekrarı var" if tekrar_var else "görüntü tekrarı yok"
    gorunum = {
        True: "yapıştırma izi var",
        False: "yapıştırma izi yok",
        None: "yapıştırma izi belirsiz",
    }[okuma.yapistirilmis_gorunum]
    yapistirma = {
        True: "Resim olarak yapıştırılmamış.",
        False: "Resim olarak yapıştırılmış.",
        None: "Resim olarak yapıştırılıp yapıştırılmadığı belirsiz.",
    }[yapistirilmamis]
    gerekce = (
        f"{oge} {varlik} (model), {islaklik} (model). {yapistirma} "
        f"PDF incelemesinde {yapi}. Belgeler arası karşılaştırmada {tekrar}. "
        f"Görsel incelemede {gorunum} (model). {okuma.gerekce}"
    )
    kanit = {
        "var": {"deger": okuma.var, "kaynak": "model"},
        "islak": {"deger": okuma.islak, "kaynak": "model"},
        "yapistirilmamis": {"deger": yapistirilmamis, "kaynaklar": kaynaklar},
        "model_gerekcesi": okuma.gerekce,
    }
    return sonuc(madde, karar, gerekce, kanit)


def madde_19(okuma: KutuOkumasi, pdf_yapistirma: bool | None, tekrar_var: bool) -> KuralSonucu:
    return _degerlendir(19, "Yetkili kaşesi", okuma, pdf_yapistirma, tekrar_var)


def madde_20(okuma: KutuOkumasi, pdf_yapistirma: bool | None, tekrar_var: bool) -> KuralSonucu:
    return _degerlendir(20, "Yetkili imzası", okuma, pdf_yapistirma, tekrar_var)


def madde_22(okuma: KutuOkumasi, pdf_yapistirma: bool | None, tekrar_var: bool) -> KuralSonucu:
    return _degerlendir(22, "Öğrenci imzası", okuma, pdf_yapistirma, tekrar_var)
