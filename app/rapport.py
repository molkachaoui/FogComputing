"""Rapport de sécurité, généré par des RÈGLES FIXES (pas de LLM) à partir de l'historique du Cloud.

Entrée : les événements de /data/historique.db (decision, panne, retour, simulation, demo)
         et les scores des modèles (/modeles/resultats.json).
Sortie : un dictionnaire JSON (chiffres + phrases en français) affiché par la page /rapport.
Les mêmes données donnent toujours le même rapport.
"""
import json
from collections import Counter, defaultdict

FENETRE_S = 5                      # fenêtre d'observation d'un détecteur avant l'alerte (voir detecteur.py)
NOEUDS = ["noeud1", "noeud2", "noeud3"]
NOMS = {"noeud1": "le nœud 1", "noeud2": "le nœud 2", "noeud3": "le nœud 3", "cloud": "le Cloud",
        "agent": "l'agent", "agent-secours": "l'agent de secours"}
NORMAL = "BenignTraffic"


def nb(x, d=1):
    """Nombre à la française : 2,3"""
    return f"{x:.{d}f}".replace(".", ",")


def pluriel(n, mot, mots=None):
    return f"{n} {mot if n <= 1 else (mots or mot + 's')}"


def stats(valeurs):
    if not valeurs:
        return None
    return {"n": len(valeurs), "moyenne": round(sum(valeurs) / len(valeurs), 2),
            "min": round(min(valeurs), 2), "max": round(max(valeurs), 2)}


