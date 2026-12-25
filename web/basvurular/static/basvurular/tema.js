// Tema (varsayılan koyu, seçim localStorage'da; JS yoksa koyu), dar ekran menüsü ve EK-1 kâğıdındaki kırmızı kalem.
(function () {
  var kok = document.documentElement;
  try { if (localStorage.getItem("tema") === "acik") kok.dataset.tema = "acik"; } catch (e) {}
  kok.classList.add("js");

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-tema-dugmesi]").forEach(function (dugme) {
      var metin = dugme.querySelector("[data-tema-metni]");
      var etiketle = function () { metin.textContent = kok.dataset.tema === "acik" ? "Koyu tema" : "Açık tema"; };
      dugme.hidden = false;
      etiketle();
      dugme.addEventListener("click", function () {
        kok.dataset.tema = kok.dataset.tema === "acik" ? "koyu" : "acik";
        try { localStorage.setItem("tema", kok.dataset.tema); } catch (e) {}
        etiketle();
      });
    });

    var menu = document.querySelector(".menu-dugmesi");
    if (menu) {
      var yan = document.getElementById("yan-menu");
      menu.hidden = false;
      menu.addEventListener("click", function () {
        menu.setAttribute("aria-expanded", yan.classList.toggle("acik") ? "true" : "false");
      });
    }

    // Onayla düğmesi yalnız beş madde de "Uygun" seçiliyken açılır (sunucu da aynı kuralı denetler).
    var kontrol = document.getElementById("hoca-kontrolu"), onay = document.getElementById("onayla");
    if (kontrol && onay) {
      var guncelle = function () {
        onay.disabled = kontrol.querySelectorAll('input[value="UYGUN"]:checked').length !== kontrol.querySelectorAll('input[value="UYGUN"]').length;
      };
      kontrol.addEventListener("change", guncelle);
      guncelle();
    }

    kalem();
  });

  // Kontrol listesindeki maddeye gelince/odaklanınca kâğıtta ilgili alan elle çizilmiş bir halkayla çevrilir.
  function kalem() {
    var yol = document.getElementById("kalem"), liste = document.querySelector("[data-kalem-listesi]");
    if (!yol || !liste) return;
    var azalt = matchMedia("(prefers-reduced-motion: reduce)").matches, simdiki = null;
    function halka(b) {
      var cx = +b[0], cy = +b[1], rx = +b[2], ry = +b[3], d = "", n = 64, a0 = -2.4, tur = Math.PI * 2.2, don = -0.05;
      for (var i = 0; i <= n; i++) {
        var t = i / n, a = a0 + tur * t, k = 1 + 0.035 * Math.sin(3 * a + 1) + 0.05 * t;
        var x = Math.cos(a) * rx * k, y = Math.sin(a) * ry * k;
        d += (i ? "L" : "M") + (cx + x * Math.cos(don) - y * Math.sin(don)).toFixed(2) + "," + (cy + x * Math.sin(don) + y * Math.cos(don)).toFixed(2);
      }
      return d;
    }
    function goster(bolge) {
      if (bolge === simdiki) return;
      simdiki = bolge;
      yol.classList.remove("ciz", "acik");
      if (!bolge) return;
      yol.setAttribute("d", halka(bolge.split(" ")));
      var uzunluk = yol.getTotalLength();
      yol.style.strokeDasharray = uzunluk;
      yol.style.strokeDashoffset = azalt ? 0 : uzunluk;
      yol.getBoundingClientRect(); // geçiş baştan başlasın
      yol.classList.add("ciz", "acik");
      yol.style.strokeDashoffset = 0;
    }
    function bul(e) { var m = e.target.closest("[data-bolge]"); return m && m.dataset.bolge; }
    liste.addEventListener("mouseover", function (e) { var b = bul(e); if (b) goster(b); });
    liste.addEventListener("focusin", function (e) { var b = bul(e); if (b) goster(b); });
    liste.addEventListener("mouseleave", function () { if (!liste.contains(document.activeElement)) goster(null); });
    liste.addEventListener("focusout", function (e) { if (!liste.contains(e.relatedTarget)) goster(null); });
  }
})();
