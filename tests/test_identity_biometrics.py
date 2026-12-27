import io
import json
import os
import re

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
import cv2
import numpy as np
import app as appmod

a = appmod.app
a.config.update(TESTING=True, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False)
appmod.limiter.enabled = False

_seq = [0]


def new_user(**over):
    with a.app_context():
        appmod.db.create_all()
    _seq[0] += 1
    d = {
        "last_name": "Keita", "first_name": "Mamadou", "age": "28", "gender": "Homme",
        "city": "Dakar", "quarter": "Plateau", "address": "12 Avenue de la Republique",
        "country": "Senegal", "phone": f"+22177{1000000 + _seq[0]}",
        "password": "Abcdefghij12",
    }
    d.update(over)
    c = a.test_client()
    assert c.post("/register", data=d).status_code == 302, "inscription refusée"
    assert c.post("/login", data={"identifier": d["phone"], "password": d["password"]}).status_code == 302
    return c, d


def _png(img):
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def synthetic_face(seed=1):
    rng = np.random.default_rng(seed)
    img = np.full((300, 300, 3), 210, np.uint8)
    cv2.ellipse(img, (150, 150), (70, 94), 0, 0, 360, (90, 75, 60), -1)
    cv2.ellipse(img, (150, 150), (68, 91), 0, 0, 360, (200, 165, 135), -1)
    for dx in (-25, 25):
        cv2.ellipse(img, (150 + dx, 130), (12, 7), 0, 0, 360, (40, 35, 35), -1)
        cv2.circle(img, (150 + dx, 130), 3, (20, 20, 20), -1)
    cv2.ellipse(img, (150, 192), (22, 7), 0, 0, 360, (110, 60, 65), -1)
    img = np.clip(img.astype(np.int16) + rng.integers(-5, 6, (300, 300, 1), dtype=np.int16), 0, 255).astype(np.uint8)
    return _png(img)


def synthetic_fingerprint(seed=1):
    img = np.full((320, 320), 255, np.uint8)
    for y in range(320):
        for x in range(320):
            r = np.hypot(x - 160, y - 160)
            if r < 130:
                v = int(120 + 55 * np.sin(x * 0.28 + y * 0.06 + seed * 3 + 0.004 * r * r))
                img[y, x] = max(0, min(255, v))
    return _png(img)


SAMPLE = """CSF1PO,11,12
FGA,22,24
TH01,7,9.3
TPOX,8,11
vWA,16,18
D3S1358,15,16
D5S818,11,12
D7S820,10,11
D8S1179,13,14
D13S317,11,12
D16S539,11,13
D18S51,12,15
D21S11,29,30"""


def test_identity_registration_login_and_display():
    c, d = new_user()
    assert c.post("/login", data={"identifier": d["phone"], "password": d["password"]}).status_code == 302
    me = c.get("/api/me").get_json()
    assert me["full_name"] == "Mamadou Keita"
    assert me["age"] == 28 and me["city"] == "Dakar" and me["quarter"] == "Plateau"
    assert me["phone"] == d["phone"] and me["email"] == ""
    assert me["code"].startswith("HLX-")
    home = c.get("/").get_data(as_text=True)
    assert "Mamadou Keita" in home and "@helixia.local" not in home
    # Connexion par matricule
    c.post("/logout")
    assert c.post("/login", data={"identifier": me["code"], "password": d["password"]}).status_code == 302
    # Téléphone dupliqué refusé
    c2 = a.test_client()
    dup = dict(d, first_name="Autre")
    r = c2.post("/register", data=dup)
    assert r.status_code == 200 and "déjà utilisé" in r.get_data(as_text=True)


def test_identity_suit_le_compte_connecte_sans_cache():
    c1, d1 = new_user(first_name="Mamadou", last_name="Keita")
    home1 = c1.get("/")
    assert home1.headers.get("Cache-Control", "").startswith("no-store")
    assert "Mamadou" in home1.get_data(as_text=True)
    # Un second compte se connecte dans la même session : son nom remplace le précédent
    d2 = dict(d1, first_name="Awa", last_name="Diallo", phone=f"+22177{3000000 + _seq[0]}")
    c2 = a.test_client()
    assert c2.post("/register", data=d2).status_code == 302
    assert c2.post("/login", data={"identifier": d2["phone"], "password": d2["password"]}).status_code == 302
    home2 = c2.get("/")
    text2 = home2.get_data(as_text=True)
    assert "Awa" in text2 and "Diallo" in text2 and "Mamadou" not in text2
    assert c2.get("/api/me").get_json()["full_name"] == "Awa Diallo"