def calculer(lignes, resultats, debut, fin):
    """lignes : [(ts, type, contenu_json)] triées par ts, déjà limitées à la période."""
    evts = [{"ts": ts, "type": ty, **json.loads(c)} for ts, ty, c in lignes]
    decisions = [e for e in evts if e["type"] == "decision"]
    bloquees = [d for d in decisions if d.get("action") == "bloquer"]
    ignorees = [d for d in decisions if d.get("action") != "bloquer"]

    # ---------- attaques et IP ----------
    par_type = Counter(d.get("label") or "?" for d in bloquees)
    par_ip = defaultdict(lambda: {"blocages": 0, "duree_s": 0, "types": set(), "dernier": 0})
    for d in bloquees:
        p = par_ip[d["ip"]]
        p["blocages"] += 1
        p["duree_s"] += d.get("duree_s", 0)
        p["types"].add(d.get("label") or "?")
        p["dernier"] = d["ts"]
    ips = sorted(({"ip": ip, **v, "types": sorted(v["types"])} for ip, v in par_ip.items()),
                 key=lambda x: -x["blocages"])
    alertes_par_noeud = Counter(d.get("origine") or str(d.get("id", "")).rsplit("-", 1)[0] for d in decisions)

    # ---------- accord entre les modèles ----------
    unanimes = partages = 0
    accord = defaultdict(lambda: {"votes": 0, "accord": 0, "attaque": 0})
    remplacements = Counter()                    # nœud absent -> nb de votes où le Cloud l'a remplacé
    votes_cloud = 0
    for d in decisions:
        v = d.get("votes") or {}
        if len(set(v.values())) <= 1:
            unanimes += 1
        else:
            partages += 1
        final = d.get("action") == "bloquer"
        origine = d.get("origine")
        for n, a in v.items():
            if n == origine:
                continue                 # le nœud qui alerte vote « attaque » d'office : on ne compte que les avis demandés
            accord[n]["votes"] += 1
            accord[n]["accord"] += int(bool(a) == final)
            accord[n]["attaque"] += int(bool(a))
        if "cloud" in v:
            votes_cloud += 1
            for n in NOEUDS:
                if n not in v:
                    remplacements[n] += 1
    accord_modeles = {n: {**a, "taux": round(a["accord"] / a["votes"], 3) if a["votes"] else None}
                      for n, a in sorted(accord.items())}

    # ---------- faux positifs évités ----------
    fp_evites = [d for d in ignorees if (d.get("label") or NORMAL) == NORMAL]
    attaques_non_confirmees = [d for d in ignorees if (d.get("label") or NORMAL) != NORMAL]

    # ---------- temps de réaction ----------
    # alerte = début de la fenêtre + 5 s ; les horloges de PC différents peuvent être décalées : on écarte l'absurde
    total, vote = [], []
    for d in bloquees:
        if d.get("debut_attaque"):
            t = d["ts"] - d["debut_attaque"]
            if 0 <= t <= 120:
                total.append(t)
                vote.append(max(0.0, t - FENETRE_S))

    # ---------- pannes et bascules ----------
    simulations = [e for e in evts if e["type"] == "simulation"]
    pannes = []
    for i, p in enumerate(e for e in evts if e["type"] == "panne"):
        qui = p.get("qui")
        retour = next((r for r in evts if r["type"] == "retour" and r.get("qui") == qui and r["ts"] > p["ts"]), None)
        sim = next((s for s in reversed(simulations) if s.get("noeud") == qui and s.get("panne")
                    and 0 <= p["ts"] - s["ts"] <= 20), None)
        depart = sim["ts"] if sim else p.get("dernier_heartbeat", p["ts"])
        fin_panne = retour["ts"] if retour else None
        pendant = [d for d in decisions if d["ts"] >= p["ts"] and (fin_panne is None or d["ts"] <= fin_panne)]
        if qui == "agent":
            relais = "l'agent de secours du Cloud"
            n_relais = sum(1 for d in pendant if d.get("decide_par") == "agent-secours")
            detail = f"{pluriel(n_relais, 'décision prise', 'décisions prises')} par l'agent de secours"
        elif qui in NOEUDS:
            relais = "le Cloud (vote à sa place)"
            n_relais = sum(1 for d in pendant if "cloud" in (d.get("votes") or {}))
            detail = f"le Cloud a voté dans {pluriel(n_relais, 'décision')}"
        else:
            relais, n_relais, detail = "aucun (c'est le secours)", 0, ""
        pannes.append({"qui": qui, "ts": p["ts"], "simulee": bool(sim),
                       "detection_s": round(p["ts"] - depart, 1),
                       "duree_s": round(fin_panne - depart, 1) if fin_panne else None,
                       "retour_ts": fin_panne, "relais": relais, "n_relais": n_relais, "detail": detail})
    reelles = [p for p in pannes if not p["simulee"]]
    bascules_agent = [p for p in pannes if p["qui"] == "agent"]

    # ---------- niveau de risque (règle à points, expliquée) ----------
    points, raisons = 0, []
    n_att = len(bloquees)
    if n_att >= 5:
        points += 2
        raisons.append(f"+2 : {n_att} attaques confirmées et bloquées (5 ou plus)")
    elif n_att >= 1:
        points += 1
        raisons.append(f"+1 : {pluriel(n_att, 'attaque confirmée et bloquée', 'attaques confirmées et bloquées')}")
    recidivistes = [x for x in ips if x["blocages"] >= 3]
    if recidivistes:
        points += 1
        raisons.append(f"+1 : {pluriel(len(recidivistes), 'IP récidiviste', 'IP récidivistes')} (bloquées 3 fois ou plus) : "
                       + ", ".join(x["ip"] for x in recidivistes[:5]))
    if attaques_non_confirmees:
        points += 1
        raisons.append(f"+1 : {pluriel(len(attaques_non_confirmees), 'attaque réelle non confirmée', 'attaques réelles non confirmées')} "
                       "par le vote (pas assez de votes « attaque »)")
    if reelles:
        points += 1
        raisons.append(f"+1 : {pluriel(len(reelles), 'panne réelle', 'pannes réelles')} (non simulées) d'un composant")
    if not raisons:
        raisons.append("0 : aucune attaque confirmée ni panne réelle sur la période")
    niveau = "élevé" if points >= 4 else "moyen" if points >= 2 else "faible"

    # ---------- résumé en phrases modèles ----------
    phrases = []
    if decisions:
        p = f"{pluriel(len(decisions), 'alerte soumise', 'alertes soumises')} au vote : {pluriel(n_att, 'attaque bloquée', 'attaques bloquées')}"
        if vote:
            p += f" en {nb(sum(vote) / len(vote))} s en moyenne après l'alerte"
        p += f", {pluriel(len(ignorees), 'alerte ignorée', 'alertes ignorées')}."
        phrases.append(p)
    else:
        phrases.append("Aucune alerte n'a été soumise au vote sur cette période.")
    if par_type:
        t, n = par_type.most_common(1)[0]
        phrases.append(f"Type d'attaque le plus fréquent : {t} ({n} fois sur {n_att}).")
    if alertes_par_noeud:
        n, c = alertes_par_noeud.most_common(1)[0]
        phrases.append(f"{NOMS.get(n, n).capitalize()} a lancé le plus d'alertes ({c}).")
    if ips:
        x = ips[0]
        phrases.append(f"IP la plus active : {x['ip']}, bloquée {x['blocages']} fois.")
    if decisions:
        phrases.append(f"Les modèles étaient unanimes dans {unanimes} vote{'s' if unanimes > 1 else ''} sur {len(decisions)}"
                       f" ({nb(100 * unanimes / len(decisions))} %).")
    for n, c in sorted(remplacements.items()):
        phrases.append(f"Le Cloud a remplacé {NOMS[n]} (absent ou en panne) dans {pluriel(c, 'vote')}.")
    if fp_evites:
        phrases.append(f"{pluriel(len(fp_evites), 'fausse alerte évitée', 'fausses alertes évitées')} : un seul modèle croyait à une attaque, "
                       "la majorité a refusé le blocage.")
    if attaques_non_confirmees:
        phrases.append(f"Attention : {pluriel(len(attaques_non_confirmees), 'alerte', 'alertes')} sur une vraie attaque "
                       + ("n'a" if len(attaques_non_confirmees) == 1 else "n'ont") + " pas obtenu 2 votes (souvent parce qu'un seul nœud était en marche).")
    if pannes:
        par_qui = Counter(p["qui"] for p in pannes)
        phrases.append("Pannes : " + ", ".join(f"{NOMS.get(q, q)} ×{c}" for q, c in par_qui.items())
                       + f" ({len(pannes) - len(reelles)} simulées, {len(reelles)} réelles).")
    utiles = [p for p in bascules_agent if p["simulee"] or p["n_relais"]] or bascules_agent
    for p in utiles[-1:]:
        phrases.append(f"Panne de l'agent : relais pris par l'agent de secours en {nb(p['detection_s'])} s ({p['detail']}).")

    return {
        "periode": {"debut": debut, "fin": fin},
        "niveau": niveau, "points": points, "raisons": raisons, "phrases": phrases,
        "totaux": {"decisions": len(decisions), "bloquees": n_att, "ignorees": len(ignorees),
                   "fp_evites": len(fp_evites), "attaques_non_confirmees": len(attaques_non_confirmees),
                   "ips_distinctes": len(ips), "pannes": len(pannes), "pannes_reelles": len(reelles),
                   "votes_cloud": votes_cloud},
        "par_type": par_type.most_common(), "ips": ips[:30], "alertes_par_noeud": alertes_par_noeud.most_common(),
        "accord": {"unanimes": unanimes, "partages": partages, "modeles": accord_modeles},
        "remplacements": dict(remplacements),
        "reaction": {"vote": stats(vote), "total": stats(total), "fenetre_s": FENETRE_S},
        "pannes": pannes, "resultats": resultats,
        "journal": [{k: v for k, v in e.items() if k not in ("features", "scores")} for e in reversed(evts)][:1500],
    }
