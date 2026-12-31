"""W-40: öğrencinin üye olması, e-posta doğrulaması, şifre sıfırlama ve deneme sınırı.

Hesap numaralandırma yok: kayıt ve sıfırlama, adres kayıtlı olsa da olmasa da aynı sayfaya gider.
"""

import time
import unicodedata
from functools import partial
from hashlib import sha256
from ipaddress import IPv6Address, IPv6Network, ip_address
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.hashers import make_password
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods
from django.views.generic import TemplateView

from .forms import UyeOlFormu, YeniSifreFormu
from .models import Bildirim, Kullanici

SINIR_SURESI = 15 * 60
EPOSTA_SINIRI = 5
# Kampüs ağında öğrenciler tek dış IP'yi paylaşabilir: IP sınırı e-postanınkinden geniş.
IP_SINIRI = 20
COK_DENEME = "Çok fazla deneme. 15 dakika sonra yeniden dene."
NUMARA_KULLANILAMAZ = "Bu numarayla hesap açılamıyor. Sorun sürerse staj komisyonuna yaz."
HESAP_SAYFASI = "basvurular/hesap.html"


def istemci_ip(request: HttpRequest) -> str:
    if settings.ISTEMCI_IP_BASLIGI:
        deger = request.headers.get(settings.ISTEMCI_IP_BASLIGI, "").strip()
        if deger:
            return deger
    return request.META.get("REMOTE_ADDR", "")


def _ozet(deger: str) -> str:
    # Önbellek anahtarında adres açık durmasın; anahtar karakter sınırına da takılmaz.
    return sha256(deger.encode()).hexdigest()


def sayac_epostasi(eposta: str) -> str:
    """Giriş formu kullanıcı adını NFKC'ye çevirir: her yazım aynı sayaca düşmeli."""
    return unicodedata.normalize("NFKC", eposta or "").strip().casefold()


def _ip_kovasi(ip: str) -> str:
    # IPv6'da istemci /64 içinde adres değiştirebilir: sayaç ağ başına tutulur.
    try:
        adres = ip_address(ip)
    except ValueError:
        return ip
    if isinstance(adres, IPv6Address):
        if adres.ipv4_mapped:
            return str(adres.ipv4_mapped)
        return str(IPv6Network(f"{adres}/64", strict=False))
    return str(adres)


def _sayaclar(islem: str, request: HttpRequest, eposta: str) -> list[tuple[str, int]]:
    sayaclar = [(f"sinir:{islem}:ip:{_ozet(_ip_kovasi(istemci_ip(request)))}", IP_SINIRI)]
    eposta = sayac_epostasi(eposta)
    if eposta:
        sayaclar.append((f"sinir:{islem}:eposta:{_ozet(eposta)}", EPOSTA_SINIRI))
    return sayaclar


def sayac_degeri(anahtar: str) -> int:
    deger = cache.get(anahtar)
    return deger[0] if deger and deger[1] > time.time() else 0


def sayaci_artir(anahtar: str, sure: int) -> int:
    """Pencere ilk denemede başlar ve uzamaz. Bitiş değerde tutulur, her yazımda kalan süre
    verilir: DatabaseCache'in incr'i set ile varsayılan TIMEOUT'a (300 sn) döndürürdü.
    shortcut: oku-yaz atomik değil; eş zamanlı istekler sınırı birkaç deneme aşabilir."""
    simdi = time.time()
    deger = cache.get(anahtar)
    sayi, bitis = deger if deger and deger[1] > simdi else (0, simdi + sure)
    cache.set(anahtar, (sayi + 1, bitis), max(1, int(bitis - simdi) + 1))
    return sayi + 1


def sinirda(islem: str, request: HttpRequest, eposta: str = "") -> bool:
    """IP ya da e-posta için 15 dakikalık deneme hakkı dolmuş mu (sayaç artmaz)."""
    return any(sayac_degeri(anahtar) >= sinir for anahtar, sinir in _sayaclar(
        islem, request, eposta
    ))


def say(islem: str, request: HttpRequest, eposta: str = "") -> None:
    for anahtar, _ in _sayaclar(islem, request, eposta):
        sayaci_artir(anahtar, SINIR_SURESI)


