"""Entraîne les 4 modèles, mesure les 3 scénarios et prépare les fichiers de rejeu.

  noeud1 -> XGBoost              noeud2 -> régression logistique
  noeud3 -> Random Forest        cloud  -> XGBoost global (toutes les données)

Protocole d'évaluation (version 2, 30/11/2026) :
  - découpage train/test PAR FICHIER de capture : aucune capture n'est à la fois en train et en test
    (classes à un seul fichier : 70 % premières lignes en train, 30 % dernières en test) ;
  - 17 features sans fuite (Number, Tot sum et compteurs retirés) ;
  - deux répartitions des données entre nœuds : IID (chaque nœud voit tout) et non-IID
    (chaque nœud ne voit que certaines familles d'attaques, comme des zones IoT différentes) ;
  - 3 scénarios comparés sur le même jeu de test : nœud seul, collaboration (plusieurs règles), Cloud centralisé ;
  - rappel par type d'attaque, tests de contrôle (fuite, sans IAT, ancien découpage ligne à ligne).

Usage (dans Docker, rien à installer sur le PC) :
  docker compose run --rm -v "C:\\...\\CSV\\CSV:/data/brut" entrainement     # vrais CSV CIC-IoT-2023
  docker compose run --rm entrainement --echantillon /data/eval              # échantillon déjà extrait
  docker compose run --rm entrainement --demo                                # données synthétiques
  option --non-iid : déployer les modèles entraînés en non-IID (sinon IID)
"""
import glob
import json
import os
import sys
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from commun import FEATURES, NORMAL

NOEUDS = ["noeud1", "noeud2", "noeud3"]
FUITE = ["Number", "Tot sum", "syn_count", "ack_count"]      # retirées : dépendent de la fenêtre de capture
LIGNES_NORMAL_PAR_FICHIER = 80000
LIGNES_DDOS_PAR_FICHIER = 2000
LIGNES_CLASSE_RARE = 6000                                    # classes à un seul fichier (HTTP Flood, SlowLoris)
# Répartition non-IID : chaque zone IoT ne voit que certaines familles d'attaques
FAMILLES = {
    "noeud1": ["DDoS-SYN_Flood", "DDoS-TCP_Flood", "DDoS-SynonymousIP_Flood", "DDoS-PSHACK_FLOOD", "DDoS-RSTFINFLOOD"],
    "noeud2": ["DDoS-UDP_Flood", "DDoS-UDP_Fragmentation", "DDoS-ICMP_Flood"],
    "noeud3": ["DDoS-ICMP_Fragmentation", "DDoS-ACK_Fragmentation", "DDoS-HTTP_Flood", "DDoS-SlowLoris"],
}
SEUIL_CONFIANCE = 0.9                                        # règle « un nœud sûr suffit »


# ---------------------------------------------------------------- données
def classe_du_fichier(chemin):
    dossier = os.path.basename(os.path.dirname(chemin))
    return NORMAL if dossier.lower().startswith("benign") else dossier


def donnees_cic():
    """Lit les CSV (un dossier par classe), tire des lignes AU HASARD dans chaque fichier et garde le nom du fichier."""
    fichiers = sorted(glob.glob("/data/brut/**/*.csv", recursive=True))
    fichiers = [f for f in fichiers if classe_du_fichier(f) == NORMAL or classe_du_fichier(f).startswith("DDoS")]
    if not fichiers:
        raise SystemExit("Aucun CSV dans data/brut/. Montez le dossier CIC-IoT-2023, ou utilisez --echantillon / --demo.")
    seules = {c for c in {classe_du_fichier(f) for f in fichiers}
              if sum(classe_du_fichier(f) == c for f in fichiers) == 1}
    parts = []
    for i, f in enumerate(fichiers):
        c = classe_du_fichier(f)
        d = pd.read_csv(f, usecols=FEATURES + FUITE, dtype="float32")
        d["pos"] = np.arange(len(d)) / max(1, len(d))        # position dans la capture (0 = début)
        n = LIGNES_NORMAL_PAR_FICHIER if c == NORMAL else LIGNES_CLASSE_RARE if c in seules else LIGNES_DDOS_PAR_FICHIER
        d = d.sample(min(n, len(d)), random_state=i)
        parts.append(d.assign(classe=c, fichier=f"{os.path.basename(os.path.dirname(f))}/{os.path.basename(f)}"))
        print(f"{i + 1}/{len(fichiers)} {c} {len(d)} lignes", flush=True)
    return pd.concat(parts, ignore_index=True)


def donnees_echantillon(dossier):
    fichiers = sorted(glob.glob(os.path.join(dossier, "echantillon*.csv")))
    if not fichiers:
        raise SystemExit(f"Aucun echantillon*.csv dans {dossier}")
    return pd.concat([pd.read_csv(f) for f in fichiers], ignore_index=True)


