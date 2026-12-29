// Hareket: açılış sıralaması, akan rakamlar, satır → başlık geçişi.
// JS yoksa ya da hareket azaltılmışsa sayfa doğrudan son durumda görünür (sunucu HTML'i son durumu taşır).
(function () {
  var kok = document.documentElement;
  var azalt = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var gezinme = performance.getEntriesByType ? performance.getEntriesByType("navigation")[0] : null;
  // Geri/ileri dönüşte açılış tekrar oynamaz.
  if (!azalt && !(gezinme && gezinme.type === "back_forward")) kok.classList.add("acilis");

  // cubic-bezier(0.22, 1, 0.36, 1) ile aynı karakterde: ease-out quint.
  function egri(p) { return 1 - Math.pow(1 - p, 5); }

  function sayilar() {
    document.querySelectorAll("[data-say]").forEach(function (el) {
      var hedef = parseInt(el.textContent, 10);
      if (!(hedef > 0)) return;
      var t0 = null;
      el.textContent = "0";
      requestAnimationFrame(function kare(t) {
        if (t0 === null) t0 = t;
        var p = Math.min(1, (t - t0) / 600);
        el.textContent = String(Math.round(hedef * egri(p)));
        if (p < 1) requestAnimationFrame(kare);
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    if (kok.classList.contains("acilis")) sayilar();
  });

  // Satırın tamamı tıklanır. Örtü (th a::after) tr'yi konum kabı saymayan tarayıcıda
  // (eski Safari) işlemezse tıklama hücreye düşer; o zaman satırın bağlantısı açılır.
  document.addEventListener("click", function (e) {
    var satir = e.target.closest && e.target.closest(".tablo-tikla tbody tr");
    if (!satir || e.defaultPrevented || e.target.closest("a, button, input, select, textarea, label")) return;
    if (String(getSelection()).length) return;  // metin seçen gezinmesin
    var baglanti = satir.querySelector("a.evrak");
    if (!baglanti) return;
    if (e.ctrlKey || e.metaKey || e.shiftKey) open(baglanti.href, "_blank", "noopener");
    else baglanti.click();
  });
  // Orta tık: yeni sekme (yalnız örtü çalışmadığında hücreye düşer).
  document.addEventListener("auxclick", function (e) {
    var satir = e.button === 1 && e.target.closest && e.target.closest(".tablo-tikla tbody tr");
    if (!satir || e.target.closest("a, button, input, select, textarea, label")) return;
    var baglanti = satir.querySelector("a.evrak");
    if (baglanti) { e.preventDefault(); open(baglanti.href, "_blank", "noopener"); }
  });

  // Satır → başlık: view-transition-name sayfada tekil olmalı; yalnız gidilen/gelinen satıra verilir.
  var tiklanan = null;
  document.addEventListener("click", function (e) { tiklanan = e.target.closest && e.target.closest(".tablo-tikla tbody tr"); }, true);
  function satirBul(adres) {
    var yol = new URL(adres).pathname, bulunan = null;
    document.querySelectorAll(".tablo-tikla a.evrak").forEach(function (a) { if (a.pathname === yol) bulunan = a.closest("tr"); });
    return bulunan;
  }
  function adla(satir, ver) {
    var evrak = satir.querySelector(".evrak"), ad = satir.querySelector(".vt-ad");
    if (evrak) evrak.style.viewTransitionName = ver ? "evrak" : "";
    if (ad) ad.style.viewTransitionName = ver ? "ogrenci" : "";
  }
  addEventListener("pageswap", function (e) {
    if (!e.viewTransition || !e.activation || !e.activation.entry) return;
    // Takvim çubuğundan gidilirse satır dönüşümü yapılmaz: yalnız tıklanan tablo satırı başlığa dönüşür.
    var satir = satirBul(e.activation.entry.url);
    if (satir && satir === tiklanan) adla(satir, true);
  });
  // Sayfa önbellekten (bfcache) geri gelirse gidişte verilen adlar kalmasın.
  addEventListener("pageshow", function (e) {
    if (e.persisted) document.querySelectorAll(".tablo-tikla tbody tr").forEach(function (satir) { adla(satir, false); });
  });
  addEventListener("pagereveal", function (e) {
    if (!e.viewTransition || !window.navigation || !navigation.activation || !navigation.activation.from) return;
    var satir = satirBul(navigation.activation.from.url);
    if (!satir) return;
    adla(satir, true);
    e.viewTransition.finished.finally(function () { adla(satir, false); });
  });
})();
