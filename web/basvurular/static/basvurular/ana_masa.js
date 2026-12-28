// Ana masa: masadaki karton dosya (ortak sahne: masa_sahne.js). Yalnız ana masa sayfası yükler.
// Sürekli dönen bir şey yok; yalnız fare, yelpaze ya da uçuş sürerken çizer.
// JS, WebGL ya da hareket yoksa sayfa statik görüntüyle kalır ve düğme normal bağlantıdır.
(function () {
  "use strict";
  var canvas = document.getElementById("masa-sahne");
  if (!canvas || !window.MasaSahne || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var S = window.MasaSahne(canvas);
  if (!S) return;
  var THREE = S.THREE, camera = S.camera, dosya = S.dosya, sahneKutusu = S.kutu;
  var dugme = document.getElementById("masa-basla");
  var veriEl = document.getElementById("masa-kagit");
  var VERI = veriEl ? JSON.parse(veriEl.textContent) : null;
  var ADET = Math.max(0, Math.min(8, parseInt(canvas.dataset.kagit, 10) || 0));

  // Kâğıtlar: bekleyen başvuru sayısı kadar (en çok 8). Üstteki, sıradaki başvurunun EK-1 alanlarıyla çizilir
  // (inceleme ekranı W-24'ten beri öğrencinin yüklediği gerçek PDF'i gösterir; bu kâğıt yalnız masadaki önizlemedir);
  // üniversite adı, mühür, T.C. ve telefon yok; imza ve kaşe çizilmez (onlara hoca taranmış nüshadan bakar, K-22).
  var ustMat = ADET ? S.belgeMalzemesi(function (ctx) { S.ek1Ciz(ctx, VERI); }) : null;
  if (ustMat) { ustMat.emissive.set("#ffffff"); ustMat.emissiveMap = ustMat.map; ustMat.emissiveIntensity = 0; }
  var kagitlar = [];
  for (var i = 0; i < ADET; i++) {
    var k = S.kagitYap(i === ADET - 1 ? ustMat : null, i, ADET);
    dosya.add(k); kagitlar.push(k);
  }
  var ustKagit = kagitlar[ADET - 1] || null;
  if (ustKagit) S.atasEkle(ustKagit);

  S.boyutla(function (W, H) {
    var dar = W < 720;
    // Kenar çubuğu yanında sahne daralır: dosya metne yaklaşmasın diye biraz küçülür.
    camera.zoom = dar ? Math.min(1, camera.aspect * 1.15) : Math.max(0.78, Math.min(1, W / 1320));
    // Metin solda, dosya sağda (dar ekranda dosya üstte, metin altta).
    camera.setViewOffset(W, H, dar ? W * 0.02 : -W * 0.24, dar ? H * 0.17 : -H * 0.02, W, H);
  });

  // ---------- poz ----------
  var baslangic = null, girisBitti = false, yelpaze = 0, yelpazeHedef = 0;
  var hedef = { x: 0, y: 0 }, simdi = { x: 0, y: 0 };

  function pozla(t) {
    var bitti = true;
    kagitlar.forEach(function (k, i) {
      if (k.parent !== dosya) return; // uçan kâğıda dokunma
      var n = i - (ADET - 1) / 2;
      if (S.inis(k, i, t) < 1) bitti = false;
      k.position.x += yelpaze * i * 0.012; k.position.y += yelpaze * i * 0.006; k.position.z += yelpaze * n * 0.02;
      k.rotation.y += yelpaze * n * 0.042;
    });
    if (!S.kapakPozu(t)) bitti = false;
    return bitti;
  }
  function dosyayiYerlestir() { S.yonelt(simdi.x, simdi.y, 3, 6); }

  // ---------- en üst kâğıdın kameraya uçuşu, ardından ayrıntı sayfası ----------
  function kameraPozu() {
    camera.updateMatrixWorld();
    // Varış: inceleme ekranında belge görüntüleyicisinin durduğu yer (solda, yüksekliğin büyük kısmı).
    var dar = S.W < 720, ry = dar ? 0.62 : 0.86, cxp = dar ? 0.5 : 0.3, cyp = 0.52;
    var tanY = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) / camera.zoom;
    var derinlik = S.PW / (2 * tanY * ry);
    var yon = S.V(cxp * 2 - 1, -(cyp * 2 - 1), 0.5).unproject(camera).sub(camera.position).normalize();
    var ileri = S.V(0, 0, -1).applyQuaternion(camera.quaternion);
    var pos = camera.position.clone().addScaledVector(yon, derinlik / yon.dot(ileri));
    var m = new THREE.Matrix4().makeBasis(S.V(0, -1, 0), S.V(0, 0, 1), S.V(-1, 0, 0)); // üst yüz kameraya, form başı yukarı
    var quat = new THREE.Quaternion().setFromRotationMatrix(m).premultiply(camera.quaternion);
    return { pos: pos, quat: quat };
  }
  var ucus = null, gidiliyor = false;
  function ucusUygula(e) {
    var k = S.icDis(e);
    ustKagit.position.lerpVectors(ucus.a.pos, ucus.b.pos, k);
    ustKagit.position.y += Math.sin(Math.PI * k) * 0.9; // önce dosyadan kalkar
    ustKagit.quaternion.slerpQuaternions(ucus.a.quat, ucus.b.quat, k);
    S.kivir(ustKagit.geometry, 1 - k);
    ustMat.emissiveIntensity = k; ustMat.color.setScalar(1 - k * 0.95); // varışta sahne ışığından bağımsız: görüntüleyicideki PDF sayfasının beyazı
  }
  function git(adres) {
    if (gidiliyor) return;
    gidiliyor = true;
    yelpazeHedef = 0; canvas.classList.remove("uzerinde");
    sahneKutusu.classList.add("gidiyor");
    dosyayiYerlestir(); girisBitti = true; pozla(1e9); dosya.updateMatrixWorld(true);
    S.scene.attach(ustKagit);
    ucus = { a: { pos: ustKagit.position.clone(), quat: ustKagit.quaternion.clone() }, b: kameraPozu(), t0: null, bitti: function () { location.assign(adres); } };
    setTimeout(function () { if (gidiliyor) location.assign(adres); }, 1500); // çizim döngüsü takılırsa bile sayfaya gidilir
    uyandir();
  }
  // Geri tuşuyla önbellekten dönülürse masa ilk haline gelsin.
  addEventListener("pageshow", function (e) {
    if (!e.persisted || !gidiliyor) return;
    gidiliyor = false; ucus = null; sahneKutusu.classList.remove("gidiyor");
    if (ustKagit) { dosya.attach(ustKagit); S.kivir(ustKagit.geometry, 1); ustMat.emissiveIntensity = 0; ustMat.color.setScalar(1); }
    pozla(1e9); uyandir();
  });
  function yerindeGit(e) {
    return ustKagit && dugme && !(e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button);
  }
  if (dugme) dugme.addEventListener("click", function (e) {
    if (!yerindeGit(e)) return;
    e.preventDefault();
    git(dugme.href);
  });

  // ---------- etkileşim: hafif dönme, üstüne gelince yelpaze ----------
  var isin = new THREE.Raycaster(), fare = new THREE.Vector2();
  var hedefler = [S.arka, S.kapak].concat(kagitlar);
  sahneKutusu.addEventListener("pointermove", function (e) {
    if (gidiliyor || e.pointerType === "touch") return;
    var r = canvas.getBoundingClientRect();
    hedef.y = (e.clientX - r.left) / r.width - 0.5;
    hedef.x = (e.clientY - r.top) / r.height - 0.5;
    var ustunde = false;
    if (e.target === canvas) {
      fare.set((e.clientX - r.left) / r.width * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      isin.setFromCamera(fare, camera);
      ustunde = isin.intersectObjects(hedefler, false).length > 0;
    }
    yelpazeHedef = ustunde && ustKagit ? 1 : 0;
    canvas.classList.toggle("uzerinde", ustunde && !!dugme);
    uyandir();
  }, { passive: true });
  sahneKutusu.addEventListener("pointerleave", function () { hedef.x = hedef.y = 0; yelpazeHedef = 0; canvas.classList.remove("uzerinde"); uyandir(); });
  canvas.addEventListener("click", function (e) { if (canvas.classList.contains("uzerinde") && yerindeGit(e)) git(dugme.href); });

  // ---------- döngü ----------
  var uyandir = S.dongu(function (now) {
    if (baslangic === null) baslangic = now;
    var devam = false;
    if (!girisBitti) { girisBitti = pozla(now - baslangic); devam = !girisBitti; S.ciz = true; }
    var yf = yelpazeHedef - yelpaze;
    if (Math.abs(yf) > 0.002) { yelpaze += yf * 0.14; devam = true; } else yelpaze = yelpazeHedef;
    simdi.x += (hedef.x - simdi.x) * 0.06; simdi.y += (hedef.y - simdi.y) * 0.06;
    if (Math.abs(hedef.x - simdi.x) + Math.abs(hedef.y - simdi.y) > 0.0005) devam = true;
    if (devam || S.ciz) { dosyayiYerlestir(); if (girisBitti) pozla(1e9); }
    if (ucus) {
      if (ucus.t0 === null) ucus.t0 = now;
      var e = Math.min(1, (now - ucus.t0) / 1050);
      ucusUygula(e); S.ciz = true;
      if (e >= 1) { var b = ucus.bitti; ucus = null; b(); } else devam = true;
    }
    return devam;
  });
  uyandir();
})();
