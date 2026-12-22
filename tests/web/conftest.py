import pytest
from basvurular.models import Kullanici


@pytest.fixture(autouse=True)
def hizli_sifre_karma(settings) -> None:
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def ogrenci(db) -> Kullanici:
    return Kullanici.objects.create_user("ogrenci@ornek.test")


@pytest.fixture
def komisyon(db) -> Kullanici:
    return Kullanici.objects.create_user("komisyon@ornek.test", rol=Kullanici.Rol.KOMISYON)