def donnees_demo(n=30000):
    """Faux trafic au format CIC-IoT-2023, pour tester la chaîne sans le dataset."""
    rng = np.random.default_rng(42)
    classes = [NORMAL] + sum(FAMILLES.values(), [])
    proba = [0.5] + [0.5 / (len(classes) - 1)] * (len(classes) - 1)
    labels = rng.choice(classes, n, p=proba)
    df = pd.DataFrame(rng.normal(0, 1, (n, len(FEATURES + FUITE))), columns=FEATURES + FUITE)
    for j, c in enumerate(classes[1:]):
        df.loc[labels == c, FEATURES[j % len(FEATURES)]] += 2.5
    df["classe"] = labels
    df["fichier"] = [f"{c}/f{k % 5}.csv" for k, c in enumerate(labels)]
    df["pos"] = rng.random(n)
    return df


def decouper(df):
    """Test = 30 % des fichiers de chaque classe ; classe à un seul fichier : les 30 % dernières lignes."""
    rng = np.random.default_rng(0)
    test_fichiers = set()
    for _, g in df.groupby("classe"):
        fs = sorted(g["fichier"].unique())
        if len(fs) >= 2:
            test_fichiers |= set(rng.choice(fs, max(1, round(0.3 * len(fs))), replace=False))
    un_seul = df.groupby("classe")["fichier"].transform("nunique") == 1
    test = df["fichier"].isin(test_fichiers) | (un_seul & (df["pos"] >= 0.7))
    return df[~test].reset_index(drop=True), df[test].reset_index(drop=True), sorted(test_fichiers)


# ---------------------------------------------------------------- modèles et mesures
def nouveau_modele(noeud):
    return {
        "noeud1": lambda: XGBClassifier(n_estimators=200, max_depth=6, learning_rate=0.1, eval_metric="logloss", n_jobs=-1),
        "noeud2": lambda: make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)),
        "noeud3": lambda: RandomForestClassifier(n_estimators=100, max_depth=15, n_jobs=-1, random_state=0),
        "cloud": lambda: XGBClassifier(n_estimators=200, max_depth=6, learning_rate=0.1, eval_metric="logloss", n_jobs=-1),
    }[noeud]()


def mesurer(y, p, classes=None):
    tn, fp, fn, tp = confusion_matrix(y, p, labels=[0, 1]).ravel()
    r = {"precision": round(precision_score(y, p, zero_division=0), 4), "rappel": round(recall_score(y, p), 4),
         "f1": round(f1_score(y, p), 4), "faux_positifs": round(fp / max(1, fp + tn), 4),
         "matrice": {"vrais_normaux": int(tn), "faux_positifs": int(fp), "attaques_manquees": int(fn), "attaques_detectees": int(tp)}}
    if classes is not None:     # taux de détection par type (pour le normal : taux de fausses alertes)
        r["par_classe"] = {c: round(float(p[classes == c].mean()), 4) for c in sorted(set(classes))}
    return r


def parts_noeuds(train, mode):
    normal = train[train.y == 0].sample(frac=1, random_state=1)
    attaques = train[train.y == 1].sample(frac=1, random_state=1)
    for i, n in enumerate(NOEUDS):
        att = attaques.iloc[i::3] if mode == "iid" else attaques[attaques.classe.isin(FAMILLES[n])]
        yield n, pd.concat([normal.iloc[i::3], att])


def scenario(train, test, mode):
    """Entraîne les 3 nœuds sur leur part et mesure : chaque nœud seul, puis plusieurs règles de collaboration."""
    X, y, cl = test[FEATURES].values, test.y.values, test.classe.values
    res, modeles, pred, proba = {}, {}, {}, {}
    for n, part in parts_noeuds(train, mode):
        t = time.time()
        m = nouveau_modele(n).fit(part[FEATURES].values, part.y.values)
        modeles[n], proba[n] = m, m.predict_proba(X)[:, 1]
        pred[n] = (proba[n] >= 0.5).astype(int)
        res[f"seul_{n}"] = {"modele": type(m[-1] if hasattr(m, "steps") else m).__name__,
                            "lignes_train": len(part), **mesurer(y, pred[n], cl)}
        print(f"[{mode}] {n} F1={res[f'seul_{n}']['f1']} ({time.time() - t:.0f} s)", flush=True)
    votes = sum(pred.values())
    res["collab_majorite"] = {"regle": "au moins 2 nœuds sur 3 disent attaque", **mesurer(y, (votes >= 2).astype(int), cl)}
    res["collab_moyenne"] = {"regle": "moyenne des probabilités >= 0,5",
                             **mesurer(y, (np.mean(list(proba.values()), axis=0) >= 0.5).astype(int), cl)}
    res["collab_un_sur"] = {"regle": f"au moins un nœud sûr à {SEUIL_CONFIANCE:.0%}".replace(".", ","),
                            **mesurer(y, (np.max(list(proba.values()), axis=0) >= SEUIL_CONFIANCE).astype(int), cl)}
    return res, modeles


