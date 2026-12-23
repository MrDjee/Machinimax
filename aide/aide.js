// Aide integree (2026-12-22) : bouton « ? Aide » et panneau, charges par atelier, createur, montage et starmaker.
// Textes : aide/<langue>.md (format decrit en tete de aide/fr.md), servis par /aide/textes (atelier.py). Touche F1.
(() => {
  const T = trad, corps = document.body;
  const css = document.createElement("style");
  css.textContent = `
  .boutonAide { font-weight: 600; white-space: nowrap; }
  .boutonAide.coin { position: absolute; right: 12px; top: 8px; z-index: 5; padding: 6px 12px; }
  .coinAide { position: absolute; right: 8px; top: 8px; display: flex; gap: 8px; z-index: 5; }
  .ecranChoix .haut .boutonAide { font-size: 17px; padding: 9px 16px; border-radius: 4px; }
  #panneauAide, #panneauAide * { box-sizing: border-box; }
  #panneauAide { color-scheme: dark; position: fixed; top: 0; bottom: 0; right: 0; width: min(430px, 92vw); z-index: 900; display: none; flex-direction: column;
    background: #20242b; color: #e6e8ec; border-left: 1px solid #3a404b; box-shadow: -8px 0 28px #000a; font: 14px/1.5 "Segoe UI", system-ui, sans-serif; text-align: left; }
  #panneauAide.ouvert { display: flex; }
  #panneauAide.gauche { right: auto; left: 0; border-left: 0; border-right: 1px solid #3a404b; box-shadow: 8px 0 28px #000a; }
  #panneauAide .barre { display: flex; gap: 6px; padding: 10px; border-bottom: 1px solid #3a404b; background: #1a1d22; }
  #panneauAide .barre input { flex: 1; min-width: 0; font: inherit; padding: 6px 9px; background: #15181d; color: inherit; border: 1px solid #3a404b; border-radius: 4px; }
  #panneauAide button { font: inherit; padding: 5px 10px; background: #2f343d; color: inherit; border: 1px solid #3a404b; border-radius: 4px; cursor: pointer; }
  #panneauAide button:hover { border-color: #5b9cff; }
  #panneauAide :focus-visible { outline: 2px solid #5b9cff; outline-offset: 1px; }
  #panneauAide .texte { flex: 1; overflow: auto; padding: 14px 18px 40px; user-select: text; }
  #panneauAide h2 { all: unset; display: block; font-size: 20px; font-weight: 600; margin: 0 0 8px; }
  #panneauAide h3 { all: unset; display: block; font-size: 15px; font-weight: 600; color: #8fbaff; margin: 20px 0 6px; scroll-margin-top: 10px; }
  #panneauAide h3.trouve { background: #5b9cff33; border-radius: 3px; }
  #panneauAide p { margin: 0 0 10px; color: inherit; font-size: inherit; }
  #panneauAide ul, #panneauAide ol { margin: 0 0 10px; padding-left: 22px; }
  #panneauAide li { margin: 4px 0; }
  #panneauAide b { color: #fff; font-weight: 600; }
  #panneauAide kbd { font: 12px Consolas, monospace; background: #15181d; border: 1px solid #4a515e; border-bottom-width: 2px; border-radius: 4px; padding: 1px 6px; white-space: nowrap; }
  #panneauAide a { color: #8fbaff; cursor: pointer; text-decoration: underline; }
  #panneauAide .sommaire button { display: block; width: 100%; text-align: left; margin: 4px 0; }
  #panneauAide .sommaire small { display: block; color: #aab2c0; }
  #panneauAide .sommaire .ici { border-color: #5b9cff; background: #26364f; }`;
  document.head.appendChild(css);

  const $e = (nom, o = {}, ...enfants) => { const e = Object.assign(document.createElement(nom), o); e.append(...enfants); return e; };
  const cherche = $e("input", { type: "search", placeholder: T("aide.rechercher") }), texte = $e("div", { className: "texte", tabIndex: -1 });
  const retour = $e("button", { textContent: "☰", title: T("aide.sommaire") }), cote = $e("button", { textContent: "⇄", title: T("aide.cote") }), fermer = $e("button", { textContent: "✕", title: T("aide.fermer") });
  for (const b of [retour, cote, fermer]) b.setAttribute("aria-label", b.title);
  cherche.setAttribute("aria-label", T("aide.rechercher"));
  const panneau = $e("aside", { id: "panneauAide" }, $e("div", { className: "barre" }, retour, cherche, cote, fermer), texte);
  panneau.setAttribute("aria-label", T("aide.titre"));
  // Panneau isole (shadow DOM) : les styles des pages (listes, aside, boutons) ne l'atteignent pas.
  const hote = $e("div", { id: "aideIntegree" }), ombre = hote.attachShadow({ mode: "open" });
  ombre.append(css.cloneNode(true), panneau); corps.appendChild(hote);

  let pages = null, avant = null;
  const html = s => s.replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  // [[cle]] : libelle du logiciel ; {Ctrl+S} : touche ; [texte](page) : lien ; **gras**.
  const clavier = s => s.replace(/\{touche:([A-Z])\}/g, (m, k) => "{" + nomTouche(k) + "}");
  const ligne = s => html(clavier(s)).replace(/\[\[([\w.]+)\]\]/g, (m, k) => "<b>" + html(T(k)) + "</b>").replace(/\{([^{}]+)\}/g, "<kbd>$1</kbd>")
    .replace(/\[([^\]]+)\]\(([\w-]+)\)/g, '<a data-page="$2" tabindex="0" role="link">$1</a>').replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
  const brut = s => clavier(s).replace(/\[\[([\w.]+)\]\]/g, (m, k) => T(k)).replace(/[{}*]/g, "").replace(/\[([^\]]+)\]\([\w-]+\)/g, "$1");
  const simple = s => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[’]/g, "'");
  function analyser(source) {
    const out = [];
    for (const l of source.replace(/<!--[\s\S]*?-->/g, "").split(/\r?\n/)) {
      if (l.startsWith("# ")) { const [id, titre, groupe] = l.slice(2).split("|").map(x => x.trim()); out.push({ id, titre, groupe, sections: [{ titre: "", lignes: [] }] }); }
      else if (!out.length) continue;
      else if (l.startsWith("## ")) out[out.length - 1].sections.push({ titre: l.slice(3).trim(), lignes: [] });
      else out[out.length - 1].sections[out[out.length - 1].sections.length - 1].lignes.push(l);
    }
    return out;
  }
  function rendre(lignes) {
    let h = "", liste = "";
    const finir = () => { if (liste) h += "</" + liste + ">"; liste = ""; };
    for (const l of lignes) {
      const m = /^(-|\d+\.) (.*)/.exec(l), sorte = m && (m[1] === "-" ? "ul" : "ol");
      if (!l.trim()) continue;
      if (liste !== (sorte || "")) { finir(); if (sorte) h += "<" + (liste = sorte) + ">"; }
      h += m ? "<li>" + ligne(m[2]) + "</li>" : "<p>" + ligne(l) + "</p>";
    }
    finir(); return h;
  }
  async function charger() {
    if (!pages) { const r = await fetch("/aide/textes"); if (!r.ok) throw new Error(r.status); pages = analyser(await r.text()); }
    return pages;
  }
  // Page de l'ecran ou l'on est.
  function pageIci() {
    const chemin = location.pathname, d = corps.dataset;
    if (chemin === "/montage") return "montage";
    if (chemin === "/starmaker") return "starmaker";
    if (chemin === "/createur") return { tenus: "createur-effets", effets: "createur-effets", objets: "objets", ambiance: "ambiance", camera: "camera" }[d.page === "scene" ? d.onglet : ""] || "createur";
    if (d.ecran === "principal") return corps.classList.contains("filmVide") ? "demarrer" : { objets: "objets", ambiance: "ambiance", camera: "camera" }[d.onglet] || "atelier";
    return { decors: "scenes", scenes: "scenes", tetes: "acteurs", stars: "starmanager", relookage: "relookage", costumes: "relookage", objets: "objets", mods: "mods", modeles: "mods" }[d.ecran] || "demarrer";
  }
  function montrer(id, section) {
    const p = pages.find(x => x.id === id) || pages[0];
    texte.innerHTML = "<h2>" + html(p.titre) + "</h2>" + p.sections.map(s => (s.titre ? "<h3>" + ligne(s.titre) + "</h3>" : "") + rendre(s.lignes)).join("");
    texte.dataset.page = p.id; texte.scrollTop = 0;
    const v = { demarrer: visites("film"), createur: visites("creation") }[p.id];
    if (v && v.length) texte.querySelector("p").after($e("div", { className: "sommaire" }, ...v));
    if (section) { const h = texte.querySelectorAll("h3")[section - 1]; if (h) { h.classList.add("trouve"); h.scrollIntoView(); } }
  }
  const bouton = (p, sous, section, ici) => $e("button", { className: ici ? "ici" : "", onclick: () => montrer(p.id, section) }, p.titre, ...(sous ? [$e("small", { textContent: sous })] : []));
  // Visites guidees (visite.js, dans l'atelier) : le film depuis l'atelier, la scene aussi depuis le Scene Creator.
  function visites(laquelle) {
    let v = null; try { v = window.visiteMachinimax || (location.pathname === "/createur" && window.parent.visiteMachinimax); } catch (e) {}
    if (!v) return [];
    return [["film", "visite.lancer", "visite.lancer_aide"], ["creation", "visite.c_lancer", "visite.c_lancer_aide"]].filter(([n]) => (!laquelle || n === laquelle) && (n === "creation" || window.visiteMachinimax))
      .map(([n, titre, aide]) => $e("button", { className: "ici", onclick: () => v.lancer(n) }, "▶ " + T(titre), $e("small", { textContent: T(aide) })));
  }
  function sommaire() {
    texte.innerHTML = ""; delete texte.dataset.page;
    const s = $e("div", { className: "sommaire" }, $e("h2", { textContent: T("aide.titre") })), ici = pages.find(p => p.id === pageIci());
    if (ici) s.append(bouton(ici, T("aide.cet_ecran"), 0, true));
    s.append(...visites());
    let groupe = null;
    for (const p of pages) { if (p.groupe !== groupe) s.append($e("h3", { textContent: groupe = p.groupe })); s.append(bouton(p)); }
    texte.append(s); texte.scrollTop = 0;
  }
  function chercher() {
    const mots = simple(cherche.value).split(/\s+/).filter(Boolean);
    if (!mots.length) return sommaire();
    const trouves = [];
    for (const p of pages) p.sections.forEach((s, i) => {
      const plein = s.lignes.map(brut).filter(l => l.trim()), tout = simple((i ? "" : p.titre + " ") + brut(s.titre) + " " + plein.join(" "));
      if (!mots.every(m => tout.includes(m))) return;
      const titre = simple(p.titre + " " + brut(s.titre)), l = plein.find(x => mots.some(m => simple(x).includes(m))) || plein[0] || "";
      trouves.push({ p, i, note: mots.filter(m => titre.includes(m)).length, sous: (s.titre ? brut(s.titre) + " – " : "") + l.replace(/^(-|\d+\.) /, "").slice(0, 110) });
    });
    trouves.sort((a, b) => b.note - a.note);
    texte.innerHTML = ""; delete texte.dataset.page;
    texte.append($e("div", { className: "sommaire" }, ...(trouves.length ? trouves.slice(0, 25).map(t => bouton(t.p, t.sous, t.i)) : [$e("p", { textContent: T("aide.rien", { mots: cherche.value }) })])));
  }
  async function ouvrir(id) {
    if (!panneau.classList.contains("ouvert")) avant = document.activeElement; panneau.classList.add("ouvert"); cherche.value = "";
    try { await charger(); montrer(typeof id === "string" ? id : pageIci()); } catch (e) { texte.textContent = T("aide.erreur"); }
    cherche.focus();
  }
  function clore() { panneau.classList.remove("ouvert"); if (avant && avant.isConnected) avant.focus(); }
  const basculer = () => panneau.classList.contains("ouvert") ? clore() : ouvrir();
  window.aideMachinimax = { ouvrir, fermer: clore };
  retour.onclick = () => { cherche.value = ""; if (pages) sommaire(); };
  cote.onclick = () => panneau.classList.toggle("gauche");
  fermer.onclick = clore;
  cherche.oninput = () => { if (pages) chercher(); };
  texte.addEventListener("click", e => { const a = e.target.closest("a[data-page]"); if (a) montrer(a.dataset.page); });
  // Le clavier du panneau reste au panneau : aucun raccourci de l'ecran ne part pendant une recherche.
  panneau.addEventListener("keydown", e => {
    if (e.code === "F1") return;
    e.stopPropagation();
    if (e.key === "Escape") { e.preventDefault(); clore(); }
    else if (e.key === "Enter" && e.target.matches("a[data-page]")) montrer(e.target.dataset.page);
    else if (e.key === "Enter" && e.target === cherche) { const b = texte.querySelector(".sommaire button"); if (b && cherche.value.trim()) b.click(); }
  });
  const f1 = e => { if (e.code === "F1") { e.preventDefault(); e.stopPropagation(); if (!document.querySelector("dialog[open]")) basculer(); } };
  addEventListener("keydown", f1, true);
  // La vue 3D et le mannequin ont le clavier quand on y a clique : F1 y marche aussi. Les outils en plein ecran ont leur propre aide.
  document.querySelectorAll("iframe").forEach(f => {
    const poser = () => { try { const w = f.contentWindow; if (w.location.href !== "about:blank" && !w.aideMachinimax && !w.aideF1) { w.aideF1 = true; w.addEventListener("keydown", f1, true); } } catch (e) {} };
    if (!f.closest("#ecranOutil")) { f.addEventListener("load", poser); poser(); }
  });

  // Boutons : dans le bandeau de l'ecran, ou dans son coin en haut a droite.
  const poser = (parent, avantQui, classe = "") => { if (parent) parent.insertBefore($e("button", { type: "button", className: "boutonAide " + classe, textContent: "? " + T("aide.titre"), title: T("aide.bouton"), onclick: basculer }), avantQui || null); };
  const $i = id => document.getElementById(id);
  if ($i("menuLangue")) {
    poser($i("menuLangue").parentNode, $i("menuLangue"));
    poser(document.querySelector("#ecranAccueil .droite"));
    document.querySelectorAll(".ecranChoix .haut > button.danger").forEach(q => poser(q.parentNode, q.nextSibling));
    // Star Manager et Mods : Quitter est dans le coin ; les deux boutons s'y rangent cote a cote.
    for (const q of [$i("quitterStars"), $i("quitterMods")]) if (q) {
      const coin = $e("div", { className: "coinAide" }); q.parentNode.appendChild(coin); poser(coin); coin.appendChild(q); q.style.position = "static";
    }
    poser($i("ecranNom"), null, "coin");
    const r = document.querySelector(".hautRelook"); if (r) { r.style.position = "relative"; poser(r, null, "coin relook"); }
    new MutationObserver(() => { if (corps.dataset.ecran === "outil" && panneau.classList.contains("ouvert")) clore(); }).observe(corps, { attributes: true, attributeFilter: ["data-ecran"] });
  } else { const q = $i("quitterOutil") || $i("quitter"); if (q) poser(q.parentNode, q); }
})();
