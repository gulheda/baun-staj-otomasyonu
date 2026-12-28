// Yalnız statik tanıtımda yüklenir: kapalı işleme dokununca kısa bir not gösterir.
(function () {
  var kutu, sure;
  function goster() {
    if (!kutu) {
      kutu = document.createElement("p");
      kutu.className = "tanitim-ipucu";
      kutu.setAttribute("role", "status");
      document.body.appendChild(kutu);
    }
    kutu.textContent = "Tanıtımda kapalı";
    clearTimeout(sure);
    sure = setTimeout(function () { kutu.textContent = ""; }, 2500);
  }
  document.addEventListener("click", function (e) {
    var kapali = e.target.closest("[data-kapali]");
    var form = e.target.closest("form[aria-disabled]");
    // Kapalı denetimler tıklamayı yutar (CSS pointer-events: none), tıklama forma düşer.
    var denetimde = form && (e.target.closest("label") || Array.prototype.some.call(form.querySelectorAll(":disabled"), function (el) {
      var r = el.getBoundingClientRect();
      return e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    }));
    if (!kapali && !denetimde) return;
    e.preventDefault();
    goster();
  });
  // tema.js'in yeniden açtığı düğme (Onayla) formu göndermeye çalışırsa.
  document.addEventListener("submit", function (e) {
    if (e.target.closest("form[aria-disabled]")) { e.preventDefault(); goster(); }
  });
})();
