"""Helixia : application Flask sécurisée. Lancer : flask --app app init-db && flask --app app run"""
import os, re, json, hashlib, hmac, random, secrets, smtplib, io, click, threading, urllib.request, urllib.error
from datetime import datetime, timedelta, UTC
from urllib.parse import urlsplit
from sqlalchemy.exc import IntegrityError
from werkzeug.middleware.proxy_fix import ProxyFix

def utcnow():
    # naive UTC for DB compatibility (SQLite/Postgres) while avoiding utcnow() deprecation
    return datetime.now(UTC).replace(tzinfo=None)
from email.message import EmailMessage
from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, abort, flash, send_file
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
from flask_wtf.csrf import CSRFProtect, CSRFError
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_talisman import Talisman
from cellid import engine, ml

load_dotenv()
https = os.getenv("FORCE_HTTPS", "0") == "1"
# En production (HTTPS) on n'affiche jamais le lien de réinitialisation à l'écran.
SHOW_RESET_LINK = os.getenv("SHOW_RESET_LINK", "0" if https else "1") == "1"
_db_url = os.getenv("DATABASE_URL", "sqlite:///dev.db")
# Render fournit postgres:// ou postgresql:// ; on force le driver psycopg2 (installé).
if _db_url.startswith("postgres://"):
    _db_url = _db_url.replace("postgres://", "postgresql+psycopg2://", 1)
elif _db_url.startswith("postgresql://"):
    _db_url = _db_url.replace("postgresql://", "postgresql+psycopg2://", 1)
_secret = os.getenv("SECRET_KEY")
if https and not _secret:
    raise RuntimeError("SECRET_KEY doit être configurée en production (FORCE_HTTPS=1).")
app = Flask(__name__)
if https:
    # Derrière le proxy HTTPS de Render : request.is_secure et url_for(_external=True)
    # doivent refléter le protocole/host publics (liens de reset et de partage en https).
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
app.config.update(
    SECRET_KEY=_secret or os.urandom(32).hex(),
    SQLALCHEMY_DATABASE_URI=_db_url,
    SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_SECURE=https,
    # En HTTPS (production/PWA iOS), le navigateur peut ne pas envoyer de Referer :
    # le jeton CSRF signé + lié à la session suffit, sans dépendre du Referer.
    WTF_CSRF_SSL_STRICT=False,
    WTF_CSRF_TIME_LIMIT=None,  # le jeton reste valide toute la durée de la session
    SESSION_REFRESH_EACH_REQUEST=True,
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8), MAX_CONTENT_LENGTH=6 * 1024 * 1024)
db = SQLAlchemy(app); bcrypt = Bcrypt(app); csrf = CSRFProtect(app)
_DUMMY_HASH = bcrypt.generate_password_hash("DummyPass1234").decode()

def ensure_schema():
    # create missing tables first (safe on SQLite and Postgres)
    db.create_all()
    # lightweight column migrations (SQLite + Postgres)
    try:
        eng = db.engine.name
        if eng == "sqlite":
            cols = [r[1] for r in db.session.execute(db.text("PRAGMA table_info(users)")).fetchall()]
            for col, ddl in (('is_active', 'BOOLEAN NOT NULL DEFAULT 1'), ('pw_version', 'INTEGER NOT NULL DEFAULT 0'),
                             ('first_name', 'VARCHAR(80)'), ('last_name', 'VARCHAR(80)'), ('age', 'INTEGER'),
                             ('gender', 'VARCHAR(20)'), ('city', 'VARCHAR(100)'), ('quarter', 'VARCHAR(100)'),
                             ('address', 'VARCHAR(200)'), ('phone', 'VARCHAR(30) UNIQUE'), ('country', 'VARCHAR(80)'),
                             ('code', 'VARCHAR(20) UNIQUE'), ('recovery_hash', 'VARCHAR(64)')):
                if cols and col not in cols:
                    db.session.execute(db.text(f"ALTER TABLE users ADD COLUMN {col} {ddl}"))
                    db.session.commit()
            # Matricule HLX-… pour les comptes existants (identifiant sans e-mail)
            db.session.execute(db.text("UPDATE users SET code = 'HLX-' || printf('%06d', id) WHERE code IS NULL"))
            db.session.commit()
            acols = [r[1] for r in db.session.execute(db.text("PRAGMA table_info(analyses)")).fetchall()]
            for col, ddl in (('rows_json', 'TEXT'), ('partial', 'INTEGER')):
                if acols and col not in acols:
                    db.session.execute(db.text(f"ALTER TABLE analyses ADD COLUMN {col} {ddl}"))
                    db.session.commit()
            ucols = [r[1] for r in db.session.execute(db.text("PRAGMA table_info(audit_log)")).fetchall()]
            if ucols and 'actor_id' not in ucols:
                db.session.execute(db.text("ALTER TABLE audit_log ADD COLUMN actor_id INTEGER"))
                db.session.commit()
        else:
            db.session.execute(db.text("ALTER TABLE users ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE"))
            db.session.execute(db.text("ALTER TABLE users ADD COLUMN IF NOT EXISTS pw_version INTEGER NOT NULL DEFAULT 0"))
            for col, ddl in (('first_name', 'VARCHAR(80)'), ('last_name', 'VARCHAR(80)'), ('age', 'INTEGER'),
                             ('gender', 'VARCHAR(20)'), ('city', 'VARCHAR(100)'), ('quarter', 'VARCHAR(100)'),
                             ('address', 'VARCHAR(200)'), ('phone', 'VARCHAR(30) UNIQUE'), ('country', 'VARCHAR(80)'),
                             ('code', 'VARCHAR(20) UNIQUE'), ('recovery_hash', 'VARCHAR(64)')):
                db.session.execute(db.text(f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {col} {ddl}"))
            db.session.execute(db.text("UPDATE users SET code = 'HLX-' || lpad(id::text, 6, '0') WHERE code IS NULL"))
            db.session.execute(db.text("ALTER TABLE analyses ADD COLUMN IF NOT EXISTS rows_json TEXT"))
            db.session.execute(db.text("ALTER TABLE analyses ADD COLUMN IF NOT EXISTS partial INTEGER"))
            db.session.execute(db.text("ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS actor_id INTEGER"))
            db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Échec de la migration de schéma")
    backfill_identity()

def backfill_identity():
    """Nom/prénom par défaut pour les comptes créés avant l'identité complète."""
    try:
        changed = False
        for row in User.query.filter(db.or_(User.first_name.is_(None), User.last_name.is_(None))).all():
            parts = [p for p in re.split(r"[._\-@]+", row.email or "") if p]
            if not row.first_name:
                row.first_name = (parts[0].capitalize()[:80] if parts else "Utilisateur")
            if not row.last_name:
                row.last_name = (parts[1].capitalize()[:80] if len(parts) > 1 else "Helixia")
            changed = True
        if changed:
            db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Échec du remplissage de l'identité")


def bootstrap_admin():
    """Sur plan gratuit Render (pas de Shell), promeut le compte ADMIN_EMAIL en admin au démarrage."""
    email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    if not email:
        return
    u = User.query.filter_by(email=email).first()
    if not u:
        app.logger.warning("ADMIN_EMAIL=%s : compte introuvable. Inscris-toi d'abord avec cet e-mail puis redéploie.", email)
        return
    if not u.is_active:
        app.logger.warning("ADMIN_EMAIL=%s est désactivé : rôle non modifié, compte non réactivé.", email)
    elif u.role != "admin":
        u.role = "admin"
        db.session.commit()
        app.logger.info("Compte administrateur activé : %s", email)

_schema_ready = False

@app.after_request
def _private_no_store(resp):
    """Empêche le navigateur de réafficher l'identité d'un compte précédent."""
    if not request.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return resp

@app.before_request
def _ensure_schema_once():
    global _schema_ready
    if _schema_ready:
        return
    ensure_schema()
    bootstrap_admin()
    _schema_ready = True

def _client_ip():
    if https:
        xff = request.headers.get("X-Forwarded-For", "")
        if xff:
            return xff.split(",")[0].strip()
    return get_remote_address()

limiter = Limiter(_client_ip, app=app, default_limits=["200 per hour"], storage_uri="memory://")
if "static" in app.view_functions:
    limiter.exempt(app.view_functions["static"])
Talisman(app, force_https=https, session_cookie_secure=https, session_cookie_samesite="Strict",
         content_security_policy={
             "default-src": "'self'", "style-src": "'self' 'unsafe-inline'", "script-src": "'self'",
             "img-src": "'self' data:", "manifest-src": "'self'", "connect-src": "'self'",
             "object-src": "'none'", "base-uri": "'self'", "form-action": "'self'",
         }, content_security_policy_nonce_in=["script-src"], frame_options="DENY", referrer_policy="strict-origin-when-cross-origin")

class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    # Identité de la personne (l'e-mail n'est plus requis ni affiché ; conservé pour compatibilité)
    first_name = db.Column(db.String(80))
    last_name = db.Column(db.String(80))
    age = db.Column(db.Integer)
    gender = db.Column(db.String(20))
    city = db.Column(db.String(100))
    quarter = db.Column(db.String(100))
    address = db.Column(db.String(200))
    country = db.Column(db.String(80))
    phone = db.Column(db.String(30), unique=True)
    code = db.Column(db.String(20), unique=True)
    email = db.Column(db.String(190), unique=True, nullable=False)
    pw_hash = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="analyste")
    failed_attempts = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    pw_version = db.Column(db.Integer, nullable=False, default=0)
    recovery_hash = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, default=utcnow)


