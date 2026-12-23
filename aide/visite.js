// Visites guidees « Mon premier film » et « Ma premiere scene » (Scene Creator) (etapes 2 et 3 de l'aide, 2026-12-22), chargees
// par l'atelier seul (le Scene Creator est un de ses cadres). Une visite montre un vrai bouton a
// la fois et avance toute seule quand l'utilisateur a fait le geste : rien n'est fait a sa place, rien n'est bloque.
// Textes : cles visite.* de langues\*.json ([[cle]] : libelle d'un bouton). Etat garde par le serveur (/app/visite).
(() => {
  const $i = id => document.getElementById(id), ecran = () => document.body.dataset.ecran;
  const hote = document.createElement("div"); hote.id = "visiteGuidee";
  const ombre = hote.attachShadow({ mode: "open" });
  ombre.innerHTML = `<style>
  * { box-sizing: border-box; }
  #halo { position: fixed; z-index: 800; border: 3px solid #ffd257; border-radius: 8px; box-shadow: 0 0 0 200vmax #0006, 0 0 18px 4px #ffd25788; pointer-events: none; }
  #halo.clair { box-shadow: 0 0 18px 4px #ffd25788; }
  #bulle { position: fixed; z-index: 801; width: 340px; max-width: calc(100vw - 20px); padding: 14px 16px; background: #20242b; color: #e6e8ec; border: 1px solid #ffd257; border-radius: 8px;
    box-shadow: 0 8px 30px #000b; font: 14px/1.5 "Segoe UI", system-ui, sans-serif; }
  #bulle small { color: #aab2c0; } #bulle h2 { margin: 0 0 6px; font-size: 17px; } #bulle p { margin: 0 0 12px; } #bulle b { color: #fff; }
  .boutons { display: flex; gap: 8px; flex-wrap: wrap; }
  button { font: inherit; padding: 6px 12px; background: #2f343d; color: inherit; border: 1px solid #4a515e; border-radius: 4px; cursor: pointer; }
  button:hover { border-color: #ffd257; } button:focus-visible { outline: 2px solid #5b9cff; outline-offset: 1px; }
  button.principal { background: #ffd257; color: #1d2026; border-color: #ffd257; font-weight: 600; }
  #arreter { margin-left: auto; background: none; border-color: transparent; color: #aab2c0; }
  [hidden] { display: none !important; }
  </style><div id="halo" hidden></div><section id="bulle" role="status" hidden></section>`;
  document.body.appendChild(hote);
  const halo = ombre.getElementById("halo"), bulle = ombre.getElementById("bulle");
  bulle.addEventListener("keydown", e => { if (e.code !== "F1") e.stopPropagation(); });

  const html = s => s.replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  const texte = cle => html(trad(cle)).replace(/\[\[([\w.]+)\]\]/g, (m, k) => "<b>" + html(trad(k)) + "</b>").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
  const cadre = id => { const f = $i(id); try { return f && f.classList.contains("actif") && f.contentDocument || null; } catch (e) { return null; } };
  const outil = () => ["cadreStarmaker", "cadreBanc", "cadreCreateur"].find(cadre);
  const scenes = () => typeof film !== "undefined" && film ? film.scenes.length : 0;
  const acteurs = () => typeof film !== "undefined" && film ? film.roles_film.filter(r => r.acteur).length : 0;
  const dans = (id, sel) => { const f = $i(id); try { return f.contentDocument.querySelector(sel); } catch (e) { return null; } };
  const choixEcran = () => ecran() === "decors" ? { cible: $i("grilleDecors"), cle: "visite.decors", large: true } : ecran() === "scenes" ? { cible: $i("grilleScenes"), cle: "visite.scenes", large: true } : null;

  // Une etape : ici() rend { cible, cle, large } d'apres l'ecran ouvert, ou null hors du chemin (petite bulle de rappel) ;
  // fait() passe a la suivante ; suite : bouton Suivant (etape a lire) ou Passer (etape facultative).
  const FILM = [
    { nom: "projet", entree: () => { depart = typeof film !== "undefined" ? film : null; }, fait: () => ecran() === "principal" && typeof film !== "undefined" && film && film !== depart && !scenes(),
      ici: () => ecran() === "accueil" ? { cible: document.querySelector("#grilleProjets .projet"), cle: "visite.projet" } : ecran() === "nom" ? { cible: $i("nomFilm"), cle: "visite.nom" }
        : ecran() === "principal" ? { cible: $i("projetNouveau"), cle: "visite.projet_atelier" } : null },
    { nom: "decor", fait: () => ecran() === "scenes" || scenes() > 0, ici: () => ecran() === "decors" ? choixEcran() : ecran() === "principal" ? { cible: $i("choixDecor"), cle: "visite.decor" } : null },
    { nom: "scene", fait: () => scenes() > 0 && ecran() === "principal", ici: () => choixEcran() || (ecran() === "principal" ? { cible: $i("choixDecor"), cle: "visite.decor" } : null) },
    { nom: "lecture", suite: "suivant", ici: () => ecran() === "principal" ? { cible: dans("vue", "#lecture"), cle: "visite.lecture", clair: true } : null },
    { nom: "acteur", suite: "passer", entree: () => { depart = acteurs(); }, fait: () => acteurs() > depart && ecran() === "principal", ici: () => {
      if (ecran() === "stars") return { cible: $i("grilleStars"), cle: "visite.stars", large: true };
      if (outil() === "cadreStarmaker") return { cible: dans("cadreStarmaker", "#sauver"), cle: "visite.starmaker", clair: true };
      if (ecran() !== "principal") return null;
      return document.body.dataset.onglet === "distribution" ? { cible: document.querySelector("#distribution .acteurFilm button"), cle: "visite.acteur" }
        : { cible: document.querySelector('#ongletsInspecteur [data-onglet="distribution"]'), cle: "visite.onglet" }; } },
    { nom: "suite", suite: "passer", entree: () => { depart = scenes(); }, fait: () => scenes() > depart && ecran() === "principal", ici: () => choixEcran() || (ecran() === "principal" ? { cible: $i("ajouterScene"), cle: "visite.suite" } : null) },
    { nom: "enregistrer", suite: "passer", entree: () => { depart = false; }, clic: "projetEnregistrer", fait: () => depart === true, ici: () => ecran() === "principal" ? { cible: $i("projetEnregistrer"), cle: "visite.enregistrer" } : null },
    { nom: "banc", fait: () => outil() === "cadreBanc", ici: () => ecran() === "principal" ? { cible: $i("banc"), cle: "visite.banc" } : null },
    { nom: "regarder", suite: "suivant", ici: () => outil() === "cadreBanc" ? { cible: dans("cadreBanc", "#lecture"), cle: "visite.regarder", clair: true } : ecran() === "principal" ? { cible: $i("banc"), cle: "visite.banc" } : null },
    { nom: "exporter", suite: "suivant", ici: () => outil() === "cadreBanc" ? { cible: dans("cadreBanc", "#exporter"), cle: "visite.exporter" } : ecran() === "principal" ? { cible: $i("banc"), cle: "visite.banc" } : null },
    { nom: "fin", ici: () => ({ cible: null, cle: "visite.fin" }) },
  ];
  // Scene Creator : etat lu par etatCreateur() (createur.html), null tant qu'il n'est pas ouvert et pret.
  const creat = () => { const d = cadre("cadreCreateur"); try { return d && d.defaultView.etatCreateur ? d.defaultView.etatCreateur() : null; } catch (e) { return null; } };
  const la = sel => dans("cadreCreateur", sel);
  const gestes = c => c.roles.reduce((t, a) => t + a.blocs.filter(b => !["trajet", "tour", "attente", "partenaire"].includes(b.type)).length, 0);
  const trajets = c => c.roles.reduce((t, a) => t + a.blocs.filter(b => b.type === "trajet" && b.points.length).length, 0);
  // Le Scene Creator est ferme, ou revenu a la liste des scenes : on y ramene d'abord.
  const dansScene = suite => () => {
    const c = creat();
    if (!c) return ecran() === "principal" ? { cible: $i("ouvrirCreateur"), cle: "visite.c_revenir" } : ecran() === "accueil" ? { cible: $i("accueilCreateur"), cle: "visite.c_revenir" } : null;
    return c.page !== "scene" ? { cible: la("#grilleScenes"), cle: "visite.c_rouvrir", large: true } : suite(c);
  };
  const ongletRoles = suite => dansScene(c => c.onglet === "roles" ? suite(c) : { cible: la('#onglets [data-onglet="roles"]'), cle: "visite.c_onglet" });
  const compte = f => () => { const c = creat(); depart = c ? f(c) : 0; };
  const plus = f => () => { const c = creat(); return !!c && c.page === "scene" && !c.trace && f(c) > depart; };
  const CREATION = [
    { nom: "ouvrir", fait: () => { const c = creat(); return !!c && !!c.page; },
      ici: () => ecran() === "accueil" ? { cible: $i("accueilCreateur"), cle: "visite.c_ouvrir" } : ecran() === "principal" ? { cible: $i("ouvrirCreateur"), cle: "visite.c_ouvrir" } : outil() === "cadreCreateur" ? { cible: null, cle: "visite.c_charge", large: true } : null },
    { nom: "nouvelle", entree: () => { depart = creat().page === "scene" ? "ancienne" : ""; }, fait: () => { const c = creat(); if (c && c.page === "scenes") depart = ""; return !!c && c.page === "scene" && !depart; },
      ici: () => {
        const c = creat(); if (!c) return dansScene()();
        if (c.page === "scene") return { cible: la("#ouvrirScenes"), cle: "visite.c_mes_scenes" };
        const boite = la("#boite[open]"), choix = la("#choix[open]");
        if (boite) return { cible: [...boite.querySelectorAll("#boiteBoutons button")].find(b => b.textContent === trad("creat.depart_modele")), cle: "visite.c_modele" };
        if (choix) return { cible: choix, cle: choix.dataset.sorte === "modele" ? "visite.c_choix_modele" : "visite.c_choix_decor", large: true };
        return { cible: la("#grilleScenes .nouvelle"), cle: "visite.c_nouvelle" };
      } },
    { nom: "regarder", suite: "suivant", ici: dansScene(() => ({ cible: la("#jouer"), cle: "visite.c_regarder", clair: true })) },
    { nom: "personnage", suite: "passer", entree: compte(c => c.roles.length), fait: plus(c => c.roles.length), ici: ongletRoles(() => ({ cible: la("#ajouterRole"), cle: "visite.c_personnage" })) },
    { nom: "geste", suite: "passer", entree: compte(gestes), fait: plus(gestes), ici: dansScene(c => c.choisi < 0 ? { cible: la("#roles"), cle: "visite.c_choisir_role" } : { cible: la("#gauche"), cle: "visite.c_geste", clair: true }) },
    { nom: "enchainer", suite: "passer", entree: compte(gestes), fait: plus(gestes), ici: dansScene(c => c.choisi < 0 ? { cible: la("#roles"), cle: "visite.c_choisir_role" }
      : c.recherche ? { cible: la("#recherche"), cle: "visite.c_vider", clair: true } : { cible: la("#liste"), cle: "visite.c_enchainer", clair: true }) },
    { nom: "trajet", suite: "passer", entree: compte(trajets), fait: plus(trajets), ici: dansScene(c => c.trace ? { cible: la("#consigne"), cle: "visite.c_tracer", large: true }
      : c.choisi < 0 ? { cible: la("#roles"), cle: "visite.c_choisir_role" } : { cible: la("#plusTrajet"), cle: "visite.c_trajet" }) },
    { nom: "temps", suite: "suivant", ici: dansScene(() => ({ cible: la("#defile"), cle: "visite.c_temps", clair: true })) },
    { nom: "garder", suite: "passer", entree: compte(c => c.enregistrements), fait: plus(c => c.enregistrements), ici: dansScene(() => ({ cible: la("#enregistrer"), cle: "visite.c_enregistrer" })) },
    // Ouvert depuis un film : la scene peut y entrer ; depuis l'accueil, on dit seulement ou la retrouver.
    { nom: "au_film", suite: "suivant", entree: () => { depart = scenes(); }, fait: () => ecran() === "principal" && scenes() > depart, ici: () => {
      const c = creat(); if (!c || c.page !== "scene") return { cible: null, cle: "visite.c_plus_tard" };
      const b = la("#ajouterAuFilm"); return b && !b.hidden ? { cible: b, cle: "visite.c_au_film" } : { cible: null, cle: "visite.c_plus_tard" }; } },
    { nom: "fin", ici: () => ({ cible: null, cle: "visite.c_fin" }) },
  ];
  const VISITES = { film: FILM, creation: CREATION };
  let nom = "film", ETAPES = FILM;
  let n = -1, depart = null, montre = "", minuterie = null;

  function garder(etat) { fetch("/app/visite", { method: "POST", body: JSON.stringify({ etat }) }).catch(() => {}); }
  function aller(i) { n = i; montre = ""; const e = ETAPES[n]; if (e.entree) e.entree(); if (e.nom === "fin" && nom === "film") garder("finie"); suivre(); }
  function lancer(laquelle = "film") {
    nom = VISITES[laquelle] ? laquelle : "film"; ETAPES = VISITES[nom];
    const h = $i("bienvenue"); if (h) h.remove();
    for (const w of [window, outil() && cadre(outil()).defaultView]) if (w && w.aideMachinimax) w.aideMachinimax.fermer();
    clearInterval(minuterie); minuterie = setInterval(suivre, 250);
    // Film deja ouvert et encore vide : la visite part de lui.
    aller(nom === "film" && ecran() === "principal" && !scenes() ? 1 : 0);
  }
  function arreter() { clearInterval(minuterie); n = -1; halo.hidden = bulle.hidden = true; if (nom === "film") garder("finie"); }
  // Rectangle d'un element, dans la fenetre de l'atelier (l'element peut etre dans un cadre).
  function rectangle(e) {
    if (!e || !e.isConnected) return null;
    let r = e.getBoundingClientRect(), x = r.left, y = r.top, w = e.ownerDocument.defaultView;
    if (!r.width || !r.height) return null;
    while (w && w !== window && w.frameElement) { const f = w.frameElement.getBoundingClientRect(); x += f.left; y += f.top; w = w.parent; }
    return { x, y, l: r.width, h: r.height };
  }
  function placer(r, large) {
    const L = innerWidth, H = innerHeight, b = bulle.getBoundingClientRect(), m = 14, borne = (v, max) => Math.max(8, Math.min(v, max - 8));
    let x, y;
    if (!r) { x = (L - b.width) / 2; y = (H - b.height) / 2; }
    else if (large) { x = L - b.width - 24; y = H - b.height - 24; }
    else if (r.y + r.h + m + b.height < H) { x = r.x + r.l / 2 - b.width / 2; y = r.y + r.h + m; }
    else if (r.y - m - b.height > 0) { x = r.x + r.l / 2 - b.width / 2; y = r.y - m - b.height; }
    else if (r.x + r.l + m + b.width < L) { x = r.x + r.l + m; y = r.y; }
    else { x = r.x - m - b.width; y = r.y; }
    bulle.style.left = borne(x, L - b.width) + "px"; bulle.style.top = borne(y, H - b.height) + "px";
  }
  const bouton = (cle, geste, classe = "") => Object.assign(document.createElement("button"), { type: "button", textContent: trad(cle), className: classe, onclick: geste });
  function dessiner(cle, e, perdu) {
    const fin = e.nom === "fin", boutons = document.createElement("div"); boutons.className = "boutons";
    bulle.innerHTML = (fin ? "" : "<small>" + html(trad("visite.etape", { n: n + 1, total: ETAPES.length - 1 })) + "</small>") + "<h2>" + html(trad(cle + "_titre")) + "</h2><p>" + texte(cle) + "</p>";
    if (fin) boutons.append(bouton("visite.voir_aide", () => { arreter(); const page = nom === "creation" ? "createur-effets" : outil() ? "export" : "atelier"; (outil() ? cadre(outil()).defaultView : window).aideMachinimax.ouvrir(page); }), bouton("visite.fermer", arreter, "principal"));
    else {
      if (e.suite && !perdu) boutons.append(bouton("visite." + e.suite, () => aller(n + 1), e.suite === "suivant" ? "principal" : ""));
      const stop = bouton("visite.arreter", arreter); stop.id = "arreter"; boutons.append(stop);
    }
    bulle.append(boutons);
  }
  function suivre() {
    if (n < 0) return;
    const e = ETAPES[n];
    if (e.fait && e.fait()) return aller(n + 1);
    // Une question du logiciel est ouverte : la visite s'efface le temps d'y repondre.
    // (Sauf les choix d'une nouvelle scene, que la visite du Scene Creator accompagne.)
    const question = [document, outil() && cadre(outil())].some(d => d && d.querySelector("dialog[open]"));
    if (question && !(e.nom === "nouvelle" && !document.querySelector("dialog[open]") && (creat() || {}).page === "scenes")) { halo.hidden = bulle.hidden = true; return; }
    const v = e.ici(), r = v && rectangle(v.cible), cle = v ? v.cle : nom === "creation" ? "visite.c_perdu" : "visite.perdu";
    bulle.hidden = false;
    if (montre !== cle) {
      montre = cle; dessiner(cle, e, !v);
      // Bouton plus bas dans une colonne qui defile : on l'amene a l'ecran.
      if (r && !v.large && (r.y < 0 || r.y + r.h > innerHeight)) v.cible.scrollIntoView({ block: "center" });
    }
    halo.hidden = !r || !!v.large; halo.classList.toggle("clair", !!(v && v.clair));
    if (r && !v.large) Object.assign(halo.style, { left: r.x - 6 + "px", top: r.y - 6 + "px", width: r.l + 12 + "px", height: r.h + 12 + "px" });
    placer(r || (v && !v.large ? null : { x: 0, y: 0, l: 0, h: 0 }), !v || v.large);
  }
  addEventListener("click", ev => { const e = ETAPES[n]; if (e && e.clic && ev.target.closest && ev.target.closest("#" + e.clic)) depart = true; }, true);
  addEventListener("resize", () => suivre());
  window.visiteMachinimax = { lancer, arreter, etape: () => n < 0 ? null : ETAPES[n].nom };

  // Accueil : proposee tant qu'il n'y a aucun projet et qu'elle n'a ete ni suivie ni refusee. Sinon : par l'aide.
  window.accueilVide = async () => {
    const vieux = $i("bienvenue"); if (vieux) vieux.remove();
    if (projets.projets.length || n >= 0) return;
    let etat = null; try { etat = (await (await fetch("/app/visite")).json()).etat; } catch (e) {}
    if ($i("bienvenue") || projets.projets.length || n >= 0) return;
    const b = document.createElement("div"); b.id = "bienvenue"; b.className = "indication";
    b.innerHTML = "<h2>" + html(trad("visite.bienvenue_titre")) + "</h2><p>" + texte(etat ? "visite.accueil_vide" : "visite.bienvenue") + "</p>";
    const l = document.createElement("div"); l.append(bouton("visite.lancer", () => lancer(), "principal"));
    if (!etat) l.append(bouton("visite.non_merci", () => { garder("refusee"); accueilRefuse(b); }));
    b.append(l); $i("ecranAccueil").appendChild(b);
  };
  const accueilRefuse = b => { b.querySelector("p").innerHTML = texte("visite.accueil_vide"); b.querySelector("div").lastChild.remove(); };
})();
