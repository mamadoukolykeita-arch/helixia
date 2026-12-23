import io, os, re
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
from openpyxl import Workbook
import app as appmod

a = appmod.app
a.config.update(WTF_CSRF_ENABLED=False, TESTING=True)


def client():
    with a.app_context():
        appmod.db.create_all()
    return a.test_client()


def register_login(email="user@b.co", pw="Abcdefghij12"):
    c = client()
    c.post("/register", data={"email": email, "password": pw})
    c.post("/login", data={"email": email, "password": pw})
    return c


def test_forgot_and_reset_password():
    c = client()
    c.post("/register", data={"email": "reset@b.co", "password": "Abcdefghij12"})
    r = c.post("/forgot-password", data={"email": "reset@b.co"}, follow_redirects=True)
    assert r.status_code == 200
    m = re.search(r"/reset-password/([A-Za-z0-9_-]+)", r.get_data(as_text=True))
    assert m, "lien de réinitialisation absent (mode démo)"
    token = m.group(1)
    r = c.post(f"/reset-password/{token}", data={"password": "NouveauPass12", "confirm_password": "NouveauPass12"})
    assert r.status_code == 302
    assert c.post("/login", data={"email": "reset@b.co", "password": "NouveauPass12"}).status_code == 302
    assert c.get("/api/me").get_json()["email"] == "reset@b.co"
    # le lien n'est plus réutilisable
    c.post("/logout")
    r = c.get(f"/reset-password/{token}")
    assert r.status_code == 302


def test_account_self_service():
    c = register_login("compte@b.co")
    assert c.get("/account").status_code == 200
    r = c.post("/account", data={"email": "compte@b.co", "current_password": "Abcdefghij12",
                                 "new_password": "MonNouveau12", "confirm_password": "MonNouveau12"})
    assert r.status_code == 302
    c.post("/logout")
    assert c.post("/login", data={"email": "compte@b.co", "password": "MonNouveau12"}).status_code == 302
    r = c.post("/account", data={"email": "compte@b.co", "current_password": "Mauvais12",
                                 "new_password": "AutrePass123", "confirm_password": "AutrePass123"})
    assert r.status_code == 200 and b"incorrect" in r.get_data(as_text=True).encode()


