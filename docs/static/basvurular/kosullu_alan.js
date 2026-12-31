// Koşullu alanlar (W-39): pazartesi dışı başlangıçta gerekçe, Yaz stajı 2'de eski Staj I beyanı.
// JS yoksa alanlar görünür kalır; sunucu kuralı yine denetler.
(() => {
  const bagla = (alanId, kaynakId, gorunur) => {
    const alan = document.getElementById(alanId);
    const kaynak = document.getElementById(kaynakId);
    if (!alan || !kaynak) return;
    const kutu = alan.closest(".alan") || alan;
    const guncelle = () => { kutu.hidden = !gorunur(kaynak.value); };
    kaynak.addEventListener("input", guncelle);
    kaynak.addEventListener("change", guncelle);
    guncelle();
  };
  const pazartesiDegil = (v) => Boolean(v) && new Date(`${v}T12:00:00`).getDay() !== 1;
  const yazStaji2 = (v) => v === "ZORUNLU_2";
  document.addEventListener("DOMContentLoaded", () => {
    bagla("id_baslangic_gerekcesi", "id_baslangic", pazartesiDegil);
    bagla("id_eski_staj1", "id_staj_turu", yazStaji2);
  });
})();

// Geri dönüşsüz işlemler (ret, iptal kabulü) için onay adımı.
document.addEventListener("click", (olay) => {
  const dugme = olay.target.closest("[data-onay]");
  if (dugme && !dugme.disabled && !window.confirm(dugme.dataset.onay)) olay.preventDefault();
});
