// Yalnız statik tanıtımın yeni başvuru sayfasında: sunucu yok, gönderim tarayıcıda canlandırılır.
// Hiçbir veri bir yere gönderilmez ya da saklanmaz.
(function () {
  var ZORUNLU = ["firma_adi", "faaliyet_alani", "calisan_sayisi", "muhendis_sayisi", "baslangic", "bitis", "yetkili_ad_soyad"];
  var GUN = 86400000;

  function gun(deger) { return deger ? new Date(deger + "T00:00:00") : null; }

  document.addEventListener("DOMContentLoaded", function () {
    var form = document.querySelector("form[data-tanitim-acik]");
    var sonuc = document.getElementById("tanitim-sonuc");
    if (!form || !sonuc) return;
    // Sunucuyla aynı hesap (K-38): yarım günler tam sayılır, cumartesi beyan edilirse sayılır.
    var isGunleri = JSON.parse(document.getElementById("tanitim-is-gunleri").textContent);
    ZORUNLU.forEach(function (ad) { if (form.elements[ad]) form.elements[ad].required = true; });
    // Canlıdaki "Kontrol et" burada tek gönderim düğmesi olur.
    var dugmeler = form.querySelectorAll('button[type="submit"]');
    dugmeler.forEach(function (d, i) { if (i) d.remove(); else d.textContent = "Başvuruyu gönder"; });

    function temizle() {
      form.querySelectorAll(".tanitim-hata").forEach(function (h) { h.remove(); });
      form.querySelectorAll(".alan.hatali").forEach(function (a) { a.classList.remove("hatali"); });
    }
    function hata(ad, metin) {
      var alan = form.querySelector('[name="' + ad + '"]').closest(".alan");
      alan.classList.add("hatali");
      var liste = document.createElement("ul");
      liste.className = "errorlist tanitim-hata";
      liste.id = "hata-" + ad;
      liste.innerHTML = "<li></li>";
      liste.firstChild.textContent = metin;
      alan.appendChild(liste);
      return alan;
    }

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      temizle();
      var bas = gun(form.elements.baslangic.value), bit = gun(form.elements.bitis.value);
      var bugun = new Date(); bugun.setHours(0, 0, 0, 0);
      var hatalar = [];
      if (!form.querySelector('input[name="muhendis_alanlari"]:checked')) hatalar.push(hata("muhendis_alanlari", "En az bir alan seçin."));
      if (bas && bit && bit <= bas) {
        hatalar.push(hata("bitis", "Bitiş başlangıçtan sonra olmalı."));
      } else if (bas && bit) {
        var ilk = form.elements.baslangic.value, son = form.elements.bitis.value;
        var cumartesi = form.elements.cumartesi && form.elements.cumartesi.value === "E";
        var sayi = isGunleri[cumartesi ? "E" : "H"].filter(function (g) { return g >= ilk && g <= son; }).length;
        if (sayi !== isGunleri.is_gunu) hatalar.push(hata("bitis", "Staj tam " + isGunleri.is_gunu + " iş günü olmalı (şu an " + sayi + ")."));
      }
      // Madde 21 (K-38): başvuru staj başlangıcından en az N gün önce.
      if (bas && Math.round((bas - bugun) / GUN) < isGunleri.sure) hatalar.push(hata("baslangic", "Başlangıç bugünden en az " + isGunleri.sure + " gün sonra olmalı."));
      if (hatalar.length) {
        var girdi = hatalar[0].querySelector("input");
        if (girdi) girdi.focus();
        return;
      }
      form.closest(".form-sayfa").hidden = true;
      sonuc.hidden = false;
      sonuc.focus();
      window.scrollTo(0, 0);
    });
  });
})();