def test_account_identity_update():
    c, d = new_user()
    r = c.post("/account", data={
        "last_name": "Diallo", "first_name": "Awa", "age": "31", "gender": "Femme",
        "city": "Thies", "quarter": "Medina", "address": "Rue 4", "country": "Senegal",
        "phone": "+22178" + str(2000000 + _seq[0]),
        "current_password": d["password"],
    })
    assert r.status_code == 302
    me = c.get("/api/me").get_json()
    assert me["full_name"] == "Awa Diallo" and me["city"] == "Thies" and me["age"] == 31
    assert me["gender"] == "Femme" and me["quarter"] == "Medina"


def test_biometric_enroll_verify_and_login():
    c, d = new_user()
    face = synthetic_face()
    print_img = synthetic_fingerprint()
    # Visage : enrôlement + vérification + connexion
    r = c.post("/api/biometrics/enroll", data={"kind": "face", "image": (io.BytesIO(face), "face.png")},
               content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["ok"] is True
    st = c.get("/api/biometrics").get_json()
    assert st["enrolled"]["face"] is True and st["enrolled"]["fingerprint"] is False
    v = c.post("/api/biometrics/verify", data={"kind": "face", "image": (io.BytesIO(face), "face.png")},
               content_type="multipart/form-data").get_json()
    assert v["match"] is True and v["score"] == 1.0
    c.post("/logout")
    login = c.post("/api/biometrics/login", data={
        "identifier": d["phone"], "kind": "face", "image": (io.BytesIO(face), "face.png")
    }, content_type="multipart/form-data")
    assert login.status_code == 200 and login.get_json()["full_name"] == "Mamadou Keita"
    assert c.get("/api/me").status_code == 200
    # Empreinte : enrôlement + vérification
    r = c.post("/api/biometrics/enroll", data={"kind": "fingerprint", "image": (io.BytesIO(print_img), "print.png")},
               content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["ok"] is True
    v = c.post("/api/biometrics/verify", data={"kind": "fingerprint", "image": (io.BytesIO(print_img), "print.png")},
               content_type="multipart/form-data").get_json()
    assert v["match"] is True and 0 <= v["score"] <= 1
    # Suppression du gabarit face : connexion biométrique impossible
    assert c.delete("/api/biometrics/face").status_code == 200
    c.post("/logout")
    assert c.post("/api/biometrics/login", data={
        "identifier": d["phone"], "kind": "face", "image": (io.BytesIO(face), "face.png")
    }, content_type="multipart/form-data").status_code == 401


def test_gabarit_facial_ancienne_version_invite_a_reenroler():
    """Un gabarit v1 en base ne doit jamais provoquer une erreur 500 à la connexion."""
    c, d = new_user()
    face = synthetic_face(seed=7)
    with a.app_context():
        u = appmod.User.query.filter_by(phone=d["phone"]).first()
        appmod.db.session.add(appmod.Biometric(
            user_id=u.id, kind="face",
            descriptor=json.dumps({"v": 1, "vec": [0.1] * 640}), meta_json="{}"))
        appmod.db.session.commit()
    c.post("/logout")
    r = c.post("/api/biometrics/login", data={
        "kind": "face", "image": (io.BytesIO(face), "face.png")
    }, content_type="multipart/form-data")
    assert r.status_code == 422 and "ré-enrôle" in r.get_json()["error"]
    r2 = c.post("/api/biometrics/login", data={
        "identifier": d["phone"], "kind": "face", "image": (io.BytesIO(face), "face.png")
    }, content_type="multipart/form-data")
    assert r2.status_code == 422 and "ré-enrôle" in r2.get_json()["error"]
    with a.app_context():
        appmod.Biometric.query.filter_by(kind="face").delete(synchronize_session=False)
        appmod.db.session.commit()


def test_biometrie_ouvre_la_camera_avant_le_fichier():
    js = open("static/biometrics.js", encoding="utf-8").read()
    css = open("static/style.css", encoding="utf-8").read()
    assert "startCamera(btn.dataset.quick, 'login')" in js
    assert "bioCamSheet" in js and "bioCamFile" in js and "cameraUnavailable" in js
    assert "getUserMedia" in js
    assert ".cam-sheet[hidden]{display:none}" in css
    assert "id=\"bioCamSheet\"" not in open("templates/dashboard.html", encoding="utf-8").read()


def test_pages_exposent_un_jeton_csrf():
    c, _ = new_user()
    import re
    for path in ('/', '/login', '/register', '/account'):
        r = c.get(path)
        assert r.status_code == 200
        metas = re.findall(r'<meta name="csrf" content="([^"]+)"', r.get_data(as_text=True))
        assert len(metas) == 1 and metas[0], f'jeton CSRF manquant sur {path}'


def test_biometric_quick_login_without_identifier():
    """Connexion 1:N (Face ID / empreinte) sans saisir d'identifiant."""
    c, d = new_user()
    face = synthetic_face(seed=7)
    none = c.post("/api/biometrics/login", data={
        "kind": "face", "image": (io.BytesIO(face), "face.png")
    }, content_type="multipart/form-data")
    assert none.status_code == 401 and "Aucun gabarit" in none.get_json()["error"]
    r = c.post("/api/biometrics/enroll", data={"kind": "face", "image": (io.BytesIO(face), "face.png")},
               content_type="multipart/form-data")
    assert r.status_code == 200
    c.post("/logout")
    login = c.post("/api/biometrics/login", data={
        "kind": "face", "image": (io.BytesIO(face), "face.png")
    }, content_type="multipart/form-data")
    assert login.status_code == 200 and login.get_json()["full_name"] == "Mamadou Keita"
    assert c.get("/api/me").status_code == 200
    c.post("/logout")
    img = np.full((300, 300, 3), 210, np.uint8)
    cv2.ellipse(img, (150, 150), (95, 110), 0, 0, 360, (200, 165, 135), -1)
    for dx in (-42, 42):
        cv2.ellipse(img, (150 + dx, 125), (16, 10), 0, 0, 360, (40, 35, 35), -1)
        cv2.circle(img, (150 + dx, 125), 4, (20, 20, 20), -1)
    cv2.ellipse(img, (150, 205), (34, 10), 0, 0, 360, (110, 60, 65), -1)
    assert c.post("/api/biometrics/login", data={
        "kind": "face", "image": (io.BytesIO(_png(img)), "face.png")
    }, content_type="multipart/form-data").status_code == 401


def test_opencv_qr_and_analysis_card():
    c, d = new_user()
    assert c.post("/login", data={"identifier": d["phone"], "password": d["password"]}).status_code == 302
    r = c.post("/api/vision/qr", json={"text": SAMPLE})
    assert r.status_code == 200 and r.data.startswith(b"\x89PNG")
    rd = c.post("/api/vision/qr-read", data={"image": (io.BytesIO(r.data), "qr.png")},
                content_type="multipart/form-data")
    assert rd.status_code == 200 and rd.get_json()["ok"] is True and rd.get_json()["loci"] == 13
    an = c.post("/api/analyze", json={"a": SAMPLE, "b": SAMPLE})
    assert an.status_code == 200
    aid = an.get_json()["id"]
    card = c.get(f"/api/analysis/{aid}/card.png")
    assert card.status_code == 200 and card.data.startswith(b"\x89PNG")
    pdf = c.get(f"/api/report/{aid}")
    assert pdf.status_code == 200 and pdf.data[:4] == b"%PDF"


def test_recuperation_mot_de_passe_par_code():
    c, d = new_user()
    with a.app_context():
        assert appmod.User.query.filter_by(phone=d["phone"]).first().recovery_hash
    bad = c.post("/forgot-password", data={"identifier": d["phone"], "recovery_code": "HLX-AAAA-BBBB"},
                 follow_redirects=True)
    assert b"incorrect" in bad.data
    regen = c.post("/account", data={"action": "recovery", "current_password": d["password"]},
                   follow_redirects=True)
    m = re.search(r"HLX-[A-Z2-9]{4}-[A-Z2-9]{4}", regen.get_data(as_text=True))
    assert m, "code de récupération non affiché"
    code = m.group(0)
    c.post("/logout")
    r = c.post("/forgot-password", data={"identifier": d["phone"], "recovery_code": code})
    assert r.status_code == 302 and "/reset-password/" in r.headers["Location"]
    token = r.headers["Location"].rsplit("/", 1)[-1]
    assert c.post(f"/reset-password/{token}",
                  data={"password": "NewPassword123", "confirm_password": "NewPassword123"}).status_code == 302
    assert c.post("/login", data={"identifier": d["phone"], "password": "NewPassword123"}).status_code == 302
    c.post("/logout")
    old = c.post("/forgot-password", data={"identifier": d["phone"], "recovery_code": code},
                 follow_redirects=True)
    assert b"incorrect" in old.data


def test_camera_guide_et_reprise_apres_refus():
    js = open("static/biometrics.js", encoding="utf-8").read()
    assert "bioCamRetry" in js and "permissionHelp" in js and "openWithConstraints" in js
    assert "isSecureContext" in js and "startCamera(btn.dataset.quick, 'login')" in js


def test_session_longue_et_jeton_csrf_rafraichi():
    from datetime import timedelta
    assert a.config["PERMANENT_SESSION_LIFETIME"] >= timedelta(hours=8)
    assert a.config["WTF_CSRF_TIME_LIMIT"] is None
    c, _ = new_user()
    r = c.get("/api/me")
    assert r.status_code == 200 and len(r.headers.get("X-CSRF-Token", "")) > 20


def test_scenario_apparente_et_frequences_documentees():
    from cellid import engine
    c, _ = new_user()
    sets = c.get("/api/freq-sets").get_json()["sets"]
    assert all(s.get("description") for s in sets)
    s = c.post("/api/scenario", json={"kind": "relative"}).get_json()
    r = c.post("/api/analyze", json=s).get_json()
    assert r["counts"]["partial"] >= 11 and r["counts"]["discordant"] == 0
    assert "parenté" in r["verdict"].lower()
    assert len(r["fingerprint"]) == 64
    A, B = engine.scenario("relative", __import__("random").Random(5))
    assert all(len(set(A[k]) & set(B[k])) == 1 for k in engine.L)


def test_performance_biometrique_far_frr():
    from cellid import biometrics
    c, _ = new_user()
    r = c.get("/api/biometrics/performance")
    assert r.status_code == 200
    d = r.get_json()
    for kind in ("face", "fingerprint"):
        k = d["kinds"][kind]
        assert 0 <= k["far"] <= 1 and 0 <= k["frr"] <= 1 and 0 <= k["eer"] <= 1
        assert 0.4 <= k["threshold"] <= 0.99 and k["pairs"]["genuine"] >= 10
        assert k["strict_far"] <= 0.03 and k["eer"] <= 0.20
        assert "synthétiques" in k["note"]
        assert k["active_threshold"] == biometrics.THRESHOLDS[kind] == k["strict_threshold"]
    # Le descripteur facial v2 sépare nettement les identités (EER < 15 %, au lieu de ~36 % en v1)
    assert d["kinds"]["face"]["eer"] < 0.15
    assert d["kinds"]["face"]["genuine_mean"] > d["kinds"]["face"]["impostor_mean"] + 0.20


def test_descripteur_facial_versionne_et_reenrolement():
    from cellid import biometrics, engine
    import json
    old = {"v": 1, "vec": [0.1] * 640}
    new = {"v": biometrics.DESCRIPTOR_VERSION, "vec": [0.1] * 640}
    try:
        biometrics.compare("face", json.dumps(old), json.dumps(new))
        assert False, "un ancien gabarit doit être rejeté"
    except ValueError as e:
        assert "ré-enrôle" in str(e)
    assert biometrics.compare("face", json.dumps(new), json.dumps(new))["match"] is True


def test_qr_rapport_lie_au_pdf_avec_empreinte():
    from cellid.report import fingerprint
    c, _ = new_user()
    r = c.post("/api/analyze", json={"a": SAMPLE, "b": SAMPLE}).get_json()
    d = c.post(f"/api/report/{r['id']}/share", json={}).get_json()
    assert d["qr"].startswith("data:image/png;base64,")
    assert d["fingerprint"] == r["fingerprint"] and len(d["fingerprint"]) == 64
    assert d["url"].endswith("?inline=1")
    token = d["url"].split("/share/report/")[1].split("?")[0]
    pdf = c.get(f"/share/report/{token}?inline=1")
    assert pdf.status_code == 200 and pdf.data[:4] == b"%PDF"
    assert "inline" in pdf.headers.get("Content-Disposition", "")
    with a.app_context():
        rec = appmod.db.session.get(appmod.Analysis, r["id"])
        assert fingerprint(rec) == r["fingerprint"]


def test_p0_p2_interface_presente():
    html = open("templates/dashboard.html", encoding="utf-8").read()
    appjs = open("static/app.js", encoding="utf-8").read()
    biojs = open("static/biometrics.js", encoding="utf-8").read()
    uijs = open("static/ui.js", encoding="utf-8").read()
    css = open("static/style.css", encoding="utf-8").read()
    for needle in ('id="testCamBtn"', 'id="tryExampleBtn"', 'id="showGuideBtn"',
                   'id="bioPerfBody"', 'data-sc="relative"', 'Nouvelle analyse'):
        assert needle in html, needle
    for needle in ('Comment lire ce résultat', 'Démonstration pédagogique', 'runExample', 'shareDialog', 'loadBioPerformance'):
        assert needle in appjs or needle in uijs, needle
    assert 'measureQuality' in biojs and 'camMode === \'test\'' in biojs
    sw = open("static/sw.js", encoding="utf-8").read()
    assert 'onboardKey' in uijs and re.search(r"const CACHE = 'helixia-v\d+'", sw)
    assert "min-height:44px" in css
