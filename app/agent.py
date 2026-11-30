"""Agent orchestrateur : recueille les votes et décide à la majorité.

1. reçoit une alerte d'un détecteur (fog/alertes) -> ce nœud vote "attaque"
2. demande l'avis des autres nœuds (fog/verification) avec les features du flux
3. attend les votes 2 s (fog/votes)
4. règle de décision (choix de Molka) :
   - 3 nœuds Fog votent : la majorité décide (2 « attaque » sur 3 -> blocage)
   - 2 nœuds Fog votent (le 3e est en panne) : s'ils sont d'accord, ils décident seuls ;
     s'ils sont en désaccord (1 oui, 1 non), le vote du Cloud tranche
   - le Cloud vote dès qu'un nœud manque, mais son vote n'est utilisé QUE pour départager
5. publie l'ordre (fog/decisions) avec le délai de détection et le coût de communication

Le même code tourne dans le Cloud comme AGENT DE SECOURS (SECOURS=1) :
il reste en veille et ne s'active que si le Cloud déclare l'agent principal mort.

L'agent écoute les DEUX brokers (nœud 3 et Cloud) : après une panne, les détecteurs
qui ont basculé sur le Cloud sont toujours servis, sans redémarrage.
"""
import json
import os
import threading
import time

from commun import Mqtt, journal_central, log

NOM = os.getenv("NOM", "agent")
SECOURS = os.getenv("SECOURS", "0") == "1"
ATTENTE_VOTES = 2.0
VOTES_REQUIS = 2
DUREE_BLOCAGE = int(os.getenv("DUREE_BLOCAGE", "300"))

en_cours = {}            # id alerte -> {"alerte", "votes"}
actif = not SECOURS
deja_decide = {}         # ip -> instant (évite de redécider la même IP)
simule_panne = False     # panne simulée depuis le tableau de bord (agent principal seulement)
NOEUDS_FOG = ("noeud1", "noeud2", "noeud3")


def sur_message(client, userdata, msg):
    data = json.loads(msg.payload)
    if not actif:
        return
    if msg.topic == "fog/alertes":
        if time.time() - deja_decide.get(data["ip"], 0) < 30:
            return
        deja_decide[data["ip"]] = time.time()
        # « doute » : le nœud voit beaucoup de flux mais son modèle dit normal -> il vote normal
        verif = {k: data[k] for k in ("id", "noeud", "ip", "features")}
        en_cours[data["id"]] = {"alerte": data, "votes": {data["noeud"]: bool(data.get("attaque", True))},
                                "scores": {data["noeud"]: data["score"]},
                                "octets": len(msg.payload) + len(json.dumps(verif))}
        bus.publier("fog/verification", verif)
        log(NOM, f"{'doute' if data.get('type') == 'doute' else 'alerte'} de {data['noeud']} sur {data['ip']} -> vérification demandée")
        threading.Timer(ATTENTE_VOTES, decider, args=(data["id"],)).start()
    elif msg.topic == "fog/votes" and data["id"] in en_cours:
        c = en_cours[data["id"]]
        if data["noeud"] in c["votes"]:
            return                     # même vote reçu par l'autre broker
        c["votes"][data["noeud"]] = data["attaque"]
        c["scores"][data["noeud"]] = data["score"]
        c["octets"] += len(msg.payload)
        log(NOM, f"  vote de {data['noeud']} : {'attaque' if data['attaque'] else 'normal'} (score {data['score']})")


