// Yalnız statik tanıtımda yüklenir: kapalı işleme dokununca yanında kısa bir not gösterir,
// komisyon listesinin süzgecini sunucusuz çalıştırır.
(function () {
  var kutu, sure;
  function goster(yer) {
    if (!kutu) {
      kutu = document.createElement("p");
      kutu.className = "tanitim-ipucu";
      kutu.setAttribute("role", "status");
      document.body.appendChild(kutu);
    }
    kutu.textContent = "Tanıtım sürümü — bu işlem kapalı";
    // Tıklanan öğenin hemen altında; sığmazsa üstünde. Konum yoksa ekranın altında.
    var r = yer && yer.getBoundingClientRect && yer.getBoundingClientRect();
    if (r && r.width) {
      kutu.setAttribute("data-yanda", "");
      var gen = kutu.offsetWidth, yuk = kutu.offsetHeight;
      var sol = Math.min(Math.max(16, r.left), innerWidth - gen - 16);
      var ust = r.bottom + 8 + yuk > innerHeight ? r.top - yuk - 8 : r.bottom + 8;
      kutu.style.left = sol + "px";
      kutu.style.top = Math.max(8, ust) + "px";
    } else {
      kutu.removeAttribute("data-yanda");
      kutu.style.left = kutu.style.top = "";
    }
    clearTimeout(sure);
    sure = setTimeout(function () { kutu.textContent = ""; }, 2500);
  }

  document.addEventListener("click", function (e) {
    var kapali = e.target.closest("[data-kapali]");
    // Çalışan bir bağlantı ya da denetime tıklandıysa (ör. kaymış sayfada yapışkan çubuk,
    // menü) asla engellenmez; altında kapalı bir alan olsa bile.
    if (!kapali && e.target.closest("a[href], button:not(:disabled), summary, input:not(:disabled), select:not(:disabled), textarea:not(:disabled)")) return;
    // Kapalı denetimler tıklamayı yutar (CSS pointer-events: none); tıklama altındaki öğeye
    // (form, yapışkan çubuk ya da sayfa) düşer. Bu yüzden konuma göre aranır.
    var denetim = e.target.closest("form[aria-disabled] label");
    Array.prototype.forEach.call(document.querySelectorAll("form[aria-disabled] :disabled"), function (el) {
      var r = el.getBoundingClientRect();
      if (r.width && e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom) denetim = el;
    });
    if (!kapali && !denetim) return;
    e.preventDefault();
    goster(kapali || denetim);
  });
  // tema.js'in yeniden açtığı düğme (Onayla) formu göndermeye çalışırsa.
  document.addEventListener("submit", function (e) {
    if (e.target.closest("form[aria-disabled]")) { e.preventDefault(); goster(e.submitter); }
  });

  // Komisyon listesi süzgeci: durum o durumun sayfasını açar; diğer alanlar satırları süzer/sıralar.
  document.addEventListener("DOMContentLoaded", function () {
    var suzgec = document.querySelector("form[data-tanitim-suzgec]");
    var govde = document.querySelector(".tablo-tikla tbody");
    if (!suzgec || !govde) return;
    var alan = function (ad) { return suzgec.elements[ad]; };
    var satirlar = Array.prototype.filter.call(govde.rows, function (s) { return s.querySelector("a.evrak"); });
    var sayac = document.querySelector(".tablo-karti .kart-baslik .ikincil");
    var bos = document.createElement("tr");
    bos.className = "bos-satir-tablo";
    bos.innerHTML = '<td colspan="7"><p class="bos-baslik">Bu süzgece uyan başvuru yok.</p></td>';
    bos.hidden = true;
    govde.appendChild(bos);
    var hucre = function (s, ad) { var h = s.querySelector('[data-etiket="' + ad + '"]'); return h ? h.textContent.trim() : ""; };
    // "29.12.2026 12:18" → "2026-12-29 12:18" (sıralanabilir); gönderilmemişse "".
    var zaman = function (s) {
      var m = hucre(s, "Gönderim").match(/(\d{2})\.(\d{2})\.(\d{4})(?: (\d{2}:\d{2}))?/);
      return m ? m[3] + "-" + m[2] + "-" + m[1] + " " + (m[4] || "") : "";
    };
    var kucuk = function (m) { return m.replace(/\s+/g, " ").toLocaleLowerCase("tr"); };

    function uygula() {
      var aranan = kucuk(alan("arama").value.trim());
      var tur = alan("staj_turu").selectedOptions[0];
      var turAdi = tur && tur.value ? tur.textContent.trim() : "";
      var gun = alan("gonderim_tarihi").value;
      var eski = alan("siralama").value === "eski";
      var gorunen = 0;
      satirlar.slice().sort(function (a, b) {
        var za = zaman(a), zb = zaman(b);
        if (!za || !zb) return za ? -1 : zb ? 1 : 0;  // gönderilmemiş en sonda
        return (za < zb ? -1 : za > zb ? 1 : 0) * (eski ? 1 : -1);
      }).forEach(function (s) {
        var uyar = (!aranan || kucuk(hucre(s, "Öğrenci")).indexOf(aranan) >= 0)
          && (!turAdi || hucre(s, "Staj türü") === turAdi)
          && (!gun || zaman(s).indexOf(gun) === 0);
        s.hidden = !uyar;
        if (uyar) gorunen++;
        govde.insertBefore(s, bos);
      });
      bos.hidden = gorunen > 0;
      if (sayac) sayac.textContent = gorunen + " gösteriliyor";
    }

    alan("durum").addEventListener("change", function () {
      var secenek = this.selectedOptions[0];
      var hedef = secenek && secenek.getAttribute("data-href");
      if (hedef && hedef !== "#") location.href = hedef;
      else goster(this);
    });
    ["arama", "gonderim_tarihi"].forEach(function (ad) { alan(ad).addEventListener("input", uygula); });
    ["staj_turu", "siralama", "gonderim_tarihi"].forEach(function (ad) { alan(ad).addEventListener("change", uygula); });
  });
})();
