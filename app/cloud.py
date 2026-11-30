"""Cloud de secours : surveillance (heartbeats), historique, état publié pour la bascule.

- un acteur sans heartbeat depuis 6 s est déclaré mort
- publie l'état sur cloud/etat (retained) : l'agent de secours et le détecteur Cloud s'en servent
- garde l'historique des décisions dans /data/historique.db (SQLite)
- tableau de bord : http://localhost:8080   (données brutes : http://localhost:8080/api)
- console « messages en direct » : écoute fog/# sur le broker Cloud ET celui du nœud 3 (sans doublons)
- journal centralisé : lignes de log de tous les programmes (topic fog/logs)
- commandes de démo (fog/demo, retenu) : attaque DDoS depuis un nœud, ou trafic normal seul
"""
import hashlib
import json
import os
import random
import sqlite3
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from commun import Mqtt, journal_central, log
from dashboard import HTML
from rapport import calculer
from rapport_page import HTML_RAPPORT

DELAI_MORT = 6
DEMARRAGE = time.time()
vus = {}                 # qui -> instant du dernier heartbeat
infos = {}               # qui -> dernier heartbeat reçu (rôle, compteurs)
morts = set()
PANNABLES = {"agent", "noeud1", "noeud2", "noeud3"}   # ce qu'on peut "éteindre" depuis le tableau de bord
simulation = set()       # pannes simulées en cours
db = sqlite3.connect("/data/historique.db", check_same_thread=False)
db.execute("CREATE TABLE IF NOT EXISTS evenements (ts REAL, type TEXT, contenu TEXT)")
verrou = threading.Lock()

# ---------- console « messages en direct » et journal centralisé ----------
messages = deque(maxlen=200)     # alertes, demandes d'avis, votes, décisions, pannes, démo
trafic = deque(maxlen=100)       # échantillon des flux reçus par les nœuds (tiré des heartbeats)
journaux = deque(maxlen=300)     # lignes de log de tous les programmes
vus_msg = deque(maxlen=2000)     # empreintes des derniers messages (un même message arrive par 2 brokers)
vus_set = set()
dernier_flux = {}                # nœud -> instant du dernier flux déjà mis dans la console
seq = [0]
verrou_console = threading.Lock()
DUREE_DEMO = 20
demo = {}                        # commande de démo en cours


def ajouter(cat, noeud, texte, ts=None, heure=None, file=None):
    with verrou_console:
        seq[0] += 1
        ts = ts or time.time()
        (file if file is not None else messages).append(
            {"seq": seq[0], "ts": ts, "heure": heure or time.strftime("%H:%M:%S", time.localtime(ts)),
             "cat": cat, "noeud": noeud, "texte": texte})


def doublon(topic, payload):
    h = hashlib.md5(topic.encode() + b"|" + payload).hexdigest()
    with verrou_console:
        if h in vus_set:
            return True
        if len(vus_msg) == vus_msg.maxlen:
            vus_set.discard(vus_msg[0])
        vus_msg.append(h)
        vus_set.add(h)
    return False


def auteur(alerte_id):
    return str(alerte_id or "").rsplit("-", 1)[0]


