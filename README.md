# Détection collaborative de cyberattaques IoT avec le Fog Computing

Des nœuds Fog, placés près des objets IoT, détectent les attaques DDoS chacun avec son propre modèle.
Quand un nœud repère une attaque, ou qu'il a un doute, il demande l'avis des autres nœuds. La décision
de bloquer l'attaquant est prise collectivement, et un Cloud de secours prend le relais en cas de panne.

Projet réalisé par **Molka** (nœud 3, orchestrateur), **Abdallah** (nœud 1) et **Ola** (nœud 2).
Dataset : [CIC-IoT-2023](https://cicresearch.ca/IOTDataset/CIC_IOT_Dataset2023/).

---

**Vidéo de démonstration** : [video/DemoFog.mp4](video/DemoFog.mp4)

---

## 1. Problématique

Les objets IoT (caméras, capteurs, domotique) multiplient la surface d'attaque, en particulier pour les
attaques par déni de service distribué (DDoS). Une détection uniquement dans le Cloud impose d'y envoyer
tout le trafic : le délai de réaction et le volume de données augmentent.

Ce projet rapproche la détection des objets : chaque **nœud Fog** analyse localement le trafic de sa zone.
Comme une zone ne voit pas toutes les attaques, les nœuds **collaborent** : partage d'alerte,
vérification croisée, vote, puis blocage logique de l'IP malveillante sur tous les nœuds.

## 2. Architecture

```
          PC d'Abdallah                                  PC d'Ola
   ┌──────────────────────────────┐          ┌──────────────────────────────┐
   │ Nœud Fog 1 · XGBoost         │          │ Nœud Fog 2 · rég. logistique │
   │ iot-sim-n1 → mosquitto-n1 →  │          │ iot-sim-n2 → mosquitto-n2 →  │
   │              detecteur-n1    │          │              detecteur-n2    │
   └──────────────┬───────────────┘          └──────────────┬───────────────┘
                  │        Wi-Fi : MQTT vers le PC de Molka  │
                  │   port 1883 : alertes, votes, décisions  │
                  │   port 1884 : heartbeats, journaux       │
   ┌──────────────▼──────────────────────────────────────────▼───────────────┐
   │ PC de Molka                                                            │
   │  Nœud Fog 3 · Random Forest          │  Cloud de secours (émulé)        │
   │  iot-sim-n3 → mosquitto-n3 (1883)    │  mosquitto-cloud (1884)          │
   │              → detecteur-n3          │  cloud : surveillance + API +    │
   │  agent : coordinateur du vote        │          interface web (8080)    │
   │                                      │  agent-secours (en veille)       │
   │                                      │  detecteur-cloud · XGBoost global│
   └─────────────────────────────────────────────────────────────────────────┘
```

Chaque PC lance ses conteneurs avec `docker compose`. Les PC ne se parlent qu'en **MQTT**.

### Pourquoi des conteneurs Docker ?

Un **conteneur** est un programme isolé qui embarque tout ce dont il a besoin (Python, bibliothèques)
et démarre en une seconde. Ce n'est pas une machine virtuelle : il partage le noyau du système.

- **Un nœud Fog = plusieurs services** : broker, détecteur et simulateur sont séparés. Si l'un plante,
  les autres continuent, et `restart: always` le relance.
- **Le même code sur les 3 PC** : une seule image `fog-app` (construite depuis `app/Dockerfile`), lancée
  avec une commande différente selon le rôle (`python detecteur.py`, `python agent.py`…).
- **Des pannes réalistes** : arrêter un conteneur reproduit la chute d'un composant.
- **Proche de l'industrie** : les plateformes Fog/Edge (AWS Greengrass, Azure IoT Edge, KubeEdge)
  déploient leurs modules en conteneurs.

### Rôle de chaque conteneur

| Conteneur | Où | Rôle |
| --- | --- | --- |
| `iot-sim-nX` | chaque nœud | Objets IoT simulés : rejouent des captures du jeu de test CIC-IoT-2023 sur `iot/trafic` (20 flux/s). N'envoient plus les flux d'une IP bloquée. |
| `mosquitto-nX` | chaque nœud | Broker MQTT local du nœud. |
| `detecteur-nX` | chaque nœud | Applique le modèle du nœud à chaque flux, lève une **alerte** ou un **doute**, vote quand on lui demande son avis, applique les blocages, envoie un heartbeat toutes les 2 s. |
| `agent` | PC de Molka | Coordinateur Fog : reçoit les alertes, demande l'avis des autres nœuds, applique la règle de décision, publie l'ordre de blocage. |
| `mosquitto-cloud` | PC de Molka | Broker du Cloud (heartbeats, journaux, bascule en cas de panne). |
| `cloud` | PC de Molka | Surveille les heartbeats (panne après 6 s de silence), garde l'historique dans SQLite, sert l'interface web et l'API sur le port 8080. |
| `agent-secours` | PC de Molka | Copie de l'agent en veille, activée si l'agent principal tombe. |
| `detecteur-cloud` | PC de Molka | XGBoost entraîné sur toutes les données : arbitre en cas de désaccord quand un nœud est en panne. |

## 3. Fonctionnement collaboratif

### Parcours d'une attaque

1. Les objets IoT d'un nœud reçoivent un flood DDoS depuis une IP pirate (`10.66.x.x`).
2. Le détecteur du nœud note chaque flux avec son modèle :
   - **alerte** : au moins 10 flux jugés « attaque » en 5 s depuis cette IP, le nœud vote « attaque » ;
   - **doute** : au moins 40 flux en 5 s depuis cette IP, mais son modèle dit « normal ». Le nœud ne
     reconnaît pas cette attaque et demande de l'aide.
3. L'agent publie une **demande de vérification** (`fog/verification`) avec les caractéristiques du flux.
4. Les autres nœuds passent ce flux dans **leur** modèle et répondent sur `fog/votes`.
5. Au bout de 2 s, l'agent applique la règle de décision et publie `fog/decisions`.
6. Chaque nœud ajoute l'IP à sa liste noire : son trafic est bloqué (blocage logique) pendant la durée
   choisie.

### Règle de décision

| Situation | Décision |
| --- | --- |
| Les 3 nœuds Fog sont en ligne | La majorité (2 sur 3) décide. |
| Un nœud est en panne, les 2 autres sont d'accord | Ils décident seuls (attaque ou non). Le Cloud n'intervient pas. |
| Un nœud est en panne, les 2 autres ne sont pas d'accord | Le Cloud tranche avec son modèle global. |

### Tolérance aux pannes

- Chaque composant envoie un **heartbeat** toutes les 2 s au Cloud. Sans heartbeat depuis 6 s, il est
  déclaré en panne.
- Si l'**agent** tombe, l'`agent-secours` du Cloud s'active, puis se rendort à son retour.
- Si le **broker du nœud 3** tombe, les clients basculent sur le broker du Cloud après 3 s.

### Topics MQTT

| Topic | Émetteur → récepteur | Contenu |
| --- | --- | --- |
| `iot/trafic` | objets IoT → détecteur | un flux (IP, 17 caractéristiques) |
| `fog/alertes` | détecteur → agent | `type` alerte ou doute, IP, score, caractéristiques |
| `fog/verification` | agent → détecteurs | demande d'avis sur un flux |
| `fog/votes` | détecteurs → agent | attaque oui/non, score, modèle |
| `fog/decisions` | agent → détecteurs | bloquer/ignorer, votes, règle appliquée, Cloud utilisé ou non |
| `fog/liste_noire` | détecteur → objets IoT | IP bloquées (message retenu) |
| `fog/heartbeat`, `cloud/etat` | tous → Cloud → tous | qui est vivant, qui est en panne |
| `fog/demo`, `fog/simulation` | interface → tous | commandes de démo et pannes simulées |

## 4. Données et modèles

- **Dataset** : CIC-IoT-2023, dossiers `BenignTraffic` et `DDoS-*` (180 fichiers de capture, 8,4 Go).
  Échantillon : 679 966 lignes tirées au hasard (80 000 par fichier normal, 2 000 par fichier DDoS).
- **17 caractéristiques** communes aux modèles (`Header_Length`, `Rate`, drapeaux TCP, `IAT`, tailles…).
  `Number`, `Tot sum` et les compteurs de drapeaux sont **retirés** : ils dépendent de la taille de la
  fenêtre de capture (10 paquets pour le normal, 100 pour les DDoS) et donneraient un score parfait
  trompeur (fuite d'information).
- **Découpage par fichier** : 30 % des fichiers de chaque classe vont en test, entièrement. Aucune capture
  n'est à la fois en entraînement et en test (492 471 lignes d'entraînement, 187 495 de test).
- **Nœuds spécialisés (non-IID)** : chaque nœud n'apprend que les attaques de sa zone.

| Nœud | Modèle | Familles d'attaques apprises |
| --- | --- | --- |
| Nœud 1 (Abdallah) | XGBoost | SYN, TCP, SynonymousIP, PSH-ACK, RST-FIN Flood |
| Nœud 2 (Ola) | Régression logistique | UDP Flood, UDP Fragmentation, ICMP Flood |
| Nœud 3 (Molka) | Random Forest | ICMP et ACK Fragmentation, HTTP Flood, SlowLoris |
| Cloud | XGBoost global | toutes |

### Résultats (même jeu de test, captures jamais vues)

| Stratégie | Précision | Rappel | F1 | Fausses alertes |
| --- | --- | --- | --- | --- |
| Nœud 1 seul | 1,000 | 0,560 | 0,718 | 0,00 % |
| Nœud 2 seul | 0,993 | 0,575 | 0,728 | 0,54 % |
| Nœud 3 seul | 1,000 | 0,635 | 0,776 | 0,02 % |
| Collaboration à 3 : majorité | 1,000 | 0,621 | 0,767 | 0,00 % |
| Collaboration : nœuds 2 + 3, le Cloud tranche en cas de désaccord | 1,000 | 0,906 | 0,951 | 0,00 % |
| Collaboration : un nœud sûr à 90 % suffit | 0,999 | 0,996 | 0,997 | 0,13 % |
| Cloud centralisé (toutes les données) | 1,000 | 0,9996 | 0,9998 | 0,00 % |

À retenir :

- Seul, un nœud ne reconnaît que les attaques de sa zone (rappel 56 à 63 %).
- La collaboration avec arbitrage du Cloud fait passer le F1 de 0,73 à 0,95, sans envoyer tout le trafic
  au Cloud.
- Tests de contrôle : avec les colonnes de fuite, F1 = 1,000 (trompeur) ; sans `IAT`, le F1 ne bouge pas
  (0,9997), donc `IAT` n'est pas une fuite.

Tous les chiffres sont dans `modeles/resultats.json`, produit par `app/entrainer.py`.

## 5. Structure du dépôt

```
.
├── app/                      code Python (une seule image Docker pour tous les services)
│   ├── Dockerfile, requirements.txt
│   ├── iot_sim.py            objets IoT simulés (rejeu du dataset, démo d'attaque)
│   ├── detecteur.py          modèle du nœud : alerte, doute, vote, blocage, heartbeat
│   ├── agent.py              coordinateur : vérification croisée et règle de décision
│   ├── cloud.py              surveillance, historique SQLite, API et serveur web (8080)
│   ├── dashboard.py          interface web (HTML/JS)
│   ├── rapport.py, rapport_page.py   rapport de sécurité (règles fixes) et sa page
│   ├── commun.py             caractéristiques communes, client MQTT avec bascule, journaux
│   └── entrainer.py          entraînement et évaluation des modèles
├── deploiement/
│   ├── noeud1-abdallah/      docker-compose du nœud 1 (+ .env.exemple)
│   ├── noeud2-ola/           docker-compose du nœud 2 (+ .env.exemple)
│   └── noeud3-molka/         docker-compose du nœud 3 + agent + Cloud + entraînement
├── modeles/                  modèles entraînés (.joblib) et resultats.json
├── data/                     fichiers de rejeu (jeu de test) ; historique.db créé à l'exécution
├── mosquitto/                configuration du broker MQTT
└── video/                    vidéo de démonstration
```

## 6. Installation et lancement

**Prérequis** : [Docker Desktop](https://www.docker.com/products/docker-desktop/) sur chaque PC, tous sur
le même Wi-Fi. Rien d'autre à installer : Python et les bibliothèques sont dans l'image.

1. **PC de Molka (nœud 3, à lancer en premier)** : trouver son IP avec `ipconfig` (ligne « Adresse IPv4 »
   de la carte Wi-Fi), puis :
   ```powershell
   cd deploiement\noeud3-molka
   docker compose up -d --build
   ```
   Si les autres PC n'arrivent pas à se connecter, ouvrir les ports dans le pare-feu (PowerShell
   administrateur) :
   ```powershell
   New-NetFirewallRule -DisplayName "Fog MQTT" -Direction Inbound -Protocol TCP -LocalPort 1883,1884 -Action Allow
   ```
2. **PC d'Abdallah et PC d'Ola** : copier `.env.exemple` en `.env` dans leur dossier, y mettre l'IP de
   Molka (`IP_MOLKA=192.168.1.xxx`), puis :
   ```powershell
   cd deploiement\noeud1-abdallah      # ou deploiement\noeud2-ola
   docker compose up -d --build
   ```
   Vérifier la connexion : `Test-NetConnection <IP_MOLKA> -Port 1883`.
3. Ouvrir l'interface sur le PC de Molka : **http://localhost:8080**.

Arrêter : `docker compose down` dans le même dossier.

### Réentraîner les modèles

```powershell
cd deploiement\noeud3-molka
docker compose run --rm -v "C:\chemin\vers\CSV:/data/brut" entrainement --non-iid
```

Options : `--echantillon /data/eval` (réutilise un échantillon déjà extrait), `--demo` (données
synthétiques). Les modèles et `resultats.json` sont écrits dans `modeles/`.

## 7. Interface et démonstration

L'interface web (http://localhost:8080) est servie par le conteneur `cloud`. Elle lit les vrais messages
MQTT et la base SQLite : aucun chiffre n'est codé en dur.

API utilisée par l'interface :

| Route | Rôle |
| --- | --- |
| `GET /api` | état des nœuds, IP bloquées, compteurs, derniers événements |
| `GET /api/console?apres=N` | messages en direct et journaux |
| `GET /api/rapport?periode=heure` | rapport de sécurité |
| `POST /api/demo` | `{"mode":"attaque","noeud":"noeud2","famille":"DDoS-HTTP_Flood"}`, `{"mode":"normal"}` ou `{"mode":"stop"}` |
| `POST /api/simulation` | `{"noeud":"noeud3","panne":true}` : panne simulée |

### Scénarios de démonstration (nœud 1 absent)

| Scénario | Ce qui se passe | Ce qu'il faut montrer |
| --- | --- | --- |
| HTTP Flood sur le nœud 2 | Le nœud 2 ne connaît pas cette attaque : il lève un **doute**. Le nœud 3 vote « attaque ». | Désaccord, donc **le Cloud tranche** : IP bloquée. |
| ICMP Fragmentation sur le nœud 2 | Les nœuds 2 et 3 reconnaissent l'attaque. | Les 2 nœuds sont d'accord : blocage **sans le Cloud**. |
| Trafic normal | Aucun flux suspect. | Aucun blocage, aucune fausse alerte. |
| Panne de l'agent | Le Cloud ne reçoit plus de heartbeat de l'agent. | L'**agent de secours** prend le relais. |

## 8. Limites

- Le **Cloud est émulé** sur le PC de Molka, comme l'agent principal : si ce PC tombe, les deux tombent.
- Le **blocage est logique** : les objets IoT simulés cessent d'envoyer les flux d'une IP bloquée. Il n'y
  a pas de vrai pare-feu réseau.
- Les **IP sont simulées** : chaque ligne du dataset reçoit une IP de capteur ou d'attaquant.
- Le périmètre est limité aux **attaques DDoS** (pas de Mirai, reconnaissance, spoofing, attaques web).
- MQTT fonctionne **sans authentification ni chiffrement** sur le réseau local.
