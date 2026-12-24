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
THRESHOLDS = {"face": 0.88, "fingerprint": 0.78}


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

    # Histogramme LBP uniforme sur grille 8x8, centré et normalisé par cellule :
    # chaque région du visage pèse autant (meilleure discrimination que la luminance globale).
    lb = _lbp(crop)
    cell = (FACE_SIZE - 2) // 8
    hist = []
    for r in range(8):
        for c in range(8):
            hbin = np.bincount(lb[r * cell:(r + 1) * cell, c * cell:(c + 1) * cell].ravel(), minlength=10).astype(np.float64)
            hbin /= max(1.0, hbin.sum())
            hist.extend(_unit(hbin - hbin.mean()))

    # Coefficients DCT basse fréquence (faible poids : forme générale uniquement)
    small = cv2.resize(crop, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    small = (small - small.mean()) / (small.std() + 1e-6)
    dct = 0.25 * _unit(cv2.dct(small)[:4, :4].ravel().astype(np.float64))

    vec = _unit(np.array(hist + dct.tolist(), dtype=np.float64))
    return {"vec": [round(float(v), 5) for v in vec]}, {"box": face, "size": [W, H]}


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


def compare(kind, stored, incoming):
    """Comparaison de deux descripteurs ; renvoie score, seuil et verdict."""
    s, i = json.loads(stored), json.loads(incoming)
    cos = _cosine(s["vec"], i["vec"])
    if kind == "fingerprint":
        ms = _minutiae_score(s.get("minutiae", []), i.get("minutiae", []))
        score = 0.35 * cos + 0.65 * ms if ms > 0 else cos
    else:
        score = cos
    th = THRESHOLDS[kind]
    return {"score": round(float(score), 4), "threshold": th, "match": bool(score >= th)}
