# BAÜN Staj Otomasyonu

EK-1 belge denetim motoru (makale) ve ileride staj web sistemi.

- Çalışma düzeni: `CLAUDE.md` (orkestratör), `AGENTS.md` (kodlayıcı ajanlar)
- Plan: `docs/yol_haritasi.md` · Kararlar: `docs/kararlar.md` · Görevler: `docs/gorevler/`
- Kurallar: `docs/kurallar/`
- Gerçek belgeler yalnızca yerel makinede `veri/gercek/` altına konur; depoya girmez.

## Tanıtım modu

`make demo` yerel sunucuyu `DEMO_GIRIS=1` ile açar: giriş sayfasında öğrenci, şifresiz olarak yalnız
numarasıyla girer (hesap yoksa oluşturulur). Numarayı bilen herkes girebildiği için yayında açmayın.

Dolu bir ana masa için (tümü sentetik, tekrar çalıştırmak çoğaltmaz):

```sh
DEBUG=1 uv run python web/manage.py migrate
DEBUG=1 uv run python web/manage.py ornek_veri --tanitim
make demo
```

- 21 başvuru oluşur: 6 incelemede, 2 düzeltme, 2 onaylandı, 1 büroda, 5 stajda, 2 defter, 3 tamam.
- Komisyon girişi `komisyon@ornek.test`; şifre ilk oluşturmada yazdırılır, sonradan
  `DEBUG=1 uv run python web/manage.py changepassword komisyon@ornek.test` ile değiştirilir.
- Öğrenci tanıtım girişi: `202313709901` – `202313709921`.
- macOS'ta LibreOffice yoksa komut EK-1'leri PDF'e çevirmek için Microsoft Word'ü açar.