class Biometric(db.Model):
    """Gabarit biométrique OpenCV (descripteur numérique uniquement, jamais l'image)."""
    __tablename__ = "biometrics"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind = db.Column(db.String(20), nullable=False)  # face | fingerprint
    descriptor = db.Column(db.Text, nullable=False)
    meta_json = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=utcnow)
    __table_args__ = (db.UniqueConstraint("user_id", "kind", name="uq_biometric_user_kind"),)

class Analysis(db.Model):
    __tablename__ = "analyses"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    hash_a = db.Column(db.String(64)); hash_b = db.Column(db.String(64))
    verdict = db.Column(db.String(120)); identical = db.Column(db.Integer); discordant = db.Column(db.Integer)
    missing = db.Column(db.Integer); partial = db.Column(db.Integer)
    log10_lr = db.Column(db.Float); p_value = db.Column(db.Float)
    anomaly = db.Column(db.Integer); ml_json = db.Column(db.Text); rows_json = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=utcnow)

class PasswordReset(db.Model):
    __tablename__ = "password_resets"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash = db.Column(db.String(64), unique=True, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=utcnow)

class Audit(db.Model):
    __tablename__ = "audit_log"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    actor_id = db.Column(db.Integer)  # immuable : préserve la chaîne après détachement du compte
    action = db.Column(db.String(190), nullable=False)
    prev_hash = db.Column(db.String(64), nullable=False); hash = db.Column(db.String(64), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)

class ReportShare(db.Model):
    __tablename__ = "report_shares"
    id = db.Column(db.Integer, primary_key=True)
    analysis_id = db.Column(db.Integer, db.ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash = db.Column(db.String(64), unique=True, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)


def _h(prev, uid, action, ts): return hashlib.sha256(f"{prev}|{uid}|{action}|{ts}".encode()).hexdigest()

_AUDIT_LOCK = threading.Lock()

def log(action, uid=None):
    """Écriture sérialisée de la chaîne d'audit (4 threads gunicorn)."""
    with _AUDIT_LOCK:
        last = Audit.query.order_by(Audit.id.desc()).first()
        prev = last.hash if last else "0" * 64; ts = utcnow().replace(microsecond=0)
        act = action[:190]
        db.session.add(Audit(user_id=uid, actor_id=uid, action=act, prev_hash=prev,
                             hash=_h(prev, uid, act, ts.isoformat()), created_at=ts))
        db.session.commit()

def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    u = db.session.get(User, uid)
    if not u or not u.is_active:
        session.clear()
        return None
    # Compat sessions pré-pwv : accepter une session existante sans pwv quand pw_version==0.
    pwv = session.get("pwv")
    if pwv is not None and pwv != u.pw_version:
        session.clear(); return None
    if pwv is None:
        session["pwv"] = u.pw_version
    return u

def login_required(f):
    from functools import wraps
    @wraps(f)
    def w(*a, **k):
        u = current_user()
        if not u: return redirect(url_for("login"))
        if not u.is_active:
            session.clear(); flash("Compte désactivé."); return redirect(url_for("login"))
        return f(*a, **k)
    return w

def admin_required():
    u = current_user()
    if not u: abort(401)
    if not u.is_active: abort(403)
    if u.role != "admin": abort(403)
    return u

def strong(pw): return len(pw) >= 12 and re.search(r"[a-z]", pw) and re.search(r"[A-Z]", pw) and re.search(r"\d", pw)

EMAIL_RE = re.compile(r"[^@\s]{1,64}@[^@\s]{1,120}\.[a-z]{2,}")
GENDERS = ("", "Femme", "Homme", "Autre")
BIOMETRIC_KINDS = ("face", "fingerprint")


def norm_phone(s):
    """Normalise un numéro de téléphone : chiffres + '+' initial."""
    s = (s or "").strip()
    plus = s.startswith("+")
    d = re.sub(r"\D", "", s)
    if plus:
        d = "+" + d
    return d[:30]


def valid_phone(s):
    d = re.sub(r"\D", "", s or "")
    return 8 <= len(d) <= 15

_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

def new_recovery_code():
    """Code de récupération hors-ligne (jamais stocké en clair)."""
    return "HLX-" + "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(4)) + "-" + "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(4))

def recovery_hash(code):
    return hashlib.sha256((code or "").strip().upper().encode()).hexdigest()


def display_name(u):
    full = f"{(u.first_name or '').strip()} {(u.last_name or '').strip()}".strip()
    return full or (u.code or u.email or "Utilisateur")


def identity_dict(u):
    return {"code": u.code, "first_name": u.first_name or "", "last_name": u.last_name or "",
            "full_name": display_name(u), "age": u.age, "gender": u.gender or "",
            "city": u.city or "", "quarter": u.quarter or "", "address": u.address or "",
            "country": u.country or "", "phone": u.phone or "",
            "email": "" if (u.email or "").endswith("@helixia.local") else (u.email or ""),
            "role": u.role}


def find_user(identifier):
    """Connexion par téléphone, matricule HLX-… ou e-mail (compatibilité)."""
    ident = (identifier or "").strip().lower()
    if not ident:
        return None
    ph = norm_phone(ident)
    u = User.query.filter_by(phone=ph).first() if ph else None
    if u:
        return u
    return User.query.filter(db.or_(db.func.lower(User.code) == ident,
                                    db.func.lower(User.email) == ident)).first()


def alloc_code():
    for _ in range(10):
        code = "HLX-" + secrets.token_hex(3).upper()
        if not User.query.filter_by(code=code).first():
            return code
    raise RuntimeError("Impossible d'allouer un identifiant unique.")


