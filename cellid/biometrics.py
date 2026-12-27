"""Biométrie OpenCV (pédagogique) : empreinte faciale et empreinte digitale.

Aucun modèle externe ni service tiers : détection de visage Haar (inclus dans OpenCV),
descripteur LBP + DCT pour le visage, orientation des crêtes + minutiae pour l'empreinte.
Seuls les descripteurs numériques sont enregistrés (jamais les images brutes).
"""
import json
import math
import cv2
import numpy as np

MAX_IMAGE = 5 * 1024 * 1024
FACE_SIZE = 160
PRINT_SIZE = 320
# Version du descripteur facial : tout gabarit enregistré avec une version antérieure
# doit être ré-enrôlé (sinon comparaison de vecteurs incompatibles).
DESCRIPTOR_VERSION = 2
# Valeurs de repli ; au premier appel, les seuils actifs sont remplacés par les seuils
# « stricts » (FAR ≤ 2 %) issus de la calibration FAR/FRR.
THRESHOLDS = {"face": 0.88, "fingerprint": 0.78}
DEFAULT_THRESHOLDS = dict(THRESHOLDS)
_CALIBRATED = False
_CAL_CACHE = {}


def _decode(data):
    if not data or len(data) > MAX_IMAGE:
        raise ValueError("Image vide ou trop volumineuse (5 Mo max).")
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Image illisible (PNG, JPEG ou WEBP attendu).")
    return img


def _lbp_table():
    """Table de correspondance des motifs LBP uniformes (10 bins)."""
    tbl = np.zeros(256, dtype=np.uint8)
    for code in range(256):
        bits = [(code >> i) & 1 for i in range(8)]
        transitions = sum(bits[i] != bits[(i + 1) % 8] for i in range(8))
        tbl[code] = sum(bits) if transitions <= 2 else 9
    return tbl


_LBP_UNIFORM = _lbp_table()


def _lbp(c):
    c = c[1:-1, 1:-1]
    # Voisins circulaires à rayon 1
    p = np.pad(c, 1, mode="reflect")
    neighbors = [p[:-2, :-2], p[:-2, 1:-1], p[:-2, 2:], p[1:-1, 2:],
                 p[2:, 2:], p[2:, 1:-1], p[2:, :-2], p[1:-1, :-2]]
    bits = 0
    for i, nb in enumerate(neighbors):
        bits |= (nb >= c).astype(np.uint8) << i
    return _LBP_UNIFORM[bits]


def _unit(v):
    n = float(np.linalg.norm(v))
    return (np.asarray(v, dtype=np.float64) / n) if n > 1e-9 else np.zeros_like(v, dtype=np.float64)


def _cosine(a, b):
    return float(np.dot(_unit(a), _unit(b)))


# --------------------------------------------------------------------------- Visage

_FACE_CASCADE = None


def _cascade():
    global _FACE_CASCADE
    if _FACE_CASCADE is None:
        path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        _FACE_CASCADE = cv2.CascadeClassifier(path)
        if _FACE_CASCADE.empty():
            raise RuntimeError("Classificateur de visage OpenCV indisponible.")
    return _FACE_CASCADE