def lisible(topic, d):
    """(catégorie, nœud concerné, texte en français) pour un message fog/..."""
    if topic == "fog/alertes" and d.get("type") == "doute":
        return "alertes", d.get("noeud"), (f"{d.get('noeud')} a un DOUTE sur {d.get('ip')} : {d.get('nb_flux')} flux en 5 s "
                                           f"mais son modèle dit normal (score {d.get('score')}) -> il demande l'avis des autres "
                                           f"(vraie classe : {d.get('label') or '?'})")
    if topic == "fog/alertes":
        return "alertes", d.get("noeud"), (f"{d.get('noeud')} lève une ALERTE : {d.get('ip')} suspecte "
                                           f"(score {d.get('score')}, vraie classe : {d.get('label') or '?'})")
    if topic == "fog/verification":
        return "demandes", d.get("noeud"), (f"L'agent demande l'avis des autres nœuds sur l'alerte de "
                                            f"{d.get('noeud')} ({d.get('ip')})")
    if topic == "fog/votes":
        s = d.get("score")
        sc = f"score {s:.2f}, " if isinstance(s, (int, float)) else ""
        return "votes", d.get("noeud"), (f"{d.get('noeud')} vote {'ATTAQUE' if d.get('attaque') else 'normal'} "
                                         f"({sc}{d.get('modele', '?')}) sur l'alerte de {auteur(d.get('id'))}")
    if topic == "fog/decisions":
        v = d.get("votes", {})
        pour = sum(1 for x in v.values() if x)
        if d.get("action") == "bloquer":
            quoi = f"{d.get('ip')} BLOQUÉE {d.get('duree_s')} s sur tous les nœuds"
        else:
            quoi = f"{d.get('ip')} : alerte ignorée"
        pourquoi = d.get("regle") or f"{pour}/{len(v)} votes attaque"
        return "decisions", d.get("origine"), f"DÉCISION de {d.get('decide_par')} : {quoi} ({pourquoi})"
    if topic == "fog/liste_noire":
        return "decisions", d.get("noeud"), f"Liste noire de {d.get('noeud')} : {', '.join(d.get('ips', [])) or 'vide'}"
    if topic == "fog/simulation":
        return "pannes", None, f"Pannes simulées en cours : {', '.join(d.get('pannes', [])) or 'aucune'}"
    if topic == "fog/demo":
        if not d.get("mode"):
            return "pannes", None, "DÉMO terminée : trafic habituel sur tous les nœuds"
        if d["mode"] == "attaque":
            n = ", ".join(d.get("noeuds", []))
            return "pannes", n, f"DÉMO : attaque {d.get('famille') or 'DDoS'} depuis {n} (IP {d.get('ip')}) pendant {d.get('duree_s')} s"
        return "pannes", None, f"DÉMO : trafic normal uniquement pendant {d.get('duree_s')} s"
    return "autre", None, f"{topic} : {json.dumps(d, ensure_ascii=False)[:200]}"


def trafic_heartbeat(d):
    """Les 5 derniers flux d'un détecteur (nouvelle version) -> lignes « Trafic » de la console."""
    q = d.get("qui")
    for f in d.get("derniers") or []:
        if f.get("ts", 0) <= dernier_flux.get(q, 0):
            continue
        dernier_flux[q] = f["ts"]
        sc = f" (score {f['score']:.2f})" if isinstance(f.get("score"), (int, float)) else ""
        ajouter("trafic", q, f"{q} reçoit un flux de {f.get('ip')} [{f.get('label')}] → prédit {f.get('pred')}{sc}",
                ts=f["ts"], file=trafic)


# ---------- « coulisses MQTT » : les vrais messages, tels qu'ils passent (pour le scénario guidé) ----------
TOPICS_BRUTS = {"fog/alertes", "fog/verification", "fog/votes", "fog/decisions", "fog/liste_noire",
                "fog/simulation", "fog/demo", "cloud/etat"}
bruts = deque(maxlen=300)        # derniers messages importants, avec leur topic et le broker où on les a vus
echantillons = {"trafic": {}, "heartbeat": {}}   # dernier message de chaque émetteur bavard (iot/trafic, heartbeat)


def brut(topic, broker, d):
    with verrou_console:
        seq[0] += 1
        bruts.append({"seq": seq[0], "ts": time.time(), "topic": topic, "broker": broker, "contenu": d})


def nom_broker(client):
    hote = getattr(client, "host", "") or ""
    return "mosquitto-n3" if "n3" in hote else "mosquitto-cloud" if "cloud" in hote else hote


def sur_console(client, userdata, msg):
    """Tous les messages fog/# des deux brokers (Cloud et nœud 3), + iot/trafic du nœud 3."""
    if not msg.payload:
        return
    if msg.topic == "iot/trafic":                    # 20 messages/s : on garde seulement des échantillons
        try:
            d = json.loads(msg.payload)
        except ValueError:
            return
        d = {**d, "ts_recu": time.time(), "broker": nom_broker(client)}
        echantillons["trafic"][d.get("noeud")] = d
        if str(d.get("ip", "")).startswith("10.66."):
            echantillons["trafic"][f"{d.get('noeud')}-attaque"] = d
        return
    if msg.topic == "fog/heartbeat":
        return
    if doublon(msg.topic, msg.payload):
        return
    try:
        d = json.loads(msg.payload)
    except ValueError:
        return
    if msg.topic in TOPICS_BRUTS:
        brut(msg.topic, nom_broker(client), d)
    if msg.topic == "fog/logs":
        ajouter("logs", d.get("qui"), d.get("texte", ""), heure=d.get("heure"), file=journaux)
        return
    cat, noeud, texte = lisible(msg.topic, d)
    ajouter(cat, noeud, texte)