def form_int(name, lo, hi):
    raw = (request.form.get(name) or "").strip()
    if not raw:
        return None
    try:
        v = int(raw)
    except ValueError:
        raise ValueError("Âge invalide.")
    if not lo <= v <= hi:
        raise ValueError(f"Âge invalide ({lo}–{hi}).")
    return v

def _mail_api(to, subject, body):
    """Relais HTTPS (Render bloque parfois le SMTP sortant) : Resend ou Brevo."""
    url = os.getenv("MAIL_API_URL", "").strip()
    key = os.getenv("MAIL_API_KEY", "").strip()
    if not url or not key:
        return False
    sender = os.getenv("SMTP_FROM") or os.getenv("MAIL_FROM") or ""
    provider = os.getenv("MAIL_API_PROVIDER", "").strip().lower()
    if not provider:
        provider = "brevo" if "brevo" in url else "resend"
    if provider == "brevo":
        payload = {"sender": {"email": sender} if sender else {}, "to": [{"email": to}],
                   "subject": subject, "textContent": body}
    else:  # Resend / API compatible
        payload = {"from": sender, "to": [to], "subject": subject, "text": body}
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return 200 <= r.status < 300
    except Exception as e:
        app.logger.warning("Relais mail HTTPS indisponible : %s", e)
        return False

def send_mail(to, subject, body):
    """Envoi par relais HTTPS ou SMTP. Sans configuration, renvoie False."""
    if os.getenv("MAIL_API_URL") and _mail_api(to, subject, body):
        return True
    host = os.getenv("SMTP_HOST")
    if not host:
        return False
    port = int(os.getenv("SMTP_PORT", "587"))
    user, pwd = os.getenv("SMTP_USER", ""), os.getenv("SMTP_PASS", "")
    sender = os.getenv("SMTP_FROM") or user or "no-reply@helixia.local"
    msg = EmailMessage()
    msg["Subject"] = subject; msg["From"] = sender; msg["To"] = to
    msg.set_content(body)
    try:
        if os.getenv("SMTP_SSL", "0") == "1":
            with smtplib.SMTP_SSL(host, port, timeout=10) as s:
                if user: s.login(user, pwd)
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=10) as s:
                s.starttls()
                if user: s.login(user, pwd)
                s.send_message(msg)
        return True
    except Exception as e:
        app.logger.warning("SMTP indisponible : %s", e)
        return False

@app.route("/")
@login_required
def home(): return render_template("dashboard.html", user=current_user())

@app.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def register():
    if request.method == "POST":
        first = (request.form.get("first_name") or "").strip()[:80]
        last = (request.form.get("last_name") or "").strip()[:80]
        raw_phone = (request.form.get("phone") or "").strip()
        phone = norm_phone(raw_phone)
        email = (request.form.get("email") or "").strip().lower()
        pw = request.form.get("password", "")
        code = alloc_code()
        legacy = not valid_phone(phone)
        if legacy and not email:
            flash("Téléphone ou e-mail requis.")
            return render_template("auth.html", mode="register")
        if not first or not last:
            if legacy and email:  # compatibilité avec les anciens comptes / tests par e-mail
                parts = [p for p in re.split(r"[._\-@]+", email) if p]
                first = first or (parts[0].capitalize()[:80] if parts else "Utilisateur")
                last = last or (parts[1].capitalize()[:80] if len(parts) > 1 else "Helixia")
            else:
                flash("Nom et prénom obligatoires.")
                return render_template("auth.html", mode="register")
        try:
            age = form_int("age", 0, 120)
        except ValueError as e:
            flash(str(e)); return render_template("auth.html", mode="register")
        gender = request.form.get("gender", "") if request.form.get("gender", "") in GENDERS else ""
        city = (request.form.get("city") or "").strip()[:100]
        quarter = (request.form.get("quarter") or "").strip()[:100]
        address = (request.form.get("address") or "").strip()[:200]
        country = (request.form.get("country") or "").strip()[:80]
        if email and (len(email) > 190 or not EMAIL_RE.fullmatch(email)):
            flash("E-mail invalide (facultatif).")
        elif email and User.query.filter_by(email=email).first():
            flash("Cet e-mail est déjà utilisé.")
        elif not legacy and User.query.filter_by(phone=phone).first():
            flash("Ce numéro de téléphone est déjà utilisé.")
        elif not strong(pw):
            flash("Mot de passe : 12 caractères min., majuscule, minuscule et chiffre.")
        else:
            if not email:
                email = f"{code.lower()}@helixia.local"  # interne, jamais affiché
            if legacy:
                phone = "+000" + re.sub(r"\D", "", code)
            rec = new_recovery_code()
            u = User(email=email, phone=phone, code=code, recovery_hash=recovery_hash(rec),
                     first_name=first, last_name=last, age=age, gender=gender,
                     city=city, quarter=quarter, address=address, country=country,
                     pw_hash=bcrypt.generate_password_hash(pw).decode())
            db.session.add(u)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback(); flash("Inscription impossible avec ces informations.")
            else:
                log(f"inscription {display_name(u)} ({code})", u.id)
                flash(f"Compte créé. Identifiant {code}. Code de récupération : {rec} (à conserver).", "ok")
                return redirect(url_for("login"))
    return render_template("auth.html", mode="register")

@app.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    if request.method == "POST":
        ident = request.form.get("identifier") or request.form.get("email") or ""
        pw = request.form.get("password", "")
        u = find_user(ident); now = utcnow()
        if u and not u.is_active:
            log("connexion refusée (compte désactivé)", u.id); flash("Compte désactivé.")
        elif u and u.locked_until and u.locked_until > now: flash("Compte temporairement verrouillé.")
        elif u and bcrypt.check_password_hash(u.pw_hash, pw):
            u.failed_attempts = 0; db.session.commit(); session.clear(); session.permanent = True
            session["uid"] = u.id; session["pwv"] = u.pw_version
            nxt = _safe_next(request.form.get("next") or request.args.get("next"))
            log("connexion", u.id); return redirect(nxt)
        else:
            if u:
                u.failed_attempts += 1
                if u.failed_attempts >= 5: u.locked_until = now + timedelta(minutes=15); u.failed_attempts = 0
                db.session.commit()
            log("échec de connexion", u.id if u else None); flash("Identifiants incorrects.")
    return render_template("auth.html", mode="login")

@app.post("/logout")
def logout():
    u = current_user()
    if u: log("déconnexion", u.id)
    session.clear(); return redirect(url_for("login"))