def controles(df, train, test):
    """Tests de contrôle sur le modèle Cloud : fuite, ancien découpage, sans IAT."""
    out = {}
    a, b = train_test_split(df, test_size=0.3, stratify=df.y, random_state=0)
    for nom, cols, (tr, te) in [("ancien_decoupage_avec_fuite", FEATURES + FUITE, (a, b)),
                                ("ancien_decoupage_sans_fuite", FEATURES, (a, b)),
                                ("decoupage_par_fichier", FEATURES, (train, test)),
                                ("decoupage_par_fichier_sans_IAT", [f for f in FEATURES if f != "IAT"], (train, test))]:
        cols = [c for c in cols if c in df.columns]
        m = nouveau_modele("cloud").fit(tr[cols].values, tr.y.values)
        out[nom] = {k: v for k, v in mesurer(te.y.values, m.predict(te[cols].values)).items() if k != "matrice"}
        if nom == "decoupage_par_fichier":
            imp = sorted(zip(m.feature_importances_, cols), reverse=True)[:5]
            out["features_importantes"] = {c: round(float(v), 3) for v, c in imp}
        print("contrôle", nom, out[nom]["f1"], flush=True)
    return out


# ---------------------------------------------------------------- programme
def main():
    if "--demo" in sys.argv:
        df = donnees_demo()
    elif "--echantillon" in sys.argv:
        df = donnees_echantillon(sys.argv[sys.argv.index("--echantillon") + 1])
    else:
        df = donnees_cic()
    df = df.replace([np.inf, -np.inf], np.nan).dropna(subset=FEATURES).reset_index(drop=True)
    df["y"] = (df["classe"] != NORMAL).astype(int)
    train, test, test_fichiers = decouper(df)
    print(f"{len(df)} lignes : {len(train)} en entraînement, {len(test)} en test ({len(test_fichiers)} fichiers de test)")

    deployer = "non_iid" if "--non-iid" in sys.argv else "iid"
    resultats = {"protocole": {
        "date": time.strftime("%Y-%m-%d %H:%M"), "lignes_train": len(train), "lignes_test": len(test),
        "decoupage": "par fichier de capture (30 % des fichiers en test)", "fichiers_test": test_fichiers,
        "features": FEATURES, "familles_non_iid": FAMILLES, "repartition_deployee": deployer,
        "test_par_classe": {c: int(v) for c, v in test.classe.value_counts().items()}}}

    scenarios = {}
    g = nouveau_modele("cloud").fit(train[FEATURES].values, train.y.values)
    joblib.dump(g, "/modeles/cloud.joblib")
    pred_cloud = g.predict(test[FEATURES].values)
    scenarios["cloud_centralise"] = {"modele": "XGBoost global", "lignes_train": len(train),
                                     **mesurer(test.y.values, pred_cloud, test.classe.values)}
    for mode in ("iid", "non_iid"):
        res, modeles = scenario(train, test, mode)
        # règle du projet avec 2 nœuds en ligne (démo nœud 2 + nœud 3) : d'accord -> ils décident, désaccord -> le Cloud tranche
        p2 = modeles["noeud2"].predict(test[FEATURES].values)
        p3 = modeles["noeud3"].predict(test[FEATURES].values)
        res["collab_2_noeuds_cloud_arbitre"] = {"regle": "nœuds 2 et 3 ; s'ils ne sont pas d'accord, le Cloud tranche",
                                                **mesurer(test.y.values, np.where(p2 == p3, p2, pred_cloud), test.classe.values)}
        scenarios[mode] = res
        if mode == deployer:
            for n, m in modeles.items():
                joblib.dump(m, f"/modeles/{n}.joblib")
    resultats["scenarios"] = scenarios
    resultats["controles"] = controles(df, train, test)

    # clés lues par le tableau de bord (format inchangé)
    dep = scenarios[deployer]
    for n in NOEUDS:
        s = dep[f"seul_{n}"]
        resultats[n] = {"modele": s["modele"], **{k: s[k] for k in ("precision", "rappel", "f1", "faux_positifs")}}
    c = scenarios["cloud_centralise"]
    resultats["cloud"] = {"modele": "XGBoost global", **{k: c[k] for k in ("precision", "rappel", "f1", "faux_positifs")}}
    resultats["vote_majorite"] = {k: dep["collab_majorite"][k] for k in ("precision", "rappel", "f1")}
    with open("/modeles/resultats.json", "w", encoding="utf-8") as f:
        json.dump(resultats, f, indent=2, ensure_ascii=False)

    # fichiers rejoués par les objets IoT simulés : uniquement des captures du jeu de test
    for i, n in enumerate(NOEUDS):
        part = test.sample(frac=1, random_state=i).iloc[i::3].head(30000)
        part[FEATURES].assign(label=part.classe).to_csv(f"/data/rejeu_{n}.csv", index=False)
    print("Modèles dans modeles/, résultats dans modeles/resultats.json, fichiers de rejeu dans data/")


if __name__ == "__main__":
    main()