def console(apres):
    with verrou_console:
        tout = [m for f in (messages, trafic, journaux) for m in f if m["seq"] > apres]
    tout.sort(key=lambda m: m["seq"])
    return {"seq": seq[0], "messages": tout}


def enregistrer(type_, contenu):
    with verrou:
        db.execute("INSERT INTO evenements VALUES (?,?,?)", (time.time(), type_, json.dumps(contenu)))
        db.commit()


def sur_message(client, userdata, msg):
    if msg.topic.startswith("fog/") and msg.topic != "fog/heartbeat":
        sur_console(client, userdata, msg)
        return
    data = json.loads(msg.payload)
    if msg.topic == "fog/heartbeat":
        vus[data["qui"]] = time.time()
        infos[data["qui"]] = data
        echantillons["heartbeat"][data["qui"]] = {**data, "ts_recu": time.time(), "broker": "mosquitto-cloud"}
        if data.get("derniers"):
            trafic_heartbeat(data)
    elif msg.topic == "cloud/historique":
        enregistrer("decision", data)


dernier_etat = []


def surveiller():
    while True:
        time.sleep(1)
        maintenant = time.time()
        actuels = {q for q, t in vus.items() if maintenant - t > DELAI_MORT}
        for q in actuels - morts:
            log("cloud", f"PANNE : {q} ne répond plus depuis {maintenant - vus[q]:.1f} s")
            enregistrer("panne", {"qui": q, "dernier_heartbeat": vus[q], "detectee": maintenant})
            ajouter("pannes", q, f"PANNE détectée par le Cloud : {q} ne répond plus (plus de heartbeat depuis {DELAI_MORT} s)")
        for q in morts - actuels:
            log("cloud", f"RETOUR : {q} répond de nouveau")
            enregistrer("retour", {"qui": q})
            ajouter("pannes", q, f"RETOUR : {q} répond de nouveau")
        change = actuels != morts or not dernier_etat
        morts.clear()
        morts.update(actuels)
        e = etat()
        bus.publier("cloud/etat", e, retain=True)
        if change:                                   # publié chaque seconde : on ne garde que les changements
            dernier_etat[:] = [e]
            brut("cloud/etat", "mosquitto-cloud", e)


def etat():
    return {"vivants": sorted(set(vus) - morts), "morts": sorted(morts), "ts": time.time()}