@app.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def forgot_password():
    if request.method == "POST":
        ident = request.form.get("identifier") or request.form.get("email") or ""
        u = find_user(ident)
        code = (request.form.get("recovery_code") or "").strip()
        if code:
            # Réinitialisation immédiate par code de récupération (sans dépendre de la messagerie).
            if u and u.recovery_hash and hmac.compare_digest(u.recovery_hash, recovery_hash(code)):
                token = secrets.token_urlsafe(32)
                rec = PasswordReset(user_id=u.id, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                                    expires_at=utcnow() + timedelta(minutes=30))
                db.session.add(rec); db.session.commit()
                log("code de récupération validé", u.id)
                return redirect(url_for("reset_password", token=token))
            bcrypt.check_password_hash(_DUMMY_HASH, "dummy")
            log("code de récupération invalide", u.id if u else None)
            flash("Identifiant ou code de récupération incorrect.", "err")
            return redirect(url_for("forgot_password"))
        email = u.email if u else ""
        if u and email.endswith("@helixia.local"):
            log("réinitialisation sans e-mail (code de récupération ou admin requis)", u.id)
            flash("Aucun e-mail associé : utilise ton code de récupération ou demande la réinitialisation à un administrateur.", "err")
        elif u:
            token = secrets.token_urlsafe(32)
            rec = PasswordReset(user_id=u.id, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                                expires_at=utcnow() + timedelta(minutes=30))
            db.session.add(rec); db.session.commit()
            link = url_for("reset_password", token=token, _external=True)
            body = f"Bonjour {display_name(u)},\n\nRéinitialisez votre mot de passe Helixia avec ce lien :\n{link}\n\nCe lien expire dans 30 minutes. Si vous n'êtes pas à l'origine de cette demande, ignorez cet e-mail."
            if send_mail(email, "Helixia — Réinitialisation du mot de passe", body):
                flash("Si le compte existe, un lien de réinitialisation a été envoyé par e-mail.", "ok")
            elif SHOW_RESET_LINK:
                app.logger.warning("[DEMO] Lien de réinitialisation pour %s : %s", email, link)
                flash(f"Mode démonstration (aucun e-mail configuré) — lien valable 30 min : {link}", "ok")
            else:
                app.logger.warning("Réinitialisation demandée pour %s mais messagerie non configurée (code de récupération).", email)
                flash("Messagerie non configurée : utilise ton code de récupération ci-dessus ou contacte un administrateur.", "err")
        else:
            bcrypt.check_password_hash(_DUMMY_HASH, "dummy")  # temps de réponse comparable
            flash("Si le compte existe, un lien de réinitialisation a été envoyé par e-mail.", "ok")
        log("demande de réinitialisation")
        return redirect(url_for("forgot_password"))
    return render_template("forgot.html", has_mail=bool(os.getenv("MAIL_API_URL") or os.getenv("SMTP_HOST")))

@app.route("/reset-password/<token>", methods=["GET", "POST"])
@limiter.limit("20 per hour", methods=["POST"])
def reset_password(token):
    h = hashlib.sha256(token.encode()).hexdigest()
    rec = PasswordReset.query.filter_by(token_hash=h, used_at=None).first()
    if not rec or rec.expires_at < utcnow():
        flash("Lien invalide ou expiré. Demandez-en un nouveau.")
        return redirect(url_for("forgot_password"))
    if request.method == "POST":
        pw = request.form.get("password", "")
        if not strong(pw):
            flash("Mot de passe : 12 caractères min., majuscule, minuscule et chiffre.")
        elif pw != request.form.get("confirm_password", ""):
            flash("Les deux mots de passe ne correspondent pas.")
        else:
            u = db.session.get(User, rec.user_id)
            u.pw_hash = bcrypt.generate_password_hash(pw).decode(); u.pw_version += 1
            u.recovery_hash = None  # code de récupération à usage unique
            u.failed_attempts = 0; u.locked_until = None; rec.used_at = utcnow()
            for other in PasswordReset.query.filter_by(user_id=u.id, used_at=None):
                other.used_at = rec.used_at
            db.session.commit(); log("mot de passe réinitialisé par lien", u.id)
            flash("Mot de passe mis à jour. Connecte-toi avec le nouveau.", "ok")
            return redirect(url_for("login"))
    return render_template("reset.html", token=token)

@app.route("/account", methods=["GET", "POST"])
@login_required
def account():
    u = current_user()
    if request.method == "POST" and request.form.get("action") == "recovery":
        cur = request.form.get("current_password", "")
        if not bcrypt.check_password_hash(u.pw_hash, cur):
            flash("Mot de passe actuel incorrect.", "err")
        else:
            rec = new_recovery_code()
            u.recovery_hash = recovery_hash(rec)
            for other in PasswordReset.query.filter_by(user_id=u.id, used_at=None):
                other.used_at = utcnow()
            db.session.commit()
            log("code de récupération régénéré", u.id)
            flash(f"Nouveau code de récupération : {rec} (à conserver, l'ancien n'est plus valide).", "ok")
        return redirect(url_for("account"))
    if request.method == "POST":
        cur = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        conf = request.form.get("confirm_password", "")
        email = (request.form.get("email") or "").strip().lower()
        phone = norm_phone(request.form.get("phone"))
        legacy = not any(k in request.form for k in ("phone", "first_name", "last_name"))
        first = (u.first_name or "") if legacy else (request.form.get("first_name") or "").strip()[:80]
        last = (u.last_name or "") if legacy else (request.form.get("last_name") or "").strip()[:80]
        if legacy:
            phone = u.phone or phone
            gender = u.gender or ""
        else:
            gender = request.form.get("gender", "")
        try:
            age = form_int("age", 0, 120)
            err = None
        except ValueError as e:
            age, err = None, str(e)
        if not bcrypt.check_password_hash(u.pw_hash, cur): flash("Mot de passe actuel incorrect.")
        elif err: flash(err)
        elif not first or not last: flash("Nom et prénom obligatoires.")
        elif not valid_phone(phone) and not (legacy and (u.phone or "").startswith("+000")) and not (not phone and u.email):
            flash("Téléphone invalide (8 à 15 chiffres).")
        elif phone != u.phone and User.query.filter_by(phone=phone).first(): flash("Ce numéro de téléphone est déjà utilisé.")
        elif email and (len(email) > 190 or not EMAIL_RE.fullmatch(email)): flash("E-mail invalide (facultatif).")
        elif email and email != u.email and User.query.filter_by(email=email).first(): flash("Cet e-mail est déjà utilisé.")
        elif new and not strong(new): flash("Nouveau mot de passe : 12 caractères min., majuscule, minuscule et chiffre.")
        elif new and new != conf: flash("Les deux nouveaux mots de passe ne correspondent pas.")
        else:
            u.first_name, u.last_name, u.age = first, last, age
            u.gender = gender if gender in GENDERS else ""
            u.city = (request.form.get("city") or "").strip()[:100]
            u.quarter = (request.form.get("quarter") or "").strip()[:100]
            u.address = (request.form.get("address") or "").strip()[:200]
            u.country = (request.form.get("country") or "").strip()[:80]
            u.phone = phone
            if email:
                u.email = email
            if new: u.pw_hash = bcrypt.generate_password_hash(new).decode(); u.pw_version += 1
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback(); flash("Ces informations sont déjà utilisées.")
            else:
                log(f"compte mis à jour ({display_name(u)})", u.id)
                flash("Compte mis à jour.", "ok"); return redirect(url_for("account"))
    n = Analysis.query.filter_by(user_id=u.id).count()
    return render_template("account.html", user=u, n=n, has_recovery=bool(u.recovery_hash))

def _purge_user_analyses(uid):
    """Supprime partages puis analyses dans l'ordre des clés étrangères."""
    owned = db.select(Analysis.id).where(Analysis.user_id == uid)
    ReportShare.query.filter(db.or_(ReportShare.user_id == uid, ReportShare.analysis_id.in_(owned))).delete(synchronize_session=False)
    n = Analysis.query.filter_by(user_id=uid).delete(synchronize_session=False)
    return n

@app.post("/account/delete-analyses")
@login_required
def delete_my_analyses():
    u = current_user()
    if not bcrypt.check_password_hash(u.pw_hash, request.form.get("current_password", "")):
        flash("Mot de passe actuel incorrect."); return redirect(url_for("account"))
    n = _purge_user_analyses(u.id); db.session.commit()
    log(f"suppression historique ({n} analyse(s))", u.id)
    flash(f"{n} analyse(s) supprimée(s).", "ok"); return redirect(url_for("account"))

