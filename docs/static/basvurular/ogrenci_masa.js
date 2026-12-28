// Öğrenci ekranı (w19): "Tüm adımlar" penceresi, yükleme akışı ve masadaki öğrenci dosyası.
// JS yoksa: yükleme normal form, adımlar bağlantısı sayfadaki listeye gider, statik görüntü kalır.
// Sahne yalnız görseldir (aria-hidden); hareket azaltılmışsa ya da WebGL yoksa hiç kurulmaz.
(function () {
  "use strict";
  var AZ_HAREKET = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var sahne = sahneyiKur();

  // ---------- başarı mesajı: yükleme sonrası yeni sayfada bir kez görünür ----------
  var basari = document.getElementById("om-basari");
  try {
    var mesaj = sessionStorage.getItem("om-basari");
    if (mesaj && basari) {
      sessionStorage.removeItem("om-basari");
      basari.querySelector("span").textContent = mesaj;
      basari.hidden = false;
    }
  } catch (e) { /* gizli pencere: mesaj yalnız gösterilmez */ }

  // ---------- tüm adımlar: telefonda alttan açılan sayfa ----------
  var pencere = document.getElementById("om-adimlar");
  var acan = document.querySelector("[data-pencere]");
  if (pencere && acan && pencere.showModal) {
    acan.addEventListener("click", function (e) { e.preventDefault(); pencere.showModal(); });
    pencere.querySelector("[data-kapat]").addEventListener("click", function () { pencere.close(); });
    pencere.addEventListener("click", function (e) { if (e.target === pencere) pencere.close(); }); // dışına dokununca kapanır
    pencere.addEventListener("close", function () { acan.focus(); });
  }

  // ---------- yükleme: dosya seç → ad ve boyut → Gönder → gönderiliyor → başarı ----------
  var form = document.querySelector("[data-yukle]");
  if (!form || !window.FormData) return;
  var girdi = form.querySelector(".om-dosya");
  var sec = form.querySelector(".om-sec");
  var secilen = form.querySelector(".om-secilen");
  var gonder = form.querySelector(".om-gonder-dugmesi");
  var hataKutu = form.querySelector(".om-hata");
  var cubuk = form.querySelector(".om-cubuk");
  var duyuru = document.createElement("p");
  duyuru.className = "gizli-metin"; duyuru.setAttribute("role", "status");
  form.appendChild(duyuru);
  var UZANTI = form.dataset.uzanti, SINIR = parseInt(form.dataset.sinirMb, 10) * 1024 * 1024;
  var BELGE = form.dataset.belge;
  form.classList.add("om-yukle-js");
  girdi.tabIndex = -1;

  function boyutYaz(b) { return b < 1024 * 1024 ? Math.max(1, Math.round(b / 1024)) + " KB" : (b / 1024 / 1024).toFixed(1).replace(".", ",") + " MB"; }
  // Sunucudaki denetimle aynı sınırlar (uzantı ve boyut sunucudan gelir); asıl denetim sunucuda.
  function dosyaHatasi(f) {
    var ad = f.name.toLowerCase(), uzanti = (ad.match(/\.[^.]+$/) || [""])[0];
    if (uzanti !== UZANTI) return "Bu dosya " + (uzanti || "uzantısız") + ". " + BELGE + " için " + form.dataset.turAdi + " dosyası seç; Word ya da fotoğrafsa önce PDF olarak kaydet.";
    if (f.size === 0) return "Bu dosya boş görünüyor. Belgeyi yeniden kaydedip dene.";
    if (f.size > SINIR) return "Bu dosya " + boyutYaz(f.size) + "; en çok " + form.dataset.sinirMb + " MB olabilir. Daha düşük çözünürlükle tarayıp yeniden dene.";
    return "";
  }
  function hata(m) {
    hataKutu.hidden = !m;
    hataKutu.querySelector("span").textContent = m || "";
  }
  function duyur(m) { duyuru.textContent = ""; setTimeout(function () { duyuru.textContent = m; }, 50); }
  function asama(a) { // hazir | secildi | gonderiliyor
    form.classList.toggle("secildi", a !== "hazir");
    form.classList.toggle("gonderiliyor", a === "gonderiliyor");
    secilen.hidden = a === "hazir";
    gonder.disabled = a === "gonderiliyor";
    gonder.querySelector("span").textContent = a === "gonderiliyor" ? "Gönderiliyor…" : "Gönder";
    cubuk.hidden = a !== "gonderiliyor";
  }
  function dosyaSec() { girdi.value = ""; girdi.click(); }
  sec.addEventListener("click", dosyaSec);
  form.querySelector(".om-degistir").addEventListener("click", dosyaSec);
  form.querySelector(".om-vazgec").addEventListener("click", function () { girdi.value = ""; asama("hazir"); hata(""); sec.focus(); });
  girdi.addEventListener("change", function () {
    var f = girdi.files[0];
    if (!f) return;
    var m = dosyaHatasi(f);
    hata(m);
    if (m) { girdi.value = ""; asama("hazir"); sec.focus(); return; }
    form.querySelector(".om-dosya-adi").textContent = f.name;
    form.querySelector(".om-dosya-boyu").textContent = boyutYaz(f.size) + " · gönderilmeye hazır";
    asama("secildi");
    gonder.focus();
  });

  form.addEventListener("submit", function (e) {
    var f = girdi.files[0];
    if (!f) { e.preventDefault(); dosyaSec(); return; }
    if (dosyaHatasi(f)) { e.preventDefault(); return; }
    e.preventDefault();
    asama("gonderiliyor"); hata("");
    duyur(BELGE + " gönderiliyor.");
    var dolgu = cubuk.firstElementChild;
    dolgu.style.transform = "scaleX(0)";
    var x = new XMLHttpRequest();
    x.open("POST", form.action);
    x.upload.addEventListener("progress", function (p) {
      if (p.lengthComputable) dolgu.style.transform = "scaleX(" + Math.min(0.96, p.loaded / p.total) + ")";
    });
    x.addEventListener("load", function () {
      // Sunucu başarıda tam olarak bu başvurunun ayrıntı sayfasına yönlendirir; giriş sayfası vb. sayılmaz.
      var hedef = new URL(form.action, location.href).pathname.replace(/belge-yukle\/$/, "");
      if (x.status === 200 && x.responseURL && new URL(x.responseURL).pathname === hedef) {
        dolgu.style.transform = "scaleX(1)";
        var bitti = function () {
          try { sessionStorage.setItem("om-basari", form.dataset.basari); } catch (e2) { /* yok say */ }
          location.assign(x.responseURL);
        };
        duyur(form.dataset.basari);
        if (sahne) sahne.hayaletiIndir(bitti); else bitti();
        return;
      }
      var m = "";
      if (x.status === 400) {
        var sayfa = new DOMParser().parseFromString(x.responseText, "text/html");
        var kutu = sayfa.querySelector("[data-yukle] .om-hata span");
        m = kutu ? kutu.textContent.trim() : "";
      }
      asama("secildi");
      hata(m || "Dosya gönderilemedi. Sayfayı yenileyip yeniden dene.");
      gonder.focus();
    });
    x.addEventListener("error", function () {
      asama("secildi");
      hata("Bağlantı kesildi, dosya gönderilemedi. İnternetini kontrol edip yeniden dene.");
      gonder.focus();
    });
    x.send(new FormData(form));
  });

  // ---------- sahne: masadaki öğrenci dosyası (ortak sahne: masa_sahne.js) ----------
  function sahneyiKur() {
    var canvas = document.getElementById("om-sahne");
    var veriEl = document.getElementById("om-veri");
    if (!canvas || !veriEl || AZ_HAREKET || !window.MasaSahne) return null;
    var S = window.MasaSahne(canvas);
    if (!S) return null;
    var THREE = S.THREE, camera = S.camera, dosya = S.dosya, VERI = JSON.parse(veriEl.textContent);
    var BELGE_CIZ = {
      ek1: function (ctx) { S.ek1Ciz(ctx, VERI.ek1, false); },
      imzali: function (ctx) { S.ek1Ciz(ctx, VERI.ek1, true); },
      kabul: function (ctx) { S.kabulCiz(ctx, VERI.ek1); },
      defter: function (ctx) { S.defterCiz(ctx, VERI.ek1); }
    };
    S.etiketEkle(VERI.etiket.ad, VERI.etiket.no);

    var n = VERI.kagitlar.length, kagitlar = [];
    VERI.kagitlar.forEach(function (tur, i) {
      var k = S.kagitYap(i === n - 1 ? S.belgeMalzemesi(BELGE_CIZ[tur]) : null, i, n);
      dosya.add(k); kagitlar.push(k);
    });
    if (n) S.atasEkle(kagitlar[n - 1]);

    // Düzeltme: en üst kâğıtta yapışkan not.
    if (VERI.yapiskan && n) {
      var t = S.tuval(320, 320), x = t[1], p = S.kalem(x);
      x.fillStyle = "#d89a80"; x.fillRect(0, 0, 320, 320); S.gurultu(x, 320, 320, 8);
      x.fillStyle = "rgba(0,0,0,.06)"; x.fillRect(0, 0, 320, 44);
      var yaz = function () {
        x.fillStyle = "#d89a80"; x.fillRect(0, 50, 320, 270);
        p.yazi("Düzeltme", 28, 124, 46, 600, "#3b2117");
        p.yazi("istendi", 28, 186, 38, 400, "#4a2b1f");
        m.map.needsUpdate = true;
      };
      var m = new THREE.MeshStandardMaterial({ map: S.doku(t[0]), roughness: 0.9 });
      m.map.center.set(0.5, 0.5); m.map.rotation = Math.PI / 2;
      yaz(); S.fontBekleyenler.push(yaz);
      var not = new THREE.Mesh(new THREE.BoxGeometry(0.86, 0.004, 0.86), [S.kenarMat, S.kenarMat, m, S.kenarMat, S.kenarMat, S.kenarMat]);
      not.position.set(0.55, S.PT / 2 + 0.004, -0.42); not.rotation.y = 0.09; not.castShadow = true;
      kagitlar[n - 1].add(not);
    }

    // Sıradaki belge: dosyanın üstünde havada bekleyen kesik çizgili kâğıt.
    var hayalet = null, hayaletMat = null;
    function hayaletPozu() { var s = S.sonPoz(n, true); return { x: s.x - 0.55, y: s.y + 1.0, z: s.z + 0.1, r: s.r + 0.07 }; }
    if (VERI.hayalet) {
      var ht = S.tuval(Math.round(600 * (S.DAR ? 1 : 1.6)), Math.round(848 * (S.DAR ? 1 : 1.6)));
      var hd = S.kagitYon(S.doku(ht[0]));
      var hciz = function () { S.hayaletCiz(ht[1], VERI.hayalet); hd.needsUpdate = true; };
      hciz(); S.fontBekleyenler.push(hciz);
      hayaletMat = new THREE.MeshBasicMaterial({ map: hd, transparent: true, opacity: 0, depthWrite: false, fog: false });
      hayalet = new THREE.Mesh(new THREE.PlaneGeometry(S.PW, S.PD).rotateX(-Math.PI / 2), hayaletMat);
      hayalet.renderOrder = 2;
      var hp = hayaletPozu();
      hayalet.position.set(hp.x, hp.y, hp.z); hayalet.rotation.y = hp.r;
      dosya.add(hayalet);
    }

    S.boyutla(function (W, H) {
      if (W < 760) { // telefon: dosya üstte, metin altta
        dosya.position.set(0.25, 0, 0.55);
        camera.zoom = Math.min(1.2, camera.aspect * 1.2);
        camera.setViewOffset(W, H, W * 0.03, -H * 0.06, W, H);
      } else { // metin solda, dosya sağda
        dosya.position.set(0.2, 0, 0.9);
        camera.zoom = Math.max(0.8, Math.min(1, W / 1320));
        camera.setViewOffset(W, H, -W * 0.24, -H * 0.02, W, H);
      }
    });

    var baslangic = null, girisBitti = false, gecis = null;
    var hedef = { x: 0, y: 0 }, simdi = { x: 0, y: 0 };
    function pozla(t) {
      var bitti = true;
      kagitlar.forEach(function (k, i) { if (S.inis(k, i, t) < 1) bitti = false; });
      if (!S.kapakPozu(t)) bitti = false;
      if (hayaletMat) { // kâğıtlar indikten sonra belirir
        var p = Math.min(1, Math.max(0, (t - 900 - n * 110) / 600));
        hayaletMat.opacity = S.yumusak(p);
        if (p < 1) bitti = false;
      }
      return bitti;
    }

    // Yükleme başarılı: hayalet, gerçek kâğıda dönüşüp dosyaya iner.
    function hayaletiIndir(sonra) {
      var oldu = false, bitti = function () { if (!oldu) { oldu = true; sonra(); } };
      if (!hayalet || !VERI.yeni) { bitti(); return; }
      var k = S.kagitYap(S.belgeMalzemesi(BELGE_CIZ[VERI.yeni]), n, n + 1);
      var yuz = k.material[2], kenar = S.kenarMat.clone();
      k.material = [kenar, kenar, yuz, kenar, kenar, kenar];
      yuz.transparent = kenar.transparent = true; yuz.opacity = kenar.opacity = 0;
      var a = hayaletPozu(), b = k.userData.son;
      k.position.set(a.x, a.y, a.z); k.rotation.set(0, a.r, 0);
      dosya.add(k);
      gecis = {
        t0: null, sure: 1300,
        adim: function (e) {
          var f = Math.min(1, e / 0.25), d = S.icDis(Math.max(0, (e - 0.2) / 0.8));
          hayaletMat.opacity = 1 - f;
          yuz.opacity = kenar.opacity = f;
          k.position.set(a.x + (b.x - a.x) * d, a.y + (b.y - a.y) * d, a.z + (b.z - a.z) * d);
          k.rotation.y = a.r + (b.r - a.r) * d;
          k.rotation.z = Math.sin(Math.PI * d) * 0.03;
        },
        bitti: bitti
      };
      setTimeout(bitti, 2500); // çizim döngüsü takılırsa bile yeni sayfaya geçilir
      S.uyandir();
    }

    // Fareyle hafif dönme; telefonda sürükleyince birkaç derece döner, bırakınca geri gelir.
    addEventListener("pointermove", function (e) {
      if (e.pointerType !== "mouse") return;
      hedef.y = e.clientX / innerWidth - 0.5;
      hedef.x = e.clientY / innerHeight - 0.5;
      S.uyandir();
    }, { passive: true });
    document.addEventListener("pointerleave", function () { hedef.x = hedef.y = 0; S.uyandir(); });
    var surukle = null;
    canvas.addEventListener("pointerdown", function (e) { if (e.pointerType !== "mouse") surukle = { x: e.clientX, y: e.clientY }; });
    canvas.addEventListener("pointermove", function (e) {
      if (!surukle) return;
      hedef.y = Math.max(-0.7, Math.min(0.7, (e.clientX - surukle.x) / S.W * 1.6));
      hedef.x = Math.max(-0.5, Math.min(0.5, (e.clientY - surukle.y) / S.H));
      S.uyandir();
    });
    var birak = function () { surukle = null; hedef.x = hedef.y = 0; S.uyandir(); };
    canvas.addEventListener("pointerup", birak);
    canvas.addEventListener("pointercancel", birak);

    S.dongu(function (now) {
      if (baslangic === null) baslangic = now;
      var devam = false;
      if (!girisBitti) { girisBitti = pozla(now - baslangic); devam = !girisBitti; S.ciz = true; }
      simdi.x += (hedef.x - simdi.x) * 0.08; simdi.y += (hedef.y - simdi.y) * 0.08;
      if (Math.abs(hedef.x - simdi.x) + Math.abs(hedef.y - simdi.y) > 0.0005) { devam = true; S.ciz = true; }
      if (gecis) {
        if (gecis.t0 === null) gecis.t0 = now;
        var e = Math.min(1, (now - gecis.t0) / gecis.sure);
        gecis.adim(e); S.ciz = true;
        if (e >= 1) { var b = gecis.bitti; gecis = null; b(); } else devam = true;
      }
      if (S.ciz) S.yonelt(simdi.x, simdi.y, 3, 7);
      return devam;
    });
    S.uyandir();
    return { hayaletiIndir: hayaletiIndir };
  }
})();
