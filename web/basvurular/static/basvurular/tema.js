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

    // Yapışkan çubuk: sayfa kayınca zemin ve ayraç kazanır.
    var kaydi = function () { kok.classList.toggle("kaydi", scrollY > 8); };
    addEventListener("scroll", kaydi, { passive: true });
    kaydi();

    // Telefonda yana kayan durum şeridinde seçili hap görünür alana gelsin.
    var serit = document.querySelector(".ozet-serit");
    var secili = serit && serit.querySelector('[aria-current="true"]');
    if (secili && serit.scrollWidth > serit.clientWidth) serit.scrollLeft = secili.offsetLeft - (serit.clientWidth - secili.offsetWidth) / 2;

    // Açılır paneller (dar ekranda "Menü", geniş ekranda baş harf menüsü): düğme hedefine .acik verir.
    // Açık panel içeriği örtmesin: dışarı dokununca ya da Esc ile kapanır.
    var acilirlar = Array.prototype.slice.call(document.querySelectorAll("[data-acilir]"));
    var ac = function (dugme, acik) {
      document.getElementById(dugme.getAttribute("aria-controls")).classList.toggle("acik", acik);
      dugme.setAttribute("aria-expanded", acik ? "true" : "false");
    };
    acilirlar.forEach(function (dugme) {
      dugme.hidden = false;
      dugme.addEventListener("click", function () { ac(dugme, dugme.getAttribute("aria-expanded") !== "true"); });
      // Tab ile panelden çıkınca kapanır (odak boşluğa giderse dokunulmaz: dış tık zaten kapatır).
      [dugme, document.getElementById(dugme.getAttribute("aria-controls"))].forEach(function (el) {
        el.addEventListener("focusout", function (e) {
          var hedef = document.getElementById(dugme.getAttribute("aria-controls"));
          if (e.relatedTarget && !dugme.contains(e.relatedTarget) && !hedef.contains(e.relatedTarget)) ac(dugme, false);
        });
      });
    });
    document.addEventListener("click", function (e) {
      acilirlar.forEach(function (dugme) {
        if (!dugme.contains(e.target) && !document.getElementById(dugme.getAttribute("aria-controls")).contains(e.target)) ac(dugme, false);
      });
    });
    document.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") return;
      acilirlar.forEach(function (dugme) {
        if (dugme.getAttribute("aria-expanded") === "true") { ac(dugme, false); dugme.focus(); }
      });
    });

    // Onayla düğmesi yalnız zorunlu maddelerin hepsi "Uygun" seçiliyken açılır (sunucu da aynı kuralı denetler).
    var kontrol = document.getElementById("hoca-kontrolu"), onay = document.getElementById("onayla");
    if (kontrol && onay) {
      var guncelle = function () {
        var zorunlu = '.madde:not([data-istege-bagli]) input[value="UYGUN"]';
        onay.disabled = kontrol.querySelectorAll(zorunlu + ":checked").length !== kontrol.querySelectorAll(zorunlu).length;
      };
      kontrol.addEventListener("change", guncelle);
      guncelle();
    }
    // Kontrol listesi: seçili ✓/✗'ye yeniden tıklamak "Seçilmedi"ye döner; "Hepsi uygun" hepsini ✓ yapar.
    if (kontrol) {
      var secili = {};
      kontrol.querySelectorAll(".madde input:checked").forEach(function (r) { secili[r.name] = r.value; });
      kontrol.addEventListener("click", function (e) {
        var r = e.target;
        if (!r.matches('.madde input[type="radio"]') || !r.value) return;
        if (secili[r.name] === r.value) {
          kontrol.querySelector('.madde input[name="' + r.name + '"][value=""]').checked = true;
          secili[r.name] = "";
          kontrol.dispatchEvent(new Event("change"));
        } else secili[r.name] = r.value;
      });
      kontrol.addEventListener("change", function (e) {
        if (e.target.matches && e.target.matches(".madde input")) secili[e.target.name] = e.target.value;
      });
      var hepsi = document.querySelector("[data-hepsi-uygun]");
      if (hepsi) {
        hepsi.hidden = false;
        hepsi.addEventListener("click", function () {
          kontrol.querySelectorAll('.madde input[value="UYGUN"]').forEach(function (r) { r.checked = true; secili[r.name] = r.value; });
          kontrol.dispatchEvent(new Event("change"));
        });
      }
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