class _DogrulamaBelirteci(PasswordResetTokenGenerator):
    """Süreli (PASSWORD_RESET_TIMEOUT); etkinleşince ya da şifre değişince geçersiz olur."""

    key_salt = "basvurular.hesap.DogrulamaBelirteci"

    def _make_hash_value(self, user: Kullanici, timestamp: int) -> str:
        temel = super()._make_hash_value(user, timestamp)
        return f"{temel}{user.is_active}{user.dogrulama_bekliyor}"


dogrulama_belirteci = _DogrulamaBelirteci()


def _site() -> str:
    return settings.SITE_URL.rstrip("/")


def _gecerlilik_saati() -> int:
    return max(1, settings.PASSWORD_RESET_TIMEOUT // 3600)


def _gonder(konu: str, metin: str, adres: str) -> None:
    """Ö6: istekte SMTP beklenmez; işçi gönderir. Yanıt süresi hesabın varlığını sızdırmaz."""
    Bildirim.objects.create(alici_eposta=adres, konu=konu, metin=metin, hesap_epostasi=True)


def _dogrulama_epostasi(hesap: Kullanici) -> None:
    yol = reverse("hesap_dogrula", args=[
        urlsafe_base64_encode(force_bytes(hesap.pk)), dogrulama_belirteci.make_token(hesap),
    ])
    _gonder(
        "Staj otomasyonu: hesabını etkinleştir",
        "Merhaba,\n\n"
        f"Hesabını etkinleştirmek için bağlantıyı aç:\n{_site()}{yol}\n\n"
        f"Bağlantı {_gecerlilik_saati()} saat geçerlidir. "
        "Bu isteği sen yapmadıysan bu e-postayı yok say.\n",
        hesap.email,
    )


def _numara_kullanilamaz_epostasi(adres: str) -> None:
    _gonder(
        "Staj otomasyonu: hesap açılamadı",
        "Bu adresle yapılan üyelik isteğinde girilen öğrenci numarasıyla hesap açılamıyor.\n"
        "Numara sana aitse staj komisyonuna yaz.\n\n"
        "Bu isteği sen yapmadıysan bu e-postayı yok say.\n",
        adres,
    )


def _zaten_var_epostasi(hesap: Kullanici) -> None:
    _gonder(
        "Staj otomasyonu: hesabın zaten var",
        "Bu adresle açılmış bir hesabın var; yeniden üye olman gerekmez.\n\n"
        f"Giriş: {_site()}{reverse('giris')}\n"
        f"Şifreni unuttuysan: {_site()}{reverse('sifre_sifirla')}\n\n"
        "Bu isteği sen yapmadıysan bu e-postayı yok say.\n",
        hesap.email,
    )


def _numara_etkin_hesapta(numara: str, haric: int | None = None) -> bool:
    return Kullanici.objects.filter(ogrenci_no=numara, is_active=True).exclude(pk=haric).exists()


def _kaydet(veri: dict[str, str]) -> None:
    """Her dal aynı yanıtı verir (görünüm hep aynı sayfaya yönlendirir); fark yalnız e-postada."""
    ad, _, soyad = veri["ad_soyad"].rpartition(" ")
    bilgiler = {"first_name": ad, "last_name": soyad, "ogrenci_no": veri["ogrenci_no"]}
    with transaction.atomic():
        hesap = Kullanici.objects.select_for_update().filter(email=veri["email"]).first()
        if hesap is not None and hesap.is_active:
            make_password(veri["sifre"])  # süre farkı yeni hesapla aynı kalsın
            gonder = partial(_zaten_var_epostasi, hesap)
        elif _numara_etkin_hesapta(veri["ogrenci_no"]):
            # Etkin hesaptaki numara ikinci kez kullanılamaz; yanıt yine aynı (Ö3).
            make_password(veri["sifre"])
            gonder = partial(_numara_kullanilamaz_epostasi, veri["email"])
        elif hesap is None:
            try:
                with transaction.atomic():
                    hesap = Kullanici.objects.create_user(
                        veri["email"], veri["sifre"], rol=Kullanici.Rol.OGRENCI,
                        is_active=False, dogrulama_bekliyor=True, **bilgiler,
                    )
            except IntegrityError:  # aynı adres eş zamanlı kaydedildi
                return
            gonder = partial(_dogrulama_epostasi, hesap)
        elif hesap.dogrulama_bekliyor:
            # Son kayıt geçerli: eski şifre ve bağlantılar (belirteç şifreye bağlı) düşer.
            for alan, deger in bilgiler.items():
                setattr(hesap, alan, deger)
            hesap.set_password(veri["sifre"])
            hesap.save(update_fields=[*bilgiler, "password"])
            gonder = partial(_dogrulama_epostasi, hesap)
        else:
            make_password(veri["sifre"])
            return  # yönetici kapatmış: kayıtla açılmaz, yanıt yine aynı
    # Gönderim işlem dışında: SMTP beklerken satır kilidi tutulmaz.
    gonder()


def _hesap_sayfasi(
    request: HttpRequest, durum: int = 200, **baglam: object
) -> HttpResponse:
    return render(request, HESAP_SAYFASI, baglam, status=durum)


@sensitive_post_parameters("sifre", "sifre_tekrar")
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def uye_ol(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        return redirect("anasayfa")
    baglam = {
        "baslik": "Üye ol",
        "cumle": "Okul e-posta adresinle öğrenci hesabı aç.",
        "dugme": "Üye ol",
        "alt_baglantilar": [
            (reverse("aydinlatma_metni"), "Aydınlatma metni"), (reverse("giris"), "Giriş yap"),
        ],
    }
    if request.method != "POST":
        return _hesap_sayfasi(request, form=UyeOlFormu(), **baglam)
    if sinirda("uye-ol", request, request.POST.get("email", "")):
        return _hesap_sayfasi(request, 429, form=UyeOlFormu(), hata=COK_DENEME, **baglam)
    say("uye-ol", request, request.POST.get("email", ""))
    form = UyeOlFormu(request.POST)
    if form.is_valid():
        _kaydet(form.cleaned_data)
        return redirect("uye_ol_gonderildi")
    return _hesap_sayfasi(request, 400, form=form, **baglam)


class _SifreFormu(forms.Form):
    sifre = forms.CharField(
        label="Şifre", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )


def _bekleyen_hesap(uidb64: str, kilitli: bool = False) -> Kullanici | None:
    hesaplar = Kullanici.objects.filter(is_active=False, dogrulama_bekliyor=True)
    if kilitli:
        hesaplar = hesaplar.select_for_update()
    try:
        return hesaplar.filter(pk=urlsafe_base64_decode(uidb64).decode()).first()
    except (TypeError, ValueError, OverflowError, UnicodeDecodeError):
        return None


def _gecersiz_baglanti(request: HttpRequest) -> HttpResponse:
    return _hesap_sayfasi(
        request, 400, baslik="Bağlantı geçersiz",
        cumle="Bağlantının süresi dolmuş ya da kullanılmış; yeniden üye olarak yenisini iste.",
        eylem=(reverse("uye_ol"), "Üye ol"),
    )


@sensitive_post_parameters("sifre")
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def hesap_dogrula(request: HttpRequest, uidb64: str, token: str) -> HttpResponse:
    """Bağlantı yalnız sayfayı açar: e-posta tarayıcılarının ön yüklemesi hesabı etkinleştirmez.
    Şifre istenir; başkası adına bekleyen kayıt açılmış olsa bile bağlantı tek başına yetmez."""
    hesap = _bekleyen_hesap(uidb64)
    if hesap is None or not dogrulama_belirteci.check_token(hesap, token):
        return _gecersiz_baglanti(request)
    baglam = {
        "baslik": "Hesabını etkinleştir",
        "cumle": "Üye olurken belirlediğin şifreyi gir.",
        "dugme": "Etkinleştir",
    }
    if request.method != "POST":
        return _hesap_sayfasi(request, form=_SifreFormu(), **baglam)
    if sinirda("dogrula", request, hesap.email):
        return _hesap_sayfasi(request, 429, form=_SifreFormu(), hata=COK_DENEME, **baglam)
    form = _SifreFormu(request.POST)
    if not form.is_valid():
        return _hesap_sayfasi(request, 400, form=form, **baglam)
    # Ö4: satır kilitlenip yeniden okunur; belirteç (şifre özetine bağlı) ve şifre kilitli
    # satırda denetlenir. Arada yeniden kayıt şifreyi değiştirdiyse bağlantı geçersizdir.
    with transaction.atomic():
        hesap = _bekleyen_hesap(uidb64, kilitli=True)
        if hesap is None or not dogrulama_belirteci.check_token(hesap, token):
            return _gecersiz_baglanti(request)
        if not hesap.check_password(form.cleaned_data["sifre"]):
            say("dogrula", request, hesap.email)
            form.add_error("sifre", "Şifre yanlış.")
        elif _numara_etkin_hesapta(hesap.ogrenci_no, haric=hesap.pk):
            form.add_error(None, NUMARA_KULLANILAMAZ)
        else:
            hesap.is_active, hesap.dogrulama_bekliyor = True, False
            hesap.save(update_fields=["is_active", "dogrulama_bekliyor"])
            login(request, hesap)
            return redirect("anasayfa")
    return _hesap_sayfasi(request, 400, form=form, **baglam)


def _mesaj_sayfasi(baslik: str, cumle: str, eylem: tuple[str, str]) -> TemplateView:
    return TemplateView.as_view(
        template_name=HESAP_SAYFASI,
        extra_context={"baslik": baslik, "cumle": cumle, "eylem": eylem},
    )


uye_ol_gonderildi = _mesaj_sayfasi(
    "E-postanı kontrol et",
    "Adres uygunsa hesabını etkinleştirme bağlantısını gönderdik.",
    (reverse_lazy("giris"), "Giriş sayfasına dön"),
)
sifre_sifirla_gonderildi = _mesaj_sayfasi(
    "E-postanı kontrol et",
    "Bu adresle bir hesap varsa şifre yenileme bağlantısını gönderdik.",
    (reverse_lazy("giris"), "Giriş sayfasına dön"),
)
sifre_yenilendi = _mesaj_sayfasi(
    "Şifren yenilendi", "Yeni şifrenle giriş yapabilirsin.", (reverse_lazy("giris"), "Giriş yap"),
)


class _SifirlamaFormu(PasswordResetForm):
    def send_mail(
        self, subject_template_name: str, email_template_name: str, context: dict,
        from_email: str | None, to_email: str, html_email_template_name: str | None = None,
    ) -> None:
        konu = "".join(render_to_string(subject_template_name, context).splitlines())
        _gonder(konu, render_to_string(email_template_name, context), to_email)


class SifreSifirlama(auth_views.PasswordResetView):
    form_class = _SifirlamaFormu
    template_name = HESAP_SAYFASI
    email_template_name = "basvurular/eposta/sifre_sifirla.txt"
    subject_template_name = "basvurular/eposta/sifre_sifirla_konu.txt"
    success_url = reverse_lazy("sifre_sifirla_gonderildi")
    extra_context = {
        "baslik": "Şifremi unuttum",
        "cumle": "Hesabının e-posta adresini yaz; yenileme bağlantısı gönderelim.",
        "dugme": "Bağlantı gönder",
        "alt_baglantilar": [(reverse_lazy("giris"), "Giriş yap")],
    }

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        eposta = request.POST.get("email", "")
        if sinirda("sifirla", request, eposta):
            return self.render_to_response(
                self.get_context_data(form=self.form_class(), hata=COK_DENEME), status=429
            )
        say("sifirla", request, eposta)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form: forms.Form) -> HttpResponse:
        # Bağlantı istekteki Host'tan değil SITE_URL'den kurulur.
        self.domain_override = urlsplit(settings.SITE_URL).netloc
        self.extra_email_context = {"site": _site(), "saat": _gecerlilik_saati()}
        return super().form_valid(form)


class SifreYenileme(auth_views.PasswordResetConfirmView):
    template_name = HESAP_SAYFASI
    form_class = YeniSifreFormu
    success_url = reverse_lazy("sifre_yenilendi")

    def get_context_data(self, **kwargs: object) -> dict[str, object]:
        baglam = super().get_context_data(**kwargs)
        if baglam.get("validlink"):
            baglam.update(
                baslik="Yeni şifre", cumle="Hesabın için yeni bir şifre belirle.",
                dugme="Şifreyi kaydet",
            )
        else:
            baglam.update(
                baslik="Bağlantı geçersiz",
                cumle="Bağlantının süresi dolmuş ya da kullanılmış; yenisini iste.",
                eylem=(reverse("sifre_sifirla"), "Yeni bağlantı iste"),
            )
        return baglam


sifre_sifirla = never_cache(SifreSifirlama.as_view())
sifre_yenile = SifreYenileme.as_view()