def regle(votes):
    """(bloquer ?, cloud utilisé ?, explication) selon la règle de Molka."""
    fog = {n: v for n, v in votes.items() if n in NOEUDS_FOG}
    pour, contre = sum(fog.values()), len(fog) - sum(fog.values())
    if len(fog) >= 3:
        return pour >= 2, False, f"{len(fog)} nœuds : majorité {max(pour, contre)} contre {min(pour, contre)}"
    if len(fog) == 2 and pour != contre:
        return pour == 2, False, f"2 nœuds d'accord ({'deux attaque' if pour == 2 else 'deux normal'}), Cloud non sollicité"
    if "cloud" in votes:
        quoi = "2 nœuds en désaccord (1 contre 1)" if len(fog) == 2 else f"{len(fog)} nœud seul"
        return bool(votes["cloud"]), True, f"{quoi} : le Cloud tranche ({'attaque' if votes['cloud'] else 'normal'})"
    return pour >= 2, False, f"{len(fog)} vote(s) sans le Cloud : pas de majorité"


def decider(alerte_id):
    c = en_cours.pop(alerte_id)
    a, votes = c["alerte"], c["votes"]
    bloquer, cloud_utilise, explication = regle(votes)
    action = "bloquer" if bloquer else "ignorer"
    maintenant = time.time()
    premier = a.get("premier_flux", a.get("debut", a.get("ts", maintenant)))
    decision = {"id": alerte_id, "ip": a["ip"], "action": action, "duree_s": DUREE_BLOCAGE,
                "votes": votes, "scores": c["scores"], "decide_par": NOM, "origine": a["noeud"], "label": a.get("label"),
                "type_alerte": a.get("type", "alerte"), "regle": explication, "cloud_utilise": cloud_utilise,
                "debut_attaque": a.get("debut", premier), "ts": maintenant,
                # mesures demandées dans le projet : délai de détection et coût de communication
                "delai_s": round(maintenant - premier, 2),
                "octets_centralise": int(a.get("nb_flux", 0)) * int(a.get("octets_flux", 0))}
    decision["octets_collab"] = c["octets"] + len(json.dumps(decision)) + 30
    bus.publier("fog/decisions", decision)
    cloud.publier("cloud/historique", decision)
    log(NOM, f"DÉCISION {action.upper()} {a['ip']} : {explication} {votes}")


def sur_etat_cloud(client, userdata, msg):
    global actif, simule_panne
    if msg.topic == "fog/simulation":
        if not SECOURS:
            panne = "agent" in json.loads(msg.payload).get("pannes", [])
            if panne != simule_panne:
                simule_panne, actif = panne, not panne
                log(NOM, "PANNE SIMULÉE : l'agent se tait" if panne else "fin de la panne simulée : agent actif")
        return
    if SECOURS:
        etat = json.loads(msg.payload)
        nouveau = "agent" in etat.get("morts", [])
        if nouveau != actif:
            actif = nouveau
            log(NOM, "AGENT DE SECOURS ACTIVÉ" if actif else "agent principal revenu, mise en veille")


class Bus:
    """Un client MQTT par broker écouté ; publier() envoie sur tous."""

    def __init__(self, brokers):
        self.clients = []
        for b in [x.strip() for x in brokers.split(",") if x.strip()]:
            # chaque connexion dans son thread : un broker éteint ne bloque pas les autres
            threading.Thread(target=self._ajouter, args=(b,), daemon=True).start()

    def _ajouter(self, broker):
        self.clients.append(Mqtt(f"{NOM}-{broker.replace(':', '-')}", broker, ["fog/alertes", "fog/votes"], sur_message))

    def publier(self, topic, data):
        for c in list(self.clients):
            c.publier(topic, data)


bus = Bus(os.getenv("BROKERS", os.getenv("BROKER", "mosquitto-n3")))
cloud = Mqtt(f"{NOM}-cloud", os.getenv("BROKER_CLOUD", "mosquitto-cloud"), ["cloud/etat", "fog/simulation"], sur_etat_cloud)
journal_central(cloud)
log(NOM, "en veille (secours)" if SECOURS else "actif")
while True:
    if not SECOURS and not simule_panne:
        cloud.publier("fog/heartbeat", {"qui": "agent", "role": "agent", "ts": time.time()})
    time.sleep(2)
