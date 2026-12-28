// Masadaki karton dosya: komisyonun ana masası ve öğrenci ekranının ortak 3B sahnesi (three.js).
// Sahne, ışık, dokular, dosya, kâğıt ve ataş burada; sayfalar yalnız kendi pozunu ve etkileşimini ekler.
// Sürekli dönen bir şey yok: dongu() yalnız bir şey değişirken çizer, boştayken durur.
// three ya da WebGL yoksa null döner; sayfa statik görüntüyle kalır.
window.MasaSahne = function (canvas) {
  "use strict";
  if (!canvas || !window.THREE) return null;
  var THREE = window.THREE;
  var kutu = canvas.parentElement;
  var FONT = '"Schibsted", system-ui, sans-serif';
  var DAR = innerWidth < 760; // telefonda daha az köşe ve küçük gölge haritası

  var renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true, alpha: true });
  } catch (e) {
    return null;
  }
  if (!renderer.getContext()) return null;
  canvas.hidden = false;
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.NeutralToneMapping;

  function V(x, y, z) { return new THREE.Vector3(x, y, z); }
  // Zemin saydam: arkadaki fuşya ışık ve ızgara sayfanın CSS'inden gelir; masa yalnız gölgeyi taşır.
  renderer.setClearColor(0x000000, 0);
  var scene = new THREE.Scene();

  // Ortam yansıması: şarap rengi stüdyo, üstte ışık kutusu, arkada fuşya şerit (ataş ve kenar parlaması için).
  (function () {
    var ortam = new THREE.Scene();
    ortam.add(new THREE.Mesh(new THREE.BoxGeometry(20, 20, 20), new THREE.MeshBasicMaterial({ color: "#1c030f", side: THREE.BackSide })));
    var isikKutusu = new THREE.Mesh(new THREE.PlaneGeometry(8, 5), new THREE.MeshBasicMaterial({ color: new THREE.Color("#fff4ee").multiplyScalar(4), side: THREE.DoubleSide }));
    isikKutusu.position.set(-2, 9, 2); isikKutusu.lookAt(0, 0, 0); ortam.add(isikKutusu);
    var arkaKutu = new THREE.Mesh(new THREE.PlaneGeometry(10, 1.5), new THREE.MeshBasicMaterial({ color: new THREE.Color("#ff4fa0").multiplyScalar(1.6), side: THREE.DoubleSide }));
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

  // Kâğıt çizimleri 600×848 form koordinatında. Üniversite adı, mühür, T.C. ve telefon hiçbir kâğıtta yok.
  var INK = "#2f2a25", GRI = "#7a7167", INCE = "rgba(60,52,44,.28)", MAVI = "#2b3a66";
  var M = 48, R = 552;
  function kalem(ctx) {
    return {
      yazi: function (m, x, y, boy, kalin, renk, orta) {
        ctx.font = (kalin || 400) + " " + boy + "px " + FONT; ctx.fillStyle = renk || INK;
        ctx.textAlign = orta ? "center" : "left"; ctx.fillText(m, x, y);
      },
      cizgi: function (x1, y1, x2, y2, renk) { ctx.strokeStyle = renk || INCE; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke(); }
    };
  }
  function sayfaBasla(ctx, zemin) {
    var s = ctx.canvas.width / 600;
    ctx.setTransform(s, 0, 0, s, 0, 0);
    ctx.fillStyle = zemin; ctx.fillRect(0, 0, 600, 848);
  }
  function sayfaBitir(ctx, guc) {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    gurultu(ctx, ctx.canvas.width, ctx.canvas.height, guc);
  }
  function imza(ctx, x, y, s) { // süs karalaması: gerçek imza değil
    ctx.strokeStyle = MAVI; ctx.lineWidth = 1.6; ctx.lineCap = ctx.lineJoin = "round"; ctx.beginPath();
    ctx.moveTo(x, y); ctx.bezierCurveTo(x + 10 * s, y - 26 * s, x + 22 * s, y - 20 * s, x + 18 * s, y + 2 * s);
    ctx.bezierCurveTo(x + 14 * s, y + 18 * s, x + 40 * s, y - 30 * s, x + 52 * s, y - 6 * s);
    ctx.bezierCurveTo(x + 60 * s, y + 8 * s, x + 74 * s, y - 14 * s, x + 96 * s, y - 4 * s);
    ctx.stroke();
  }
  // EK-1: formun temel alanlarıyla çizilen masa önizlemesi (inceleme ekranı gerçek PDF'i gösterir). İmzalı nüshada yalnız süs karalaması çizilir.
  function ek1Ciz(ctx, k, imzali) {
    var p = kalem(ctx), yazi = p.yazi, cizgi = p.cizgi;
    sayfaBasla(ctx, "#f3efe7");
    function satir(etiket, deger, y) {
      yazi(etiket, M, y + 17, 11, 400, GRI);
      ctx.strokeStyle = INCE; ctx.lineWidth = 0.9; ctx.strokeRect(178, y, R - 178, 26);
      if (deger) yazi(String(deger).slice(0, 52), 190, y + 18, 13, 500, MAVI);
    }
    k = k || {};
    yazi("Bilgisayar Mühendisliği Bölümü", M, 62, 11, 400, GRI);
    ctx.strokeStyle = "rgba(47,42,37,.6)"; ctx.lineWidth = 1.2; ctx.strokeRect(496, 42, 56, 26);
    yazi(k.ek || "EK-1", 524, 60, 13, 700, INK, true);
    yazi("Staj başvuru ve kabul formu", M, 112, 19, 600);
    cizgi(M, 132, R, 132, "rgba(60,52,44,.4)");
    yazi("Öğrenci bilgileri", M, 166, 11.5, 700);
    satir("Adı soyadı", k.ad, 178); satir("Öğrenci no", k.no, 210); satir("Staj türü", k.tur, 242);
    yazi("Staj yeri bilgileri", M, 300, 11.5, 700);
    satir("Firma adı", k.firma, 312); satir("Faaliyet alanı", k.alan, 344); satir("Yetkili / unvan", k.yetkili, 376);
    yazi("Staj dönemi", M, 434, 11.5, 700);
    satir("Başlangıç – bitiş", k.bas ? k.bas + "  –  " + k.bit : "", 446); satir(k.gunler ? "Staj günü" : "İş günü", k.gun, 478);
    yazi("Cumartesi çalışılıyor mu?", M, 535, 11, 400, GRI);
    ctx.strokeStyle = "rgba(47,42,37,.6)"; ctx.lineWidth = 1.2; ctx.strokeRect(330, 523, 14, 14); ctx.strokeRect(410, 523, 14, 14);
    yazi("Evet", 352, 535, 11, 400, GRI); yazi("Hayır", 432, 535, 11, 400, GRI);
    if (k.cumartesi === "E" || k.cumartesi === "H") {
      var ix = k.cumartesi === "E" ? 332 : 412;
      ctx.strokeStyle = MAVI; ctx.lineWidth = 1.6; ctx.lineCap = ctx.lineJoin = "round";
      ctx.beginPath(); ctx.moveTo(ix, 530); ctx.lineTo(ix + 4, 534); ctx.lineTo(ix + 11, 524); ctx.stroke();
    }
    if (k.gunler) { yazi("Staj günleri", M, 563, 11, 400, GRI); yazi(k.gunler, 178, 563, 13, 500, MAVI); }
    yazi("Formdaki bilgilerin doğru olduğunu, staj süresince işyeri kurallarına uyacağımı", M, 584, 10.5, 400, GRI);
    yazi("beyan ederim.", M, 599, 10.5, 400, GRI);
    cizgi(M, 740, 250, 740, "rgba(60,52,44,.45)"); yazi("Öğrenci imzası", M, 758, 10.5, 400, GRI);
    cizgi(330, 740, R, 740, "rgba(60,52,44,.45)"); yazi("İşyeri yetkilisi · imza / kaşe", 330, 758, 10.5, 400, GRI);
    yazi("Onay tarihi", 330, 796, 10.5, 400, GRI); cizgi(398, 797, R, 797, "rgba(60,52,44,.45)");
    if (imzali) { imza(ctx, 70, 722, 1); imza(ctx, 360, 724, 1.2); }
    else { ctx.setLineDash([4, 4]); ctx.strokeStyle = "rgba(60,52,44,.3)"; ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(500, 690, 36, 0, 7); ctx.stroke(); ctx.setLineDash([]); }
    cizgi(M, 812, R, 812);
    sayfaBitir(ctx, 8);
  }
  // Kabul belgesi: işyerinin yazısı; metin yerine okunmayan satırlar (uydurma içerik yazılmaz).
  function kabulCiz(ctx, k) {
    var p = kalem(ctx);
    k = k || {};
    sayfaBasla(ctx, "#f5f2ec");
    p.yazi(String(k.firma || "İşyeri").slice(0, 40), M, 64, 15, 600, INK);
    p.cizgi(M, 104, R, 104, "rgba(60,52,44,.35)");
    p.yazi("Staj kabul belgesi", M, 196, 21, 600, INK);
    ctx.fillStyle = "rgba(96,88,78,.3)";
    [246, 270, 294, 342, 366, 414].forEach(function (y, i) { ctx.fillRect(M, y - 8, i === 2 || i === 4 ? 260 : 470, 6); });
    imza(ctx, 360, 560, 1.25);
    p.cizgi(330, 590, R, 590, "rgba(60,52,44,.45)");
    p.yazi("İşyeri yetkilisi", 330, 610, 11, 400, GRI);
    p.cizgi(M, 812, R, 812);
    sayfaBitir(ctx, 7);
  }
  // Staj defteri: başlık, ad ve çizgili sayfa.
  function defterCiz(ctx, k) {
    var p = kalem(ctx);
    k = k || {};
    sayfaBasla(ctx, "#f4f0e8");
    p.yazi("Staj defteri", M, 112, 24, 600, INK);
    p.yazi(String(k.ad || "").slice(0, 40), M, 150, 13, 500, MAVI);
    p.yazi(String(k.firma || "").slice(0, 48), M, 172, 11, 400, GRI);
    for (var y = 230; y < 790; y += 28) p.cizgi(M, y, R, y, "rgba(60,52,44,.18)");
    ctx.fillStyle = "rgba(48,58,90,.3)";
    for (var j = 0; j < 9; j++) ctx.fillRect(M + 4, 222 + j * 28, 180 + (j * 97) % 280, 4);
    sayfaBitir(ctx, 7);
  }
  function hayaletCiz(ctx, ad) { // sıradaki belge: kesik çizgili, saydam
    var s = ctx.canvas.width / 600, p = kalem(ctx);
    ctx.setTransform(s, 0, 0, s, 0, 0);
    ctx.clearRect(0, 0, 600, 848);
    ctx.fillStyle = "rgba(42,7,22,.42)"; ctx.fillRect(6, 6, 588, 836);
    ctx.strokeStyle = "rgba(255,210,63,.9)"; ctx.lineWidth = 5; ctx.setLineDash([26, 18]);
    ctx.strokeRect(8, 8, 584, 832); ctx.setLineDash([]);
    ctx.strokeStyle = "rgba(255,210,63,.85)"; ctx.lineWidth = 6; ctx.lineCap = ctx.lineJoin = "round";
    ctx.beginPath(); ctx.moveTo(300, 380); ctx.lineTo(300, 300); ctx.moveTo(268, 330); ctx.lineTo(300, 298); ctx.lineTo(332, 330); ctx.stroke();
    p.yazi(ad, 300, 460, 54, 500, "rgba(255,244,247,.96)", true);
    p.yazi("senden bekleniyor", 300, 520, 32, 400, "rgba(255,210,63,.85)", true);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
  }
  var semaDok = null;
  function semaDokusu() { // alt kâğıtlar: okunmayan şematik form
    if (semaDok) return semaDok;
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
    return (semaDok = kagitYon(doku(c)));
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
    var g = new THREE.BoxGeometry(PW, PT, PD, DAR ? 12 : 20, 1, DAR ? 16 : 26), p = g.attributes.position;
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
  var kartonDis = new THREE.MeshStandardMaterial({ map: kartonDokusu("#6e1838"), roughness: 0.84 });
  var kartonIc = new THREE.MeshStandardMaterial({ map: kartonDokusu("#8e2a50"), roughness: 0.88 });
  var FW = 3.5, FD = 2.55;
  var arka = new THREE.Mesh(kartonLevha(FW, FD, [0.55, 1.05, 0.2]), kartonDis);
  arka.position.y = 0.022; arka.castShadow = arka.receiveShadow = true;
  dosya.add(arka);

  // Sırt: kapakla arka levhayı birleştiren yumuşak büküm.
  var KAPAK_ACI = THREE.MathUtils.degToRad(158), SR = 0.03;
  var mentese = new THREE.Group();
  mentese.position.set(-FW / 2, 0.045 - SR, 0);
  dosya.add(mentese);
  var bukum = new THREE.Mesh(new THREE.CylinderGeometry(SR, SR, FD - 0.08, DAR ? 16 : 24, 1, true), kartonDis);
  bukum.geometry.rotateX(Math.PI / 2);
  bukum.position.copy(mentese.position);
  bukum.castShadow = bukum.receiveShadow = true;
  dosya.add(bukum);
  var kapak = new THREE.Mesh(kartonLevha(FW - 0.04, FD - 0.02, null), kartonIc);
  kapak.position.set((FW - 0.04) / 2, -SR, 0);
  kapak.castShadow = kapak.receiveShadow = true;
  mentese.add(kapak);

  var BAZ = -68;
  dosya.rotation.y = THREE.MathUtils.degToRad(BAZ);
  dosya.position.set(0.2, 0, 0.9);

  // Kapağın iç yüzünde kâğıt etiket: "Staj dosyası", ad ve evrak no.
  function etiketEkle(ad, no) {
    var t = tuval(640, 240), x = t[1], p = kalem(x);
    var ciz = function () {
      x.setTransform(1, 0, 0, 1, 0, 0);
      x.fillStyle = "#ece5d6"; x.fillRect(0, 0, 640, 240); gurultu(x, 640, 240, 6);
      x.strokeStyle = "rgba(60,52,44,.25)"; x.lineWidth = 2; x.strokeRect(14, 14, 612, 212);
      p.yazi("Staj dosyası", 44, 66, 26, 400, GRI);
      p.yazi(String(ad || "").slice(0, 22), 44, 136, 58, 600, INK);
      if (no) p.yazi("Evrak no " + no, 44, 192, 30, 500, "#5b5248");
      d.needsUpdate = true;
    };
    var d = doku(t[0]);
    ciz(); fontBekleyenler.push(ciz);
    var g = new THREE.PlaneGeometry(1.6, 0.6);
    g.rotateX(Math.PI / 2); // yüzü kapağın alt yüzüne (açıkken yukarıya) baksın
    var e = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ map: d, roughness: 0.95 }));
    e.position.set(0.55, -0.0075, 0.05);
    e.rotation.y = Math.PI / 2;
    e.receiveShadow = true;
    kapak.add(e);
  }

  // ---------- kâğıtlar ----------
  var kenarMat = new THREE.MeshStandardMaterial({ color: "#d8d0c2", roughness: 1 });
  var fontBekleyenler = [];
  var OLCEK = DAR ? 1.2 : 2;
  // Üstte okunan kâğıdın yüzü: ciz(ctx) ile çizilir, yazı tipi gelince yeniden çizilir.
  function belgeMalzemesi(ciz) {
    var t = tuval(600 * OLCEK, 848 * OLCEK), d = kagitYon(doku(t[0]));
    var yenile = function () { ciz(t[1]); d.needsUpdate = true; };
    yenile(); fontBekleyenler.push(yenile);
    return new THREE.MeshStandardMaterial({ map: d, roughness: 0.92 });
  }
  function sonPoz(i, enUst) {
    return { x: 0.1 + Math.sin(i * 2.1) * 0.06, y: 0.062 + i * 0.0085, z: 0.05 + Math.cos(i * 1.3) * 0.05, r: (Math.sin(i * 4.7) * 2.2 - (enUst ? 3.5 : 0)) * Math.PI / 180 };
  }
  // i: istifteki sıra (0 en alt), n: toplam. yuz verilmezse okunmayan şematik form.
  function kagitYap(yuz, i, n) {
    var enUst = i === n - 1;
    yuz = yuz || new THREE.MeshStandardMaterial({ map: semaDokusu(), roughness: 0.94, color: new THREE.Color().setScalar(0.97 - (n - 2 - i) * 0.012) });
    var k = new THREE.Mesh(kagitGeo(enUst ? 0.07 : 0.02 + i * 0.006, i * 1.7), [kenarMat, kenarMat, yuz, kenarMat, kenarMat, kenarMat]);
    k.userData.son = sonPoz(i, enUst);
    k.castShadow = k.receiveShadow = true;
    return k;
  }
  // Ataş: form koordinatı (px) → kâğıdın yerel koordinatı.
  function formdan(fx, fy, y) { return V(-PW / 2 + fy / 848 * PW, y, PD / 2 - fx / 600 * PD); }
  function atasEkle(k) {
    var x0 = 452, ap = [];
    var duzCizgi = function (x1, y1, x2, y2) { for (var j = 1; j <= 6; j++) ap.push([x1 + (x2 - x1) * j / 6, y1 + (y2 - y1) * j / 6]); };
    var yay = function (cx, cy, r, a1, a2) { for (var j = 1; j <= 10; j++) { var a = a1 + (a2 - a1) * j / 10; ap.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]); } };
    ap.push([x0 - 4, 42]);
    duzCizgi(x0 - 4, 42, x0 - 4, 4); yay(x0 + 2, 4, 6, Math.PI, 2 * Math.PI);
    duzCizgi(x0 + 8, 4, x0 + 8, 70); yay(x0 - 1, 70, 9, 0, Math.PI);
    duzCizgi(x0 - 10, 70, x0 - 10, -8); yay(x0 - 3.5, -8, 6.5, Math.PI, 2 * Math.PI);
    duzCizgi(x0 + 3, -8, x0 + 3, 52);
    var egri = new THREE.CatmullRomCurve3(ap.map(function (n, j) { return formdan(n[0], n[1], PT / 2 + 0.006 + (j > 36 && j < 70 ? 0.0025 : 0)); }));
    var atas = new THREE.Mesh(new THREE.TubeGeometry(egri, DAR ? 110 : 180, 0.0048, DAR ? 6 : 8, false),
      new THREE.MeshStandardMaterial({ color: "#c8c6c0", metalness: 1, roughness: 0.28, envMapIntensity: 3.5 }));
    atas.castShadow = true;
    k.add(atas);
  }

  // ---------- masa ----------
  var masa = new THREE.Mesh(new THREE.PlaneGeometry(40, 40), new THREE.ShadowMaterial({ color: "#1a0010", opacity: 0.42 }));
  masa.rotation.x = -Math.PI / 2; masa.receiveShadow = true;
  scene.add(masa);
  (function () { // temas gölgesi
    var t = tuval(256, 256), c = t[0], x = t[1];
    var gr = x.createRadialGradient(128, 128, 10, 128, 128, 128);
    gr.addColorStop(0, "rgba(26,0,14,.5)"); gr.addColorStop(0.6, "rgba(26,0,14,.2)"); gr.addColorStop(1, "rgba(26,0,14,0)");
    x.fillStyle = gr; x.fillRect(0, 0, 256, 256);
    var temas = new THREE.Mesh(new THREE.PlaneGeometry(FW * 1.35, FD * 1.45), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false }));
    temas.rotation.x = -Math.PI / 2; temas.position.y = 0.002;
    dosya.add(temas);
  })();

  // ---------- ışık ----------
  scene.add(new THREE.HemisphereLight("#fff6ee", "#2a0716", 0.22));
  var anaIsik = new THREE.SpotLight("#fff3ea", 270, 30, THREE.MathUtils.degToRad(24), 1, 2);
  anaIsik.position.set(-2.6, 9.5, 2.2); anaIsik.target.position.set(0.8, 0, 0.3);
  anaIsik.castShadow = true; anaIsik.shadow.mapSize.set(DAR ? 1024 : 2048, DAR ? 1024 : 2048);
  anaIsik.shadow.bias = -0.0004; anaIsik.shadow.normalBias = 0.02;
  anaIsik.shadow.camera.near = 4; anaIsik.shadow.camera.far = 16;
  scene.add(anaIsik, anaIsik.target);
  var kenarIsik = new THREE.DirectionalLight("#ff4fa0", 4); // arkadan alçak fuşya: istifin ve karton kenarlarının çizgisi
  kenarIsik.position.set(1.5, 0.12, -7);
  scene.add(kenarIsik);
  var dolgu = new THREE.DirectionalLight("#ffb3cf", 0.2);
  dolgu.position.set(5, 3, -2);
  var on = new THREE.DirectionalLight("#fff6ea", 0.6); // önden yumuşak: kapağın içi ve kâğıdın kremi okunsun
  on.position.set(1, 5, 9);
  scene.add(dolgu, on);

  // ---------- poz yardımcıları ----------
  function yumusak(t) { return 1 - Math.pow(1 - t, 3); }
  function icDis(t) { return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }
  // Girişte kâğıt sırayla dosyaya iner; 0–1 arası ilerlemeyi döndürür.
  function inis(k, i, t) {
    var s = k.userData.son, p = yumusak(Math.min(1, Math.max(0, (t - i * 110) / 900)));
    k.position.set(s.x - (1 - p) * 0.25, s.y + (1 - p) * 1.4, s.z - (1 - p) * 0.3);
    k.rotation.set(0, s.r + (1 - p) * 0.12 * (i % 2 ? 1 : -1), (1 - p) * 0.05);
    k.visible = p > 0;
    return p;
  }
  var acilis = 1; // 0 → 1: dosya biraz dönük ve havadan masaya iner
  function kapakPozu(t) {
    acilis = yumusak(Math.min(1, t / 1300));
    var kp = yumusak(Math.min(1, t / 1100));
    mentese.rotation.z = THREE.MathUtils.lerp(KAPAK_ACI - 0.5, KAPAK_ACI, kp);
    return kp >= 1;
  }
  function yonelt(x, y, kx, ky) {
    var g = 1 - acilis;
    dosya.rotation.y = THREE.MathUtils.degToRad(BAZ + y * ky - g * 16);
    dosya.rotation.x = THREE.MathUtils.degToRad(x * kx + g * 6);
    dosya.position.y = g * 0.7; // yukarıdan masaya iner
  }

  var S = {
    THREE: THREE, renderer: renderer, scene: scene, camera: camera, kutu: kutu, canvas: canvas,
    dosya: dosya, arka: arka, kapak: kapak, PW: PW, PD: PD, PT: PT, DAR: DAR, W: 1, H: 1, ciz: true,
    V: V, tuval: tuval, doku: doku, gurultu: gurultu, kagitYon: kagitYon, kalem: kalem, kivir: kivir,
    ek1Ciz: ek1Ciz, kabulCiz: kabulCiz, defterCiz: defterCiz, hayaletCiz: hayaletCiz,
    belgeMalzemesi: belgeMalzemesi, kagitYap: kagitYap, sonPoz: sonPoz, atasEkle: atasEkle,
    etiketEkle: etiketEkle, kenarMat: kenarMat, fontBekleyenler: fontBekleyenler,
    yumusak: yumusak, icDis: icDis, inis: inis, kapakPozu: kapakPozu, yonelt: yonelt,
    uyandir: function () {}
  };

  // ---------- döngü: yalnız bir şey değişirken çizer ----------
  // adim(now) her karede çağrılır; true dönerse bir sonraki kare istenir.
  S.dongu = function (adim) {
    var rafId = null, ilkKare = true;
    function kare(now) {
      if (document.hidden) { rafId = null; return; }
      var devam = adim(now);
      if (devam || S.ciz) {
        renderer.render(scene, camera); S.ciz = false;
        if (ilkKare) { ilkKare = false; kutu.classList.add("canli"); }
      }
      rafId = devam ? requestAnimationFrame(kare) : null;
    }
    S.uyandir = function () { S.ciz = true; if (rafId === null && !document.hidden) rafId = requestAnimationFrame(kare); };
    document.addEventListener("visibilitychange", S.uyandir);
    return S.uyandir;
  };

  // ---------- boyut: yerlesim(W, H) kamerayı ve dosyayı sayfaya göre yerleştirir ----------
  S.boyutla = function (yerlesim) {
    function boyut() {
      var W = S.W = kutu.clientWidth || 1, H = S.H = kutu.clientHeight || 1;
      renderer.setSize(W, H, false);
      camera.aspect = W / H;
      yerlesim(W, H);
      camera.updateProjectionMatrix();
      camera.updateMatrixWorld();
      S.ciz = true;
    }
    new ResizeObserver(function () { boyut(); S.uyandir(); }).observe(kutu);
    boyut();
  };

  document.fonts.load("600 16px " + FONT).then(function () { return document.fonts.load("400 13px " + FONT); }).then(function () {
    fontBekleyenler.forEach(function (f) { f(); }); S.uyandir();
  });
  return S;
};
