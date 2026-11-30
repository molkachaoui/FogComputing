"""Objets IoT simulés : rejouent des lignes du dataset sur le broker MQTT du nœud.

- Trafic normal : IP des capteurs 192.168.X.10..19
- Attaques     : IP des attaquants 10.66.0.10 et 10.66.0.11
- Les IP présentes dans la liste noire du nœud ne sont plus envoyées (effet du blocage).
- Si le broker du nœud tombe, bascule vers le broker suivant (Cloud).
- Mode démo (commande fog/demo du broker Cloud, envoyée par le tableau de bord) :
    "attaque" : pendant N s, uniquement des lignes DDoS du dataset, depuis l'IP d'attaquant choisie
    "normal"  : pendant N s, uniquement du trafic normal
"""
import json
import os
import random
import threading
import time

import pandas as pd

from commun import FEATURES, NORMAL, Mqtt, journal_central, log

NOEUD = os.getenv("NOEUD", "noeud1")
BROKERS = os.getenv("BROKERS", "mosquitto-n1,mosquitto-cloud")
# broker Cloud : variable BROKER_CLOUD, sinon le dernier de BROKERS (c'est le Cloud dans tous les docker-compose)
BROKER_CLOUD = os.getenv("BROKER_CLOUD") or BROKERS.split(",")[-1].strip()
DEBIT = float(os.getenv("FLUX_PAR_SECONDE", "20"))
ATTAQUANTS = ["10.66.0.10", "10.66.0.11"]
CAPTEURS = [f"192.168.{NOEUD[-1]}.{10 + i}" for i in range(10)]
liste_noire = set()
demo = {"id": None, "mode": None, "fin": 0, "ip": None, "famille": None}


def recevoir(client, userdata, msg):
    global liste_noire
    liste_noire = set(json.loads(msg.payload).get("ips", []))


def sur_demo(client, userdata, msg):
    d = json.loads(msg.payload)
    if d.get("mode") == "attaque" and NOEUD in d.get("normaux", []):
        # pendant une attaque de démo sur un AUTRE nœud, ce nœud n'envoie que du trafic normal (démo plus lisible)
        d = {**d, "mode": "normal", "noeuds": [NOEUD]}
    if not d.get("mode") or NOEUD not in d.get("noeuds", []):
        if demo["mode"]:                           # démo arrêtée ou remplacée par une autre
            demo.update(id=d.get("id"), mode=None, fin=0)
            log(f"iot-{NOEUD}", "DÉMO terminée : retour au trafic habituel")
        return
    if d.get("id") == demo["id"]:
        return                                     # même commande re-reçue après une reconnexion
    # fin calculée avec l'horloge locale (les horloges des PC ne sont pas forcément à l'heure)
    demo.update(id=d["id"], mode=d["mode"], fin=time.time() + float(d.get("duree_s", 20)), ip=d.get("ip"),
                famille=d.get("famille"))
    if d["mode"] == "attaque":
        log(f"iot-{NOEUD}", f"DÉMO : attaque {demo['famille'] or 'DDoS'} depuis {demo['ip']} pendant "
                            f"{d.get('duree_s', 20)} s (uniquement des lignes d'attaque du dataset)")
    else:
        log(f"iot-{NOEUD}", f"DÉMO : trafic normal uniquement pendant {d.get('duree_s', 20)} s")


def mode_courant():
    if demo["mode"] and time.time() > demo["fin"]:
        log(f"iot-{NOEUD}", "DÉMO terminée : retour au trafic habituel")
        demo.update(mode=None, fin=0)
    return demo["mode"]


def charger():
    fichier = f"/data/rejeu_{NOEUD}.csv"
    if not os.path.exists(fichier):
        raise SystemExit(f"{fichier} absent : lancez d'abord l'entraînement (voir README)")
    df = pd.read_csv(fichier)
    log(NOEUD, f"rejeu de {len(df)} lignes")
    lignes = [({f: float(r[f]) for f in FEATURES}, r["label"]) for r in df.to_dict("records")]
    attaques = [x for x in lignes if str(x[1]).startswith("DDoS")] or [x for x in lignes if x[1] != NORMAL]
    normales = [x for x in lignes if x[1] == NORMAL]
    return lignes, attaques, normales


def main():
    lignes, attaques, normales = charger()
    client = Mqtt(f"iot-{NOEUD}", BROKERS, ["fog/liste_noire"], recevoir)

    def connecter_cloud():                         # dans un thread : un Cloud absent ne bloque pas le trafic
        cloud = Mqtt(f"iot-{NOEUD}-cloud", BROKER_CLOUD, ["fog/demo"], sur_demo)
        journal_central(cloud)
    threading.Thread(target=connecter_cloud, daemon=True).start()

    envoyes = 0
    while True:
        mode = mode_courant()
        pool = attaques if mode == "attaque" else normales if mode == "normal" else lignes
        if mode == "attaque" and demo["famille"]:      # une seule famille d'attaque (ex. DDoS-HTTP_Flood)
            pool = [x for x in attaques if x[1] == demo["famille"]] or attaques
        features, label = random.choice(pool)
        if mode == "attaque" and demo["ip"]:
            ip = demo["ip"]
        else:
            ip = random.choice(ATTAQUANTS) if label != NORMAL else random.choice(CAPTEURS)
        if ip in liste_noire:                      # bloqué par le pare-feu du nœud
            if mode != "attaque":
                continue                           # (en démo d'attaque on attend quand même, sinon boucle à vide)
        else:
            client.publier("iot/trafic", {"noeud": NOEUD, "ip": ip, "features": features,
                                          "label": label, "ts": time.time()})
            envoyes += 1
            if envoyes % 200 == 0:
                log(f"iot-{NOEUD}", f"{envoyes} flux envoyés via {client.broker}, bloquées : {sorted(liste_noire)}")
        time.sleep(1 / DEBIT)


if __name__ == "__main__":
    main()