def face_descriptor(data):
    """Détecte un visage et renvoie (descripteur JSON, boîte du visage)."""
    img = _decode(data)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    variants = [
        (cv2.equalizeHist(gray), 1.0),
        (clahe, 1.0),
        (cv2.GaussianBlur(clahe, (3, 3), 0), 1.0),
        (cv2.equalizeHist(gray), 0.5),
        (clahe, 1.5),
    ]
    face = None
    cascade = _cascade()
    for src, scale in variants:
        frame = cv2.resize(src, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        for neighbors in (4, 2, 1):
            faces = cascade.detectMultiScale(frame, scaleFactor=1.05, minNeighbors=neighbors,
                                             minSize=(max(25, int(45 * scale)), max(25, int(45 * scale))))
            if len(faces):
                x, y, w, h = max(faces, key=lambda r: r[2] * r[3])
                face = tuple(int(v / scale) for v in (x, y, w, h))
                break
        if face:
            break
    if face is None:
        raise ValueError("Aucun visage détecté. Place ton visage face à la caméra et réessaie.")
    x, y, w, h = face
    padx, pady = int(w * 0.15), int(h * 0.15)
    H, W = gray.shape[:2]
    crop = gray[max(0, y - pady):min(H, y + h + pady), max(0, x - padx):min(W, x + w + padx)]
    crop = cv2.resize(crop, (FACE_SIZE, FACE_SIZE), interpolation=cv2.INTER_AREA)
    crop = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(crop)
    return {"v": DESCRIPTOR_VERSION, "vec": _face_crop_descriptor(crop)}, {"box": face, "size": [W, H]}


def _face_crop_descriptor(crop):
    """Descripteur LBP + gradient orienté + luminance locale sur grille 8x8 (160x160 gris).

    Le LBP seul sature à ~0,97 de similarité cosinus entre visages distincts : on ajoute
    l'orientation locale des contours (8 bins pondérés par le gradient) et l'écart de
    luminance par cellule, normalisés séparément pour ne pas écraser la texture fine.
    """
    lb = _lbp(crop)
    smooth = cv2.GaussianBlur(crop.astype(np.float32), (0, 0), 0.8)
    gx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.hypot(gx, gy)
    ang = (np.arctan2(gy, gx) + np.pi) / (2 * np.pi)
    cell = (FACE_SIZE - 2) // 8
    lb_feat, grad_feat = [], []
    for r in range(8):
        for c in range(8):
            y0, x0 = r * cell, c * cell
            y1, x1 = min(FACE_SIZE - 2, y0 + cell + 1), min(FACE_SIZE - 2, x0 + cell + 1)
            hbin = np.bincount(lb[y0:y1, x0:x1].ravel(), minlength=10).astype(np.float64)
            hbin /= max(1.0, hbin.sum())
            lb_feat.extend(_unit(hbin - hbin.mean()))
            patch = crop[y0:y1, x0:x1].astype(np.float64)
            grad_feat.extend(_unit([patch.mean() - crop.mean()]))
            og = np.histogram(ang[y0:y1, x0:x1], bins=8, weights=mag[y0:y1, x0:x1])[0].astype(np.float64)
            grad_feat.extend(_unit(og - og.mean()))

    # Forme générale (très faible poids)
    small = cv2.resize(crop, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    small = (small - small.mean()) / (small.std() + 1e-6)
    dct = 0.15 * _unit(cv2.dct(small)[:4, :4].ravel().astype(np.float64))

    vec = _unit(np.concatenate([0.6 * _unit(lb_feat), 1.5 * _unit(grad_feat), dct]))
    return [round(float(v), 5) for v in vec]


# --------------------------------------------------------------------------- Empreinte

def _zhang_suen_thin(binary):
    """Amincissement morphologique de Zhang-Suen (crêtes d'1 pixel)."""
    img = (binary > 0).astype(np.uint8)
    for _ in range(60):
        changed = False
        for step in (0, 1):
            p2 = img[:-2, 1:-1]; p3 = img[:-2, 2:]; p4 = img[1:-1, 2:]; p5 = img[2:, 2:]
            p6 = img[2:, 1:-1]; p7 = img[2:, :-2]; p8 = img[1:-1, :-2]; p9 = img[:-2, :-2]
            c = img[1:-1, 1:-1]
            neigh = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9
            seq = [p2, p3, p4, p5, p6, p7, p8, p9, p2]
            trans = sum((seq[i] == 0) & (seq[i + 1] == 1) for i in range(8))
            if step == 0:
                cond = (p2 * p4 * p6 == 0) & (p4 * p6 * p8 == 0)
            else:
                cond = (p2 * p4 * p8 == 0) & (p2 * p6 * p8 == 0)
            mask = (c == 1) & (neigh >= 2) & (neigh <= 6) & (trans == 1) & cond
            if mask.any():
                img[1:-1, 1:-1][mask] = 0
                changed = True
        if not changed:
            break
    return img


def _minutiae(skeleton, max_n=150):
    """Extraction des extrémités (CN=1) et bifurcations (CN=3) avec orientation locale."""
    p2 = skeleton[:-2, 1:-1]; p3 = skeleton[:-2, 2:]; p4 = skeleton[1:-1, 2:]; p5 = skeleton[2:, 2:]
    p6 = skeleton[2:, 1:-1]; p7 = skeleton[2:, :-2]; p8 = skeleton[1:-1, :-2]; p9 = skeleton[:-2, :-2]
    cn = (p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9).astype(np.int16)
    # orientation par gradient de la zone voisine (3x3)
    gx = cv2.Sobel(skeleton.astype(np.float32), cv2.CV_32F, 1, 0, ksize=3)[1:-1, 1:-1]
    gy = cv2.Sobel(skeleton.astype(np.float32), cv2.CV_32F, 0, 1, ksize=3)[1:-1, 1:-1]
    angle = (0.5 * np.degrees(np.arctan2(gy, gx))) % 180
    ys, xs = np.where((cn == 1) | (cn == 3))
    out = []
    for y, x in zip(ys, xs):
        out.append([int(x), int(y), round(float(angle[y, x]), 1)])
        if len(out) >= max_n:
            break
    return out


def _orientation_descriptor(ridges):
    """Histogramme pondéré de l'orientation des crêtes par blocs 8x8 (512 dims)."""
    blur = cv2.GaussianBlur(ridges.astype(np.float32), (5, 5), 0)
    gx = cv2.Sobel(blur, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(blur, cv2.CV_32F, 0, 1, ksize=3)
    theta = (0.5 * np.arctan2(gy, gx)) % math.pi
    coh = np.sqrt(gx * gx + gy * gy)
    blocks = 8
    bs = PRINT_SIZE // blocks
    hist = []
    for r in range(blocks):
        for c in range(blocks):
            t = theta[r * bs:(r + 1) * bs, c * bs:(c + 1) * bs].ravel()
            w = coh[r * bs:(r + 1) * bs, c * bs:(c + 1) * bs].ravel()
            hbin = np.bincount((t / (math.pi / 8)).astype(int).clip(0, 7), weights=w, minlength=8)
            hist.extend(hbin.tolist())
    return hist


def fingerprint_descriptor(data):
    """Extrait crêtes, champ d'orientation et minutiae d'une image d'empreinte."""
    img = _decode(data)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, (PRINT_SIZE, PRINT_SIZE), interpolation=cv2.INTER_AREA)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # Choisir la polarité qui donne le plus de squelette (crêtes blanches)
    skel = _zhang_suen_thin(th)
    if skel.sum() < 400:
        th = cv2.bitwise_not(th)
        skel = _zhang_suen_thin(th)
    if skel.sum() < 60:
        raise ValueError("Empreinte illisible : crêtes insuffisantes. Utilise une image nette et cadrée.")

    vec = _unit(np.array(_orientation_descriptor(skel), dtype=np.float64))
    mins = _minutiae(skel)
    return {"vec": [round(float(v), 5) for v in vec], "minutiae": mins}, {"minutiae": len(mins)}


def extract(kind, data):
    if kind == "face":
        return face_descriptor(data)
    if kind == "fingerprint":
        return fingerprint_descriptor(data)
    raise ValueError("Type biométrique inconnu.")


def _minutiae_score(a, b, tol_px=18, tol_deg=28):
    if len(a) < 4 or len(b) < 4:
        return 0.0
    matches = 0
    used = set()
    for x1, y1, a1 in a:
        best, bestd = None, 1e9
        for j, (x2, y2, a2) in enumerate(b):
            if j in used:
                continue
            d = math.hypot(x1 - x2, y1 - y2)
            if d > tol_px:
                continue
            da = abs(a1 - a2) % 180
            da = min(da, 180 - da)
            if da > tol_deg:
                continue
            if d + da * 0.15 < bestd:
                best, bestd = j, d + da * 0.15
        if best is not None:
            used.add(best)
            matches += 1
    return 2 * matches / (len(a) + len(b))


def _score(kind, s, i):
    cos = _cosine(s["vec"], i["vec"])
    if kind == "fingerprint":
        ms = _minutiae_score(s.get("minutiae", []), i.get("minutiae", []))
        return float(0.35 * cos + 0.65 * ms if ms > 0 else cos)
    return float(cos)


# --------------------------------------------------------------------------- Calibration FAR / FRR
# Jeu synthétique déterministe : mêmes étapes d'extraction que pour une capture réelle,
# mais à partir d'images générées (variations de lumière, bruit, flou, léger décalage).
# Le résultat mesure la sensibilité du descripteur, PAS une performance sur personnes réelles.

def _synthetic_face(identity, variant):
    """Visage synthétique à motifs locaux contrôlés pour calibrer le descripteur LBP grille 8x8."""
    rng = np.random.default_rng(1000 + identity * 31)
    S = FACE_SIZE
    img = np.full((S, S), 168 + int(rng.integers(-10, 11)), np.float32)
    ey = int(rng.integers(52, 82)); ex = int(rng.integers(30, 56))
    my = int(rng.integers(104, 132))
    rx = int(rng.integers(48, 62)); ry = int(rng.integers(64, 78))
    eye_rx, eye_ry = int(rng.integers(8, 14)), int(rng.integers(4, 8))
    cell = (S - 2) // 8
    yy, xx = np.mgrid[0:S, 0:S]
    # Chaque cellule de la grille LBP reçoit un motif propre à l'identité, stable entre captures
    for r in range(8):
        for c in range(8):
            code = int(rng.integers(0, 5))
            y0, x0 = r * cell, c * cell
            y1, x1 = min(S, y0 + cell + 1), min(S, x0 + cell + 1)
            ly, lx = yy[y0:y1, x0:x1] - y0, xx[y0:y1, x0:x1] - x0
            if code == 0:
                pat = np.zeros_like(lx, np.float32)
            elif code == 1:
                pat = 42 * (np.sin(lx * 1.4) > 0)
            elif code == 2:
                pat = 42 * (np.sin(ly * 1.4) > 0)
            elif code == 3:
                pat = 42 * (np.sin((lx + ly) * 1.2) > 0)
            else:
                pat = 42 * (((lx // 4 + ly // 4) % 2) == 0)
            img[y0:y1, x0:x1] += pat - 12
    mask = ((xx - S / 2) / rx) ** 2 + ((yy - S / 2) / ry) ** 2 <= 1
    img = np.where(mask, img, 168.0)
    img = np.clip(img, 0, 255).astype(np.uint8)
    img = cv2.ellipse(img, (S // 2 - ex, ey), (eye_rx, eye_ry), 0, 0, 360, 44, -1)
    img = cv2.ellipse(img, (S // 2 + ex, ey), (eye_rx, eye_ry), 0, 0, 360, 44, -1)
    for side in (-1, 1):
        img = cv2.ellipse(img, (S // 2 + side * ex, ey - 11), (eye_rx + 4, 3),
                          int(rng.integers(-12, 13)), 0, 360, 62, -1)
    img = cv2.line(img, (S // 2, ey), (S // 2 + int(rng.integers(-8, 9)), my), 118, 3)
    img = cv2.ellipse(img, (S // 2, my + 18), (int(rng.integers(14, 28)), 5), 0, 0, 360, 88, -1)
    # Variante : lumière, flou, bruit, décalage
    img = img.astype(np.float32) + (variant[0] - 1) * 12
    if variant[1]:
        img = cv2.GaussianBlur(img, (0, 0), variant[1])
    img += np.random.default_rng(7000 + identity * 17 + variant[2]).normal(0, variant[3], (S, S))
    img = cv2.warpAffine(np.clip(img, 0, 255).astype(np.uint8),
                         np.float32([[1, 0, variant[4]], [0, 1, variant[5]]]), (S, S), borderMode=cv2.BORDER_REFLECT)
    return cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(img)


def _synthetic_print(identity, variant):
    rng = np.random.default_rng(2000 + identity * 37)
    S = PRINT_SIZE
    theta = rng.uniform(0, math.pi)
    freq = rng.uniform(0.20, 0.34)
    curve = rng.uniform(0.0008, 0.0024)
    phase = rng.uniform(0, 2 * math.pi)
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    u = xx * math.cos(theta) + yy * math.sin(theta)
    v = -xx * math.sin(theta) + yy * math.cos(theta)
    ridge = np.sin(freq * u + curve * v * v + phase)
    # Crêtes plus ou moins marquées selon l'identité
    img = (128 + 85 * ridge * rng.uniform(0.7, 1.0)).astype(np.float32)
    img += rng.normal(0, 6, (S, S))
    img = cv2.warpAffine(np.clip(img, 0, 255).astype(np.uint8),
                         cv2.getRotationMatrix2D((S / 2, S / 2), variant[6], 1.0),
                         (S, S), borderMode=cv2.BORDER_REFLECT)
    if variant[1]:
        img = cv2.GaussianBlur(img, (0, 0), variant[1])
    img = img.astype(np.float32) + (variant[0] - 1) * 12
    img += np.random.default_rng(8000 + identity * 19 + variant[2]).normal(0, variant[3], (S, S))
    img = np.clip(img, 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode(".png", img)
    return buf.tobytes()


def calibrate(kind, n_identities=6):
    """Calibre le seuil sur un jeu synthétique : FAR (faux positifs) et FRR (faux négatifs)."""
    variants = [(0, 0.0, 1, 1.5, 0, 0, 0), (1, 0.4, 2, 3.5, 2, -1, 2), (-1, 0.0, 3, 5.5, -2, 1, -2)]
    descs = {}
    for ident in range(n_identities):
        for vi, var in enumerate(variants):
            if kind == "face":
                d, _ = {"vec": _face_crop_descriptor(_synthetic_face(ident, var))}, None
            elif kind == "fingerprint":
                d, _ = fingerprint_descriptor(_synthetic_print(ident, var))
            else:
                raise ValueError("Type biométrique inconnu.")
            descs[(ident, vi)] = d
    genuine, impostor = [], []
    keys = list(descs)
    for a_i, (i, vi) in enumerate(keys):
        for j, vj in keys[a_i + 1:]:
            score = _score(kind, descs[(i, vi)], descs[(j, vj)])
            (genuine if i == j else impostor).append(score)
    if not genuine or not impostor:
        raise RuntimeError("Calibration impossible : jeu insuffisant.")
    grid = [round(0.40 + 0.01 * k, 2) for k in range(60)]
    curve = []
    for t in grid:
        far = sum(s >= t for s in impostor) / len(impostor)
        frr = sum(s < t for s in genuine) / len(genuine)
        curve.append((t, round(far, 4), round(frr, 4)))
    eer_t, eer_far, eer_frr = min(curve, key=lambda c: (abs(c[1] - c[2]), c[1] + c[2]))
    rec_t, rec_far, rec_frr = min(curve, key=lambda c: (c[1] + c[2], abs(c[1] - c[2])))
    strict = next((c for c in curve if c[1] <= 0.03), curve[-1])
    return {
        "active_threshold": THRESHOLDS[kind],
        "threshold": rec_t, "far": rec_far, "frr": rec_frr,
        "eer_threshold": eer_t, "eer": round((eer_far + eer_frr) / 2, 4),
        "strict_threshold": strict[0], "strict_far": strict[1], "strict_frr": strict[2],
        "genuine_mean": round(float(np.mean(genuine)), 4),
        "impostor_mean": round(float(np.mean(impostor)), 4),
        "pairs": {"genuine": len(genuine), "impostor": len(impostor)},
        "curve": [{"t": t, "far": far, "frr": frr} for t, far, frr in curve[::2]],
        "note": "Calibration sur images synthétiques (6 identités × 3 variations lumière/bruit/flou/décalage) "
                "avec la chaîne d'extraction réelle. Le seuil actif privilégie un faible taux de faux positifs "
                "(FAR ≤ 3 %). Ce n'est pas une validation sur personnes réelles : pas d'anti-spoofing, "
                "résultat pédagogique non probant.",
    }


def _ensure_calibrated():
    global _CALIBRATED
    if _CALIBRATED:
        return
    _CALIBRATED = True  # évite toute réentrée
    try:
        for kind in ("face", "fingerprint"):
            res = calibrate(kind)
            _CAL_CACHE[kind] = res
            # Seuil calibré adopté seulement si la séparation est mesurable (EER < 20 %),
            # sinon on garde le seuil de repli prudent.
            if res["eer"] <= 0.20 and 0.40 <= res["strict_threshold"] <= 0.99:
                THRESHOLDS[kind] = res["strict_threshold"]
            _CAL_CACHE[kind]["active_threshold"] = THRESHOLDS[kind]
    except Exception:
        pass


def performance():
    """Résultats de calibration FAR/FRR et seuils recommandés (mis en cache)."""
    _ensure_calibrated()
    return {k: _CAL_CACHE.get(k) for k in ("face", "fingerprint")}


def compare(kind, stored, incoming):
    """Comparaison de deux descripteurs ; renvoie score, seuil actif et verdict."""
    s, i = json.loads(stored), json.loads(incoming)
    if kind == "face" and (s.get("v", 1) != DESCRIPTOR_VERSION or i.get("v", 1) != DESCRIPTOR_VERSION):
        raise ValueError("Descripteur facial mis à jour : ré-enrôle ton visage.")
    score = _score(kind, s, i)
    th = THRESHOLDS[kind]
    return {"score": round(float(score), 4), "threshold": th, "match": bool(score >= th)}
