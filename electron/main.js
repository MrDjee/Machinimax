// Fenetre de l'atelier dans Electron (outils\electron\electron.exe), a la place d'Edge en mode application.
// Lance par atelier.py : electron.exe <ce dossier> --url=http://127.0.0.1:<port>/atelier
// Le serveur Python reste le meme ; ici, seulement les fenetres et les reglages de Chromium.
const { app, BrowserWindow, Menu, dialog, session, shell } = require("electron");
const fs = require("fs");
const path = require("path");

const url = (process.argv.find(a => a.startsWith("--url=")) || "").slice(6) || "http://127.0.0.1:8000/atelier";
const origine = new URL(url).origin;

// Profil a part (cache, reglages des fenetres), hors du profil d'Edge.
app.setPath("userData", path.join(process.env.LOCALAPPDATA || app.getPath("appData"), "TheMoviesMachinima", "electron"));

// Vue 3D et exports : pas de ralentissement des fenetres cachees, reduites ou en arriere-plan (un export continue a
// pleine vitesse), carte graphique la plus puissante, WebGL jamais coupe pour ce site.
for (const option of ["disable-renderer-backgrounding", "disable-background-timer-throttling", "disable-backgrounding-occluded-windows",
                      "force_high_performance_gpu", "ignore-gpu-blocklist",
                      // Le jeu (Direct3D) reinitialise la carte graphique : sans ces options, Chromium peut couper WebGL
                      // jusqu'a la fermeture, et la vue 3D ne se redessine plus au retour du jeu (comme avec Edge).
                      "disable-domain-blocking-for-3d-apis", "disable-gpu-process-crash-limit"]) {
  app.commandLine.appendSwitch(option);
}

// Journal de la fenetre (2026-12-21) : page plantee ou bloquee (pile JavaScript du blocage), processus graphique arrete,
// erreurs de la console des pages. %LOCALAPPDATA%\TheMoviesMachinima\journal\fenetre.txt, a cote de serveur.txt (journal.py).
const dossierJournal = path.join(process.env.LOCALAPPDATA || app.getPath("appData"), "TheMoviesMachinima", "journal");
const fichierJournal = path.join(dossierJournal, "fenetre.txt");
const vusJournal = new Map();
function noter(texte, cle) {
  if (cle !== undefined) { const n = vusJournal.get(cle) || 0; if (n >= 5) return; vusJournal.set(cle, n + 1); }
  try {
    fs.mkdirSync(dossierJournal, { recursive: true });
    if (fs.existsSync(fichierJournal) && fs.statSync(fichierJournal).size > 2e6) fs.renameSync(fichierJournal, path.join(dossierJournal, "fenetre.ancien.txt"));
    const d = new Date(), z = n => String(n).padStart(2, "0");
    fs.appendFileSync(fichierJournal, `${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())} ${z(d.getHours())}:${z(d.getMinutes())}:${z(d.getSeconds())} ${texte}\n`);
  } catch (e) { /* journal impossible : rien d'autre a faire */ }
}
// Pile JavaScript d'une page bloquee (webFrameMain.collectJavaScriptCallStack) : Chromium ne la donne qu'avec cette option
// et l'en-tete Document-Policy ajoute aux pages du serveur (plus bas).
app.commandLine.appendSwitch("enable-features", "DocumentPolicyIncludeJSCallStacksInCrashReports");
app.on("child-process-gone", (e, d) => noter(`processus ${d.type} arrete : ${d.reason} (code ${d.exitCode})${d.name ? " " + d.name : ""}`));

// Une seule fenetre d'atelier : un second lancement ramene la premiere.
if (!app.requestSingleInstanceLock()) app.quit();

const reglagesPage = { backgroundThrottling: false, contextIsolation: true, nodeIntegration: false, spellcheck: false };

