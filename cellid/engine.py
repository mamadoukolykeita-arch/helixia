"""Moteur bio-informatique : profils STR (13 loci CODIS), concordance, LR, p-valeur par simulation.

Fréquences alléliques SYNTHÉTIQUES (gaussiennes autour d'un mode) : aucune base populationnelle
n'est intégrée. Les trois jeux ci-dessous servent à comparer la sensibilité du log10(LR) à
l'hypothèse de fréquences (optimiste / prudente / aplatie) et à montrer la limite du modèle.
Usage pédagogique uniquement, non probant juridiquement ; parenté non quantifiée par le LR."""
import math, random, re

L = {"CSF1PO": (6, 15, 12), "FGA": (17, 30, 23), "TH01": (5, 11, 9), "TPOX": (6, 13, 8),
     "vWA": (11, 21, 17), "D3S1358": (12, 19, 16), "D5S818": (7, 16, 12), "D7S820": (6, 15, 11),
     "D8S1179": (8, 19, 13), "D13S317": (7, 15, 11), "D16S539": (5, 15, 11),
     "D18S51": (9, 27, 14), "D21S11": (24, 38, 30)}
THETA = 0.01
_D = (1 + THETA) * (1 + 2 * THETA)
ALLELE = re.compile(r"^\d{1,2}(\.[1-3])?$")

def _build_fq(mode="synthetic"):
    fq = {}
    for k, (lo, hi, m) in L.items():
        a = list(range(lo, hi + 1))
        if mode == "uniform":
            w = [1.0 for _ in a]
        elif mode == "conservative":
            # plus plat (moins informatif) pour une estimation prudente
            s = (hi - lo) / 2.5
            w = [math.exp(-((x - m) ** 2) / (2 * s * s)) + 0.35 for x in a]
        else:  # synthetic (défaut)
            s = (hi - lo) / 4
            w = [math.exp(-((x - m) ** 2) / (2 * s * s)) for x in a]
        t = sum(w); fq[k] = (a, [v / t for v in w])
    return fq

FREQ_SETS = {
    "synthetic": {"label": "Synthétique (démo)", "fq": _build_fq("synthetic"),
                  "description": "Gaussienne centrée sur un mode par locus : jeu de démonstration, "
                                 "pas des fréquences issues d'une population réelle."},
    "uniform": {"label": "Uniforme (prudente)", "fq": _build_fq("uniform"),
                "description": "Tous les allèles d'un locus ont la même probabilité : borne prudente "
                               "qui réduit le log10(LR) et évite de sur-interpréter un résultat."},
    "conservative": {"label": "Conservative (aplatie)", "fq": _build_fq("conservative"),
                     "description": "Distribution aplatie avec plancher : analyse de sensibilité "
                                    "intermédiaire entre le jeu synthétique et l'uniforme."},
}
ACTIVE_FREQ_SET = "synthetic"
FQ = FREQ_SETS[ACTIVE_FREQ_SET]["fq"]

def set_freq_set(name):
    global ACTIVE_FREQ_SET, FQ
    if name not in FREQ_SETS:
        raise ValueError("jeu de fréquences inconnu")
    ACTIVE_FREQ_SET = name
    FQ = FREQ_SETS[name]["fq"]
    return name

def get_freq_set():
    return ACTIVE_FREQ_SET

def list_freq_sets():
    return [{"id": k, "label": v["label"], "description": v["description"],
             "active": k == ACTIVE_FREQ_SET} for k, v in FREQ_SETS.items()]

def pf(k, x):
    a, p = FQ[k]; xi = math.floor(x)
    return max(p[a.index(xi)], 0.005) if xi in a else 0.005

def genotype_freq(k, g):
    p = pf(k, g[0])
    if len(g) == 1:
        return (2 * THETA + (1 - THETA) * p) * (3 * THETA + (1 - THETA) * p) / _D
    q = pf(k, g[1])
    return 2 * (THETA + (1 - THETA) * p) * (THETA + (1 - THETA) * q) / _D

def rand_genotype(k, rng):
    a, p = FQ[k]; x, y = rng.choices(a, p, k=2)
    return [x] if x == y else sorted([x, y])

def parse_profile(text):
    """Validation stricte : liste blanche de loci, regex d'allèles, 20 Ko et 60 lignes max."""
    prof, err = {}, []
    if len(text) > 20000:
        return {}, ["Entrée trop volumineuse (max 20 Ko)."]
    lines = text.splitlines()
    non_empty = sum(1 for ln in lines if ln.strip() and not ln.strip().lower().startswith("locus"))
    if non_empty > 60:
        return {}, ["Trop de lignes (max 60)."]
    low = {k.lower(): k for k in L}
    for i, ln in enumerate(lines, 1):
        ln = ln.strip()
        if not ln or ln.lower().startswith("locus"):
            continue
        c = [x for x in re.split(r"[,;\t ]+", ln) if x]
        k = low.get(c[0].lower())
        if not k:
            err.append(f"Ligne {i} : locus inconnu ou non autorisé."); continue
        al = c[1:]
        if not 1 <= len(al) <= 2 or not all(ALLELE.match(a) for a in al):
            err.append(f"Ligne {i} : allèles invalides ({k})."); continue
        if k in prof:
            err.append(f"Ligne {i} : locus {k} en double."); continue
        prof[k] = sorted({float(a) if "." in a else int(a) for a in al})
    if not prof and not err:
        err.append("Profil vide.")
    return prof, err

