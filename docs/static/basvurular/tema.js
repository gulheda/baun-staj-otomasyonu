// Tema (varsayılan koyu, seçim localStorage'da; JS yoksa koyu), dar ekran menüsü ve inceleme ekranındaki belge sekmeleri.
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
      var ac = function (acik) {
        yan.classList.toggle("acik", acik);
        menu.setAttribute("aria-expanded", acik ? "true" : "false");
      };
      menu.addEventListener("click", function () { ac(!yan.classList.contains("acik")); });
      // Açık çekmece içeriği örtmesin: dışarı dokununca ya da Esc ile kapanır.
      document.addEventListener("click", function (e) { if (!yan.contains(e.target)) ac(false); });
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && yan.classList.contains("acik")) { ac(false); menu.focus(); }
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

    // Belge sekmeleri: bağlantı çerçevede kendiliğinden açılır (JS'siz de); burada yalnız seçili hali güncellenir.
    var sekmeler = document.querySelectorAll(".belge-sekme");
    sekmeler.forEach(function (sekme) {
      sekme.addEventListener("click", function (e) {
        if (e.metaKey || e.ctrlKey || e.shiftKey) return;
        sekmeler.forEach(function (s) { s.removeAttribute("aria-current"); });
        sekme.setAttribute("aria-current", "true");
        document.getElementsByName("belge-cercevesi")[0].title = sekme.textContent.trim();
        document.getElementById("belge-yeni").href = sekme.href;
      });
    });
  });
})();
