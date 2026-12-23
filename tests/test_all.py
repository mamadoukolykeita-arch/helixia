import random, os
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
from cellid import engine, ml
import app as appmod

def run(kind, seed=3):
    rng = random.Random(seed); A, B = engine.scenario(kind, rng)
    return engine.analyze(engine.compare(A, B), rng, 500)

def test_same(): r = run("same"); assert r["counts"]["identical"] == 13 and "forte" in r["verdict"] and r["p_value"] < 0.01
def test_diff(): assert "Exclusion" in run("diff")["verdict"]
def test_mosaic():
    r = run("mosaic")
    # mosaïcisme : au moins un locus partiellement concordant, aucun discordant complet
    assert r["counts"]["partial"] >= 1 and r["counts"]["discordant"] == 0
def test_validation():
    _, e = engine.parse_profile("XSS<script>,12,13\nFGA,abc"); assert len(e) == 2
    _, e = engine.parse_profile("x" * 30000); assert e
def test_lr_hand():  # vérification à la main : hétérozygote p,q -> 2pq (avec θ)
    k = "TH01"; g = [8, 9]; p, q = engine.pf(k, 8), engine.pf(k, 9); t = engine.THETA
    assert abs(engine.genotype_freq(k, g) - 2 * (t + (1 - t) * p) * (t + (1 - t) * q) / ((1 + t) * (1 + 2 * t))) < 1e-12
def test_ml():
    m = ml.train(1500); print(m); assert m["accuracy_test"] > 0.8
    assert "classification" in m and "random_forest" in m["classification"] and "decision_tree" in m["classification"]
    assert "regression" in m and "linear_regression" in m["regression"]
    reg = m["regression"]["linear_regression"]
    assert "mae" in reg and "rmse" in reg and "r2" in reg
def test_ml_predict_all_and_evaluate():
    rng = random.Random(3); A, B = engine.scenario("same", rng)
    c = engine.counts(engine.compare(A, B))
    p = ml.predict_all(c)
    assert set(p["random_forest"]) == set(ml.KINDS)
    assert p["decision_tree"] is not None and p["linear_regression"] is not None
    assert 0 <= p["linear_regression"]["anomaly_score_pred"] <= 100
    e = ml.evaluate()
    assert "accuracy" in e["classification"]["decision_tree"]
    assert "r2" in e["regression"]["linear_regression"]
def test_api_metrics():
    a = appmod.app; a.config.update(WTF_CSRF_ENABLED=False, TESTING=True)
    with a.app_context(): appmod.db.create_all()
    c = a.test_client()
    c.post("/register", data={"email": "m@b.co", "password": "Abcdefghij12"})
    c.post("/login", data={"email": "m@b.co", "password": "Abcdefghij12"})
    r = c.get("/api/metrics")
    assert r.status_code == 200
    assert "classification" in r.get_json() and "regression" in r.get_json()

def test_export_and_health():
    a = appmod.app; a.config.update(WTF_CSRF_ENABLED=False, TESTING=True)
    with a.app_context(): appmod.db.create_all()
    c = a.test_client()
    r = c.get('/health'); assert r.status_code == 200 and r.get_json()['status'] == 'ok'
    c.post('/register', data={'email':'e@b.co','password':'Abcdefghij12'})
    c.post('/login', data={'email':'e@b.co','password':'Abcdefghij12'})
    assert c.get('/api/me').get_json()['email'] == 'e@b.co'
    s = c.post('/api/scenario', json={'kind':'same'}).get_json()
    c.post('/api/analyze', json=s)
    ex = c.get('/api/export'); assert ex.status_code == 200 and len(ex.get_json()) >= 1
def test_app_flow():
    a = appmod.app; a.config.update(WTF_CSRF_ENABLED=False, TESTING=True)
    with a.app_context(): appmod.db.create_all()
    c = a.test_client()
    assert c.get("/").status_code == 302
    c.post("/register", data={"email": "a@b.co", "password": "Abcdefghij12"}); 
    assert c.post("/login", data={"email": "a@b.co", "password": "Abcdefghij12"}).status_code == 302
    s = c.post("/api/scenario", json={"kind": "same"}).get_json()
    r = c.post("/api/analyze", json=s); assert r.status_code == 200 and r.get_json()["counts"]["identical"] == 13
    assert c.post("/api/analyze", json={"a": "FGA,zz", "b": ""}).status_code == 422
    assert c.get("/admin/audit").status_code == 403