def compare(A, B):
    rows = []
    for k in L:
        a, b = A.get(k), B.get(k)
        if not a or not b:
            rows.append({"locus": k, "status": "missing", "lr": 1.0, "flags": [], "a": a, "b": b}); continue
        shared = [x for x in a if x in b]
        fl = []
        if a == b:
            st, lr = "identical", 0.99 / genotype_freq(k, a)
        elif shared:
            st, lr = "partial", 0.05 / genotype_freq(k, a)
            sub = set(a) <= set(b) or set(b) <= set(a)
            if sub:
                fl.append("extra_allele" if max(len(a), len(b)) > 2 else "dropout")
            else:
                fl.append("single_shared")
        else:
            st, lr = "discordant", 0.001
        if any(x < L[k][0] - 2 or x > L[k][1] + 2 for x in a + b):
            fl.append("out_of_range")
        rows.append({"locus": k, "status": st, "lr": lr, "flags": fl, "a": a, "b": b})
    return rows

def counts(rows):
    c = {s: sum(r["status"] == s for r in rows) for s in ("identical", "partial", "discordant", "missing")}
    fl = [f for r in rows for f in r["flags"]]
    c.update(extra=fl.count("extra_allele"), dropout=fl.count("dropout"), oor=fl.count("out_of_range"))
    return c

def p_value(observed, rng, n=3000):
    ge = 0
    for _ in range(n):
        m = sum(rand_genotype(k, rng) == rand_genotype(k, rng) for k in L)
        ge += m >= observed
    return (ge + 1) / (n + 1)

def verdict(c):
    if c["discordant"] >= 3: return "Exclusion probable : origines distinctes"
    if c["identical"] >= 12 and c["discordant"] == 0: return "Concordance forte : compatible avec une origine commune"
    # Un allèle partagé à chaque locus, sans discordance : signature d'un lien de parenté
    # (parent/enfant). Le LR ci-dessus ne modélise PAS la parenté : on le dit explicitement.
    if c["discordant"] == 0 and c["partial"] >= 11 and c["identical"] < 8:
        return "Piste de parenté : un allèle partagé à chaque locus (parenté non quantifiée)"
    if c["discordant"] == 0 and c["identical"] >= 8: return "Concordance compatible, à confirmer"
    return "Non concluant : données insuffisantes ou ambiguës"

def analyze(rows, rng=None, n_sim=3000):
    rng = rng or random.Random()
    c = counts(rows)
    anomaly = min(100, 12 * c["extra"] + 6 * c["dropout"] + 10 * c["discordant"] + 4 * c["missing"] + 8 * c["oor"] + 3 * c["partial"])
    return {"counts": c, "verdict": verdict(c), "log10_lr": sum(math.log10(r["lr"]) for r in rows),
            "p_value": p_value(max(c["identical"], 1), rng, n_sim), "anomaly": anomaly, "rows": rows}

def scenario(kind, rng, noise=0.0):
    """Génère deux profils synthétiques.
    kind : same | mosaic | diff | poor | relative. noise : bruit de test (dropout/mutation).
    'relative' simule un parent/enfant : exactement un allèle hérité partagé à chaque locus.
    """
    ks = list(L)
    A = {k: rand_genotype(k, rng) for k in ks}
    B = {k: (rand_genotype(k, rng) if kind == "diff" else list(A[k])) for k in ks}
    if kind == "relative":
        for k in ks:
            # Un seul allèle hérité du parent A : l'autre vient de l'autre parent (forcément distinct)
            choices = [x for x in FQ[k][0] if x not in A[k]]
            other = rng.choice(choices) if choices else A[k][-1] + 1
            B[k] = sorted({A[k][0], other})
    if kind == "mosaic":
        for k in rng.sample(ks, rng.randint(1, 3)):
            x = rng.choice(FQ[k][0])
            if x not in B[k]: B[k] = sorted({B[k][0], x})
    if kind == "poor":
        for k in rng.sample(ks, rng.randint(2, 4)):
            if len(A[k]) > 1: B[k] = [A[k][0]]
        for k in rng.sample(ks, rng.randint(1, 3)): B.pop(k, None)
        k = rng.choice(ks)
        if k in B: B[k] = [A[k][0] + 4]
    for k in ks:
        if k in B and rng.random() < noise:
            B[k] = [B[k][0]] if len(B[k]) > 1 and rng.random() < .5 else sorted({B[k][0] + rng.choice([-1, 1])} | set(B[k][1:]))
    return A, B

def to_text(p):
    return "\n".join(f"{k},{','.join(str(int(x)) if float(x).is_integer() else str(x) for x in p[k])}" for k in L if k in p)
