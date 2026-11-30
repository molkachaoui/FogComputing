"""Page HTML du rapport de sécurité (servie par cloud.py sur http://localhost:8080/rapport).

Elle lit /api/rapport (calculé par rapport.py, règles fixes) et l'affiche ; imprimable en PDF.
Aucune dépendance externe.
"""

HTML_RAPPORT = r"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rapport de sécurité - Fog IDS</title>
<style>
:root{--bg:#f4f6fa;--carte:#fff;--texte:#1d2330;--doux:#6b7385;--bord:#e3e7ef;--vert:#16a34a;--vert-f:#dcfce7;
--rouge:#dc2626;--rouge-f:#fee2e2;--orange:#d97706;--orange-f:#fef3c7;--bleu:#2563eb;--bleu-f:#dbeafe;--gris-f:#eef1f6}
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--texte)}
header{background:#111827;color:#fff;padding:16px 24px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px}
header h1{margin:0;font-size:20px}header .sous{color:#9ca3af;font-size:13px;margin-top:3px}
header a{color:#93c5fd;font-size:14px;text-decoration:none}
main{max-width:1100px;margin:0 auto;padding:18px 16px 40px}
.outils{display:flex;flex-wrap:wrap;gap:8px;align-items:center;background:var(--carte);border:1px solid var(--bord);border-radius:12px;padding:10px 14px}
.outils select,.outils input,.outils button{font:inherit;font-size:14px;border:1px solid var(--bord);border-radius:8px;padding:6px 10px;background:#fff}
.outils button{cursor:pointer;font-weight:600}.outils .imprimer{background:#111827;color:#fff;border-color:#111827;margin-left:auto}
h2{font-size:14px;text-transform:uppercase;letter-spacing:.05em;color:var(--doux);margin:24px 0 8px}
.carte{background:var(--carte);border:1px solid var(--bord);border-radius:12px;padding:16px}
.risque{display:grid;grid-template-columns:220px 1fr;gap:16px;align-items:center}
@media(max-width:700px){.risque{grid-template-columns:1fr}}
.niveau{border-radius:12px;padding:16px;text-align:center;color:#fff}
.niveau b{display:block;font-size:30px;text-transform:uppercase;letter-spacing:.04em}
.n-faible{background:var(--vert)}.n-moyen{background:var(--orange)}.n-eleve{background:var(--rouge)}
.risque ul,.resume ul{margin:6px 0 0;padding-left:20px;line-height:1.6}
.resume li{margin:2px 0;font-size:15px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.kpi{background:var(--carte);border:1px solid var(--bord);border-radius:12px;padding:12px}
.kpi span{color:var(--doux);font-size:12.5px}.kpi b{display:block;font-size:26px;margin-top:2px}
.deux{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:800px){.deux{grid-template-columns:1fr}}
.barres .b{display:grid;grid-template-columns:190px 1fr 46px;gap:8px;align-items:center;font-size:13px;margin:5px 0}
.barres .piste{background:var(--gris-f);border-radius:4px;height:14px;overflow:hidden}
.barres .piste i{display:block;height:100%;background:var(--rouge);border-radius:4px}
.barres.bleu .piste i{background:var(--bleu)}
.barres .b span:last-child{text-align:right;font-weight:600}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th{text-align:left;color:var(--doux);font-weight:600;font-size:11.5px;text-transform:uppercase;padding:6px;border-bottom:2px solid var(--bord)}
td{padding:6px;border-bottom:1px solid var(--bord);vertical-align:top}
.mono{font-family:Consolas,monospace}
.vide{color:var(--doux);font-style:italic}
.note{color:var(--doux);font-size:12.5px;margin-top:8px;line-height:1.5}
.pastille{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11.5px;font-weight:700}
.t-bloquer{background:var(--rouge);color:#fff}.t-ignorer{background:var(--gris-f);color:var(--doux)}
.t-panne{background:var(--orange);color:#fff}.t-retour{background:var(--vert);color:#fff}
.t-simulation{background:var(--orange-f);color:var(--orange)}.t-demo{background:var(--bleu-f);color:var(--bleu)}
.vote{display:inline-block;padding:1px 6px;border-radius:6px;font-size:11.5px;margin:1px 2px 1px 0}
.v-oui{background:var(--rouge-f);color:var(--rouge)}.v-non{background:var(--vert-f);color:var(--vert)}
.accord{display:flex;height:22px;border-radius:6px;overflow:hidden;margin:8px 0;font-size:12px;color:#fff;font-weight:600}
.accord div{display:flex;align-items:center;justify-content:center;white-space:nowrap}
.entete-impression{display:none}
@media print{
  body{background:#fff;font-size:12px}
  header,.outils,.no-print{display:none !important}
  .entete-impression{display:block;border-bottom:2px solid #111827;padding-bottom:8px;margin-bottom:10px}
  .entete-impression h1{margin:0;font-size:20px}.entete-impression div{color:#444;font-size:12px}
  main{max-width:none;padding:0}
  .carte,.kpi{border-color:#ccc;break-inside:avoid}
  h2{break-after:avoid;margin-top:16px}
  .niveau,.barres .piste i,.pastille,.accord div{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  #journal-corps tr:nth-child(n+121){display:none}
  @page{margin:14mm}
}
</style>
</head>
<body>
<header>
  <div><h1>Rapport de sécurité</h1><div class="sous">Détection collaborative d'attaques IoT - Fog Computing · généré par règles fixes à partir de l'historique du Cloud</div></div>
  <a href="/">← Retour au tableau de bord</a>
</header>
<main>
  <div class="entete-impression"><h1>Rapport de sécurité — Détection collaborative d'attaques IoT (Fog Computing)</h1>
    <div id="imp-info"></div></div>
  <div class="outils">
    <label>Période :
      <select id="periode" onchange="choixPeriode()">
        <option value="heure">Dernière heure</option><option value="demarrage">Depuis le démarrage du Cloud</option>
        <option value="tout">Tout l'historique</option><option value="perso">Personnalisée…</option></select></label>
    <span id="perso" style="display:none">du <input type="datetime-local" id="du"> au <input type="datetime-local" id="au"></span>
    <button onclick="charger()">Actualiser</button>
    <span id="info" style="color:var(--doux);font-size:13px"></span>
    <button class="imprimer" onclick="window.print()">🖨 Imprimer / Enregistrer en PDF</button>
  </div>

  <h2>Niveau de risque</h2>
  <div class="carte risque"><div class="niveau" id="niveau"><span>calcul…</span></div>
    <div><b>Comment il est calculé</b> (règle à points : 0-1 faible, 2-3 moyen, 4 et plus élevé)<ul id="raisons"></ul></div></div>

  <h2>Résumé</h2>
  <div class="carte resume"><ul id="phrases"></ul></div>

  <h2>Chiffres clés</h2>
  <div class="kpis" id="kpis"></div>

  <div class="deux">
    <div><h2>Attaques bloquées par type</h2><div class="carte barres" id="types"></div></div>
    <div><h2>Alertes lancées par nœud</h2><div class="carte barres bleu" id="noeuds"></div></div>
  </div>

  <h2>IP bloquées</h2>
  <div class="carte"><table><thead><tr><th>IP</th><th>Blocages</th><th>Durée cumulée</th><th>Types d'attaque</th><th>Dernier blocage</th></tr></thead>
    <tbody id="ips"></tbody></table></div>

  <h2>Accord entre les modèles</h2>
  <div class="carte"><div id="accord-barre"></div>
    <table><thead><tr><th>Votant</th><th>Modèle</th><th>Avis demandés</th><th>Avis « attaque »</th><th>D'accord avec la décision finale</th></tr></thead>
    <tbody id="accord"></tbody></table>
    <div class="note" id="remplacements"></div></div>

  <div class="deux">
    <div><h2>Temps de réaction</h2><div class="carte" id="reaction"></div></div>
    <div><h2>Alertes ignorées</h2><div class="carte" id="ignorees"></div></div>
  </div>

  <h2>Pannes et bascules</h2>
  <div class="carte"><table><thead><tr><th>Heure</th><th>Composant</th><th>Origine</th><th>Détectée en</th><th>Durée</th><th>Relais</th></tr></thead>
    <tbody id="pannes"></tbody></table>
    <div class="note">« Détectée en » : de la mise en panne (bouton de simulation) ou du dernier heartbeat reçu jusqu'à la détection par le Cloud (seuil : 6 s sans heartbeat).
      Un composant redémarré pendant que le Cloud était lui-même arrêté n'a pas de « retour » enregistré : sa durée est inconnue.</div></div>

  <h2>Précision des modèles (jeu de test CIC-IoT-2023, mesurée à l'entraînement)</h2>
  <div class="carte"><table><thead><tr><th>Votant</th><th>Modèle</th><th>Précision</th><th>Rappel</th><th>F1</th><th>Faux positifs</th></tr></thead>
    <tbody id="modeles"></tbody></table></div>

  <h2>Journal complet</h2>
  <div class="carte">
    <div class="outils no-print" style="border:0;padding:0 0 10px">
      <select id="f-type" onchange="journal()"><option value="">Tous les événements</option><option value="bloquer">IP bloquées</option>
        <option value="ignorer">Alertes ignorées</option><option value="panne">Pannes</option><option value="retour">Retours</option>
        <option value="simulation">Simulations de panne</option><option value="demo">Démos</option></select>
      <input id="f-ip" placeholder="Filtrer par IP ou nœud…" oninput="journal()">
      <span id="j-compte" style="color:var(--doux);font-size:13px"></span></div>
    <table><thead><tr><th>Heure</th><th>Événement</th><th>Détail</th></tr></thead><tbody id="journal-corps"></tbody></table>
    <div class="note">Dans le PDF, le journal est limité aux 120 événements les plus récents de la période.</div></div>
</main>
<script>
const NOMS = {agent:"Agent", "agent-secours":"Agent de secours", noeud1:"Nœud 1", noeud2:"Nœud 2", noeud3:"Nœud 3", cloud:"Cloud"};
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const h = ts => ts ? new Date(ts * 1000).toLocaleTimeString("fr-FR") : "—";
const dh = ts => ts ? new Date(ts * 1000).toLocaleString("fr-FR") : "—";
const nb = (x, d = 1) => x == null ? "—" : Number(x).toFixed(d).replace(".", ",");
const pc = x => x == null ? "—" : nb(100 * x, 1) + " %";
const duree = s => s == null ? "inconnue" : s < 120 ? nb(s, 1) + " s" : Math.floor(s / 60) + " min " + Math.round(s % 60) + " s";
let R = null;

function choixPeriode() {
  const p = document.getElementById("periode").value;
  document.getElementById("perso").style.display = p === "perso" ? "inline" : "none";
  if (p === "perso" && !document.getElementById("du").value) {
    const loc = d => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    document.getElementById("du").value = loc(new Date(Date.now() - 3600e3)); document.getElementById("au").value = loc(new Date());
  }
  if (p !== "perso") charger();
}
function barres(id, liste, total) {
  const max = Math.max(1, ...liste.map(x => x[1]));
  document.getElementById(id).innerHTML = liste.length ? liste.map(([k, v]) => `<div class="b"><span>${esc(NOMS[k] || k)}</span>
    <span class="piste"><i style="width:${100 * v / max}%"></i></span><span>${v}</span></div>`).join("") : '<div class="vide">Rien sur cette période.</div>';
}
function journalLigne(e) {
  if (e.type === "decision") {
    const b = e.action === "bloquer";
    const v = Object.entries(e.votes || {}).map(([n, a]) => `<span class="vote ${a ? "v-oui" : "v-non"}">${esc(NOMS[n] || n)} : ${a ? "attaque" : "normal"}</span>`).join("");
    return [b ? "bloquer" : "ignorer", `<span class="pastille ${b ? "t-bloquer" : "t-ignorer"}">${b ? "IP BLOQUÉE" : "ignorée"}</span>`,
      `<b class="mono">${esc(e.ip)}</b> (${esc(e.label || "?")}) — alerte de ${esc(NOMS[e.origine] || e.origine)}, décidé par ${esc(NOMS[e.decide_par] || e.decide_par)}${b ? ", " + e.duree_s + " s" : ""}<br>${v}`,
      `${e.ip} ${e.origine} ${Object.keys(e.votes || {}).join(" ")}`];
  }
  if (e.type === "panne") return ["panne", '<span class="pastille t-panne">PANNE</span>', `${esc(NOMS[e.qui] || e.qui)} ne répond plus`, e.qui];
  if (e.type === "retour") return ["retour", '<span class="pastille t-retour">RETOUR</span>', `${esc(NOMS[e.qui] || e.qui)} répond de nouveau`, e.qui];
  if (e.type === "simulation") return ["simulation", '<span class="pastille t-simulation">SIMULATION</span>',
    `${esc(NOMS[e.noeud] || e.noeud)} ${e.panne ? "mis en panne" : "rétabli"} depuis le tableau de bord`, e.noeud];
  if (e.type === "demo") return ["demo", '<span class="pastille t-demo">DÉMO</span>', e.mode === "attaque"
    ? `Attaque DDoS lancée depuis ${esc((e.noeuds || []).map(n => NOMS[n] || n).join(", "))} (IP ${esc(e.ip)}, ${e.duree_s} s)`
    : `Trafic normal uniquement (${e.duree_s} s)`, `${e.ip || ""} ${(e.noeuds || []).join(" ")}`];
  return [e.type, esc(e.type), "", ""];
}
function journal() {
  if (!R) return;
  const t = document.getElementById("f-type").value, f = document.getElementById("f-ip").value.trim().toLowerCase();
  const lignes = R.journal.map(e => [e, ...journalLigne(e)]).filter(([e, ty, , , cle]) =>
    (!t || ty === t) && (!f || String(cle).toLowerCase().includes(f) || String(NOMS[e.qui] || "").toLowerCase().includes(f)));
  document.getElementById("j-compte").textContent = `${lignes.length} événement(s)` + (lignes.length > 400 ? " (400 affichés)" : "");
  document.getElementById("journal-corps").innerHTML = lignes.slice(0, 400).map(([e, , badge, det]) =>
    `<tr><td>${h(e.ts)}</td><td>${badge}</td><td>${det}</td></tr>`).join("") || '<tr><td colspan="3" class="vide">Aucun événement.</td></tr>';
}
function afficher(r) {
  R = r;
  const niv = r.niveau, cls = niv === "élevé" ? "n-eleve" : niv === "moyen" ? "n-moyen" : "n-faible";
  const el = document.getElementById("niveau"); el.className = "niveau " + cls;
  el.innerHTML = `<span>Risque</span><b>${esc(niv)}</b><span>${r.points} point${r.points > 1 ? "s" : ""}</span>`;
  document.getElementById("raisons").innerHTML = r.raisons.map(x => `<li>${esc(x)}</li>`).join("");
  document.getElementById("phrases").innerHTML = r.phrases.map(x => `<li>${esc(x)}</li>`).join("");
  const per = `Période : du ${dh(r.periode.debut)} au ${dh(r.periode.fin)}`;
  document.getElementById("info").textContent = per;
  document.getElementById("imp-info").textContent = `Généré le ${dh(r.genere)} · ${per} · ${r.totaux.decisions} alertes soumises au vote`;
  const t = r.totaux;
  document.getElementById("kpis").innerHTML = [["Alertes soumises au vote", t.decisions], ["Attaques bloquées", t.bloquees],
    ["Alertes ignorées", t.ignorees], ["Fausses alertes évitées", t.fp_evites], ["IP distinctes bloquées", t.ips_distinctes],
    ["Votes du Cloud (remplaçant)", t.votes_cloud], ["Pannes (dont réelles)", `${t.pannes} (${t.pannes_reelles})`]]
    .map(([k, v]) => `<div class="kpi"><span>${k}</span><b>${v}</b></div>`).join("");
  barres("types", r.par_type); barres("noeuds", r.alertes_par_noeud);
  document.getElementById("ips").innerHTML = r.ips.map(x => `<tr><td class="mono"><b>${esc(x.ip)}</b></td><td>${x.blocages}</td>
    <td>${duree(x.duree_s)}</td><td>${x.types.map(esc).join(", ")}</td><td>${h(x.dernier)}</td></tr>`).join("")
    || '<tr><td colspan="5" class="vide">Aucune IP bloquée sur cette période.</td></tr>';
  const a = r.accord, tot = a.unanimes + a.partages;
  document.getElementById("accord-barre").innerHTML = tot ? `<div class="accord">
    <div style="width:${100 * a.unanimes / tot}%;background:var(--vert)">${a.unanimes} unanimes</div>
    <div style="width:${100 * a.partages / tot}%;background:var(--orange)">${a.partages ? a.partages + " partagés" : ""}</div></div>` : "";
  document.getElementById("accord").innerHTML = Object.entries(a.modeles).map(([n, m]) => `<tr><td><b>${esc(NOMS[n] || n)}</b></td>
    <td>${esc((r.resultats[n] || {}).modele || "")}</td><td>${m.votes}</td><td>${m.attaque}</td><td><b>${pc(m.taux)}</b></td></tr>`).join("")
    || '<tr><td colspan="5" class="vide">Aucun vote.</td></tr>';
  const rem = Object.entries(r.remplacements);
  document.getElementById("remplacements").textContent = (rem.length ? "Le Cloud a remplacé : " + rem.map(([n, c]) => `${NOMS[n]} dans ${c} vote(s)`).join(", ") + ". " : "")
    + "Le nœud qui lance l'alerte compte d'office pour « attaque » : ce tableau ne compte que les avis demandés aux autres votants, chacun avec son propre modèle.";
  const rv = r.reaction.vote, rt = r.reaction.total;
  document.getElementById("reaction").innerHTML = rv ? `<table><thead><tr><th></th><th>Moyenne</th><th>Min</th><th>Max</th></tr></thead><tbody>
    <tr><td>Alerte → blocage (vote)</td><td><b>${nb(rv.moyenne)} s</b></td><td>${nb(rv.min)} s</td><td>${nb(rv.max)} s</td></tr>
    <tr><td>Début de l'observation → blocage</td><td><b>${nb(rt.moyenne)} s</b></td><td>${nb(rt.min)} s</td><td>${nb(rt.max)} s</td></tr></tbody></table>
    <div class="note">Sur ${rv.n} blocage(s). Un nœud observe ${r.reaction.fenetre_s} s de trafic avant d'alerter, puis l'agent attend 2 s les votes.</div>`
    : '<div class="vide">Aucun blocage sur cette période.</div>';
  document.getElementById("ignorees").innerHTML = `<table><tbody>
    <tr><td>Alertes ignorées (moins de 2 votes « attaque »)</td><td><b>${t.ignorees}</b></td></tr>
    <tr><td>… dont fausses alertes évitées (trafic réellement normal)</td><td><b>${t.fp_evites}</b></td></tr>
    <tr><td>… dont vraies attaques non confirmées</td><td><b>${t.attaques_non_confirmees}</b></td></tr></tbody></table>
    <div class="note">Une alerte est ignorée quand un seul modèle croit à une attaque : c'est la protection contre les fausses alertes.
    Une vraie attaque non confirmée arrive surtout quand un seul nœud est en marche (par exemple pendant un redémarrage).</div>`;
  document.getElementById("pannes").innerHTML = r.pannes.slice().reverse().map(p => `<tr><td>${h(p.ts)}</td><td><b>${esc(NOMS[p.qui] || p.qui)}</b></td>
    <td>${p.simulee ? "simulée" : "réelle"}</td><td>${nb(p.detection_s)} s</td><td>${duree(p.duree_s)}</td>
    <td>${esc(p.relais)}${p.detail ? "<br><small>" + esc(p.detail) + "</small>" : ""}</td></tr>`).join("")
    || '<tr><td colspan="6" class="vide">Aucune panne sur cette période.</td></tr>';
  document.getElementById("modeles").innerHTML = ["noeud1", "noeud2", "noeud3", "cloud", "vote_majorite"].filter(n => r.resultats[n]).map(n => {
    const m = r.resultats[n]; return `<tr><td><b>${n === "vote_majorite" ? "Vote à la majorité" : esc(NOMS[n])}</b></td><td>${esc(m.modele || "3 modèles")}</td>
      <td>${pc(m.precision)}</td><td>${pc(m.rappel)}</td><td>${pc(m.f1)}</td><td>${pc(m.faux_positifs)}</td></tr>`; }).join("")
    || '<tr><td colspan="6" class="vide">resultats.json introuvable.</td></tr>';
  journal();
}
async function charger() {
  const p = document.getElementById("periode").value; let q = "periode=" + p;
  if (p === "perso") {
    const du = Date.parse(document.getElementById("du").value) / 1000, au = Date.parse(document.getElementById("au").value) / 1000;
    if (!du || !au) return; q += `&debut=${du}&fin=${au}`;
  }
  document.getElementById("info").textContent = "calcul…";
  try { afficher(await (await fetch("/api/rapport?" + q, {cache: "no-store"})).json()); }
  catch (e) { document.getElementById("info").textContent = "Cloud injoignable."; }
}
const qs = new URLSearchParams(location.search).get("periode");
if (qs) document.getElementById("periode").value = qs;
charger();
</script>
</body>
</html>
"""
