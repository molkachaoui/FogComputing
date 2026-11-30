"""Détecteur d'un nœud : applique SON modèle au trafic, alerte, vote, applique les blocages.

Connexions MQTT :
  local  : broker du nœud   -> iot/trafic (entrée), fog/liste_noire (sortie, retained)
  agent  : broker de l'agent -> fog/alertes, fog/verification, fog/votes, fog/decisions
           (liste "mosquitto-n3,mosquitto-cloud" : bascule vers le Cloud si le nœud 3 tombe)
  cloud  : broker du Cloud  -> fog/heartbeat toutes les 2 s, cloud/etat
"""
import json
import os
import threading
import time
from collections import defaultdict, deque

import joblib

from commun import Mqtt, journal_central, log, vecteur

NOEUD = os.getenv("NOEUD", "noeud1")
MODELE = os.getenv("MODELE", f"/modeles/{NOEUD}.joblib")
FENETRE_S = 5           # fenêtre d'observation par IP
SEUIL_FLUX = 10         # nb de flux "attaque" dans la fenêtre pour lever une alerte
SEUIL_VOLUME = 40       # nb de flux (tous) d'une même IP dans la fenêtre : volume suspect -> « doute »
                        # (un capteur normal envoie 1 à 4 flux/s, une attaque de démo 20 flux/s)

modele = joblib.load(MODELE)
nom_modele = type(modele[-1] if hasattr(modele, "steps") else modele).__name__
fenetres = defaultdict(deque)          # ip -> instants des flux classés "attaque"
volumes = defaultdict(deque)           # ip -> instants de TOUS les flux reçus (volume)
derniere_alerte = {}
bloquees = {}                          # ip -> fin du blocage
etat_cloud = {"morts": []}
stats = {"flux": 0, "alertes": 0, "votes": 0}
simule = {"panne": False}           # panne simulée depuis le tableau de bord
derniers = deque(maxlen=5)          # 5 derniers flux reçus (affichés sur le tableau de bord)


def score(features: dict) -> float:
    return float(modele.predict_proba([vecteur(features)])[0][1])


# ---------- trafic local ----------
def sur_trafic(client, userdata, msg):
    if simule["panne"]:
        return                         # nœud "éteint" : il ne traite plus rien
    f = json.loads(msg.payload)
    stats["flux"] += 1
    if f["ip"] in bloquees:
        derniers.append({"ip": f["ip"], "label": f.get("label"), "pred": "bloquée", "score": None, "ts": time.time()})
        return
    s = score(f["features"])
    maintenant = time.time()
    v = volumes[f["ip"]]
    v.append(maintenant)
    while v and v[0] < maintenant - FENETRE_S:
        v.popleft()
    derniers.append({"ip": f["ip"], "label": f.get("label"), "pred": "attaque" if s >= 0.5 else "normal",
                     "score": round(s, 3), "ts": time.time()})
    q = fenetres[f["ip"]]
    if s >= 0.5:
        q.append(maintenant)
    while q and q[0] < maintenant - FENETRE_S:
        q.popleft()
    if maintenant - derniere_alerte.get(f["ip"], 0) <= 10:
        return
    # 1) le modèle local est sûr : ALERTE (ce nœud vote attaque)
    # 2) volume anormal mais le modèle local ne reconnaît pas l'attaque : DOUTE, on demande l'avis des autres
    if len(q) >= SEUIL_FLUX:
        type_, attaque = "alerte", True
    elif len(v) >= SEUIL_VOLUME and s < 0.5:
        type_, attaque = "doute", False
    else:
        return
    derniere_alerte[f["ip"]] = maintenant
    stats["alertes"] += 1
    alerte = {"id": f"{NOEUD}-{int(maintenant * 1000)}", "noeud": NOEUD, "ip": f["ip"], "type": type_,
              "attaque": attaque, "score": round(s, 3), "features": f["features"], "label": f.get("label"),
              "nb_flux": len(v), "premier_flux": v[0], "octets_flux": len(msg.payload),
              "debut": v[0], "ts": maintenant}
    agent.publier("fog/alertes", alerte)
    if attaque:
        log(NOEUD, f"ALERTE {f['ip']} ({len(q)} flux suspects en {FENETRE_S}s, score {s:.2f})")
    else:
        log(NOEUD, f"DOUTE sur {f['ip']} ({len(v)} flux en {FENETRE_S}s mais mon modèle dit normal, "
                   f"score {s:.2f}) -> demande d'avis aux autres nœuds")


# ---------- échanges avec l'agent ----------
def sur_agent(client, userdata, msg):
    if simule["panne"]:
        return
    data = json.loads(msg.payload)
    if msg.topic == "fog/verification":
        if NOEUD == "cloud" and all(n in etat_cloud.get("vivants", []) for n in ("noeud1", "noeud2", "noeud3")):
            return                     # le Cloud ne vote que si un des 3 nœuds est mort ou absent
        if data["noeud"] == NOEUD:
            return                     # c'est notre propre alerte : notre vote est déjà compté
        s = score(data["features"])
        stats["votes"] += 1
        agent.publier("fog/votes", {"id": data["id"], "noeud": NOEUD, "attaque": s >= 0.5,
                                    "score": round(s, 3), "modele": nom_modele})
        log(NOEUD, f"VOTE sur l'alerte de {data['noeud']} ({data['ip']}) : "
                   f"{'ATTAQUE' if s >= 0.5 else 'normal'} (score {s:.2f}, {nom_modele})")
    elif msg.topic == "fog/decisions" and data["action"] == "bloquer":
        bloquees[data["ip"]] = time.time() + data["duree_s"]
        publier_liste_noire()
        log(NOEUD, f"BLOCAGE de {data['ip']} pour {data['duree_s']} s (votes {data['votes']})")


def sur_cloud(client, userdata, msg):
    data = json.loads(msg.payload)
    if msg.topic == "fog/simulation":
        panne = NOEUD in data.get("pannes", [])
        if panne != simule["panne"]:
            simule["panne"] = panne
            log(NOEUD, "PANNE SIMULÉE : plus de heartbeat, plus d'analyse ni de vote" if panne
                else "fin de la panne simulée : reprise normale")
    else:
        etat_cloud.update(data)


def publier_liste_noire():
    local.publier("fog/liste_noire", {"noeud": NOEUD, "ips": sorted(bloquees)}, retain=True)


def boucle():
    while True:
        time.sleep(2)
        if not simule["panne"]:
            cloud.publier("fog/heartbeat", {"qui": NOEUD, "role": "detecteur", "ts": time.time(), "modele": nom_modele,
                                           "derniers": list(derniers), **stats})
        expirees = [ip for ip, fin in bloquees.items() if fin < time.time()]
        for ip in expirees:
            del bloquees[ip]
        if expirees:
            publier_liste_noire()


log(NOEUD, f"modèle chargé : {nom_modele}")
local = Mqtt(f"det-{NOEUD}-local", os.getenv("BROKER_LOCAL", "mosquitto-n1"), ["iot/trafic"], sur_trafic)
agent = Mqtt(f"det-{NOEUD}-agent", os.getenv("BROKERS_AGENT", "mosquitto-n3,mosquitto-cloud"),
             ["fog/verification", "fog/decisions"], sur_agent)
cloud = Mqtt(f"det-{NOEUD}-cloud", os.getenv("BROKER_CLOUD", "mosquitto-cloud"), ["cloud/etat", "fog/simulation"], sur_cloud)
journal_central(cloud)
publier_liste_noire()
log(NOEUD, f"détecteur prêt ({nom_modele})")
threading.Thread(target=boucle, daemon=True).start()
while True:
    time.sleep(3600)