function preparer(win) {
  win.setMenuBarVisibility(false);
  const wc = win.webContents, nomPage = () => { try { return new URL(wc.getURL()).pathname; } catch (e) { return "?"; } };
  wc.on("console-message", (e, niveau, message, ligne, source) => {
    // Electron recent : un seul objet (level "warning" / "error") ; ancien : niveau numerique (3 = erreur).
    const m = e && e.message !== undefined ? e : { level: niveau, message, lineNumber: ligne, sourceId: source };
    if (!(m.level === "error" || m.level === 3)) return;
    noter(`console ${nomPage()} : ${m.message} (${m.sourceId || ""}:${m.lineNumber || ""})`, String(m.message).slice(0, 200));
  });
  wc.on("unresponsive", async () => {
    noter(`page ${nomPage()} bloquee (ne repond plus)`);
    try { const pile = await wc.mainFrame.collectJavaScriptCallStack(); if (pile) noter("pile JavaScript du blocage :\n" + pile); }
    catch (e) { noter("pile JavaScript impossible : " + e.message); }
  });
  wc.on("responsive", () => noter(`page ${nomPage()} repond de nouveau`));
  wc.on("render-process-gone", (e, d) => {
    noter(`page ${nomPage()} arretee : ${d.reason} (code ${d.exitCode})`);
    if (d.reason === "clean-exit" || win.isDestroyed()) return;
    // Sans cela : fenetre vide (fond sombre) jusqu'a sa fermeture.
    const choix = dialog.showMessageBoxSync(win, { type: "error", buttons: ["Recharger", "Fermer"], defaultId: 0, cancelId: 1, title: "Machinimax",
      message: "La page de Machinimax s'est arrêtée.", detail: `Cause : ${d.reason}. Le détail est noté dans ${fichierJournal}.` });
    if (choix === 0) wc.reload(); else win.close();
  });
  // F12 : outils de developpement ; F5 : recharger ; Ctrl+molette ou Ctrl+0 : zoom (Chromium).
  win.webContents.on("before-input-event", (e, input) => {
    if (input.type !== "keyDown") return;
    if (input.key === "F12" || (input.control && input.shift && input.key.toLowerCase() === "i")) { win.webContents.toggleDevTools(); e.preventDefault(); }
    else if (input.key === "F5") { win.webContents.reload(); e.preventDefault(); }
  });
  // Pages qui demandent confirmation avant de fermer (StarMaker non sauvegarde) : Electron ne pose pas la question
  // tout seul, on la pose ici.
  win.webContents.on("will-prevent-unload", e => {
    const choix = dialog.showMessageBoxSync(win, { type: "question", buttons: ["Fermer quand même", "Annuler"], defaultId: 1, cancelId: 1,
      title: "Machinimax", message: "Des réglages ne sont pas sauvegardés.", detail: "Fermer cette fenêtre les perdra." });
    if (choix === 0) e.preventDefault();
  });
  // Fenetres ouvertes par la page (banc de montage, StarMaker) : vraies fenetres liees (window.opener), memes
  // reglages ; un lien vers un autre site s'ouvre dans le navigateur.
  win.webContents.setWindowOpenHandler(({ url: cible, features }) => {
    if (!cible.startsWith(origine)) { shell.openExternal(cible); return { action: "deny" }; }
    const taille = {};
    for (const m of (features || "").matchAll(/(width|height)=(\d+)/g)) taille[m[1]] = Number(m[2]);
    return { action: "allow", overrideBrowserWindowOptions: { width: taille.width || 1400, height: taille.height || 900, autoHideMenuBar: true,
      backgroundColor: "#1d2026", webPreferences: reglagesPage } };
  });
  win.webContents.on("did-create-window", enfant => preparer(enfant));
}

app.whenReady().then(() => {
  Menu.setApplicationMenu(null);
  noter(`--- fenetre ouverte (Electron ${process.versions.electron}, ${url})`);
  session.defaultSession.webRequest.onHeadersReceived({ urls: [origine + "/*"] }, (d, rappel) => {
    rappel({ responseHeaders: { ...d.responseHeaders, "Document-Policy": ["include-js-call-stacks-in-crash-reports"] } });
  });
  // Machinimax (2026-12-16) : une seule grande fenetre (agrandie, "plein ecran fenetre"), ecrans dans la page.
  const win = new BrowserWindow({ width: 1700, height: 980, title: "Machinimax", backgroundColor: "#1d2026", autoHideMenuBar: true, show: false,
                                  icon: path.join(__dirname, "..", "interface", "icone.png"), webPreferences: reglagesPage });
  preparer(win);
  const montrer = () => { if (!win.isDestroyed() && !win.isVisible()) { win.maximize(); win.show(); } };
  win.once("ready-to-show", montrer);
  setTimeout(montrer, 5000);
  win.loadURL(url);
  app.on("second-instance", () => { if (win.isMinimized()) win.restore(); win.focus(); });
});

// Toutes les fenetres fermees : Electron s'arrete, et atelier.py (qui le surveille) arrete le serveur.
app.on("window-all-closed", () => app.quit());