@app.post("/account/delete")
@login_required
def delete_my_account():
    u = current_user()
    if not bcrypt.check_password_hash(u.pw_hash, request.form.get("current_password", "")):
        flash("Mot de passe actuel incorrect."); return redirect(url_for("account"))
    if u.role == "admin" and User.query.filter_by(role="admin", is_active=True).count() <= 1:
        flash("Impossible de supprimer le dernier compte administrateur actif."); return redirect(url_for("account"))
    uid = u.id
    # Journaliser AVANT la suppression (FK valide), puis détacher user_id tout en
    # conservant actor_id : la chaîne d'audit reste valide sans identifiant personnel.
    log("compte supprimé", uid)
    _purge_user_analyses(uid)
    PasswordReset.query.filter_by(user_id=uid).delete(synchronize_session=False)
    Audit.query.filter_by(user_id=uid).update({"user_id": None}, synchronize_session=False)
    db.session.delete(u); db.session.commit()
    session.clear(); flash("Votre compte a été supprimé.", "ok"); return redirect(url_for("register"))

@app.post("/api/analyze")
@limiter.limit("30 per hour")
def api_analyze():
    u = current_user()
    if not u: abort(401)
    d = request.get_json(silent=True)
    if not isinstance(d, dict): abort(400)
    ta, tb = d.get("a", ""), d.get("b", "")
    if not isinstance(ta, str) or not isinstance(tb, str): abort(400)
    A, ea = engine.parse_profile(ta); B, eb = engine.parse_profile(tb)
    if ea or eb: return jsonify(errors=[f"A — {e}" for e in ea] + [f"B — {e}" for e in eb]), 422
    r = engine.analyze(engine.compare(A, B), random.Random()); ml_res = ml.predict(r["counts"]); ml_models = ml.predict_all(r["counts"])
    ha, hb = (hashlib.sha256(t.encode()).hexdigest() for t in (ta, tb))
    c = r["counts"]
    rec = Analysis(user_id=u.id, hash_a=ha, hash_b=hb, verdict=r["verdict"], identical=c["identical"], discordant=c["discordant"],
                   missing=c["missing"], partial=c["partial"], log10_lr=r["log10_lr"], p_value=r["p_value"], anomaly=r["anomaly"],
                   ml_json=json.dumps(ml_res), rows_json=json.dumps(r["rows"]))
    db.session.add(rec); db.session.commit(); log(f"analyse {ha[:8]}/{hb[:8]}", u.id)
    from cellid.report import fingerprint as report_fingerprint
    return jsonify(id=rec.id, verdict=r["verdict"], counts=c, log10_lr=round(r["log10_lr"], 2), p_value=r["p_value"], anomaly=r["anomaly"],
                   ml=ml_res, ml_models=ml_models, hash_a=ha[:16], hash_b=hb[:16],
                   fingerprint=report_fingerprint(rec), rows=r["rows"])

def _analysis_summary(a):
    return {"id": a.id, "date": a.created_at.strftime("%d/%m/%Y %H:%M") if a.created_at else "",
            "verdict": a.verdict, "lr": round(a.log10_lr or 0.0, 1),
            "identical": a.identical or 0, "discordant": a.discordant or 0,
            "missing": a.missing or 0, "anomaly": a.anomaly or 0, "p_value": a.p_value}

