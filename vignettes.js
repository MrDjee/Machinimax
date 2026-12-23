// Vignettes photographiees par une vue 3D cachee (vue3d.html?mannequin=1), une seule fois, puis gardees par le serveur
// (/app/mods/vignette) : objets, costumes, coupes et effets du jeu (vignettes.py), elements des mods. Commun a l'atelier, au
// Scene Creator et au StarMaker. Seules les cases visibles (ou presque) sont photographiees : rien ne tourne ecran ferme.
// demander(o, quoi, el, fin) : o = element du catalogue { photo: cle, vignette: adresse ou null } ; quoi = { mesh } | { effet }
// | { genre, tenue, cadre } ; el = case a remplir ; fin(adresse) remplace le remplissage par defaut (image de fond de el).
const Vignettes = (() => {
  let file = [], enCours = false, cadre = null;
  const faites = new Map(), ratees = new Set(), essais = new Map(), pause = ms => new Promise(r => setTimeout(r, ms));
  function vue() {
    if (!cadre) {
      cadre = document.createElement("iframe"); cadre.id = "cadrePhotos"; cadre.tabIndex = -1; cadre.setAttribute("aria-hidden", "true");
      cadre.style.cssText = "position:fixed;left:-2000px;top:0;width:480px;height:480px;border:0;pointer-events:none";
      cadre.src = "/?mannequin=1&etal=0"; document.body.appendChild(cadre);
    }
    return cadre.contentWindow;
  }
  // Prochaine case : une visible, sinon une a moins d'un ecran ; celles d'une grille redessinee ou fermee sont oubliees.
  function suivante() {
    file = file.filter(x => x.el.isConnected);
    let proche = -1;
    for (let i = 0; i < file.length; i++) {
      const r = file[i].el.getBoundingClientRect();
      if (!r.width || !r.height || r.right < 0 || r.left > innerWidth) continue;
      if (r.bottom > 0 && r.top < innerHeight) return file.splice(i, 1)[0];
      if (proche < 0 && r.bottom > -innerHeight && r.top < 2 * innerHeight) proche = i;
    }
    return proche < 0 ? null : file.splice(proche, 1)[0];
  }
  const envoyer = (url, corps) => fetch(url, { method: "POST", body: JSON.stringify(corps) }).then(r => r.json());
  async function prendre(q) {
    const w = vue();
    for (let k = 0; k < 200 && !w.photoEffet; k++) await pause(100);
    if (q.mesh) return w.photoObjet(q.mesh);
    if (q.effet) return w.photoEffet(q.effet);
    const r = await envoyer("/app/mannequin", { tete: q.genre === "f" ? "f" : "m", tenue: q.tenue, film: 0 });
    return r.vue ? w.photoTenue(r.vue, q.cadre) : null;
  }
  function poser(x, url) {
    x.o.vignette = url;
    if (x.fin) return x.fin(url);
    x.el.classList.remove("sans"); x.el.textContent = ""; x.el.style.backgroundImage = "url(\"" + url + "\")";
  }
  async function tourner() {
    if (enCours) return;
    enCours = true;
    await pause(0);     // la page finit de poser ses cases avant la premiere recherche
    try {
      while (file.length) {
        const x = suivante();
        if (!x) { await pause(400); continue; }
        if (faites.has(x.o.photo)) { poser(x, faites.get(x.o.photo)); continue; }
        if (ratees.has(x.o.photo)) continue;
        let url = null;
        try {
          const image = await prendre(x.quoi);
          if (image) url = (await envoyer("/app/mods/vignette", { cle: x.o.photo, image })).url;
        } catch (e) { console.warn("vignette", x.o.photo, e); }
        // Adresse neuve : le navigateur retient l'echec d'une image deja demandee sans succes.
        if (url) { url += "&neuve=1"; faites.set(x.o.photo, url); poser(x, url); } else {
          // Un second essai (vue encore en chargement), puis la case garde son nom.
          const n = (essais.get(x.o.photo) || 0) + 1; essais.set(x.o.photo, n);
          if (n < 2) file.push(x); else ratees.add(x.o.photo);
        }
      }
    } finally { enCours = false; }
  }
  return {
    demander(o, quoi, el, fin) {
      if (!o || !o.photo || o.vignette || ratees.has(o.photo)) return;
      file.push({ o, quoi, el, fin }); tourner();
    }
  };
})();
