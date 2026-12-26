// Tema (varsayılan koyu, seçim localStorage'da; JS yoksa koyu), dar ekran menüsü ve EK-1 kâğıdındaki vurgu ışığı.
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

    isik();
  });

  // Kontrol listesindeki maddeye gelince/odaklanınca kâğıttaki ilgili alan yumuşak ışıkla vurgulanır,
  // kâğıdın gerisi hafif kararır. Bölgeler 600×848 kâğıt düzeninde "x y genişlik yükseklik".
  function isik() {
    var kutu = document.getElementById("isik"), liste = document.querySelector("[data-isik-listesi]");
    if (!kutu || !liste) return;
    var simdiki = null;
    function goster(bolge) {
      if (bolge === simdiki) return;
      simdiki = bolge;
      if (!bolge) { kutu.classList.remove("acik"); return; }
      var b = bolge.split(" ").map(Number), o = kutu.parentElement.clientWidth / 600;
      kutu.style.width = b[2] * o + "px";
      kutu.style.height = b[3] * o + "px";
      kutu.style.transform = "translate(" + b[0] * o + "px," + b[1] * o + "px)";
      kutu.getBoundingClientRect(); // kapalıyken yerine atlasın; açıkken maddeler arasında kaysın
      kutu.classList.add("acik");
    }
    function bul(e) { var m = e.target.closest("[data-bolge]"); return m && m.dataset.bolge; }
    liste.addEventListener("mouseover", function (e) { goster(bul(e)); });
    liste.addEventListener("focusin", function (e) { goster(bul(e)); });
    liste.addEventListener("mouseleave", function () { if (!liste.contains(document.activeElement)) goster(null); });
    liste.addEventListener("focusout", function (e) { if (!liste.contains(e.relatedTarget)) goster(null); });
  }
})();
