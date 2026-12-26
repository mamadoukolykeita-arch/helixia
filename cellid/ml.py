"""Module IA.
- Classification : Forêt aléatoire + Arbre de décision (prédiction du scénario same/mosaic/diff/poor).
- Régression linéaire : estimation du score d'anomalie à partir des indicateurs de concordance.
- Métriques d'évaluation : accuracy, précision, rappel, F1, matrice de confusion, MAE, RMSE, R².
Entraîné sur profils SYNTHÉTIQUES. Évalué sur un jeu de test indépendant, plus bruité (limite de circularité).
"""
import os, random, joblib, numpy as np
from pathlib import Path
from sklearn.ensemble import RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.linear_model import LinearRegression
from sklearn.metrics import (
    confusion_matrix, accuracy_score, precision_recall_fscore_support,
    mean_absolute_error, mean_squared_error, r2_score, roc_curve, auc,
)
from . import engine

KINDS = ["same", "mosaic", "diff", "poor"]
# La parenté ('relative') est un scénario pédagogique du moteur, volontairement hors
# du classifieur 4 classes : le LR du moteur ne quantifie pas la parenté.
MODEL = Path(__file__).resolve().parent.parent / "models" / "scenario_models.joblib"
LEGACY_MODEL = Path(__file__).resolve().parent.parent / "models" / "scenario_rf.joblib"
_model = None

def features(c):
    return [c["identical"], c["partial"], c["discordant"], c["missing"], c["extra"], c["dropout"], c["oor"]]

FEATURE_NAMES = ["identical", "partial", "discordant", "missing", "extra", "dropout", "oor"]

def _anomaly_score(c):
    # score cible (0-100) cohérent avec l'indice d'anomalie du moteur
    return float(min(100, c["extra"] * 25 + c["discordant"] * 20 + c["oor"] * 10 + c["dropout"] * 5 + max(0, c["missing"] - 2) * 5))

def dataset(n, seed, noise):
    rng = random.Random(seed); X, y, yr = [], [], []
    for _ in range(n):
        kind = rng.choice(KINDS); A, B = engine.scenario(kind, rng, noise)
        c = engine.counts(engine.compare(A, B))
        X.append(features(c)); y.append(kind); yr.append(_anomaly_score(c))
    return np.array(X), np.array(y), np.array(yr, dtype=float)

def _classification_metrics(y_true, pred, classes):
    acc = float(accuracy_score(y_true, pred))
    precision, recall, f1, support = precision_recall_fscore_support(y_true, pred, labels=classes, zero_division=0)
    macro_p, macro_r, macro_f1, _ = precision_recall_fscore_support(y_true, pred, average="macro", zero_division=0)
    return {
        "accuracy": round(acc, 4),
        "precision_macro": round(float(macro_p), 4),
        "recall_macro": round(float(macro_r), 4),
        "f1_macro": round(float(macro_f1), 4),
        "per_class": {
            cls: {
                "precision": round(float(precision[i]), 4),
                "recall": round(float(recall[i]), 4),
                "f1": round(float(f1[i]), 4),
                "support": int(support[i]),
            } for i, cls in enumerate(classes)
        },
        "confusion_matrix": {"labels": list(classes), "matrix": confusion_matrix(y_true, pred, labels=classes).tolist()},
    }

def _regression_metrics(y_true, pred):
    mse = float(mean_squared_error(y_true, pred))
    return {
        "mae": round(float(mean_absolute_error(y_true, pred)), 4),
        "mse": round(mse, 4),
        "rmse": round(float(np.sqrt(mse)), 4),
        "r2": round(float(r2_score(y_true, pred)), 4),
    }

def train(n=4000, seed=1):
    Xtr, ytr, ytr_r = dataset(n, seed, 0.0)
    Xte, yte, yte_r = dataset(1500, seed + 99, 0.08)   # test indépendant, bruit non vu à l'entraînement

    rf = RandomForestClassifier(n_estimators=200, max_depth=8, random_state=seed).fit(Xtr, ytr)
    dt = DecisionTreeClassifier(max_depth=6, random_state=seed).fit(Xtr, ytr)
    reg = LinearRegression().fit(Xtr, ytr_r)

    rf_pred = rf.predict(Xte)
    dt_pred = dt.predict(Xte)
    reg_pred = np.clip(reg.predict(Xte), 0, 100)

    bundle = {"rf": rf, "dt": dt, "reg": reg, "classes": list(rf.classes_), "features": FEATURE_NAMES}
    MODEL.parent.mkdir(exist_ok=True)
    tmp = MODEL.with_suffix(".joblib.tmp")
    joblib.dump(bundle, tmp)
    os.replace(tmp, MODEL)  # écriture atomique : pas de lecture d'un fichier partiel

    metrics = {
        "dataset": {"train_size": int(n), "test_size": int(len(yte)), "test_noise": 0.08, "features": FEATURE_NAMES},
        "classification": {
            "random_forest": _classification_metrics(yte, rf_pred, list(rf.classes_)),
            "decision_tree": _classification_metrics(yte, dt_pred, list(dt.classes_)),
        },
        "regression": {
            "linear_regression": {
                "target": "anomaly_score",
                **_regression_metrics(yte_r, reg_pred),
                "coefficients": {name: round(float(coef), 4) for name, coef in zip(FEATURE_NAMES, reg.coef_)},
                "intercept": round(float(reg.intercept_), 4),
            }
        },
        # compatibilité descendante
        "accuracy_test": float(accuracy_score(yte, rf_pred)),
        "classes": list(rf.classes_),
        "confusion": confusion_matrix(yte, rf_pred, labels=rf.classes_).tolist(),
    }
    return metrics