def resultats():
    """Scores des modèles mesurés à l'entraînement (jeu de test CIC-IoT-2023)."""
    try:
        with open("/modeles/resultats.json", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def tableau():
    """Tout ce qu'affiche le tableau de bord, en un seul JSON."""
    maintenant = time.time()
    with verrou:
        dernieres = db.execute("SELECT ts, type, contenu FROM evenements ORDER BY ts DESC LIMIT 40").fetchall()
        compte = dict(db.execute("SELECT type, COUNT(*) FROM evenements GROUP BY type").fetchall())
        recentes = db.execute("SELECT contenu FROM evenements WHERE type='decision' AND ts > ?",
                              (maintenant - 600,)).fetchall()
        session = dict(db.execute("SELECT CASE WHEN type='decision' AND contenu LIKE '%\"action\": \"bloquer\"%' "
                                  "THEN 'bloquer' ELSE type END, COUNT(*) FROM evenements WHERE ts > ? GROUP BY 1",
                                  (DEMARRAGE,)).fetchall())
        nb_cloud = db.execute("SELECT COUNT(*) FROM evenements WHERE type='decision' AND ts > ? "
                              "AND contenu LIKE '%\"cloud_utilise\": true%'", (DEMARRAGE,)).fetchone()[0]
        nb_bloquer = db.execute("SELECT COUNT(*) FROM evenements WHERE type='decision' "
                                "AND contenu LIKE '%\"action\": \"bloquer\"%'").fetchone()[0]
    bloquees = {}
    for (c,) in recentes:
        d = json.loads(c)
        fin = d.get("ts", 0) + d.get("duree_s", 0)
        if d.get("action") == "bloquer" and fin > maintenant:
            bloquees[d["ip"]] = {"ip": d["ip"], "reste_s": round(fin - maintenant), "votes": d.get("votes", {}),
                                 "label": d.get("label"), "decide_par": d.get("decide_par"),
                                 "duree_s": d.get("duree_s", 1)}
    acteurs = {q: {**infos.get(q, {}), "vivant": q not in morts, "depuis_s": round(maintenant - t, 1)}
               for q, t in vus.items()}
    d = demo_courante()
    return {"etat": etat(), "acteurs": acteurs, "simulation": sorted(simulation), "maintenant": maintenant,
            "demo": {**d, "reste_s": round(d["fin"] - maintenant, 1)} if d else None, "resultats": resultats(), "bloquees": list(bloquees.values()),
            "compteurs_session": {"bloquer": session.get("bloquer", 0), "pannes": session.get("panne", 0),
                                  "decisions": session.get("decision", 0), "cloud": nb_cloud},
            "compteurs": {"decisions": compte.get("decision", 0), "bloquer": nb_bloquer,
                          "pannes": compte.get("panne", 0), "retours": compte.get("retour", 0)},
            "evenements": [{"ts": t, "heure": time.strftime("%H:%M:%S", time.localtime(t)), "type": ty,
                            **json.loads(c)} for t, ty, c in dernieres]}


def rapport(q):
    """GET /api/rapport?periode=heure|demarrage|tout|perso&debut=<ts>&fin=<ts>"""
    maintenant = time.time()
    periode = (q.get("periode") or ["heure"])[0]
    try:
        debut = {"heure": maintenant - 3600, "demarrage": DEMARRAGE, "tout": 0}.get(periode)             if periode != "perso" else float(q["debut"][0])
        fin = float(q["fin"][0]) if periode == "perso" and q.get("fin") else maintenant
    except (KeyError, ValueError, IndexError):
        debut, fin = maintenant - 3600, maintenant
    with verrou:
        lignes = db.execute("SELECT ts, type, contenu FROM evenements WHERE ts BETWEEN ? AND ? ORDER BY ts",
                            (debut, fin)).fetchall()
        premier = db.execute("SELECT MIN(ts) FROM evenements").fetchone()[0]
    r = calculer(lignes, resultats(), debut or premier or 0, fin)
    r.update(genere=maintenant, demarrage=DEMARRAGE, periode_nom=periode)
    return r


def demo_courante():
    return dict(demo) if demo and demo.get("fin", 0) > time.time() else None


def publier_demo(**commande):
    bus.publier("fog/demo", {**commande, "ts": time.time()}, retain=True)


def lancer_demo(mode, noeuds, famille=None):
    ident = f"demo-{int(time.time() * 1000)}"
    ip = f"10.66.{random.randint(1, 250)}.{random.randint(20, 250)}" if mode == "attaque" else None
    demo.clear()
    demo.update(id=ident, mode=mode, noeuds=noeuds, ip=ip, duree_s=DUREE_DEMO, famille=famille, fin=time.time() + DUREE_DEMO)
    # attaque : les autres nœuds passent en trafic normal pendant la démo (sinon leurs attaques de fond se mélangent)
    normaux = [n for n in ("noeud1", "noeud2", "noeud3", "cloud") if n not in noeuds] if mode == "attaque" else []
    publier_demo(id=ident, mode=mode, noeuds=noeuds, ip=ip, duree_s=DUREE_DEMO, normaux=normaux, famille=famille)
    enregistrer("demo", {"mode": mode, "noeuds": noeuds, "ip": ip, "duree_s": DUREE_DEMO, "famille": famille})
    log("cloud", f"DÉMO lancée : {mode} sur {', '.join(noeuds)}" + (f" (IP attaquante {ip})" if ip else ""))

    def finir():
        time.sleep(DUREE_DEMO)
        if demo.get("id") == ident:            # pas remplacée entre-temps
            demo.clear()
            publier_demo(id=ident + "-fin", mode=None, noeuds=[])
    threading.Thread(target=finir, daemon=True).start()


def publier_simulation():
    bus.publier("fog/simulation", {"pannes": sorted(simulation), "ts": time.time()}, retain=True)


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api/console"):
            try:
                apres = int((parse_qs(urlparse(self.path).query).get("apres") or ["0"])[0])
            except ValueError:
                apres = 0
            corps, type_ = json.dumps(console(apres), ensure_ascii=False).encode(), "application/json"
        elif self.path.startswith("/api/mqtt"):
            try:
                apres = int((parse_qs(urlparse(self.path).query).get("apres") or ["0"])[0])
            except ValueError:
                apres = 0
            with verrou_console:
                liste = [m for m in bruts if m["seq"] > apres]
            for _ in range(5):                       # les échantillons changent 20 fois/s : on réessaie si besoin
                try:
                    corps = json.dumps({"seq": seq[0], "messages": liste, "echantillons": echantillons},
                                       ensure_ascii=False).encode()
                    break
                except RuntimeError:
                    time.sleep(0.01)
            type_ = "application/json"
        elif self.path.startswith("/api/rapport"):
            corps, type_ = json.dumps(rapport(parse_qs(urlparse(self.path).query)), ensure_ascii=False).encode(), "application/json"
        elif self.path.startswith("/rapport"):
            corps, type_ = HTML_RAPPORT.encode(), "text/html"
        elif self.path.startswith("/api"):
            corps, type_ = json.dumps(tableau(), ensure_ascii=False, indent=2).encode(), "application/json"
        else:
            corps, type_ = HTML.encode(), "text/html"
        self.send_response(200)
        self.send_header("Content-Type", f"{type_}; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corps)

    def repondre(self, data, code=200):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_POST(self):
        """POST /api/simulation  {"noeud": "noeud3", "panne": true|false}
        POST /api/demo        {"mode": "attaque"|"normal"|"stop", "noeud": "noeud1"|"noeud2"|"noeud3"}"""
        if self.path == "/api/demo":
            try:
                d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            except Exception:
                d = {}
            if d.get("mode") == "attaque" and d.get("noeud") in ("noeud1", "noeud2", "noeud3"):
                famille = d.get("famille") if str(d.get("famille") or "").startswith("DDoS-") else None
                lancer_demo("attaque", [d["noeud"]], famille)
            elif d.get("mode") == "normal":
                lancer_demo("normal", ["noeud1", "noeud2", "noeud3", "cloud"])
            elif d.get("mode") == "stop":
                demo.clear()
                publier_demo(id=f"stop-{int(time.time() * 1000)}", mode=None, noeuds=[])
                log("cloud", "DÉMO arrêtée depuis le tableau de bord")
            else:
                return self.repondre({"erreur": "commande inconnue"}, 400)
            return self.repondre({"demo": demo_courante()})
        try:
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            assert self.path == "/api/simulation" and d.get("noeud") in PANNABLES
        except Exception:
            self.send_response(400)
            self.end_headers()
            return
        (simulation.add if d.get("panne") else simulation.discard)(d["noeud"])
        enregistrer("simulation", {"noeud": d["noeud"], "panne": bool(d.get("panne"))})
        publier_simulation()
        log("cloud", f"SIMULATION : {d['noeud']} {'mis en panne' if d.get('panne') else 'rétabli'} "
                     f"(pannes simulées : {sorted(simulation) or 'aucune'})")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"simulation": sorted(simulation)}).encode())

    def log_message(self, *args):
        pass


bus = Mqtt("cloud", "mosquitto-cloud", ["fog/#", "cloud/historique"], sur_message)
journal_central(bus)
# 2e écoute : broker du nœud 3 / agent (alertes, votes...). Dans un thread : s'il est éteint, le Cloud continue.
threading.Thread(target=lambda: Mqtt("cloud-ecoute-n3", os.getenv("BROKER_N3", "mosquitto-n3"), ["fog/#", "iot/trafic"], sur_console),
                 daemon=True).start()
publier_simulation()     # au démarrage : aucune panne simulée
publier_demo(id=f"init-{int(time.time())}", mode=None, noeuds=[])   # et aucune démo en cours
threading.Thread(target=surveiller, daemon=True).start()
log("cloud", "surveillance démarrée, tableau de bord sur http://localhost:8080")
ThreadingHTTPServer(("0.0.0.0", 8080), Page).serve_forever()
