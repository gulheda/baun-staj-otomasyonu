// Ana masa: masadaki karton dosya (three.js). Yalnız ana masa sayfası yükler.
// Sürekli dönen bir şey yok; yalnız fare, yelpaze ya da uçuş sürerken çizer.
// JS, WebGL ya da hareket yoksa sayfa statik görüntüyle kalır ve düğme normal bağlantıdır.
(function () {
  "use strict";
  var canvas = document.getElementById("masa-sahne");
  if (!canvas || !window.THREE || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var THREE = window.THREE;
  var sahneKutusu = canvas.parentElement;
  var dugme = document.getElementById("masa-basla");
  var veriEl = document.getElementById("masa-kagit");
  var VERI = veriEl ? JSON.parse(veriEl.textContent) : null;
  var ADET = Math.max(0, Math.min(8, parseInt(canvas.dataset.kagit, 10) || 0));
  var FONT = '"Schibsted", system-ui, sans-serif';

  var renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true });
  } catch (e) {
    return;
  }
  canvas.hidden = false;
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.NeutralToneMapping;

  function V(x, y, z) { return new THREE.Vector3(x, y, z); }
  var ZEMIN = new THREE.Color("#12100e");
  var scene = new THREE.Scene();
  scene.background = ZEMIN;
  scene.fog = new THREE.Fog(ZEMIN, 13, 22);

  // Ortam yansıması: koyu stüdyo ve üstte bir ışık kutusu (ataş ve kenar parlaması için).
  (function () {
    var ortam = new THREE.Scene();
    ortam.add(new THREE.Mesh(new THREE.BoxGeometry(20, 20, 20), new THREE.MeshBasicMaterial({ color: "#0d0b09", side: THREE.BackSide })));
    var kutu = new THREE.Mesh(new THREE.PlaneGeometry(8, 5), new THREE.MeshBasicMaterial({ color: new THREE.Color("#fff2dc").multiplyScalar(4), side: THREE.DoubleSide }));
    kutu.position.set(-2, 9, 2); kutu.lookAt(0, 0, 0); ortam.add(kutu);
    var arkaKutu = new THREE.Mesh(new THREE.PlaneGeometry(10, 1.5), new THREE.MeshBasicMaterial({ color: new THREE.Color("#ffe8c8").multiplyScalar(1.5), side: THREE.DoubleSide }));
    arkaKutu.position.set(0, 2, -9); arkaKutu.lookAt(0, 0, 0); ortam.add(arkaKutu);
    scene.environment = new THREE.PMREMGenerator(renderer).fromScene(ortam, 0.04).texture;
    scene.environmentIntensity = 0.28;
  })();

  var camera = new THREE.PerspectiveCamera(27, 1, 0.1, 60);
  camera.position.set(0.3, 8.2, 11.6);
  camera.lookAt(0, 0, -0.4);

  // ---------- dokular ----------
  function tuval(w, h) { var c = document.createElement("canvas"); c.width = w; c.height = h; return [c, c.getContext("2d", { willReadFrequently: true })]; }
  function doku(c, tekrar) {
    var t = new THREE.CanvasTexture(c);
    t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = renderer.capabilities.getMaxAnisotropy();
    if (tekrar) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(tekrar, tekrar); }
    return t;
  }
  function gurultu(ctx, w, h, guc) {
    var img = ctx.getImageData(0, 0, w, h), d = img.data;
    for (var i = 0; i < d.length; i += 4) { var n = (Math.random() - 0.5) * guc; d[i] += n; d[i + 1] += n; d[i + 2] += n; }
    ctx.putImageData(img, 0, 0);
  }
  function kagitYon(t) { t.center.set(0.5, 0.5); t.rotation = Math.PI / 2; return t; } // form başı dosya sırtına baksın

  // Üst kâğıt: inceleme ekranındaki EK-1 kâğıdıyla aynı düzen (600×848). Üniversite adı, mühür,
  // T.C. ve telefon yok; imza ve kaşe çizilmez (onlara hoca taranmış nüshadan bakar, K-22).
  var INK = "#2f2a25", GRI = "#7a7167", INCE = "rgba(60,52,44,.28)", MAVI = "#2b3a66";
  var M = 48, R = 552;
  function ustKagidiCiz(ctx, k) {
    var s = ctx.canvas.width / 600;
    ctx.setTransform(s, 0, 0, s, 0, 0);
    ctx.fillStyle = "#f3efe7"; ctx.fillRect(0, 0, 600, 848);
    function yazi(m, x, y, boy, kalin, renk, orta) {
      ctx.font = (kalin || 400) + " " + boy + "px " + FONT; ctx.fillStyle = renk || INK;
      ctx.textAlign = orta ? "center" : "left"; ctx.fillText(m, x, y);
    }
    function cizgi(x1, y1, x2, y2, renk) { ctx.strokeStyle = renk || INCE; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke(); }
    function satir(etiket, deger, y) {
      yazi(etiket, M, y + 17, 11, 400, GRI);
      ctx.strokeStyle = INCE; ctx.lineWidth = 0.9; ctx.strokeRect(178, y, R - 178, 26);
      if (deger) yazi(String(deger).slice(0, 52), 190, y + 18, 13, 500, MAVI);
    }
    k = k || {};
    yazi("Bilgisayar Mühendisliği Bölümü", M, 62, 11, 400, GRI);
    ctx.strokeStyle = "rgba(47,42,37,.6)"; ctx.lineWidth = 1.2; ctx.strokeRect(496, 42, 56, 26);
    yazi("EK-1", 524, 60, 13, 700, INK, true);
    yazi("Staj başvuru ve kabul formu", M, 112, 19, 600);
    cizgi(M, 132, R, 132, "rgba(60,52,44,.4)");
    yazi("Öğrenci bilgileri", M, 166, 11.5, 700);
    satir("Adı soyadı", k.ad, 178); satir("Öğrenci no", k.no, 210); satir("Staj türü", k.tur, 242);
    yazi("Staj yeri bilgileri", M, 300, 11.5, 700);
    satir("Firma adı", k.firma, 312); satir("Faaliyet alanı", k.alan, 344); satir("Yetkili / unvan", k.yetkili, 376);
    yazi("Staj dönemi", M, 434, 11.5, 700);
    satir("Başlangıç – bitiş", k.bas ? k.bas + "  –  " + k.bit : "", 446); satir("İş günü", k.gun, 478);
    yazi("Cumartesi çalışılıyor mu?", M, 535, 11, 400, GRI);
    ctx.strokeStyle = "rgba(47,42,37,.6)"; ctx.lineWidth = 1.2; ctx.strokeRect(330, 523, 14, 14); ctx.strokeRect(410, 523, 14, 14);
    yazi("Evet", 352, 535, 11, 400, GRI); yazi("Hayır", 432, 535, 11, 400, GRI);
    if (k.cumartesi === "E" || k.cumartesi === "H") {
      var ix = k.cumartesi === "E" ? 332 : 412;
      ctx.strokeStyle = MAVI; ctx.lineWidth = 1.6; ctx.lineCap = ctx.lineJoin = "round";
      ctx.beginPath(); ctx.moveTo(ix, 530); ctx.lineTo(ix + 4, 534); ctx.lineTo(ix + 11, 524); ctx.stroke();
    }
    yazi("Formdaki bilgilerin doğru olduğunu, staj süresince işyeri kurallarına uyacağımı", M, 584, 10.5, 400, GRI);
    yazi("beyan ederim.", M, 599, 10.5, 400, GRI);
    cizgi(M, 740, 250, 740, "rgba(60,52,44,.45)"); yazi("Öğrenci imzası", M, 758, 10.5, 400, GRI);
    cizgi(330, 740, R, 740, "rgba(60,52,44,.45)"); yazi("İşyeri yetkilisi · imza / kaşe", 330, 758, 10.5, 400, GRI);
    yazi("Onay tarihi", 330, 796, 10.5, 400, GRI); cizgi(398, 797, R, 797, "rgba(60,52,44,.45)");
    ctx.setLineDash([4, 4]); ctx.strokeStyle = "rgba(60,52,44,.3)"; ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(500, 690, 36, 0, 7); ctx.stroke(); ctx.setLineDash([]);
    cizgi(M, 812, R, 812);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    gurultu(ctx, ctx.canvas.width, ctx.canvas.height, 8);
  }
  function semaDokusu() { // alt kâğıtlar: okunmayan şematik form
    var W = 600, H = 848, t = tuval(W, H), c = t[0], x = t[1];
    x.fillStyle = "#f1ede6"; x.fillRect(0, 0, W, H); gurultu(x, W, H, 7);
    var ink = "rgba(96,88,78,";
    x.fillStyle = ink + ".35)"; x.fillRect(48, 54, 180, 7);
    x.fillStyle = ink + ".55)"; x.fillRect(48, 98, 260, 12);
    x.fillStyle = ink + ".25)"; x.fillRect(48, 131, 504, 1.2);
    [178, 210, 242, 312, 344, 376, 446, 478].forEach(function (y0) {
      x.fillStyle = ink + ".28)"; x.fillRect(48, y0 + 10, 80, 5);
      x.strokeStyle = ink + ".2)"; x.lineWidth = 1; x.strokeRect(178, y0, 374, 26);
      x.fillStyle = "rgba(48,58,90,.28)"; x.fillRect(190, y0 + 10, 60 + (y0 * 7) % 160, 4);
    });
    x.fillStyle = ink + ".3)"; x.fillRect(48, 740, 200, 1.4); x.fillRect(330, 740, 222, 1.4);
    return kagitYon(doku(c));
  }
  function kartonDokusu(renk) {
    var t = tuval(512, 512), c = t[0], x = t[1];
    x.fillStyle = renk; x.fillRect(0, 0, 512, 512); gurultu(x, 512, 512, 14);
    for (var i = 0; i < 900; i++) {
      x.strokeStyle = "rgba(" + (Math.random() < 0.5 ? "255,240,210" : "60,40,20") + "," + Math.random() * 0.06 + ")";
      var px = Math.random() * 512, py = Math.random() * 512, a = Math.random() * 0.4 - 0.2;
      x.beginPath(); x.moveTo(px, py); x.lineTo(px + Math.cos(a) * 14, py + Math.sin(a) * 14); x.stroke();
    }
    return doku(c, 2);
  }
  function kartonSekli(w, d, r, kulak) {
    var s = new THREE.Shape(), x0 = -w / 2, x1 = w / 2, y0 = -d / 2, y1 = d / 2;
    s.moveTo(x0 + r, y0); s.lineTo(x1 - r, y0); s.quadraticCurveTo(x1, y0, x1, y0 + r);
    s.lineTo(x1, y1 - r); s.quadraticCurveTo(x1, y1, x1 - r, y1);
    if (kulak) {
      var a = kulak[0], g = kulak[1], h = kulak[2], k = 0.06;
      s.lineTo(a + g, y1); s.quadraticCurveTo(a + g - k * 0.4, y1 + h, a + g - k * 1.6, y1 + h);
      s.lineTo(a + k * 1.6, y1 + h); s.quadraticCurveTo(a + k * 0.4, y1 + h, a, y1);
    }
    s.lineTo(x0 + r, y1); s.quadraticCurveTo(x0, y1, x0, y1 - r);
    s.lineTo(x0, y0 + r); s.quadraticCurveTo(x0, y0, x0 + r, y0);
    return s;
  }
  function kartonLevha(w, d, kulak) {
    var g = new THREE.ExtrudeGeometry(kartonSekli(w, d, 0.07, kulak), { depth: 0.018, bevelEnabled: true, bevelThickness: 0.005, bevelSize: 0.005, bevelSegments: 2, curveSegments: 6 });
    g.rotateX(-Math.PI / 2);
    var p = g.attributes.position, uv = g.attributes.uv;
    for (var i = 0; i < p.count; i++) uv.setXY(i, p.getX(i) * 0.35, p.getZ(i) * 0.35);
    return g;
  }

  // Kâğıt: gerçek kalınlıkta ince kutu, köşesi hafif kıvrık.
  var PW = 2.97, PD = 2.1, PT = 0.0045;
  function kagitGeo(kivrim, tohum) {
    var g = new THREE.BoxGeometry(PW, PT, PD, 20, 1, 26), p = g.attributes.position;
    var duz = Float32Array.from(p.array), egri = new Float32Array(p.count);
    for (var i = 0; i < p.count; i++) {
      var u = p.getX(i) / PW + 0.5, v = p.getZ(i) / PD + 0.5;
      var kose = Math.pow(Math.max(0, u - 0.55) / 0.45, 2.2) * Math.pow(Math.max(0, v - 0.5) / 0.5, 1.6);
      egri[i] = kose * kivrim + Math.sin(u * 3.1 + tohum) * 0.0012 + Math.sin(v * 2.3 + tohum * 2) * 0.0009; // istif aralığından küçük: kâğıtlar birbirine girmesin
    }
    g.userData = { duz: duz, egri: egri };
    kivir(g, 1);
    return g;
  }
  function kivir(g, a) {
    var p = g.attributes.position, duz = g.userData.duz, egri = g.userData.egri;
    for (var i = 0; i < p.count; i++) p.setY(i, duz[i * 3 + 1] + egri[i] * a);
    p.needsUpdate = true; g.computeVertexNormals();
  }

  // ---------- dosya ----------
  var dosya = new THREE.Group();
  scene.add(dosya);
  var kartonDis = new THREE.MeshStandardMaterial({ map: kartonDokusu("#a98b63"), roughness: 0.86 });
  var kartonIc = new THREE.MeshStandardMaterial({ map: kartonDokusu("#b89a70"), roughness: 0.88 });
  var FW = 3.5, FD = 2.55;
  var arka = new THREE.Mesh(kartonLevha(FW, FD, [0.55, 1.05, 0.2]), kartonDis);
  arka.position.y = 0.022; arka.castShadow = arka.receiveShadow = true;
  dosya.add(arka);

  // Sırt: kapakla arka levhayı birleştiren yumuşak büküm.
  var KAPAK_ACI = THREE.MathUtils.degToRad(158), SR = 0.03;
  var mentese = new THREE.Group();
  mentese.position.set(-FW / 2, 0.045 - SR, 0);
  dosya.add(mentese);
  var bukum = new THREE.Mesh(new THREE.CylinderGeometry(SR, SR, FD - 0.08, 24, 1, true), kartonDis);
  bukum.geometry.rotateX(Math.PI / 2);
  bukum.position.copy(mentese.position);
  bukum.castShadow = bukum.receiveShadow = true;
  dosya.add(bukum);
  var kapak = new THREE.Mesh(kartonLevha(FW - 0.04, FD - 0.02, null), kartonIc);
  kapak.position.set((FW - 0.04) / 2, -SR, 0);
  kapak.castShadow = kapak.receiveShadow = true;
  mentese.add(kapak);

  // Kâğıtlar: bekleyen başvuru sayısı kadar (en çok 8).
  var kenarMat = new THREE.MeshStandardMaterial({ color: "#d8d0c2", roughness: 1 });
  var semaDok = ADET > 1 ? semaDokusu() : null;
  var ust = tuval(1200, 1696), ustTuval = ust[0], ustCtx = ust[1];
  var ustDoku = kagitYon(doku(ustTuval));
  var ustMat = new THREE.MeshStandardMaterial({ map: ustDoku, roughness: 0.92, emissive: "#ffffff", emissiveMap: ustDoku, emissiveIntensity: 0 });
  var kagitlar = [];
  for (var i = 0; i < ADET; i++) {
    var enUst = i === ADET - 1;
    var yuz = enUst ? ustMat : new THREE.MeshStandardMaterial({ map: semaDok, roughness: 0.94, color: new THREE.Color().setScalar(0.97 - (ADET - 2 - i) * 0.012) });
    var k = new THREE.Mesh(kagitGeo(enUst ? 0.07 : 0.02 + i * 0.006, i * 1.7), [kenarMat, kenarMat, yuz, kenarMat, kenarMat, kenarMat]);
    k.userData.son = { x: 0.1 + Math.sin(i * 2.1) * 0.06, y: 0.062 + i * 0.0085, z: 0.05 + Math.cos(i * 1.3) * 0.05, r: (Math.sin(i * 4.7) * 2.2 - (enUst ? 3.5 : 0)) * Math.PI / 180 };
    k.castShadow = k.receiveShadow = true;
    dosya.add(k); kagitlar.push(k);
  }
  var ustKagit = kagitlar[ADET - 1] || null;

  // Ataş: form koordinatı (px) → üst kâğıdın yerel koordinatı.
  function formdan(fx, fy, y) { return V(-PW / 2 + fy / 848 * PW, y, PD / 2 - fx / 600 * PD); }
  if (ustKagit) {
    var x0 = 452, ap = [];
    var duzCizgi = function (x1, y1, x2, y2) { for (var j = 1; j <= 6; j++) ap.push([x1 + (x2 - x1) * j / 6, y1 + (y2 - y1) * j / 6]); };
    var yay = function (cx, cy, r, a1, a2) { for (var j = 1; j <= 10; j++) { var a = a1 + (a2 - a1) * j / 10; ap.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]); } };
    ap.push([x0 - 4, 42]);
    duzCizgi(x0 - 4, 42, x0 - 4, 4); yay(x0 + 2, 4, 6, Math.PI, 2 * Math.PI);
    duzCizgi(x0 + 8, 4, x0 + 8, 70); yay(x0 - 1, 70, 9, 0, Math.PI);
    duzCizgi(x0 - 10, 70, x0 - 10, -8); yay(x0 - 3.5, -8, 6.5, Math.PI, 2 * Math.PI);
    duzCizgi(x0 + 3, -8, x0 + 3, 52);
    var egriAtas = new THREE.CatmullRomCurve3(ap.map(function (n, j) { return formdan(n[0], n[1], PT / 2 + 0.006 + (j > 36 && j < 70 ? 0.0025 : 0)); }));
    var atas = new THREE.Mesh(new THREE.TubeGeometry(egriAtas, 180, 0.0048, 8, false),
      new THREE.MeshStandardMaterial({ color: "#c8c6c0", metalness: 1, roughness: 0.28, envMapIntensity: 3.5 }));
    atas.castShadow = true;
    ustKagit.add(atas);
  }

  var BAZ = -68;
  dosya.rotation.y = THREE.MathUtils.degToRad(BAZ);
  dosya.position.set(0.2, 0, 0.9);

  // ---------- masa ----------
  var masa = new THREE.Mesh(new THREE.PlaneGeometry(40, 40), new THREE.MeshStandardMaterial({ color: "#1d1915", roughness: 0.96 }));
  masa.rotation.x = -Math.PI / 2; masa.receiveShadow = true;
  scene.add(masa);
  (function () { // temas gölgesi
    var t = tuval(256, 256), c = t[0], x = t[1];
    var gr = x.createRadialGradient(128, 128, 10, 128, 128, 128);
    gr.addColorStop(0, "rgba(0,0,0,.55)"); gr.addColorStop(0.6, "rgba(0,0,0,.25)"); gr.addColorStop(1, "rgba(0,0,0,0)");
    x.fillStyle = gr; x.fillRect(0, 0, 256, 256);
    var temas = new THREE.Mesh(new THREE.PlaneGeometry(FW * 1.35, FD * 1.45), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false }));
    temas.rotation.x = -Math.PI / 2; temas.position.y = 0.002;
    dosya.add(temas);
  })();

  // ---------- ışık ----------
  scene.add(new THREE.HemisphereLight("#fff4e6", "#0b0907", 0.22));
  var anaIsik = new THREE.SpotLight("#fff1dc", 270, 30, THREE.MathUtils.degToRad(24), 1, 2);
  anaIsik.position.set(-2.6, 9.5, 2.2); anaIsik.target.position.set(0.8, 0, 0.3);
  anaIsik.castShadow = true; anaIsik.shadow.mapSize.set(2048, 2048);
  anaIsik.shadow.bias = -0.0004; anaIsik.shadow.normalBias = 0.02;
  anaIsik.shadow.camera.near = 4; anaIsik.shadow.camera.far = 16;
  scene.add(anaIsik, anaIsik.target);
  var kenarIsik = new THREE.DirectionalLight("#ffe6c4", 1.5); // arkadan alçak: istifin ve karton kenarlarının çizgisi
  kenarIsik.position.set(1.5, 2.2, -7);
  scene.add(kenarIsik);
  var dolgu = new THREE.DirectionalLight("#c9d3e0", 0.14);
  dolgu.position.set(5, 3, -2);
  scene.add(dolgu);

  // ---------- boyut ----------
  var ciz = true, W = 1, H = 1;
  function boyut() {
    W = sahneKutusu.clientWidth || 1; H = sahneKutusu.clientHeight || 1;
    renderer.setSize(W, H, false);
    camera.aspect = W / H;
    var dar = W < 720;
    // Kenar çubuğu yanında sahne daralır: dosya metne yaklaşmasın diye biraz küçülür.
    camera.zoom = dar ? Math.min(1, camera.aspect * 1.15) : Math.max(0.78, Math.min(1, W / 1320));
    // Metin solda, dosya sağda (dar ekranda dosya üstte, metin altta).
    camera.setViewOffset(W, H, dar ? W * 0.02 : -W * 0.24, dar ? H * 0.17 : -H * 0.02, W, H);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    ciz = true;
  }
  function ustDokuyuCiz() { ustKagidiCiz(ustCtx, VERI); ustDoku.needsUpdate = true; ciz = true; }

  // ---------- poz ----------
  function yumusak(t) { return 1 - Math.pow(1 - t, 3); }
  function icDis(t) { return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }
  var baslangic = null, girisBitti = false, yelpaze = 0, yelpazeHedef = 0;
  var hedef = { x: 0, y: 0 }, simdi = { x: 0, y: 0 };

  function pozla(t) {
    var bitti = true;
    kagitlar.forEach(function (k, i) {
      if (k.parent !== dosya) return; // uçan kâğıda dokunma
      var s = k.userData.son, n = i - (ADET - 1) / 2;
      var p = yumusak(Math.min(1, Math.max(0, (t - i * 110) / 900)));
      if (p < 1) bitti = false;
      k.position.set(s.x - (1 - p) * 0.25 + yelpaze * i * 0.012, s.y + (1 - p) * 1.4 + yelpaze * i * 0.006, s.z - (1 - p) * 0.3 + yelpaze * n * 0.02);
      k.rotation.set(0, s.r + (1 - p) * 0.12 * (i % 2 ? 1 : -1) + yelpaze * n * 0.042, (1 - p) * 0.05);
      k.visible = p > 0;
    });
    var kp = yumusak(Math.min(1, t / 1100));
    mentese.rotation.z = THREE.MathUtils.lerp(KAPAK_ACI - 0.5, KAPAK_ACI, kp);
    if (kp < 1) bitti = false;
    return bitti;
  }
  function dosyayiYerlestir() {
    dosya.rotation.y = THREE.MathUtils.degToRad(BAZ + simdi.y * 6);
    dosya.rotation.x = THREE.MathUtils.degToRad(simdi.x * 3);
  }

  // ---------- en üst kâğıdın kameraya uçuşu, ardından ayrıntı sayfası ----------
  function kameraPozu() {
    camera.updateMatrixWorld();
    // Varış: inceleme ekranında kâğıdın durduğu yer (solda, yüksekliğin büyük kısmı).
    var dar = W < 720, ry = dar ? 0.62 : 0.86, cxp = dar ? 0.5 : 0.3, cyp = 0.52;
    var tanY = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) / camera.zoom;
    var derinlik = PW / (2 * tanY * ry);
    var yon = V(cxp * 2 - 1, -(cyp * 2 - 1), 0.5).unproject(camera).sub(camera.position).normalize();
    var ileri = V(0, 0, -1).applyQuaternion(camera.quaternion);
    var pos = camera.position.clone().addScaledVector(yon, derinlik / yon.dot(ileri));
    var m = new THREE.Matrix4().makeBasis(V(0, -1, 0), V(0, 0, 1), V(-1, 0, 0)); // üst yüz kameraya, form başı yukarı
    var quat = new THREE.Quaternion().setFromRotationMatrix(m).premultiply(camera.quaternion);
    return { pos: pos, quat: quat };
  }
  var ucus = null, gidiliyor = false;
  function ucusUygula(e) {
    var k = icDis(e);
    ustKagit.position.lerpVectors(ucus.a.pos, ucus.b.pos, k);
    ustKagit.position.y += Math.sin(Math.PI * k) * 0.9; // önce dosyadan kalkar
    ustKagit.quaternion.slerpQuaternions(ucus.a.quat, ucus.b.quat, k);
    kivir(ustKagit.geometry, 1 - k);
    ustMat.emissiveIntensity = k; ustMat.color.setScalar(1 - k * 0.95); // varışta sahne ışığından bağımsız: sayfadaki kâğıt tonu
  }
  function git(adres) {
    if (gidiliyor) return;
    gidiliyor = true;
    yelpazeHedef = 0; canvas.classList.remove("uzerinde");
    sahneKutusu.classList.add("gidiyor");
    dosyayiYerlestir(); girisBitti = true; pozla(1e9); dosya.updateMatrixWorld(true);
    scene.attach(ustKagit);
    ucus = { a: { pos: ustKagit.position.clone(), quat: ustKagit.quaternion.clone() }, b: kameraPozu(), t0: null, bitti: function () { location.assign(adres); } };
    setTimeout(function () { if (gidiliyor) location.assign(adres); }, 1500); // çizim döngüsü takılırsa bile sayfaya gidilir
    uyandir();
  }
  // Geri tuşuyla önbellekten dönülürse masa ilk haline gelsin.
  addEventListener("pageshow", function (e) {
    if (!e.persisted || !gidiliyor) return;
    gidiliyor = false; ucus = null; sahneKutusu.classList.remove("gidiyor");
    if (ustKagit) { dosya.attach(ustKagit); kivir(ustKagit.geometry, 1); ustMat.emissiveIntensity = 0; ustMat.color.setScalar(1); }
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
  var hedefler = [arka, kapak].concat(kagitlar);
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
  new ResizeObserver(function () { boyut(); uyandir(); }).observe(sahneKutusu);

  // ---------- döngü: yalnız bir şey değişirken çizer ----------
  var rafId = null, ilkKare = true;
  function kare(now) {
    if (document.hidden) { rafId = null; return; }
    if (baslangic === null) baslangic = now;
    var devam = false;
    if (!girisBitti) { girisBitti = pozla(now - baslangic); devam = !girisBitti; ciz = true; }
    var yf = yelpazeHedef - yelpaze;
    if (Math.abs(yf) > 0.002) { yelpaze += yf * 0.14; devam = true; } else yelpaze = yelpazeHedef;
    simdi.x += (hedef.x - simdi.x) * 0.06; simdi.y += (hedef.y - simdi.y) * 0.06;
    if (Math.abs(hedef.x - simdi.x) + Math.abs(hedef.y - simdi.y) > 0.0005) devam = true;
    if (devam || ciz) { dosyayiYerlestir(); if (girisBitti) pozla(1e9); }
    if (ucus) {
      if (ucus.t0 === null) ucus.t0 = now;
      var e = Math.min(1, (now - ucus.t0) / 1050);
      ucusUygula(e); ciz = true;
      if (e >= 1) { var b = ucus.bitti; ucus = null; b(); } else devam = true;
    }
    if (devam || ciz) {
      renderer.render(scene, camera); ciz = false;
      if (ilkKare) { ilkKare = false; sahneKutusu.classList.add("canli"); }
    }
    rafId = devam ? requestAnimationFrame(kare) : null;
  }
  function uyandir() { ciz = true; if (rafId === null && !document.hidden) rafId = requestAnimationFrame(kare); }
  document.addEventListener("visibilitychange", uyandir);

  boyut();
  if (ustKagit) {
    ustDokuyuCiz();
    document.fonts.load("600 16px " + FONT).then(function () { return document.fonts.load("400 13px " + FONT); }).then(function () { ustDokuyuCiz(); uyandir(); });
  }
  uyandir();
})();