def test_import_csv_and_xlsx():
    c = register_login("import@b.co")
    csv = b"LOCUS,allele1,allele2\nCSF1PO,12,12\nFGA,23,24\nTH01,9,9.3\n"
    r = c.post("/api/import", data={"file": (io.BytesIO(csv), "profil.csv")},
               content_type="multipart/form-data")
    assert r.status_code == 200
    d = r.get_json(); assert d["loci"] == 3 and d["text"].startswith("CSF1PO,12")
    wb = Workbook(); ws = wb.active
    ws.append(["locus", "a1", "a2"]); ws.append(["vWA", 17, 18]); ws.append(["TPOX", 8, 8])
    bio = io.BytesIO(); wb.save(bio); bio.seek(0)
    r = c.post("/api/import", data={"file": (bio, "profil.xlsx")}, content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["loci"] == 2
    r = c.post("/api/import", data={"file": (io.BytesIO(b"X,1,2"), "bad.csv")},
               content_type="multipart/form-data")
    assert r.status_code == 422


def test_history_detail_and_filters():
    c = register_login("hist@b.co")
    s = c.post("/api/scenario", json={"kind": "same"}).get_json()
    r = c.post("/api/analyze", json=s); assert r.status_code == 200
    h = c.get('/api/history')
    assert h.status_code == 200
    data = h.get_json()
    assert data['total'] >= 1 and len(data['items']) >= 1
    aid = data['items'][0]['id']
    d = c.get(f'/api/analysis/{aid}')
    assert d.status_code == 200
    body = d.get_json()
    assert body['id'] == aid and isinstance(body['rows'], list) and len(body['rows']) == 13
    f = c.get('/api/history?verdict=concordant&q=forte')
    assert f.status_code == 200 and f.get_json()['total'] >= 1


def test_delete_analysis():
    c = register_login("del@b.co")
    s = c.post("/api/scenario", json={"kind": "same"}).get_json()
    r = c.post("/api/analyze", json=s); assert r.status_code == 200
    aid = r.get_json()["id"]
    d = c.delete(f"/api/analysis/{aid}")
    assert d.status_code == 200 and d.get_json()["ok"] is True
    assert c.get(f"/api/analysis/{aid}").status_code == 404


def test_share_report_link():
    c = register_login("share@b.co")
    s = c.post("/api/scenario", json={"kind": "same"}).get_json()
    r = c.post("/api/analyze", json=s); assert r.status_code == 200
    aid = r.get_json()["id"]
    share = c.post(f"/api/report/{aid}/share")
    assert share.status_code == 200
    url = share.get_json()["url"]
    token = url.rstrip('/').split('/')[-1]
    # public access (no login)
    pub = client()
    pdf = pub.get(f"/share/report/{token}")
    assert pdf.status_code == 200 and pdf.data[:4] == b"%PDF"


def test_delete_account_after_share_keeps_audit_valid():
    c = register_login("gone@b.co")
    s = c.post("/api/scenario", json={"kind": "same"}).get_json()
    r = c.post("/api/analyze", json=s); assert r.status_code == 200
    aid = r.get_json()["id"]
    assert c.post(f"/api/report/{aid}/share").status_code == 200
    # delete analyses then account: must not 500 and must keep audit chain valid
    r = c.post("/account/delete-analyses", data={"current_password": "Abcdefghij12"})
    assert r.status_code == 302
    r = c.post("/account/delete", data={"current_password": "Abcdefghij12"})
    assert r.status_code == 302
    with appmod.app.app_context():
        rows, ok = appmod._audit_rows()
        assert ok and len(rows) >= 1


def test_pdf_report_and_charts():
    c = register_login("pdf@b.co")
    s = c.post("/api/scenario", json={"kind": "same"}).get_json()
    r = c.post("/api/analyze", json=s); assert r.status_code == 200
    aid = r.get_json()["id"]
    pdf = c.get(f"/api/report/{aid}")
    assert pdf.status_code == 200 and pdf.data[:4] == b"%PDF"
    assert c.get("/api/report/999999").status_code == 404
    ch = c.get("/api/charts")
    assert ch.status_code == 200
    d = ch.get_json()
    assert d["roc"] and d["roc"].startswith("data:image/svg+xml;base64,")
    assert d["bars"] and d["confusion"]


def test_admin_bootstrap_env(monkeypatch):
    c = register_login("boss@b.co")
    assert c.get("/admin/audit").status_code == 403
    monkeypatch.setenv("ADMIN_EMAIL", "absent@b.co")
    with a.app_context():
        appmod.bootstrap_admin()
        assert appmod.User.query.filter_by(email="absent@b.co").first() is None
    monkeypatch.setenv("ADMIN_EMAIL", "boss@b.co")
    with a.app_context():
        appmod.bootstrap_admin()
    assert c.get("/admin/audit").status_code == 200
    assert c.get("/admin/users").status_code == 200


def test_https_post_without_referer():
    """En prod/PWA iOS, aucun Referer n'est envoyé : le POST HTTPS doit être accepté."""
    old = a.config.get("WTF_CSRF_ENABLED")
    a.config["WTF_CSRF_ENABLED"] = True
    try:
        c = client()
        # GET pour établir session + récupérer CSRF, puis POST sans Referer.
        page = c.get("/register", base_url="https://localhost")
        token = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True)).group(1)
        r = c.post("/register", base_url="https://localhost",
                   data={"csrf_token": token, "email": "https@b.co", "password": "Abcdefghij12"})
        assert r.status_code == 302
        page = c.get("/login", base_url="https://localhost")
        token = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True)).group(1)
        r = c.post("/login", base_url="https://localhost",
                   data={"csrf_token": token, "email": "https@b.co", "password": "Abcdefghij12"})
        assert r.status_code == 302 and r.headers["Location"] == "/"
        assert c.get("/api/me", base_url="https://localhost").get_json()["email"] == "https@b.co"
    finally:
        a.config["WTF_CSRF_ENABLED"] = old
