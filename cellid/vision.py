"""Fonctions OpenCV : QR (génération/lecture) et carte visuelle d'analyse."""
import io
import cv2
import numpy as np


def qr_png(text: str) -> bytes:
    text = (text or "").strip()
    if not text:
        raise ValueError("Texte vide.")
    if len(text) > 4000:
        raise ValueError("Texte trop long pour un QR code.")
    import qrcode
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, border=4)
    q.add_data(text)
    q.make(fit=True)
    mat = np.array(q.get_matrix(), dtype=np.uint8)
    qr = 255 - mat * 255
    factor = max(4, min(12, 480 // max(1, qr.shape[0])))
    qr = cv2.resize(qr, None, fx=factor, fy=factor, interpolation=cv2.INTER_NEAREST)
    ok, buf = cv2.imencode('.png', qr)
    if not ok:
        raise ValueError("Encodage PNG impossible.")
    return buf.tobytes()


def decode_qr_image(data: bytes) -> str:
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Image illisible.")
    det = cv2.QRCodeDetector()
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    candidates = [img, gray]
    for scale in (0.5, 1.5):
        candidates.append(cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC))
    candidates.append(cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 7))
    text = ""
    for cand in candidates:
        text, _, _ = det.detectAndDecode(cand)
        if text:
            break
        try:
            text, _, _ = det.detectAndDecodeCurved(cand)
        except ValueError:
            pass
        if text:
            break
    text = (text or "").strip()
    if not text:
        raise ValueError("Aucun QR code STR détecté dans l'image.")
    return text


def analysis_card_png(analysis: dict, owner: str = "") -> bytes:
    w, h = 1200, 675
    img = np.zeros((h, w, 3), dtype=np.uint8)
    # background gradient
    for y in range(h):
        t = y / max(1, h - 1)
        b = int(26 * (1 - t) + 10 * t)
        g = int(22 * (1 - t) + 16 * t)
        r = int(58 * (1 - t) + 18 * t)
        img[y, :] = (b, g, r)
    # accent shapes
    cv2.circle(img, (1040, 120), 180, (90, 60, 30), -1)
    cv2.circle(img, (1040, 120), 180, (170, 120, 70), 2)
    cv2.circle(img, (170, 560), 220, (50, 35, 20), -1)
    cv2.line(img, (760, 90), (1140, 520), (120, 180, 160), 2)
    cv2.line(img, (790, 90), (1170, 520), (180, 120, 220), 1)

    def txt(s, x, y, scale=1.0, color=(235, 240, 245), thick=2, font=cv2.FONT_HERSHEY_SIMPLEX):
        cv2.putText(img, str(s), (x, y), font, scale, color, thick, cv2.LINE_AA)

    txt("HELIXIA", 60, 78, 1.6, (220, 235, 255), 3)
    txt("Carte de resultat STR", 60, 118, 0.8, (170, 210, 230), 2)
    verdict = (analysis.get("verdict") or "")[:70]
    txt(verdict, 60, 190, 0.9, (120, 230, 210), 2)

    counts = analysis.get("counts") or {}
    boxes = [
        ("Identiques", f"{counts.get('identical', 0)}/13", (120, 210, 140)),
        ("Discordants", str(counts.get("discordant", 0)), (120, 140, 240)),
        ("Manquants", str(counts.get("missing", 0)), (120, 200, 240)),
        ("Anomalie", f"{analysis.get('anomaly', 0)}/100", (190, 170, 255)),
    ]
    x0 = 60
    for i, (label, value, color) in enumerate(boxes):
        x = x0 + i * 270
        cv2.rectangle(img, (x, 240), (x + 240, 360), (45, 55, 75), -1)
        cv2.rectangle(img, (x, 240), (x + 240, 360), (90, 110, 140), 1)
        txt(label, x + 20, 280, 0.65, (180, 200, 220), 1)
        txt(value, x + 20, 335, 1.2, color, 3)

    lr = analysis.get("log10_lr")
    p = analysis.get("p_value")
    ptxt = "< 0.001" if isinstance(p, (int, float)) and p < 0.001 else (f"{p:.3f}" if isinstance(p, (int, float)) else "-")
    txt(f"log10(LR): {lr}", 60, 430, 0.8, (220, 230, 245), 2)
    txt(f"p-value: {ptxt}", 60, 470, 0.8, (220, 230, 245), 2)
    txt(f"ID analyse: #{analysis.get('id', '-')}", 60, 510, 0.75, (170, 190, 210), 1)
    txt(f"Date: {analysis.get('date', '')}", 60, 545, 0.75, (170, 190, 210), 1)
    if owner:
        import unicodedata
        ascii_owner = unicodedata.normalize("NFKD", str(owner)).encode("ascii", "ignore").decode()
        if ascii_owner:
            txt(ascii_owner[:60], 60, 585, 0.65, (150, 170, 190), 1)
    txt("Pedagogique uniquement - donnees synthetiques ou autorisees", 60, 640, 0.55, (140, 160, 180), 1)

    # mini locus bar chart
    rows = (analysis.get("rows") or [])[:13]
    bx, by, bw, bh = 760, 260, 360, 260
    cv2.rectangle(img, (bx, by), (bx + bw, by + bh), (35, 45, 62), -1)
    cv2.rectangle(img, (bx, by), (bx + bw, by + bh), (90, 110, 140), 1)
    txt("Loci", bx + 14, by + 30, 0.7, (180, 200, 220), 2)
    colors = {"identical": (120, 210, 140), "partial": (80, 200, 240), "discordant": (120, 120, 240), "missing": (140, 140, 140)}
    bar_w = max(10, (bw - 40) // max(1, len(rows)))
    for i, row in enumerate(rows):
        st = row.get("status", "missing")
        color = colors.get(st, (140, 140, 140))
        hbar = 170 if st in ("identical", "discordant", "partial", "missing") else 20
        # variable height by status
        hbar = {"identical": 170, "partial": 110, "discordant": 50, "missing": 25}.get(st, 25)
        x = bx + 20 + i * bar_w
        y = by + bh - 30 - hbar
        cv2.rectangle(img, (x, y), (x + bar_w - 6, by + bh - 30), color, -1)

    ok, buf = cv2.imencode('.png', img)
    if not ok:
        raise ValueError("Encodage PNG impossible.")
    return buf.tobytes()
