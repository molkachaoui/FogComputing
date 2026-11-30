"""Page HTML du tableau de bord (servie par cloud.py sur http://localhost:8080).

Version simplifiée validée sur maquette par Molka (30/11) :
- 3 démos guidées (nœuds d'accord / panne d'un nœud / désaccord -> le Cloud tranche) ;
- « Ce qui se passe » : chaque attaque racontée en 5 étapes, remplies par les VRAIS messages MQTT
  (fog/alertes, fog/verification, fog/votes, fog/decisions) avec les vrais scores des modèles ;
- bulles de vote sur la carte ; détails techniques (terminal, flux reçus, conteneurs) dans un onglet.

Données lues par polling (une seule fonction à remplacer le jour où on passe en WebSocket) :
  /api          acteurs (heartbeats), pannes simulées, démo en cours, IP bloquées, décisions (SQLite)
  /api/mqtt     vrais messages MQTT
  /api/console  journaux centralisés des conteneurs
Fonctionne sans Internet (les polices Google sont optionnelles).
"""

HTML = r"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Supervision Fog IoT</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;600&family=Space+Grotesk:wght@500;600;700&display=swap">
<style>
:root{
  --bg:#f3f6f9; --panel:#ffffff; --panel2:#f0f4f8; --line:#dbe3eb; --fg:#13212e; --muted:#5d7083;
  --ok:#12a46b; --atk:#e03c3c; --ask:#8a5cf0; --vote:#1590d4; --off:#9ba7b2; --cloud:#c4870f;
  --f-titre:"Space Grotesk","Segoe UI",system-ui,sans-serif; --f-texte:"Inter","Segoe UI",system-ui,sans-serif;
  --f-mono:"JetBrains Mono",Consolas,ui-monospace,monospace;
}
*{box-sizing:border-box}
html,body{margin:0;background:var(--bg);color:var(--fg)}
body{font-family:var(--f-texte);font-size:14px;line-height:1.45}
.page{padding:14px 16px 28px;max-width:1500px;margin:0 auto;display:flex;flex-direction:column;gap:14px}
h1,h2,h3{font-family:var(--f-titre);margin:0}
h1{font-size:20px;font-weight:600}
h2{font-size:12px;letter-spacing:.09em;text-transform:uppercase;color:var(--muted);font-weight:600}
button,select,.bouton{font:inherit;color:var(--fg);background:var(--panel2);border:1px solid var(--line);border-radius:8px;padding:7px 12px;cursor:pointer;text-decoration:none}
button:hover,.bouton:hover{border-color:var(--muted)}
button:disabled{opacity:.5;cursor:default}
button:focus-visible,select:focus-visible,[tabindex]:focus-visible,summary:focus-visible{outline:2px solid var(--vote);outline-offset:2px}
button.principal{background:var(--fg);border-color:var(--fg);color:#fff;font-weight:600}
button.danger{background:var(--atk);border-color:var(--atk);color:#fff;font-weight:600}
.tete{display:flex;flex-wrap:wrap;gap:12px 20px;align-items:center;justify-content:space-between}
.tete .sous{color:var(--muted);font-size:13px}
.marque{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
#connexion{font-size:12px;color:var(--muted)}
#connexion b{color:var(--ok)}
.kpis{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.kpi{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:6px 12px;min-width:110px}
.kpi span{display:block;font-size:11px;color:var(--muted)}
.kpi b{font-family:var(--f-titre);font-size:20px;font-variant-numeric:tabular-nums}
.demos{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
@media(max-width:900px){.demos{grid-template-columns:1fr}}
.demo{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px;display:flex;flex-direction:column;gap:8px;min-width:0}
.demo.active{border-color:var(--vote);box-shadow:0 0 0 3px color-mix(in srgb,var(--vote) 18%,transparent)}
.demo .num{font-family:var(--f-titre);font-weight:700;font-size:13px;color:var(--muted)}
.demo h3{font-size:16px}
.demo p{margin:0;font-size:13px;color:var(--muted)}
.demo .regarder{font-size:13px;background:var(--panel2);border-radius:8px;padding:8px 10px}
.demo .regarder b{display:block;font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin-bottom:2px}
.demo button{align-self:flex-start;margin-top:auto}
details.libre{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:8px 12px}
details.libre summary{cursor:pointer;color:var(--muted);font-size:13px}
.boite.barre{display:flex;flex-direction:row;flex-wrap:wrap;gap:8px;align-items:center}
.barre label{color:var(--muted);font-size:13px}
.encours{font-size:13px;color:var(--muted);min-height:1.2em;padding:0 4px}
.encours.actif{color:var(--atk);font-weight:500}
.grille{display:grid;grid-template-columns:minmax(0,1.45fr) minmax(0,1fr);gap:14px}
@media(max-width:980px){.grille{grid-template-columns:1fr}}
.boite{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px;min-width:0;display:flex;flex-direction:column;gap:10px}
#carte{width:100%;height:auto;display:block}
#carte text{font-family:var(--f-texte);fill:var(--fg)}
#carte .petit{font-size:12px;fill:var(--muted)}
#carte .noeud{cursor:pointer}
#carte .noeud:focus{outline:none}
.legende{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:12px;color:var(--muted)}
.legende i{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:middle}
.onglets{display:flex;gap:4px;border-bottom:1px solid var(--line)}
.onglets button{border:0;border-bottom:2px solid transparent;border-radius:0;background:none;padding:6px 10px;color:var(--muted);font-weight:500}
.onglets button[aria-selected="true"]{color:var(--fg);border-bottom-color:var(--vote)}
.recit{display:flex;flex-direction:column;gap:8px}
.pas{display:grid;grid-template-columns:28px minmax(0,1fr);gap:10px;align-items:start;padding:10px 12px;border-radius:12px;background:var(--panel2);border:1px solid transparent;opacity:.4;transition:opacity .3s,border-color .3s}
.pas.fait{opacity:1}
.pas.cour{opacity:1;border-color:var(--vote);background:color-mix(in srgb,var(--vote) 6%,var(--panel))}
.pas .rond{width:28px;height:28px;border-radius:50%;display:grid;place-items:center;font-family:var(--f-titre);font-weight:700;background:var(--panel);border:1.5px solid var(--line);font-size:13px}
.pas.fait .rond{background:var(--fg);border-color:var(--fg);color:#fff}
.pas b.t{display:block;font-family:var(--f-titre);font-size:14px}
.pas .d{font-size:13px;color:var(--muted)}
.pas .d strong{color:var(--fg);font-weight:600}
.lignes{display:flex;flex-direction:column;gap:4px;margin-top:6px}
.ligne{display:flex;flex-wrap:wrap;gap:8px;align-items:center;font-size:13px;color:var(--fg)}
.ligne small{color:var(--muted)}
.resultat{border-radius:14px;padding:14px 16px;display:flex;flex-direction:column;gap:4px;border:1px solid var(--line);background:var(--panel2)}
.resultat b{font-family:var(--f-titre);font-size:19px}
.resultat span{font-size:13px;color:var(--muted)}
.resultat.bloque{background:color-mix(in srgb,var(--atk) 9%,var(--panel));border-color:color-mix(in srgb,var(--atk) 40%,transparent)}
.resultat.bloque b{color:var(--atk)}
.resultat.ignore{background:color-mix(in srgb,var(--ok) 9%,var(--panel));border-color:color-mix(in srgb,var(--ok) 40%,transparent)}
.resultat.ignore b{color:var(--ok)}
.resultat.panne{background:color-mix(in srgb,var(--off) 14%,var(--panel))}
.pastille{font-size:12px;font-weight:600;padding:3px 10px;border-radius:99px;white-space:nowrap;display:inline-block}
.p-ok{background:color-mix(in srgb,var(--ok) 15%,transparent);color:var(--ok)}
.p-off{background:color-mix(in srgb,var(--off) 25%,transparent);color:var(--muted)}
.p-atk{background:color-mix(in srgb,var(--atk) 14%,transparent);color:var(--atk)}
.p-ask{background:color-mix(in srgb,var(--ask) 14%,transparent);color:var(--ask)}
.p-cloud{background:color-mix(in srgb,var(--cloud) 16%,transparent);color:var(--cloud)}
.fiche-tete{display:flex;justify-content:space-between;gap:10px;align-items:flex-start}
.fiche-tete h3{font-size:20px}
.fiche-tete p{margin:2px 0 0;color:var(--muted);font-size:13px}
.chiffres{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}
@media(max-width:460px){.chiffres{grid-template-columns:repeat(2,minmax(0,1fr))}}
.chiffres div{background:var(--panel2);border-radius:8px;padding:6px 8px}
.chiffres span{display:block;font-size:11px;color:var(--muted)}
.chiffres b{font-family:var(--f-titre);font-size:17px;font-variant-numeric:tabular-nums}
.spark{width:100%;height:42px;display:block}
.threads{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:6px}
.thread{background:var(--panel2);border-radius:8px;padding:6px 8px;font-size:12px;display:flex;gap:8px;align-items:flex-start;min-width:0}
.thread i{width:8px;height:8px;border-radius:50%;background:var(--off);margin-top:4px;flex:none;transition:background .15s,box-shadow .15s}
.thread i.on{background:var(--ok)}
.thread i.pub{background:var(--vote);box-shadow:0 0 0 4px color-mix(in srgb,var(--vote) 30%,transparent)}
.thread b{display:block;font-family:var(--f-mono);font-weight:600;font-size:12px}
.thread small{color:var(--muted);overflow-wrap:anywhere}
.sous-onglets{display:flex;gap:6px;flex-wrap:wrap}
.sous-onglets button{padding:4px 10px;font-size:12px}
.sous-onglets button[aria-pressed="true"]{background:var(--fg);color:#fff;border-color:var(--fg)}
.term{background:#0e1720;color:#dce6ef;border:1px solid var(--line);border-radius:8px;font-family:var(--f-mono);font-size:12px;line-height:1.55;height:240px;overflow:auto;padding:8px 10px}
.term div{white-space:pre-wrap;word-break:break-word}
.term .h{color:#8a9db0} .term .a{color:#ff6b6b} .term .v{color:#56c6ff} .term .q{color:#bb95ff} .term .o{color:#45d99b} .term .c{color:#f0c46a}
.tab-wrap{overflow:auto;max-height:240px}
table{border-collapse:collapse;width:100%;font-size:12px;font-variant-numeric:tabular-nums}
th{text-align:left;color:var(--muted);font-weight:500;padding:4px 6px;border-bottom:1px solid var(--line);position:sticky;top:0;background:var(--panel)}
td{padding:4px 6px;border-bottom:1px solid color-mix(in srgb,var(--line) 60%,transparent);font-family:var(--f-mono);white-space:nowrap}
td.atk{color:var(--atk)} td.ok{color:var(--ok)} td.blq{color:var(--muted);text-decoration:line-through}
.histo td{font-family:var(--f-texte)}
.vide{color:var(--muted);font-size:13px}
[hidden]{display:none!important}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
</style>
</head>
<body>
<div class="page">
  <header class="tete">
    <div>
      <div class="marque"><h1>Détection collaborative d'attaques IoT</h1><span id="connexion">connexion...</span></div>
      <div class="sous">3 nœuds Fog : Abdallah, Ola et Molka · l'agent organise le vote · le Cloud ne tranche qu'en cas de désaccord</div>
    </div>
    <div class="kpis">
      <div class="kpi"><span>Nœuds en ligne</span><b id="k-on">0 / 3</b></div>
      <div class="kpi"><span>Attaques bloquées</span><b id="k-bloq">0</b></div>
      <div class="kpi"><span>Le Cloud a tranché</span><b id="k-cloud">0 fois</b></div>
      <a class="bouton" href="/rapport" target="_blank">Rapport de sécurité</a>
    </div>
  </header>

  <div class="barre boite" role="toolbar" aria-label="Commandes">
    <label for="cible">Nœud</label>
    <select id="cible"><option value="noeud1">Nœud 1 · Abdallah</option><option value="noeud2">Nœud 2 · Ola</option><option value="noeud3" selected>Nœud 3 · Molka</option></select>
    <label for="famille">Attaque</label>
    <select id="famille">
      <option value="DDoS-ICMP_Fragmentation" selected>ICMP Fragmentation</option>
      <option value="DDoS-HTTP_Flood">HTTP Flood</option>
      <option value="DDoS-SlowLoris">SlowLoris</option>
      <option value="DDoS-SYN_Flood">SYN Flood</option>
      <option value="DDoS-UDP_Flood">UDP Flood</option>
      <option value="DDoS-RSTFINFLOOD">RST/FIN Flood</option>
      <option value="">Toutes les familles DDoS</option>
    </select>
    <button class="danger" id="b-attaque">Lancer l'attaque (20 s)</button>
    <button id="b-panne">Mettre en panne</button>
    <span style="flex:1"></span>
    <button id="b-stop">Arrêter l'attaque</button>
    <button id="b-reset">Tout rétablir</button>
  </div>
  <div class="encours" id="encours" aria-live="polite"></div>

  <div class="grille">
    <section class="boite" aria-label="Carte du réseau">
      <h2>Le réseau en direct · cliquez sur un nœud pour ses détails</h2>
      <svg id="carte" viewBox="0 0 1000 640" role="img" aria-label="Carte : Cloud, agent, 3 nœuds Fog et leurs capteurs IoT">
        <defs><filter id="lueur" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="4" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>
        <rect x="8" y="8" width="984" height="118" rx="14" stroke="#c4870f" stroke-opacity=".45" fill="#fffaf0" stroke-dasharray="6 6"/>
        <text x="26" y="34" class="petit" style="fill:#a8720a;letter-spacing:.08em">COUCHE CLOUD · SECOURS</text>
        <text x="26" y="54" class="petit">utilisé seulement si 2 nœuds votent différemment</text>
        <rect x="8" y="140" width="984" height="492" rx="14" fill="#f7fbfe" stroke="#1590d4" stroke-opacity=".25"/>
        <text x="26" y="166" class="petit" style="fill:#1178b3;letter-spacing:.08em">COUCHE FOG · RÉSEAU LOCAL</text>
        <g id="liens"></g><g id="iots"></g><g id="paquets"></g><g id="composants"></g><g id="bulles"></g>
      </svg>
      <div class="legende">
        <span><i style="background:var(--ok)"></i>trafic normal</span>
        <span><i style="background:var(--atk)"></i>attaque, blocage</span>
        <span><i style="background:var(--ask)"></i>doute, demande d'avis</span>
        <span><i style="background:var(--vote)"></i>vote</span>
        <span><i style="background:var(--cloud)"></i>Cloud</span>
        <span><i style="background:var(--off)"></i>hors ligne</span>
      </div>
    </section>
    <section class="boite" aria-label="Panneau de droite">
      <div class="onglets" role="tablist">
        <button role="tab" id="t-recit" aria-selected="true">Ce qui se passe</button>
        <button role="tab" id="t-details" aria-selected="false">Détails du nœud</button>
      </div>
      <div id="p-recit" class="recit" aria-live="polite"></div>
      <div id="p-details" hidden></div>
    </section>
  </div>

  <section class="boite">
    <h2>Historique des décisions</h2>
    <div class="tab-wrap" style="max-height:260px">
      <table class="histo"><thead><tr><th>Heure</th><th>IP</th><th>Signalée par</th><th>Votes des nœuds</th><th>Cloud</th><th>Résultat</th><th>Délai</th></tr></thead>
      <tbody id="histo"><tr><td colspan="7" class="vide">Aucune décision pour l'instant. Lancez une démo.</td></tr></tbody></table>
    </div>
  </section>
</div>

<script>
(() => {
const C = {ok:"#12a46b", atk:"#e03c3c", ask:"#8a5cf0", vote:"#1590d4", off:"#9ba7b2", cloud:"#c4870f", fg:"#13212e", line:"#dbe3eb"};
const NS = "http://www.w3.org/2000/svg";
const $ = id => document.getElementById(id);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const hms = ts => new Date(ts * 1000).toLocaleTimeString("fr-FR");
const fr = x => typeof x === "number" ? x.toFixed(2).replace(".", ",") : "?";
const famille = f => f ? String(f).replace("DDoS-", "").replace("_", " ") : "DDoS";

const AGENT = {x:500, y:262}, CLOUD = {x:500, y:68};
const N = {
  noeud1:{id:"noeud1", num:"1", nom:"Nœud 1", qui:"Abdallah", modele:"XGBoost", x:190, y:262, iot:[120,500]},
  noeud2:{id:"noeud2", num:"2", nom:"Nœud 2", qui:"Ola", modele:"Régression logistique", x:810, y:262, iot:[880,500]},
  noeud3:{id:"noeud3", num:"3", nom:"Nœud 3", qui:"Molka", modele:"Random Forest", x:500, y:470, iot:[500,588]},
};
const nomC = id => N[id] ? `${N[id].nom} (${N[id].qui})` : id === "cloud" ? "le Cloud" : String(id);
const THREADS = [
  {k:"iot", nom:"iot-sim", role:"publie iot/trafic"}, {k:"mqtt", nom:"mosquitto", role:"broker MQTT local"},
  {k:"det", nom:"detecteur", role:"publie fog/alertes"}, {k:"vote", nom:"votant", role:"publie fog/votes"},
  {k:"hb", nom:"heartbeat", role:"signal de vie → Cloud"}, {k:"fw", nom:"liste noire", role:"applique les blocages"},
];
for (const n of Object.values(N)) Object.assign(n, {fluxps:0, spark:Array(40).fill(0), flows:[], logs:[], actif:{}, dernierFlux:null, dernierHb:0});
const agent = {logs:[]}, cloud = {logs:[], sollicite:false};
const S = {A:{}, sim:new Set(), demo:null, bloquees:[], evenements:[], compteurs:{}, sel:"noeud3", vue:"term",
           seqMqtt:0, seqConsole:0, premierMqtt:true, tours:{}, tour:null, demoVue:null, occupe:false, messageJusqua:0};

/* ---------- état ---------- */
function etat(id){ if (S.sim.has(id)) return "panne"; const a = S.A[id]; if (!a) return "absent"; return a.vivant ? "ok" : "panne"; }
const enLigne = id => etat(id) === "ok";
const sousAttaque = id => S.demo && S.demo.mode === "attaque" && (S.demo.noeuds || []).includes(id);
function libelleEtat(id){
  const e = etat(id);
  if (e === "ok") return sousAttaque(id) ? ["sous attaque", "p-atk"] : ["en ligne", "p-ok"];
  if (e === "absent") return ["absent · PC non connecté", "p-off"];
  return [S.sim.has(id) ? "en panne (simulée)" : "en panne", "p-off"];
}
let LOGN = 0;
function log(c, cls, txt, h){ c.logs.push({h:h || new Date().toLocaleTimeString("fr-FR"), cls, txt, seq:++LOGN}); if (c.logs.length > 300) c.logs.shift(); }
const pub = (o, k) => { o.actif[k] = performance.now(); };

/* ---------- carte ---------- */
function el(tag, a, p){ const e = document.createElementNS(NS, tag); for (const k in a) e.setAttribute(k, a[k]); p && p.appendChild(e); return e; }
const liens = {};
function cliquable(g, id){ g.addEventListener("click", () => choisir(id)); g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choisir(id); } }); }
function dessiner(){
  const gL = $("liens"), gI = $("iots"), gC = $("composants"), gB = $("bulles");
  liens.cloud = el("line", {x1:AGENT.x, y1:AGENT.y, x2:CLOUD.x, y2:CLOUD.y, stroke:C.cloud, "stroke-width":2}, gL);
  for (const n of Object.values(N)) {
    liens[n.id] = el("line", {x1:n.x, y1:n.y, x2:AGENT.x, y2:AGENT.y, stroke:C.vote, "stroke-width":2}, gL);
    n.lienIot = el("line", {x1:n.iot[0], y1:n.iot[1], x2:n.x, y2:n.y, stroke:C.ok, "stroke-opacity":.3, "stroke-width":1.5, "stroke-dasharray":"3 5"}, gL);
    const g = el("g", {}, gI);
    for (let i = 0; i < 4; i++) el("rect", {x:n.iot[0] - 30 + (i % 2) * 34, y:n.iot[1] - 18 + Math.floor(i / 2) * 22, width:24, height:16, rx:4, fill:"#e9f0f6", stroke:"#bccad6"}, g);
    el("text", {x:n.iot[0] + (n.id === "noeud3" ? 52 : 0), y:n.iot[1] + (n.id === "noeud3" ? 4 : 42), "text-anchor":n.id === "noeud3" ? "start" : "middle", class:"petit"}, g).textContent = "capteurs IoT";
  }
  const gc = el("g", {class:"noeud", tabindex:0, role:"button", "aria-label":"Cloud"}, gC);
  cloud.halo = el("rect", {x:CLOUD.x - 70, y:CLOUD.y - 30, width:140, height:60, rx:30, fill:"none", stroke:C.cloud, "stroke-width":2, "stroke-dasharray":"5 5"}, gc);
  cloud.anneau = el("rect", {x:CLOUD.x - 62, y:CLOUD.y - 24, width:124, height:48, rx:24, fill:"#fff4dc", stroke:C.cloud, "stroke-width":2}, gc);
  el("text", {x:CLOUD.x, y:CLOUD.y - 2, "text-anchor":"middle", "font-weight":600}, gc).textContent = "Cloud";
  cloud.etat = el("text", {x:CLOUD.x, y:CLOUD.y + 15, "text-anchor":"middle", class:"petit"}, gc);
  el("text", {x:CLOUD.x + 84, y:CLOUD.y + 5, class:"petit"}, gc).textContent = "XGBoost global · arbitre";
  cliquable(gc, "cloud");
  const ga = el("g", {class:"noeud", tabindex:0, role:"button", "aria-label":"Agent"}, gC);
  agent.anneau = el("circle", {cx:AGENT.x, cy:AGENT.y, r:38, fill:"#fff", stroke:C.vote, "stroke-width":2.5}, ga);
  el("path", {d:`M${AGENT.x-14} ${AGENT.y+8} l14 -22 l14 22 z M${AGENT.x-5} ${AGENT.y+8} v8 h10 v-8`, fill:"none", stroke:C.vote, "stroke-width":2, "stroke-linejoin":"round"}, ga);
  el("text", {x:AGENT.x - 30, y:AGENT.y + 58, "text-anchor":"end", "font-weight":600}, ga).textContent = "Agent (vote)";
  agent.info = el("text", {x:AGENT.x - 30, y:AGENT.y + 76, "text-anchor":"end", class:"petit"}, ga);
  cliquable(ga, "agent");
  for (const n of Object.values(N)) {
    const g = el("g", {class:"noeud", tabindex:0, role:"button", "aria-label":nomC(n.id)}, gC);
    n.pulse = el("circle", {cx:n.x, cy:n.y, r:40, fill:"none", stroke:C.ok, "stroke-width":2, opacity:0}, g);
    n.sel = el("circle", {cx:n.x, cy:n.y, r:52, fill:"none", stroke:C.fg, "stroke-width":1.5, "stroke-dasharray":"3 5", opacity:0}, g);
    n.anneau = el("circle", {cx:n.x, cy:n.y, r:40, fill:"#fff", stroke:C.ok, "stroke-width":3}, g);
    el("text", {x:n.x, y:n.y + 10, "text-anchor":"middle", "font-size":30, "font-weight":700, style:"font-family:var(--f-titre)"}, g).textContent = n.num;
    const dessous = n.id !== "noeud3";
    const lx = dessous ? n.x : n.x - 58, la = dessous ? "middle" : "end", ly = dessous ? n.y + 64 : n.y - 8;
    el("text", {x:lx, y:ly, "text-anchor":la, "font-weight":600}, g).textContent = `${n.nom} · ${n.qui}`;
    el("text", {x:lx, y:ly + 18, "text-anchor":la, class:"petit"}, g).textContent = n.modele;
    n.info = el("text", {x:lx, y:ly + 36, "text-anchor":la, class:"petit"}, g);
    const bx = n.id === "noeud3" ? n.x + 56 : n.x - 70, by = n.id === "noeud3" ? n.y - 16 : n.y - 84;
    n.bulle = el("g", {opacity:0}, gB);
    n.bulleFond = el("rect", {x:bx, y:by, width:140, height:32, rx:16, fill:"#fff", stroke:C.atk, "stroke-width":2}, n.bulle);
    n.bulleTxt = el("text", {x:bx + 70, y:by + 21, "text-anchor":"middle", "font-size":13, "font-weight":700}, n.bulle);
    cliquable(g, n.id);
  }
  cloud.bulle = el("g", {opacity:0}, gB);
  cloud.bulleFond = el("rect", {x:CLOUD.x + 260, y:CLOUD.y - 16, width:150, height:32, rx:16, fill:"#fff", stroke:C.cloud, "stroke-width":2}, cloud.bulle);
  cloud.bulleTxt = el("text", {x:CLOUD.x + 335, y:CLOUD.y + 5, "text-anchor":"middle", "font-size":13, "font-weight":700}, cloud.bulle);
}
let minuterieBulles = null;
function bulle(o, v){
  const txt = (v.attaque ? "ATTAQUE " : "NORMAL ") + fr(v.score), coul = o === cloud ? C.cloud : v.attaque ? C.atk : v.doute ? C.ask : C.ok;
  o.bulleTxt.textContent = txt; o.bulleTxt.setAttribute("fill", coul); o.bulleFond.setAttribute("stroke", coul); o.bulle.setAttribute("opacity", 1);
  clearTimeout(minuterieBulles); minuterieBulles = setTimeout(effacerBulles, 15000);
}
function effacerBulles(){ for (const o of [...Object.values(N), cloud]) o.bulle.setAttribute("opacity", 0); }

const paquets = [];
function envoyer(de, vers, couleur, duree = 900, r = 5){
  return new Promise(res => paquets.push({x1:de.x ?? de[0], y1:de.y ?? de[1], x2:vers.x ?? vers[0], y2:vers.y ?? vers[1], t0:performance.now(), duree, couleur, r, res, e:null}));
}
function animer(t){
  const g = $("paquets");
  for (let i = paquets.length - 1; i >= 0; i--) {
    const p = paquets[i];
    if (!p.e) p.e = el("circle", {r:p.r, fill:p.couleur, filter:"url(#lueur)"}, g);
    const k = Math.min(1, (t - p.t0) / p.duree), e = k < .5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
    p.e.setAttribute("cx", p.x1 + (p.x2 - p.x1) * e); p.e.setAttribute("cy", p.y1 + (p.y2 - p.y1) * e);
    if (k >= 1) { p.e.remove(); paquets.splice(i, 1); p.res(); }
  }
  for (const n of Object.values(N)) {
    const ok = enLigne(n.id), att = ok && sousAttaque(n.id), coul = !ok ? C.off : att ? C.atk : C.ok;
    n.anneau.setAttribute("stroke", coul); n.anneau.setAttribute("stroke-dasharray", ok ? "" : "6 6"); n.anneau.setAttribute("opacity", ok ? 1 : .6);
    liens[n.id].setAttribute("stroke-dasharray", ok ? "" : "4 8"); liens[n.id].setAttribute("stroke-opacity", ok ? .35 : .15);
    n.lienIot.setAttribute("stroke", att ? C.atk : C.ok);
    const age = (t - (n.actif.iot || 0)) / 700;
    n.pulse.setAttribute("stroke", coul); n.pulse.setAttribute("r", 40 + Math.min(age, 1) * 16); n.pulse.setAttribute("opacity", ok ? Math.max(0, .7 - age * .7) : 0);
    n.sel.setAttribute("opacity", S.sel === n.id && !$("p-details").hidden ? .8 : 0);
    n.info.textContent = ok ? `${n.fluxps} flux/s` : etat(n.id) === "absent" ? "absent · PC non connecté" : "EN PANNE · ne vote plus";
  }
  const agentOk = !S.sim.has("agent") && (!S.A.agent || S.A.agent.vivant);
  agent.anneau.setAttribute("stroke", agentOk ? C.vote : C.off); agent.anneau.setAttribute("stroke-dasharray", agentOk ? "" : "6 6");
  agent.info.textContent = agentOk ? "sur le PC de Molka" : "en panne · l'agent de secours prend le relais";
  cloud.halo.setAttribute("stroke-opacity", cloud.sollicite ? .9 : .2);
  liens.cloud.setAttribute("stroke-opacity", cloud.sollicite ? .9 : .2); liens.cloud.setAttribute("stroke-dasharray", cloud.sollicite ? "" : "4 8");
  cloud.etat.textContent = cloud.sollicite ? "tranche le vote" : "en veille";
  requestAnimationFrame(animer);
}

/* ---------- lecture du backend (polling ; à remplacer par un WebSocket plus tard) ---------- */
async function lire(url){ const r = await fetch(url, {cache:"no-store"}); if (!r.ok) throw new Error(r.status); return r.json(); }
let derniereMaj = 0;
async function boucleApi(){
  try {
    const d = await lire("/api");
    derniereMaj = Date.now();
    const avantSim = new Set(S.sim), avantVivant = Object.fromEntries(Object.keys(N).map(id => [id, enLigne(id)]));
    S.A = d.acteurs || {}; S.sim = new Set(d.simulation || []); S.demo = d.demo; S.bloquees = d.bloquees || [];
    S.evenements = d.evenements || []; S.compteurs = d.compteurs_session || {};
    const maintenant = d.maintenant || Date.now() / 1000;
    for (const n of Object.values(N)) {
      const a = S.A[n.id];
      if (a && enLigne(n.id)) {
        if (n.dernierFlux && a.flux > n.dernierFlux.flux) {
          n.fluxps = Math.round((a.flux - n.dernierFlux.flux) / Math.max(.5, maintenant - n.dernierFlux.t));
          pub(n, "iot"); envoyer(n.iot, n, sousAttaque(n.id) ? C.atk : C.ok, 650, 4);
        } else if (n.dernierFlux) n.fluxps = 0;
        if (a.ts && a.ts !== n.dernierHb) { n.dernierHb = a.ts; pub(n, "hb"); }
        n.dernierFlux = {flux:a.flux || 0, t:maintenant};
        for (const f of a.derniers || []) if (!n.flows.some(x => x.ts === f.ts && x.ip === f.ip)) n.flows.unshift(f);
        n.flows.sort((x, y) => y.ts - x.ts); n.flows.length = Math.min(n.flows.length, 40);
        if ((a.derniers || []).some(f => f.pred === "bloquée")) pub(n, "fw");
      } else n.fluxps = 0;
      n.spark.push(n.fluxps); n.spark.shift();
      // récit d'une panne : le Cloud vient de déclarer le nœud mort (ou de nouveau vivant)
      if (S.recitPanne && S.recitPanne.id === n.id && avantVivant[n.id] !== enLigne(n.id)) suitePanne();
    }
    // une démo d'attaque démarre (lancée ici ou ailleurs) -> étape 1
    if (S.demo && S.demo.mode === "attaque" && S.demo.id !== S.demoVue) { S.demoVue = S.demo.id; debutAttaque(S.demo); }
    $("k-on").textContent = Object.keys(N).filter(enLigne).length + " / 3";
    $("k-bloq").textContent = S.compteurs.bloquer ?? 0; $("k-cloud").textContent = (S.compteurs.cloud ?? 0) + " fois";
    majBarre(); majHisto(); majDetails();
  } catch (e) { $("connexion").textContent = "pas de connexion avec le Cloud (port 8080)"; }
  setTimeout(boucleApi, 1000);
}
setInterval(() => { if (derniereMaj) $("connexion").innerHTML = Date.now() - derniereMaj < 4000 ? "<b>●</b> en direct" : "connexion perdue..."; }, 1000);

async function boucleMqtt(){
  try {
    const d = await lire("/api/mqtt?apres=" + S.seqMqtt);
    const premier = S.premierMqtt; S.premierMqtt = false;
    for (const m of d.messages || []) {
      S.seqMqtt = Math.max(S.seqMqtt, m.seq);
      if (!premier) traiter(m.topic, m.contenu || {});
    }
    S.seqMqtt = Math.max(S.seqMqtt, d.seq || 0);
  } catch (e) {}
  setTimeout(boucleMqtt, 500);
}
function quiVers(qui){
  qui = String(qui || "");
  if (qui.includes("agent")) return agent;
  for (const id of Object.keys(N)) if (qui.includes(id)) return N[id];
  if (qui.includes("cloud")) return cloud;
  return null;
}
function classeLog(t){
  t = t.toUpperCase();
  if (/ALERTE|PANNE|BLOCAGE|BLOQUER|ATTAQUE|PERTE/.test(t)) return "a";
  if (/DOUTE|VÉRIFICATION|AVIS/.test(t)) return "q";
  if (/VOTE/.test(t)) return "v";
  if (/CLOUD TRANCHE|SECOURS|BASCULE/.test(t)) return "c";
  if (/CONNECTÉ|RETOUR|REPRISE|ACTIF/.test(t)) return "o";
  return "h";
}
async function boucleConsole(){
  try {
    const d = await lire("/api/console?apres=" + S.seqConsole);
    for (const m of d.messages || []) {
      S.seqConsole = Math.max(S.seqConsole, m.seq);
      if (m.cat === "trafic") continue;
      if (m.cat === "logs") { const c = quiVers(m.noeud); if (c) log(c, classeLog(m.texte), `[${m.noeud}] ${m.texte}`, m.heure); }
      else if (m.cat === "decisions" || m.cat === "demandes") log(agent, m.cat === "decisions" ? "a" : "q", m.texte, m.heure);
      else if (m.cat === "pannes") log(cloud, "c", m.texte, m.heure);
    }
    S.seqConsole = Math.max(S.seqConsole, d.seq || 0);
    majDetails();
  } catch (e) {}
  setTimeout(boucleConsole, 1000);
}

/* ---------- récit en étapes ---------- */
function puce(v){
  if (!v) return '<span class="pastille p-off">attente</span>';
  return v.attaque ? `<span class="pastille p-atk">ATTAQUE ${fr(v.score)}</span>` : `<span class="pastille p-ok">NORMAL ${fr(v.score)}</span>`;
}
const R = {titres:[]};
function recitVide(){
  R.titres = [];
  $("p-recit").innerHTML = `
    <div class="resultat"><b>Prête pour la démo</b><span>Choisissez un nœud et lancez une attaque, ou mettez un nœud en panne. Chaque étape s'allumera ici avec les vrais messages : le nœud, son modèle, son score et son vote.</span></div>
    <div class="pas fait"><div class="rond">i</div><div><b class="t">La règle de décision</b><div class="d"><strong>3 nœuds en ligne</strong> : la majorité décide.<br><strong>Un nœud en panne</strong> : si les 2 autres sont d'accord, ils décident seuls.<br><strong>Les 2 nœuds en désaccord</strong> : le vote du Cloud tranche.</div></div></div>`;
}
function recit(titres, resultat){
  R.titres = titres;
  $("p-recit").innerHTML = `<div class="resultat" id="r-res"><b>${resultat || "En cours..."}</b><span>Suivez les étapes ci-dessous.</span></div>` +
    titres.map((t, i) => `<div class="pas" id="r${i}"><div class="rond">${i + 1}</div><div><b class="t">${t}</b><div class="d" id="r${i}d">En attente...</div></div></div>`).join("");
  ouvrirOnglet("recit");
}
function etape(i, html){
  for (let k = 0; k < R.titres.length; k++) { const e = $("r" + k); if (e) e.className = "pas" + (k < i ? " fait" : k === i ? " cour" : (e.className.includes("fait") ? " fait" : "")); }
  if (html != null && $("r" + i + "d")) $("r" + i + "d").innerHTML = html;
}
function finRecit(cls, titre, sous){
  for (let k = 0; k < R.titres.length; k++) if ($("r" + k)) $("r" + k).className = "pas fait";
  const r = $("r-res"); if (!r) return; r.className = "resultat " + cls; r.innerHTML = `<b>${titre}</b><span>${sous}</span>`;
}
const TITRES_ATTAQUE = ["Attaque lancée", "Détection par le nœud attaqué", "Votes des autres nœuds", "Le Cloud est-il utilisé ?", "Décision"];
function debutAttaque(dm){
  effacerBulles();
  S.tour = {demo:dm, id:null, votes:{}, lignes:{}};
  recit(TITRES_ATTAQUE);
  const cible = (dm.noeuds || [])[0];
  etape(0, `<strong>${famille(dm.famille)}</strong> depuis les capteurs du <strong>${nomC(cible)}</strong> · IP attaquante <strong>${esc(dm.ip)}</strong> · pendant ${dm.duree_s || 20} s`);
  etape(1, "Le détecteur du nœud analyse chaque flux avec son modèle (fenêtre de 5 s)...");
}

/* ---------- vrais messages MQTT -> carte + récit ---------- */
function tour(id){ return S.tours[id] || (S.tours[id] = {id, alerte:null, votes:{}, cloud:null, decision:null}); }
function rattacher(c){
  // le récit suit l'alerte de la démo en cours ; sans démo, il suit la dernière alerte reçue
  const demoIp = S.tour && S.tour.demo && S.tour.demo.ip;
  if (demoIp && c.ip !== demoIp) return false;
  if (S.tour && S.tour.id && S.tour.id !== c.id && S.tour.decision == null) return false;
  if (!S.tour || (S.tour.id && S.tour.id !== c.id)) { S.tour = {demo:null, id:null, votes:{}, lignes:{}}; recit(TITRES_ATTAQUE); etape(0, `Alerte reçue sans démo en cours (trafic d'attaque de fond) · IP <strong>${esc(c.ip)}</strong>`); }
  S.tour.id = c.id; return true;
}
function lignesVotes(t){
  const hors = Object.keys(N).filter(id => !(id in t.votes) && !enLigne(id));
  return `<div class="lignes">${Object.entries(t.votes).filter(([id]) => id !== t.origine).map(([id, v]) =>
      `<div class="ligne"><strong>${nomC(id)}</strong><small>${N[id].modele}</small>${puce(v)}</div>`).join("")}${hors.map(id =>
      `<div class="ligne"><strong>${nomC(id)}</strong><span class="pastille p-off">${etat(id) === "absent" ? "absent" : "en panne"} · ne vote pas</span></div>`).join("")}</div>`;
}
function traiter(topic, c){
  if (topic === "fog/alertes") {
    const n = N[c.noeud]; if (!n) return;
    const v = {attaque:c.attaque !== false, score:c.score, doute:c.type === "doute"};
    pub(n, "det"); pub(n, "vote"); bulle(n, v);
    envoyer(n, AGENT, v.doute ? C.ask : C.atk, 900, 6);
    if (!rattacher(c)) return;
    const t = S.tour; t.origine = c.noeud; t.votes[c.noeud] = v;
    etape(1, v.doute
      ? `<strong>${nomC(c.noeud)}</strong> · ${n.modele} : ${puce(v)}<br>${c.nb_flux || "Beaucoup de"} flux en 5 s de cette IP, mais son modèle dit « normal » : il envoie un <strong>doute</strong> à l'agent.`
      : `<strong>${nomC(c.noeud)}</strong> · ${n.modele} : ${puce(v)}<br>Son modèle reconnaît l'attaque : il envoie une <strong>alerte</strong> à l'agent.`);
  } else if (topic === "fog/verification") {
    const autres = Object.keys(N).filter(id => id !== c.noeud && enLigne(id));
    for (const id of autres) envoyer(AGENT, N[id], C.ask, 800, 5);
    if (S.tour && S.tour.id === c.id) etape(2, `L'agent demande l'avis de ${autres.map(nomC).join(" et ") || "personne (aucun autre nœud en ligne)"}...` + lignesVotes(S.tour));
  } else if (topic === "fog/votes") {
    const v = {attaque:!!c.attaque, score:c.score};
    if (c.noeud === "cloud") { tour(c.id).cloud = v; log(cloud, "v", `vote prêt : ${v.attaque ? "attaque" : "normal"} (${fr(v.score)}) · utilisé seulement en cas d'égalité`); return; }
    const n = N[c.noeud]; if (!n) return;
    pub(n, "vote"); bulle(n, v); envoyer(n, AGENT, C.vote, 800, 5);
    if (S.tour && S.tour.id === c.id) { S.tour.votes[c.noeud] = v; etape(2, lignesVotes(S.tour)); }
  } else if (topic === "fog/decisions") {
    const t = tour(c.id); t.decision = c;
    decisionAnimee(c, S.tour && S.tour.id === c.id ? S.tour : null);
  } else if (topic === "fog/liste_noire") {
    const n = N[c.noeud]; if (n) pub(n, "fw");
  }
}
async function decisionAnimee(c, t){
  const fog = Object.entries(c.votes || {}).filter(([k]) => k in N).map(([, v]) => v);
  const oui = fog.filter(Boolean).length, non = fog.length - oui;
  if (t) {
    t.decision = c;
    etape(3, c.cloud_utilise ? `<strong>Oui.</strong> ${esc(c.regle || "")}. L'agent demande au Cloud de trancher...`
                             : `<strong>Non.</strong> ${esc(c.regle || `${oui} attaque contre ${non} normal`)}. Le Cloud reste en veille.`);
  }
  if (c.cloud_utilise) {
    cloud.sollicite = true;
    await envoyer(AGENT, CLOUD, C.cloud, 900, 6);
    const vc = {attaque:!!(c.votes || {}).cloud, score:(c.scores || {}).cloud};
    bulle(cloud, vc);
    await envoyer(CLOUD, AGENT, C.cloud, 900, 6);
    cloud.sollicite = false;
    if (t) etape(3, `<strong>Oui.</strong> ${oui} attaque contre ${non} normal entre les nœuds en ligne.<div class="lignes"><div class="ligne"><strong>Cloud</strong><small>XGBoost global</small>${puce(vc)}<small>voix décisive</small></div></div>`);
  }
  const en = Object.keys(N).filter(enLigne);
  if (c.action === "bloquer") for (const id of en) envoyer(AGENT, N[id], C.atk, 700, 5);
  if (!t) return;
  const delai = c.delai_s != null ? String(c.delai_s).replace(".", ",") + " s" : "?";
  const ko = o => (o / 1024).toFixed(1).replace(".", ",") + " Ko";
  const cout = c.octets_collab ? ` · échanges collaboratifs ${ko(c.octets_collab)} (au lieu de ${ko(c.octets_centralise || 0)} si tout le trafic allait au Cloud)` : "";
  const qui = c.cloud_utilise ? "décision du Cloud (égalité entre les nœuds)" : fog.length >= 3 ? "décision à la majorité des 3 nœuds" : "décision des nœuds d'accord, sans le Cloud";
  if (c.action === "bloquer") {
    etape(4, `L'agent envoie l'ordre de blocage à ${en.map(nomC).join(", ")} pendant ${c.duree_s} s.`);
    finRecit("bloque", `Attaque bloquée : ${esc(c.ip)}`, `Détectée en ${delai} · ${qui}${cout}`);
  } else {
    etape(4, "Pas de blocage : surveillance seulement.");
    finRecit("ignore", `Pas d'attaque retenue pour ${esc(c.ip)}`, `${qui} · les votes disent « normal »${cout}`);
  }
}

/* ---------- récit d'une panne ---------- */
function debutPanne(id, enPanne){
  S.recitPanne = {id, enPanne};
  recit(enPanne ? ["Panne simulée", "Le Cloud ne reçoit plus le signal de vie", "Conséquence sur le vote"] : ["Nœud rétabli", "Le Cloud reçoit de nouveau le signal de vie", "Conséquence sur le vote"]);
  etape(0, enPanne ? `<strong>${nomC(id)}</strong> s'arrête : il n'analyse plus son trafic et ne vote plus.` : `<strong>${nomC(id)}</strong> reprend son analyse et ses signaux de vie.`);
  etape(1, enPanne ? "Le Cloud attend 6 s sans heartbeat avant de déclarer la panne..." : "En attente du prochain heartbeat...");
  // la panne simulée est visible tout de suite ; la détection par le Cloud arrive quelques secondes après
  setTimeout(() => { if (S.recitPanne && S.recitPanne.id === id) suitePanne(); }, enPanne ? 7000 : 3000);
}
function suitePanne(){
  const p = S.recitPanne; if (!p) return; S.recitPanne = null;
  etape(1, p.enPanne ? "Plus de heartbeat depuis 6 s : le Cloud déclare le nœud <strong>en panne</strong>. Il reste visible en gris sur la carte." : "Le nœud est de nouveau compté dans le vote.");
  const on = Object.keys(N).filter(enLigne);
  etape(2, on.length === 3 ? "3 nœuds votent : la majorité décide, le Cloud reste en veille."
    : on.length === 2 ? `Seuls <strong>${on.map(nomC).join(" et ")}</strong> votent. S'ils sont d'accord, ils décident seuls ; sinon le Cloud tranche.`
    : "Un seul nœud vote : le Cloud confirme chaque décision.");
  finRecit("panne", p.enPanne ? `${nomC(p.id)} en panne` : `${nomC(p.id)} rétabli`, `${on.length} nœud${on.length > 1 ? "s" : ""} sur 3 participent au vote.`);
}

/* ---------- historique ---------- */
function majHisto(){
  const dec = S.evenements.filter(e => e.type === "decision").slice(0, 15);
  if (!dec.length) return;
  $("histo").innerHTML = dec.map(d => {
    const fog = Object.entries(d.votes || {}).filter(([k]) => k in N).map(([, v]) => v), oui = fog.filter(Boolean).length;
    return `<tr><td>${esc(d.heure)}</td><td>${esc(d.ip)}</td><td>${nomC(d.origine)}${d.type_alerte === "doute" ? " (doute)" : ""}</td><td>${oui} attaque / ${fog.length - oui} normal</td>
      <td>${d.cloud_utilise ? '<span class="pastille p-cloud">a tranché</span>' : '<span style="color:var(--muted)">non utilisé</span>'}</td>
      <td>${d.action === "bloquer" ? '<span class="pastille p-atk">bloquée</span>' : '<span class="pastille p-ok">ignorée</span>'}</td>
      <td>${d.delai_s != null ? String(d.delai_s).replace(".", ",") + " s" : "–"}</td></tr>`;
  }).join("");
}

/* ---------- onglets et détails ---------- */
function ouvrirOnglet(o){
  $("t-recit").setAttribute("aria-selected", o === "recit"); $("t-details").setAttribute("aria-selected", o === "details");
  $("p-recit").hidden = o !== "recit"; $("p-details").hidden = o !== "details";
  if (o === "details") construireDetails();
}
$("t-recit").onclick = () => ouvrirOnglet("recit");
$("t-details").onclick = () => ouvrirOnglet("details");
function choisir(id){ S.sel = id; S.vue = "term"; ouvrirOnglet("details"); }
function spark(vals, coul){
  const max = Math.max(10, ...vals), w = 300, h = 42;
  const pts = vals.map((v, i) => [i * w / (vals.length - 1), h - 3 - v / max * (h - 8)]);
  const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" "), l = pts[pts.length - 1];
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><path d="${d} L${w} ${h} L0 ${h} Z" fill="${coul}" fill-opacity=".12"/><path d="${d}" fill="none" stroke="${coul}" stroke-width="1.6" vector-effect="non-scaling-stroke"/><circle cx="${l[0]}" cy="${l[1]}" r="3" fill="${coul}"/></svg>`;
}
function construireDetails(){
  const p = $("p-details"), id = S.sel;
  if (N[id]) {
    p.innerHTML = `<div style="display:flex;flex-direction:column;gap:10px">
      <div class="fiche-tete"><div><h3>${nomC(id)}</h3><p>Modèle : ${N[id].modele}</p></div><span id="f-etat" class="pastille"></span></div>
      <div class="chiffres"><div><span>Flux / s</span><b id="f-fps"></b></div><div><span>Flux reçus</span><b id="f-flux"></b></div><div><span>Alertes</span><b id="f-al"></b></div><div><span>Votes</span><b id="f-vo"></b></div></div>
      <div id="f-spark"></div>
      <h2>Conteneurs</h2><div class="threads" id="f-threads"></div>
      <div class="sous-onglets"><button id="v-term" data-v="term">Terminal</button><button id="v-data" data-v="data">Données reçues</button><button id="f-panne"></button></div>
      <div id="f-corps"></div></div>`;
    p.querySelectorAll("[data-v]").forEach(b => b.onclick = () => { S.vue = b.dataset.v; corpsDetails(); });
    $("f-panne").onclick = () => panne(id, !S.sim.has(id));
  } else {
    p.innerHTML = `<div style="display:flex;flex-direction:column;gap:10px">
      <div class="fiche-tete"><div><h3>${id === "agent" ? "Agent (vote)" : "Cloud"}</h3><p>${id === "agent" ? "Sur le PC de Molka · reçoit les alertes, demande les avis, applique la règle de vote" : "XGBoost global · surveille les signaux de vie · tranche en cas d'égalité"}</p></div>${id === "agent" ? '<button id="f-panne"></button>' : ""}</div>
      <h2>Terminal</h2><div id="f-corps"></div></div>`;
    if (id === "agent") $("f-panne").onclick = () => panne("agent", !S.sim.has("agent"));
    S.vue = "term";
  }
  corpsDetails();
}
function corpsDetails(){
  const c = $("f-corps"); if (!c) return;
  if ($("v-term")) { $("v-term").setAttribute("aria-pressed", S.vue === "term"); $("v-data").setAttribute("aria-pressed", S.vue === "data"); }
  c.innerHTML = S.vue === "data" ? `<div class="tab-wrap"><table><thead><tr><th>Heure</th><th>IP source</th><th>Vraie classe</th><th>Score</th><th>Prédiction</th></tr></thead><tbody id="f-rows"></tbody></table></div>` : `<div class="term" id="f-term"></div>`;
  c.dataset.n = 0; majDetails();
}
function majDetails(){
  if ($("p-details").hidden || !$("f-corps")) return;
  const id = S.sel, t = performance.now();
  if (N[id]) {
    const n = N[id], a = S.A[id] || {}, [lib, cls] = libelleEtat(id), ok = enLigne(id);
    $("f-etat").className = "pastille " + cls; $("f-etat").textContent = lib;
    $("f-fps").textContent = n.fluxps; $("f-flux").textContent = a.flux ?? 0; $("f-al").textContent = a.alertes ?? 0; $("f-vo").textContent = a.votes ?? 0;
    $("f-spark").innerHTML = spark(n.spark, sousAttaque(id) ? C.atk : C.ok);
    $("f-threads").innerHTML = THREADS.map(th => `<div class="thread"><i class="${!ok ? "" : t - (n.actif[th.k] || 0) < 900 ? "pub" : "on"}"></i><div><b>${th.nom}</b><small>${!ok ? "arrêté" : th.role}</small></div></div>`).join("");
    $("f-panne").textContent = S.sim.has(id) ? "Rétablir ce nœud" : "Simuler une panne";
    $("f-panne").disabled = etat(id) === "absent";
    if (S.vue === "data" && $("f-rows")) $("f-rows").innerHTML = n.flows.slice(0, 30).map(f => {
      const p = f.pred || "?", cl = p === "attaque" ? "atk" : p === "bloquée" ? "blq" : "ok";
      return `<tr><td>${hms(f.ts)}</td><td class="${f.label && f.label !== "BenignTraffic" ? "atk" : ""}">${esc(f.ip)}</td><td>${esc(f.label || "?")}</td><td>${fr(f.score)}</td><td class="${cl}">${esc(p)}</td></tr>`;
    }).join("") || `<tr><td colspan="5" class="vide">${etat(id) === "absent" ? "Ce PC n'est pas connecté." : "Aucun flux reçu pour l'instant."}</td></tr>`;
    else remplirTerm(n.logs, etat(id) === "absent" ? "Ce nœud n'a jamais envoyé de signal de vie : son PC n'est pas connecté." : !ok ? "Nœud en panne : il ne publie plus." : n.logs.length ? null : "En attente des journaux de ce nœud...");
  } else {
    if (id === "agent") $("f-panne").textContent = S.sim.has("agent") ? "Rétablir l'agent" : "Simuler une panne de l'agent";
    const o = id === "agent" ? agent : cloud;
    remplirTerm(o.logs, o.logs.length ? null : "En attente des journaux...");
  }
}
function remplirTerm(logs, note){
  const term = $("f-term"); if (!term) return;
  const c = $("f-corps"), deja = +c.dataset.n || 0, bas = term.scrollHeight - term.scrollTop - term.clientHeight < 30;
  if (deja === 0) term.innerHTML = "";
  for (const l of logs) if (l.seq > deja) { const d = document.createElement("div"); d.className = l.cls; d.textContent = `${l.h}  ${l.txt}`; term.appendChild(d); }
  while (term.children.length > 300) term.firstChild.remove();
  term.querySelector(".note")?.remove();
  if (note) { const d = document.createElement("div"); d.className = "h note"; d.textContent = note; term.appendChild(d); }
  c.dataset.n = logs.length ? logs[logs.length - 1].seq : -1;
  if (bas || deja === 0) term.scrollTop = term.scrollHeight;
}

/* ---------- commandes (POST vers cloud.py) ---------- */
async function poster(url, corps){
  try { const r = await fetch(url, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(corps)}); return r.ok; }
  catch (e) { return false; }
}
function message(txt, actif){ const e = $("encours"); e.textContent = txt; e.className = "encours" + (actif ? " actif" : ""); S.messageJusqua = Date.now() + 6000; }
async function panne(id, enPanne, raconter = true){
  if (!await poster("/api/simulation", {noeud:id, panne:enPanne})) { message("Commande refusée par le Cloud."); return false; }
  S.sim[enPanne ? "add" : "delete"](id);
  if (raconter && N[id]) debutPanne(id, enPanne);
  return true;
}
async function attaquer(id, fam){
  if (!enLigne(id)) { message(`${nomC(id)} n'est pas en ligne : impossible de l'attaquer.`); return false; }
  const corps = {mode:"attaque", noeud:id}; if (fam) corps.famille = fam;
  if (!await poster("/api/demo", corps)) { message("Commande refusée par le Cloud."); return false; }
  return true;
}
async function demo(k){
  if (S.occupe) return; S.occupe = true;
  document.querySelectorAll(".demo").forEach(d => d.classList.toggle("active", d.id === "d" + k));
  try {
    if (k === 1) {
      for (const id of Object.keys(N)) if (S.sim.has(id)) await panne(id, false, false);
      await attaquer("noeud3", "DDoS-ICMP_Fragmentation");
    } else {
      if (etat("noeud1") === "ok") { await panne("noeud1", true); await sleep(9000); }
      else if (etat("noeud1") === "absent") { message("Le nœud 1 (Abdallah) n'est pas connecté : il compte déjà comme en panne.", true); await sleep(1500); }
      if (k === 2) await attaquer("noeud3", "DDoS-ICMP_Fragmentation");
      else {
        if (!enLigne("noeud2")) message("La démo 3 a besoin du nœud 2 (Ola) en ligne.", true);
        else await attaquer("noeud2", "DDoS-HTTP_Flood");
      }
    }
  } finally { S.occupe = false; }
}
$("b-attaque").onclick = () => attaquer($("cible").value, $("famille").value);
$("b-panne").onclick = () => { const id = $("cible").value; panne(id, !S.sim.has(id)); };
$("cible").onchange = majBarre;
$("b-stop").onclick = () => poster("/api/demo", {mode:"stop"});
$("b-reset").onclick = async () => { for (const id of [...S.sim]) await panne(id, false, false); await poster("/api/demo", {mode:"stop"}); recitVide(); effacerBulles(); };
function majBarre(){
  const id = $("cible").value;
  $("b-panne").textContent = S.sim.has(id) ? "Rétablir ce nœud" : "Mettre en panne";
  $("b-panne").disabled = etat(id) === "absent";
  $("b-attaque").disabled = !enLigne(id);
  if (S.messageJusqua > Date.now()) return;
  const e = $("encours");
  if (S.demo && S.demo.mode === "attaque") {
    e.className = "encours actif";
    e.textContent = `Attaque ${famille(S.demo.famille)} en cours depuis les capteurs du ${(S.demo.noeuds || []).map(nomC).join(", ")} · encore ${Math.max(0, Math.round(S.demo.reste_s))} s`;
  } else if (S.demo && S.demo.mode === "normal") {
    e.className = "encours"; e.textContent = `Trafic normal uniquement · encore ${Math.max(0, Math.round(S.demo.reste_s))} s`;
  } else {
    const on = Object.keys(N).filter(enLigne), hors = Object.keys(N).filter(x => !enLigne(x));
    e.className = "encours";
    e.textContent = `En ligne : ${on.map(nomC).join(", ") || "aucun nœud"}` + (hors.length ? ` · hors ligne : ${hors.map(nomC).join(", ")}` : "");
  }
}

dessiner(); recitVide(); requestAnimationFrame(animer);
boucleApi(); boucleMqtt(); boucleConsole();
})();
</script>
</body>
</html>
"""