@app.get("/api/history")
def api_history():
    u = current_user()
    if not u: abort(401)
    q = Analysis.query.filter_by(user_id=u.id)
    verdict = (request.args.get('verdict') or '').strip().lower()
    needle = (request.args.get('q') or '').strip().lower()
    if verdict == 'concordant':
        q = q.filter(db.or_(Analysis.verdict.ilike('%Concordance forte%'), Analysis.verdict.ilike('%Concordance compatible%')))
    elif verdict == 'mosaic':
        q = q.filter(db.or_(Analysis.verdict.ilike('%Non concluant%'), Analysis.verdict.ilike('%Concordance compatible, à confirmer%')))
    elif verdict == 'different':
        q = q.filter(Analysis.verdict.ilike('%Exclusion probable%'))
    if needle:
        like = f"%{needle}%"
        q = q.filter(db.or_(Analysis.verdict.ilike(like), Analysis.hash_a.ilike(like), Analysis.hash_b.ilike(like)))
    try:
        page = max(1, int(request.args.get('page', 1)))
        per_page = min(50, max(5, int(request.args.get('per_page', 10))))
    except ValueError:
        page, per_page = 1, 10
    total = q.count()
    items = q.order_by(Analysis.id.desc()).offset((page - 1) * per_page).limit(per_page).all()
    return jsonify(items=[_analysis_summary(a) for a in items], total=total, page=page, per_page=per_page,
                   pages=max(1, (total + per_page - 1) // per_page))

@app.get("/api/analysis/<int:aid>")
@login_required
def api_analysis_detail(aid):
    u = current_user()
    a = Analysis.query.filter_by(id=aid, user_id=u.id).first() or abort(404)
    rows = []
    if a.rows_json:
        try: rows = json.loads(a.rows_json)
        except Exception: rows = []
    ml_data = {}
    if a.ml_json:
        try: ml_data = json.loads(a.ml_json)
        except Exception: ml_data = {}
    partial = a.partial
    if partial is None:
        partial = sum(1 for r in rows if r.get("status") == "partial")
    from cellid.report import fingerprint as report_fingerprint
    return jsonify(id=a.id, date=a.created_at.strftime("%d/%m/%Y %H:%M") if a.created_at else "",
                   verdict=a.verdict,
                   counts={"identical":a.identical or 0, "discordant":a.discordant or 0,
                           "missing":a.missing or 0, "partial":partial},
                   log10_lr=round(a.log10_lr or 0.0, 2), p_value=a.p_value, anomaly=a.anomaly or 0,
                   hash_a=a.hash_a, hash_b=a.hash_b, fingerprint=report_fingerprint(a),
                   ml=ml_data, rows=rows)


@app.delete("/api/analysis/<int:aid>")
@login_required
def api_analysis_delete(aid):
    u = current_user()
    a = Analysis.query.filter_by(id=aid, user_id=u.id).first() or abort(404)
    ReportShare.query.filter_by(analysis_id=a.id, user_id=u.id).delete()
    db.session.delete(a); db.session.commit(); log(f"suppression analyse {aid}", u.id)
    return jsonify(ok=True)


@app.post("/api/report/<int:aid>/share")
@login_required
def api_report_share(aid):
    u = current_user()
    a = Analysis.query.filter_by(id=aid, user_id=u.id).first() or abort(404)
    token = secrets.token_urlsafe(24)
    rec = ReportShare(analysis_id=a.id, user_id=u.id,
                      token_hash=hashlib.sha256(token.encode()).hexdigest(),
                      expires_at=utcnow() + timedelta(days=7))
    db.session.add(rec); db.session.commit(); log(f"partage rapport {aid}", u.id)
    link = url_for('shared_report', token=token, _external=True) + '?inline=1'
    from cellid.vision import qr_png
    from cellid.report import fingerprint as report_fingerprint
    import base64
    return jsonify(url=link, expires_in_days=7,
                   qr='data:image/png;base64,' + base64.b64encode(qr_png(link)).decode(),
                   fingerprint=report_fingerprint(a))


@app.get("/share/report/<token>")
def shared_report(token):
    h = hashlib.sha256(token.encode()).hexdigest()
    rec = ReportShare.query.filter_by(token_hash=h).first()
    if not rec or rec.expires_at < utcnow():
        return render_template('error.html', code=404, title="Lien expiré", message="Ce lien de partage est invalide ou expiré."), 404
    a = db.session.get(Analysis, rec.analysis_id) or abort(404)
    owner = db.session.get(User, rec.user_id)
    from cellid.report import build_report
    buf = build_report(a, display_name(owner) if owner else 'utilisateur')
    return send_file(buf, mimetype="application/pdf",
                     as_attachment=request.args.get('inline') != '1',
                     download_name=f"helixia-rapport-{a.id}.pdf")


@app.post("/api/scenario")
def api_scenario():
    if not current_user(): abort(401)
    d = request.get_json(silent=True)
    kind = d.get("kind") if isinstance(d, dict) else None
    if kind not in ml.KINDS + ["relative"]: abort(400)
    A, B = engine.scenario(kind, random.Random()); return jsonify(a=engine.to_text(A), b=engine.to_text(B))


@app.post("/api/vision/qr")
@login_required
@limiter.limit("60 per hour")
def api_vision_qr():
    d = request.get_json(silent=True)
    text = (d.get("text") if isinstance(d, dict) else "") or ""
    text = str(text).strip()
    if not text:
        return jsonify(error="Texte manquant."), 400
    try:
        from cellid.vision import qr_png
        png = qr_png(text)
    except Exception as e:
        return jsonify(error=str(e)), 400
    return send_file(io.BytesIO(png), mimetype="image/png", download_name="helixia-qr.png")


@app.post("/api/vision/qr-read")
@login_required
@limiter.limit("60 per hour")
def api_vision_qr_read():
    f = request.files.get("image")
    if not f or not f.filename:
        return jsonify(error="Image manquante."), 400
    data = f.read()
    if len(data) > 5 * 1024 * 1024:
        return jsonify(error="Image trop volumineuse (5 Mo max)."), 413
    try:
        from cellid.vision import decode_qr_image
        text = decode_qr_image(data)
        A, err = engine.parse_profile(text)
        if err:
            return jsonify(text=text, loci=len(A), errors=err, ok=False)
        return jsonify(text=engine.to_text(A), loci=len(A), ok=True)
    except Exception as e:
        return jsonify(error=str(e)), 422


@app.get("/api/analysis/<int:aid>/card.png")
@login_required
def api_analysis_card(aid):
    u = current_user()
    a = Analysis.query.filter_by(id=aid, user_id=u.id).first() or abort(404)
    rows = json.loads(a.rows_json) if a.rows_json else []
    partial = a.partial if a.partial is not None else sum(1 for r in rows if r.get("status") == "partial")
    payload = {"id": a.id, "date": a.created_at.strftime("%d/%m/%Y %H:%M") if a.created_at else "",
               "verdict": a.verdict, "log10_lr": round(a.log10_lr or 0.0, 2), "p_value": a.p_value,
               "anomaly": a.anomaly or 0,
               "counts": {"identical": a.identical or 0, "discordant": a.discordant or 0,
                          "missing": a.missing or 0, "partial": partial},
               "rows": rows}
    from cellid.vision import analysis_card_png
    png = analysis_card_png(payload, display_name(u))
    return send_file(io.BytesIO(png), mimetype="image/png", download_name=f"helixia-carte-{a.id}.png")


def _biometric_image():
    f = request.files.get("image")
    data = f.read(5 * 1024 * 1024 + 1) if f and f.filename else b""
    if not data:
        raw = (request.form.get("image") or "").strip()
        if raw.startswith("data:image/"):
            import base64
            try: data = base64.b64decode(raw.split(",", 1)[1], validate=True)
            except Exception: abort(400)
    if not data: abort(400)
    if len(data) > 5 * 1024 * 1024: abort(413)
    return data


def _biometric_kind():
    kind = (request.form.get("kind") or request.args.get("kind") or "").strip().lower()
    if kind not in BIOMETRIC_KINDS: abort(400)
    return kind


@app.get("/api/biometrics")
@login_required
def api_biometrics_status():
    u = current_user()
    rows = Biometric.query.filter_by(user_id=u.id).all()
    return jsonify(enrolled={k: (r is not None) for k, r in
                              [(k, next((x for x in rows if x.kind == k), None)) for k in BIOMETRIC_KINDS]},
                   kinds=list(BIOMETRIC_KINDS),
                   updated={r.kind: r.created_at.strftime("%d/%m/%Y %H:%M") if r.created_at else "" for r in rows})


@app.get("/api/biometrics/performance")
@login_required
def api_biometrics_performance():
    from cellid import biometrics
    return jsonify(kinds=biometrics.performance(), thresholds=biometrics.THRESHOLDS)


@app.post("/api/biometrics/enroll")
@login_required
@limiter.limit("30 per hour")
def api_biometrics_enroll():
    u = current_user()
    kind, data = _biometric_kind(), _biometric_image()
    from cellid import biometrics
    try:
        desc, meta = biometrics.extract(kind, data)
    except ValueError as e:
        return jsonify(error=str(e)), 422
    rec = Biometric.query.filter_by(user_id=u.id, kind=kind).first()
    if rec:
        rec.descriptor = json.dumps(desc); rec.meta_json = json.dumps(meta); rec.created_at = utcnow()
    else:
        db.session.add(Biometric(user_id=u.id, kind=kind, descriptor=json.dumps(desc),
                                 meta_json=json.dumps(meta)))
    db.session.commit()
    log(f"enrôlement biométrique ({kind})", u.id)
    return jsonify(ok=True, kind=kind, meta=meta)


@app.post("/api/biometrics/verify")
@login_required
@limiter.limit("40 per hour")
def api_biometrics_verify():
    u = current_user()
    kind, data = _biometric_kind(), _biometric_image()
    rec = Biometric.query.filter_by(user_id=u.id, kind=kind).first()
    if not rec:
        return jsonify(error="Aucun gabarit enrôlé pour ce type."), 404
    from cellid import biometrics
    try:
        desc, meta = biometrics.extract(kind, data)
        res = biometrics.compare(kind, rec.descriptor, json.dumps(desc))
    except ValueError as e:
        return jsonify(error=str(e)), 422
    res["ok"] = True; res["kind"] = kind
    return jsonify(res)


@app.delete("/api/biometrics/<kind>")
@login_required
def api_biometrics_delete(kind):
    if kind not in BIOMETRIC_KINDS: abort(400)
    u = current_user()
    n = Biometric.query.filter_by(user_id=u.id, kind=kind).delete(synchronize_session=False)
    db.session.commit()
    log(f"suppression gabarit biométrique ({kind})", u.id)
    return jsonify(ok=True, deleted=n)


@app.post("/api/biometrics/login")
@limiter.limit("10 per minute", methods=["POST"])
def api_biometrics_login():
    ident = (request.form.get("identifier") or "").strip()
    kind, data = _biometric_kind(), _biometric_image()
    now = utcnow()
    from cellid import biometrics
    try:
        desc, _ = biometrics.extract(kind, data)
    except ValueError as e:
        return jsonify(error=str(e)), 422
    if ident:  # vérification 1:1 (identifiant fourni)
        u = find_user(ident)
        if not u or not u.is_active:
            log("échec connexion biométrique", u.id if u else None)
            return jsonify(error="Identifiant ou biométrie non reconnu."), 401
        if u.locked_until and u.locked_until > now:
            return jsonify(error="Compte temporairement verrouillé."), 401
        rec = Biometric.query.filter_by(user_id=u.id, kind=kind).first()
        if not rec:
            return jsonify(error="Aucune biométrie enrôlée pour ce compte."), 401
        try:
            res = biometrics.compare(kind, rec.descriptor, json.dumps(desc))
        except ValueError as e:
            return jsonify(error=str(e)), 422
        if not res["match"]:
            u.failed_attempts += 1
            if u.failed_attempts >= 5:
                u.locked_until = now + timedelta(minutes=15); u.failed_attempts = 0
            db.session.commit(); log("échec connexion biométrique", u.id)
            return jsonify(error="Biométrie non reconnue."), 401
    else:  # identification 1:N (type Face ID / Touch ID, sans identifiant)
        all_recs = Biometric.query.filter_by(kind=kind).all()
        if not all_recs:
            return jsonify(error="Aucun gabarit enrôlé. Connecte-toi puis ouvre Biométrie."), 401
        best_u, best_score, best_thr, stale = None, -1.0, 0.0, False
        for rec in all_recs:
            u = db.session.get(User, rec.user_id)
            if not u or not u.is_active or (u.locked_until and u.locked_until > now):
                continue
            try:
                r = biometrics.compare(kind, rec.descriptor, json.dumps(desc))
            except ValueError:
                stale = True
                continue
            if r["match"] and r["score"] > best_score:
                best_u, best_score, best_thr = u, r["score"], r["threshold"]
        if not best_u:
            if stale:
                return jsonify(error="Descripteur facial mis à jour : connecte-toi par mot de passe puis ré-enrôle ton visage."), 422
            log("échec connexion biométrique")
            return jsonify(error="Biométrie non reconnue."), 401
        u = best_u
    u.failed_attempts = 0; db.session.commit()
    session.clear(); session.permanent = True
    session["uid"] = u.id; session["pwv"] = u.pw_version
    log(f"connexion biométrique ({kind})", u.id)
    return jsonify(ok=True, full_name=display_name(u), role=u.role)

_TRAIN_STATUS = {"running": False, "last": None, "error": None}

def _run_train(admin_id):
    try:
        metrics = ml.train()
        ml._model = None  # recharge le nouveau modèle au prochain appel (sinon cache obsole)
        _METRICS_CACHE["key"] = None; _METRICS_CACHE["data"] = None
        _CHARTS_CACHE["key"] = None; _CHARTS_CACHE["data"] = None
        _TRAIN_STATUS["last"] = {"ok": True, "metrics": metrics}
        _TRAIN_STATUS["error"] = None
        with app.app_context():
            log("entraînement modèles IA (terminé)", admin_id)
    except Exception as e:
        _TRAIN_STATUS["error"] = str(e)
        _TRAIN_STATUS["last"] = {"ok": False}
    finally:
        _TRAIN_STATUS["running"] = False

@app.post("/api/admin/train-ml")
def api_admin_train_ml():
    admin = admin_required()
    if _TRAIN_STATUS["running"]:
        return jsonify(status="running", message="Entraînement déjà en cours."), 202
    _TRAIN_STATUS["running"] = True
    _TRAIN_STATUS["error"] = None
    threading.Thread(target=_run_train, args=(admin.id,), daemon=True).start()
    log("entraînement modèles IA (lancé)", admin.id)
    return jsonify(status="started", message="Entraînement lancé en arrière-plan. Rafraîchis les métriques dans quelques instants."), 202

@app.get("/api/admin/train-ml/status")
def api_admin_train_status():
    admin_required()
    return jsonify(_TRAIN_STATUS)

_METRICS_CACHE = {"key": None, "data": None}

def _metrics_payload():
    key = engine.get_freq_set()
    if _METRICS_CACHE["key"] != key or _METRICS_CACHE["data"] is None:
        _METRICS_CACHE["data"] = ml.evaluate()
        _METRICS_CACHE["key"] = key
    return _METRICS_CACHE["data"]

@app.get("/api/metrics")
def api_metrics():
    u = current_user()
    if not u: abort(401)
    return jsonify(_metrics_payload())

@app.get("/api/freq-sets")
def api_freq_sets():
    u = current_user()
    if not u: abort(401)
    return jsonify(active=engine.get_freq_set(), sets=engine.list_freq_sets())

@app.post("/api/freq-sets")
def api_freq_set_select():
    admin = admin_required()
    d = request.get_json(silent=True)
    name = (d.get("name") if isinstance(d, dict) else None) or ""
    name = str(name).strip()
    try:
        engine.set_freq_set(name)
    except ValueError:
        abort(400)
    _METRICS_CACHE["key"] = None; _METRICS_CACHE["data"] = None
    log(f"jeu de fréquences -> {name}", admin.id)
    return jsonify(active=engine.get_freq_set(), sets=engine.list_freq_sets())

@app.get("/api/me")
def api_me():
    u = current_user()
    if not u: abort(401)
    d = identity_dict(u); d["role"] = u.role
    resp = jsonify(d)
    # Permet au client de rafraîchir son jeton CSRF sans changer de session
    from flask_wtf.csrf import generate_csrf
    resp.headers["X-CSRF-Token"] = generate_csrf()
    return resp

@app.get("/api/export")
def api_export():
    u = current_user()
    if not u: abort(401)
    try:
        limit = min(5000, max(1, int(request.args.get("limit", 1000))))
    except ValueError:
        limit = 1000
    q = Analysis.query.filter_by(user_id=u.id).order_by(Analysis.id.desc()).limit(limit)
    rows = [{"date": a.created_at.strftime("%Y-%m-%d %H:%M:%S") if a.created_at else "",
             "hash_a": a.hash_a, "hash_b": a.hash_b, "verdict": a.verdict,
             "identical": a.identical or 0, "discordant": a.discordant or 0,
             "missing": a.missing or 0, "partial": a.partial,
             "log10_lr": a.log10_lr, "p_value": a.p_value, "anomaly": a.anomaly or 0} for a in q]
    return jsonify(rows)

def _parse_xlsx(data):
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    lines = []
    for row in wb.active.iter_rows(values_only=True):
        cells = [str(int(c)) if isinstance(c, float) and c.is_integer() else str(c).strip()
                 for c in row if c is not None and str(c).strip()]
        if cells: lines.append(",".join(cells))
    return "\n".join(lines[:60])

@app.post("/api/import")
@login_required
@limiter.limit("40 per hour")
def api_import():
    f = request.files.get("file")
    if not f or not f.filename: abort(400)
    ext = f.filename.rsplit(".", 1)[-1].lower()
    if ext not in ("csv", "txt", "tsv", "xlsx"): abort(400)
    data = f.read(100 * 1024 + 1)
    if len(data) > 100 * 1024: abort(413)
    try:
        if ext == "xlsx":
            text = _parse_xlsx(data)
        else:
            text = data.decode("utf-8-sig", errors="replace")
            if "\ufffd" in text: text = data.decode("latin-1", errors="replace")
    except Exception:
        return jsonify(errors=["Fichier illisible. Utilise un CSV/TSV/TXT ou un XLSX simple (colonnes locus, allèle1, allèle2)."]), 400
    prof, errs = engine.parse_profile(text)
    if errs: return jsonify(errors=errs), 422
    return jsonify(text=engine.to_text(prof), loci=len(prof), preview=engine.to_text(prof).splitlines())

@app.get("/api/report/<int:aid>")
@login_required
def api_report(aid):
    u = current_user()
    a = Analysis.query.filter_by(id=aid, user_id=u.id).first() or abort(404)
    from cellid.report import build_report
    buf = build_report(a, display_name(u))
    return send_file(buf, mimetype="application/pdf", as_attachment=True,
                     download_name=f"helixia-rapport-{aid}.pdf")

_CHARTS_CACHE = {"key": None, "data": None}

@app.get("/api/charts")
@login_required
def api_charts():
    u = current_user()
    if not u: abort(401)
    key = engine.get_freq_set()
    if _CHARTS_CACHE["key"] != key or _CHARTS_CACHE["data"] is None:
        from cellid import charts
        _CHARTS_CACHE["data"] = charts.visualization_data()
        _CHARTS_CACHE["key"] = key
    return jsonify(_CHARTS_CACHE["data"])

@limiter.exempt
@app.get("/manifest.webmanifest")
@app.get("/manifest.json")
def manifest():
    return app.send_static_file("manifest.webmanifest")

@limiter.exempt
@app.get("/offline.html")
def offline_page():
    return app.send_static_file("offline.html")

@limiter.exempt
@app.get("/sw.js")
def service_worker():
    resp = app.send_static_file("sw.js")
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp

@app.get("/confidentialite")
def privacy():
    return render_template("privacy.html")

@app.get("/health")
def health():
    return jsonify(status="ok")

def _safe_next(target):
    if not target:
        return url_for("home")
    ref = urlsplit(request.host_url)
    test = urlsplit(target)
    if (not test.netloc or test.netloc == ref.netloc) and test.scheme in ("", "http", "https"):
        path = test.path or "/"
        if not path.startswith("/"):
            path = "/" + path
        return path + (("?" + test.query) if test.query else "")
    return url_for("home")

def _audit_rows():
    rows = Audit.query.order_by(Audit.id).all(); ok, prev = True, "0" * 64
    for r in rows:
        actor = r.actor_id if r.actor_id is not None else r.user_id
        if r.prev_hash != prev or r.hash != _h(prev, actor, r.action, r.created_at.isoformat()): ok = False; break
        prev = r.hash
    return rows, ok

@app.get("/admin/audit")
@login_required
def admin_audit():
    admin_required()
    rows, ok = _audit_rows()
    return render_template("audit.html", rows=rows[-100:][::-1], ok=ok, n=len(rows))

@app.get("/admin/audit/export")
@login_required
def admin_audit_export():
    admin_required()
    rows, ok = _audit_rows()
    out = [{"date": r.created_at.strftime("%Y-%m-%d %H:%M:%S"), "user_id": r.user_id, "action": r.action, "prev_hash": r.prev_hash, "hash": r.hash} for r in rows]
    return jsonify(chain_valid=ok, count=len(out), rows=out)

@app.get("/admin/users")
@login_required
def admin_users():
    admin_required()
    users = User.query.order_by(User.id.desc()).all()
    return render_template("admin_users.html", users=users)

@app.post("/admin/users/<int:uid>/role")
@login_required
def admin_user_role(uid):
    admin = admin_required()
    u = db.session.get(User, uid) or abort(404)
    role = request.form.get("role", "")
    if role not in ("admin", "analyste"): abort(400)
    if u.id == admin.id and role != "admin":
        flash("Vous ne pouvez pas retirer votre propre rôle admin."); return redirect(url_for("admin_users"))
    u.role = role; db.session.commit(); log(f"role {display_name(u)}->{role}", admin.id)
    flash("Rôle mis à jour."); return redirect(url_for("admin_users"))

@app.post("/admin/users/<int:uid>/toggle")
@login_required
def admin_user_toggle(uid):
    admin = admin_required()
    u = db.session.get(User, uid) or abort(404)
    if u.id == admin.id:
        flash("Vous ne pouvez pas désactiver votre propre compte."); return redirect(url_for("admin_users"))
    u.is_active = not bool(u.is_active)
    if u.is_active: u.failed_attempts = 0; u.locked_until = None
    db.session.commit(); log(f"{'activation' if u.is_active else 'désactivation'} {display_name(u)}", admin.id)
    flash("Statut mis à jour."); return redirect(url_for("admin_users"))

@app.post("/admin/users/<int:uid>/reset-password")
@login_required
def admin_user_reset_password(uid):
    admin = admin_required()
    u = db.session.get(User, uid) or abort(404)
    pw = request.form.get("password", "")
    if not strong(pw):
        flash("Mot de passe : 12 caractères min., majuscule, minuscule et chiffre."); return redirect(url_for("admin_users"))
    u.pw_hash = bcrypt.generate_password_hash(pw).decode(); u.pw_version += 1
    u.failed_attempts = 0; u.locked_until = None
    db.session.commit(); log(f"réinitialisation mot de passe {display_name(u)}", admin.id)
    flash(f"Mot de passe réinitialisé pour {display_name(u)}."); return redirect(url_for("admin_users"))

def _wants_json():
    return request.path.startswith('/api/') or request.path.startswith('/manifest') or request.accept_mimetypes.accept_json and not request.accept_mimetypes.accept_html

@app.errorhandler(401)
def _401(e):
    if _wants_json() or request.path.startswith('/api/'):
        return jsonify(error="Session expirée. Reconnecte-toi."), 401
    return redirect(url_for("login"))

@app.errorhandler(CSRFError)
def _csrf(e):
    if request.path.startswith('/api/'):
        return jsonify(error="Session expirée ou formulaire invalide. Recharge la page puis réessaie."), 400
    flash("Session expirée ou formulaire invalide. Merci de réessayer.", "err")
    return redirect(url_for('login'))

@app.errorhandler(403)
def _403(e):
    if request.path.startswith('/api/'):
        return jsonify(error="Accès refusé."), 403
    return render_template('error.html', code=403, title="Accès refusé", message="Tu n’as pas les droits pour accéder à cette page."), 403

@app.errorhandler(404)
def _404(e):
    if request.path.startswith('/api/'):
        return jsonify(error="Introuvable."), 404
    return render_template('error.html', code=404, title="Page introuvable", message="Cette page n’existe pas ou a été déplacée."), 404

@app.errorhandler(413)
def _413(e):
    if request.path.startswith('/api/'):
        return jsonify(error="Fichier trop volumineux (100 Ko max pour les profils, 5 Mo pour les images)."), 413
    flash("Fichier trop volumineux.", "err")
    return redirect(url_for('home'))

@app.errorhandler(429)
def _429(e):
    if request.path.startswith('/api/'):
        return jsonify(error="Trop de tentatives. Patiente un instant puis réessaie."), 429
    return render_template('error.html', code=429, title="Trop de tentatives", message="Tu as fait trop de tentatives. Patiente un instant puis réessaie."), 429

@app.errorhandler(500)
def _500(e):
    db.session.rollback()
    if request.path.startswith('/api/'):
        return jsonify(error="Erreur interne. Réessaie dans un instant."), 500
    return render_template('error.html', code=500, title="Erreur interne", message="Une erreur est survenue. Réessaie dans un instant."), 500

@app.cli.command("init-db")
def init_db(): ensure_schema(); bootstrap_admin(); click.echo("Base initialisée.")

@app.cli.command("create-admin")
@click.argument("email")
def create_admin(email):
    ensure_schema()
    pw = click.prompt("Mot de passe", hide_input=True, confirmation_prompt=True)
    if not strong(pw): raise click.ClickException("Mot de passe trop faible.")
    email = email.lower().strip()
    u = User.query.filter_by(email=email).first()
    if u:
        u.role = "admin"; u.is_active = True
        u.pw_hash = bcrypt.generate_password_hash(pw).decode(); u.pw_version += 1
        u.failed_attempts = 0; u.locked_until = None
        db.session.commit(); click.echo("Compte existant promu admin (mot de passe mis à jour).")
        return
    parts = [p for p in re.split(r"[._\-@]+", email) if p]
    db.session.add(User(email=email, code=alloc_code(), first_name=parts[0].capitalize()[:80] if parts else "Admin",
                        last_name=(parts[1].capitalize()[:80] if len(parts) > 1 else "Helixia"),
                        pw_hash=bcrypt.generate_password_hash(pw).decode(), role="admin"))
    db.session.commit(); click.echo("Admin créé.")

@app.cli.command("train-ml")
def train_ml(): click.echo(json.dumps(ml.train(), indent=2, ensure_ascii=False))

if __name__ == "__main__":
    app.run(debug=False)