def _load():
    global _model
    if _model is not None:
        return _model
    if MODEL.exists():
        _model = joblib.load(MODEL)
    elif LEGACY_MODEL.exists():
        # compat: ancien modèle RF seul
        rf = joblib.load(LEGACY_MODEL)
        _model = {"rf": rf, "dt": None, "reg": None, "classes": list(rf.classes_), "features": FEATURE_NAMES}
    else:
        train()
        _model = joblib.load(MODEL)
    return _model

def predict(c):
    m = _load()
    x = [features(c)]
    rf = m["rf"]
    p = rf.predict_proba(x)[0]
    return {str(k): round(float(v), 3) for k, v in zip(m["classes"], p)}

def predict_all(c):
    m = _load()
    x = np.array([features(c)])
    rf = m["rf"]
    classes = list(m["classes"])
    res = {
        "random_forest": {str(k): round(float(v), 3) for k, v in zip(classes, rf.predict_proba(x)[0])},
        "decision_tree": None,
        "linear_regression": None,
    }
    dt = m.get("dt")
    if dt is not None:
        res["decision_tree"] = {str(k): round(float(v), 3) for k, v in zip(classes, dt.predict_proba(x)[0])}
    reg = m.get("reg")
    if reg is not None:
        pred = float(np.clip(reg.predict(x)[0], 0, 100))
        res["linear_regression"] = {"anomaly_score_pred": round(pred, 2), "target": "anomaly_score"}
    return res

def evaluate():
    # évaluation à la volée (jeu de test indépendant) sans modifier les modèles sauvegardés
    m = _load()
    Xte, yte, yte_r = dataset(1500, 999, 0.08)
    classes = list(m["classes"])
    out = {"dataset": {"test_size": int(len(yte)), "test_noise": 0.08, "features": FEATURE_NAMES}, "classification": {}, "regression": {}}
    rf = m.get("rf")
    if rf is not None:
        out["classification"]["random_forest"] = _classification_metrics(yte, rf.predict(Xte), classes)
    dt = m.get("dt")
    if dt is not None:
        out["classification"]["decision_tree"] = _classification_metrics(yte, dt.predict(Xte), classes)
    reg = m.get("reg")
    if reg is not None:
        pred = np.clip(reg.predict(Xte), 0, 100)
        out["regression"]["linear_regression"] = {"target": "anomaly_score", **_regression_metrics(yte_r, pred)}
    return out

def visualization_data():
    """Données pour les graphiques : ROC (un contre tous), barres de métriques, matrice de confusion."""
    m = _load()
    classes = list(m["classes"])
    Xte, yte, _ = dataset(1500, 999, 0.08)
    proba = m["rf"].predict_proba(Xte)
    roc = []
    for i, cls in enumerate(classes):
        ybin = (yte == cls).astype(int)
        if 0 < ybin.sum() < len(ybin):
            fpr, tpr, _ = roc_curve(ybin, proba[:, i])
            step = max(1, len(fpr) // 120)
            fx, tx = [round(float(v), 3) for v in fpr[::step]], [round(float(v), 3) for v in tpr[::step]]
            if not fx or fx[-1] != 1.0:
                fx.append(1.0); tx.append(1.0)
            roc.append({"class": cls, "auc": round(float(auc(fpr, tpr)), 3), "fpr": fx, "tpr": tx})
    ev = evaluate()
    bars = []
    for name, key in (("Forêt aléatoire", "random_forest"), ("Arbre de décision", "decision_tree")):
        mm = ev["classification"].get(key)
        if mm:
            bars.append({"name": name, "accuracy": mm["accuracy"], "precision": mm["precision_macro"],
                         "recall": mm["recall_macro"], "f1": mm["f1_macro"]})
    return {"roc": roc, "bars": bars,
            "confusion": ev["classification"].get("random_forest", {}).get("confusion_matrix")}
