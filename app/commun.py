"""Outils partagés : connexion MQTT avec bascule, features, chargement du modèle."""
import json
import os
import threading
import time

import paho.mqtt.client as mqtt

# Colonnes du dataset CIC-IoT-2023 utilisées par LES TROIS modèles (même espace de features)
# (colonnes présentes dans les deux versions des CSV CIC-IoT-2023 : avec colonne "label" ou un dossier par classe)
FEATURES = [
    "Header_Length", "Protocol Type", "Rate",
    "fin_flag_number", "syn_flag_number", "rst_flag_number", "psh_flag_number",
    "ack_flag_number",
    "TCP", "UDP", "ICMP", "Min", "Max", "AVG", "Tot size", "IAT", "Variance",
]
# "Number", "Tot sum" et les compteurs (syn_count, ack_count, fin_count, rst_count) sont retirés : dans CIC-IoT-2023 elles dépendent de la taille de la fenêtre
# de capture (10 paquets pour le trafic normal, 100 pour les DDoS) et non du trafic lui-même.
# Les garder donnerait un score parfait trompeur (fuite d'information).
NORMAL = "BenignTraffic"


_journal = {"client": None}      # client MQTT vers le broker Cloud, pour le journal centralisé


def journal_central(client):
    """Chaque programme enregistre ici son client Cloud : log() publiera aussi sur fog/logs."""
    _journal["client"] = client


def log(qui, *msg):
    heure, texte = time.strftime("%H:%M:%S"), " ".join(str(m) for m in msg)
    print(heure, f"[{qui}]", texte, flush=True)
    c = _journal["client"]
    if c is not None:
        try:     # qos 0 : un journal perdu pendant une coupure n'est pas grave
            c.c.publish("fog/logs", json.dumps({"qui": qui, "heure": heure, "texte": texte}, ensure_ascii=False), qos=0)
        except Exception:
            pass


def vecteur(features: dict) -> list:
    return [float(features.get(f, 0) or 0) for f in FEATURES]


class Mqtt:
    """Client MQTT qui essaie une liste de brokers dans l'ordre.

    Si le broker courant ne répond plus pendant 3 s, il passe au suivant
    (c'est la bascule vers le Cloud en cas de panne).
    """

    def __init__(self, nom, brokers, abonnements=(), on_message=None):
        self.nom = nom
        self.brokers = [b.strip() for b in brokers.split(",") if b.strip()]
        self.i = 0
        self.abonnements = list(abonnements)
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{nom}-{os.getpid()}")
        self.c.on_connect = self._connecte
        self.c.on_disconnect = self._deconnecte
        if on_message:
            self.c.on_message = on_message
        self.coupe_depuis = None
        self.connecte_le = None
        self._connecter()
        threading.Thread(target=self._surveiller, daemon=True).start()

    @property
    def broker(self):
        return self.brokers[self.i]

    def _connecte(self, client, userdata, flags, rc, props=None):
        for t in self.abonnements:
            client.subscribe(t, qos=1)
        if self.coupe_depuis:
            log(self.nom, f"BASCULE vers {self.broker} en {time.time() - self.coupe_depuis:.1f} s")
        else:
            log(self.nom, f"connecté à {self.broker}")
        self.coupe_depuis = None
        self.connecte_le = time.time()

    def _deconnecte(self, client, userdata, flags, rc, props=None):
        if self.coupe_depuis is None:
            self.coupe_depuis = time.time()
            log(self.nom, f"perte de {self.broker}")

    def _connecter(self):
        essais = 0
        while True:
            # un broker s'écrit "nom" (même PC, port 1883) ou "IP:port" (autre PC du Wi-Fi)
            hote, _, port = self.broker.partition(":")
            try:
                self.c.connect(hote, int(port or 1883), keepalive=3)
                self.c.loop_start()
                return
            except OSError:
                if essais % 10 == 0:
                    log(self.nom, f"impossible de joindre {self.broker}, nouvel essai...")
                essais += 1
                self.coupe_depuis = self.coupe_depuis or time.time()
                self.i = (self.i + 1) % len(self.brokers)
                time.sleep(1)

    def _surveiller(self):
        while True:
            time.sleep(1)
            if self.coupe_depuis and time.time() - self.coupe_depuis > 3 and len(self.brokers) > 1:
                self.c.loop_stop()
                try:
                    self.c.disconnect()
                except Exception:
                    pass
                self.i = (self.i + 1) % len(self.brokers)
                self._connecter()

    def publier(self, topic, data, retain=False):
        self.c.publish(topic, json.dumps(data), qos=1, retain=retain)
