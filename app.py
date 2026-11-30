import csv
import hashlib
import io
import os
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from functools import wraps

import bcrypt
from dotenv import load_dotenv
from flask import (Flask, abort, flash, g, make_response, redirect, render_template,
                   request, session, url_for)
from werkzeug.middleware.proxy_fix import ProxyFix

load_dotenv()
app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY", "development-only-change-me"),
    DATABASE=os.getenv("DATABASE_PATH", "loyalty.db"),
    CODE_PEPPER=os.getenv("CODE_PEPPER", "development-pepper-change-me"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "0") == "1",
)
# Only enable ProxyFix when deployed behind a trusted proxy.
if os.getenv("TRUST_PROXY") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

MAX_INVALID_ATTEMPTS = int(os.getenv("MAX_INVALID_ATTEMPTS", "5"))
CLAIM_LIMIT = int(os.getenv("CLAIM_LIMIT", "10"))
CLAIM_WINDOW_SECONDS = int(os.getenv("CLAIM_WINDOW_SECONDS", "3600"))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"], timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 15000")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
      email TEXT NOT NULL UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL,
      role TEXT NOT NULL DEFAULT 'customer' CHECK(role IN ('customer','admin')),
      points_balance INTEGER NOT NULL DEFAULT 0 CHECK(points_balance >= 0),
      invalid_attempts INTEGER NOT NULL DEFAULT 0, locked_until TEXT,
      is_blocked INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS products (
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
      sku TEXT UNIQUE, points_per_box INTEGER NOT NULL CHECK(points_per_box > 0),
      is_active INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS code_batches (
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
      product_id INTEGER NOT NULL REFERENCES products(id),
      quantity INTEGER NOT NULL, created_at TEXT NOT NULL, is_void INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS reward_codes (
      id INTEGER PRIMARY KEY AUTOINCREMENT, code_hash TEXT NOT NULL UNIQUE,
      batch_id INTEGER NOT NULL REFERENCES code_batches(id),
      claimed_by INTEGER REFERENCES users(id), claimed_at TEXT,
      is_void INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS claim_attempts (
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER REFERENCES users(id),
      ip_address TEXT NOT NULL, attempted_at TEXT NOT NULL, result TEXT NOT NULL,
      code_hint TEXT
    );
    CREATE TABLE IF NOT EXISTS ledger (
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
      points INTEGER NOT NULL, entry_type TEXT NOT NULL CHECK(entry_type IN ('earn','spend','adjustment')),
      description TEXT NOT NULL, reference_id INTEGER, created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS rewards (
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
      description TEXT, points_cost INTEGER NOT NULL CHECK(points_cost > 0),
      is_active INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS redemptions (
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
      reward_id INTEGER NOT NULL REFERENCES rewards(id), points_cost INTEGER NOT NULL,
      status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
      created_at TEXT NOT NULL, reviewed_at TEXT, reviewed_by INTEGER REFERENCES users(id)
    );
    CREATE INDEX IF NOT EXISTS idx_attempt_ip_time ON claim_attempts(ip_address, attempted_at);
    CREATE INDEX IF NOT EXISTS idx_attempt_user_time ON claim_attempts(user_id, attempted_at);
    CREATE INDEX IF NOT EXISTS idx_ledger_user ON ledger(user_id, created_at);
    """)
    db.commit()


def code_digest(code):
    return hashlib.sha256((app.config["CODE_PEPPER"] + code.strip().upper()).encode()).hexdigest()


def current_user():
    if "user_id" not in session:
        return None
    return get_db().execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()


@app.context_processor
def inject_user():
    return {"current_user": current_user()}


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user or user["role"] != "admin":
            abort(403)
        return fn(*args, **kwargs)
    return wrapper


def create_user(name, email, password, role="customer"):
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    db = get_db()
    cur = db.execute("INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?)",
                     (name.strip(), email.strip().lower(), hashed, role, now()))
    db.commit()
    return cur.lastrowid


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name, email, password = request.form.get("name", "").strip(), request.form.get("email", "").strip(), request.form.get("password", "")
        if len(name) < 2 or "@" not in email or len(password) < 8:
            flash("Enter a valid name/email and a password of at least 8 characters.", "danger")
        else:
            try:
                create_user(name, email, password)
                flash("Account created. Please log in.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("An account with that email already exists.", "danger")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email, password = request.form.get("email", "").strip(), request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and user["locked_until"] and user["locked_until"] > now():
            flash("Account temporarily locked after repeated invalid attempts.", "danger")
        elif user and bcrypt.checkpw(password.encode(), user["password_hash"].encode()) and not user["is_blocked"]:
            db = get_db()
            db.execute("UPDATE users SET invalid_attempts=0, locked_until=NULL WHERE id=?", (user["id"],))
            db.commit()
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("admin_dashboard" if user["role"] == "admin" else "dashboard"))
        else:
            if user:
                attempts = user["invalid_attempts"] + 1
                locked = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(timespec="seconds") if attempts >= MAX_INVALID_ATTEMPTS else None
                db = get_db()
                db.execute("UPDATE users SET invalid_attempts=?, locked_until=? WHERE id=?", (attempts, locked, user["id"]))
                db.commit()
            flash("Invalid credentials or account unavailable.", "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    history = get_db().execute("SELECT * FROM ledger WHERE user_id=? ORDER BY id DESC LIMIT 20", (user["id"],)).fetchall()
    rewards = get_db().execute("SELECT * FROM rewards WHERE is_active=1 ORDER BY points_cost").fetchall()
    redemptions = get_db().execute("""SELECT r.*, w.name reward_name FROM redemptions r
        JOIN rewards w ON w.id=r.reward_id WHERE r.user_id=? ORDER BY r.id DESC""", (user["id"],)).fetchall()
    return render_template("dashboard.html", user=user, history=history, rewards=rewards, redemptions=redemptions)


@app.route("/claim", methods=["POST"])
@login_required
def claim_code():
    user = current_user()
    if user["is_blocked"]:
        flash("Your account is blocked. Contact the program administrator.", "danger")
        return redirect(url_for("dashboard"))
    code = request.form.get("code", "").strip().upper()
    ip = request.remote_addr or "unknown"
    db = get_db()
    cutoff = datetime.fromtimestamp(time.time() - CLAIM_WINDOW_SECONDS, timezone.utc).isoformat(timespec="seconds")
    count = db.execute("""SELECT COUNT(*) FROM claim_attempts WHERE attempted_at>=?
        AND (ip_address=? OR user_id=?)""", (cutoff, ip, user["id"])).fetchone()[0]
    if count >= CLAIM_LIMIT:
        db.execute("INSERT INTO claim_attempts(user_id,ip_address,attempted_at,result,code_hint) VALUES(?,?,?,?,?)",
                   (user["id"], ip, now(), "rate_limited", code[-4:]))
        db.commit()
        flash("Too many attempts. Please try again later.", "danger")
        return redirect(url_for("dashboard"))

    # BEGIN IMMEDIATE serializes competing claim transactions in SQLite.
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT c.id,c.batch_id,c.is_void,b.is_void batch_void,p.points_per_box
            FROM reward_codes c JOIN code_batches b ON b.id=c.batch_id
            JOIN products p ON p.id=b.product_id WHERE c.code_hash=?""", (code_digest(code),)).fetchone()
        result = "invalid"
        if row and not row["is_void"] and not row["batch_void"]:
            cur = db.execute("UPDATE reward_codes SET claimed_by=?,claimed_at=? WHERE id=? AND claimed_by IS NULL AND is_void=0",
                             (user["id"], now(), row["id"]))
            if cur.rowcount == 1:
                points = row["points_per_box"]
                db.execute("INSERT INTO ledger(user_id,points,entry_type,description,reference_id,created_at) VALUES(?,?,?,?,?,?)",
                           (user["id"], points, "earn", "Product box code claimed", row["id"], now()))
                db.execute("UPDATE users SET points_balance=points_balance+? WHERE id=?", (points, user["id"]))
                result = "claimed"
            else:
                result = "already_claimed"
        elif row:
            result = "void"
        db.execute("INSERT INTO claim_attempts(user_id,ip_address,attempted_at,result,code_hint) VALUES(?,?,?,?,?)",
                   (user["id"], ip, now(), result, code[-4:]))
        if result == "invalid":
            attempts = user["invalid_attempts"] + 1
            locked = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(timespec="seconds") if attempts >= MAX_INVALID_ATTEMPTS else None
            db.execute("UPDATE users SET invalid_attempts=?,locked_until=? WHERE id=?", (attempts, locked, user["id"]))
        db.commit()
        flash("Code accepted. Points added!" if result == "claimed" else
              ("This code has already been claimed." if result == "already_claimed" else
               ("This code has been voided." if result == "void" else "Invalid code.")),
              "success" if result == "claimed" else "danger")
    except Exception:
        db.rollback()
        raise
    return redirect(url_for("dashboard"))


@app.route("/redeem/<int:reward_id>", methods=["POST"])
@login_required
def redeem(reward_id):
    db, user = get_db(), current_user()
    try:
        db.execute("BEGIN IMMEDIATE")
        reward = db.execute("SELECT * FROM rewards WHERE id=? AND is_active=1", (reward_id,)).fetchone()
        balance = db.execute("SELECT points_balance,is_blocked FROM users WHERE id=?", (user["id"],)).fetchone()
        if not reward or balance["is_blocked"] or balance["points_balance"] < reward["points_cost"]:
            db.rollback()
            flash("Reward unavailable or insufficient points.", "danger")
        else:
            cur = db.execute("INSERT INTO redemptions(user_id,reward_id,points_cost,created_at) VALUES(?,?,?,?)",
                             (user["id"], reward_id, reward["points_cost"], now()))
            db.execute("UPDATE users SET points_balance=points_balance-? WHERE id=?", (reward["points_cost"], user["id"]))
            db.execute("INSERT INTO ledger(user_id,points,entry_type,description,reference_id,created_at) VALUES(?,?,?,?,?,?)",
                       (user["id"], -reward["points_cost"], "spend", f"Redemption request: {reward['name']}", cur.lastrowid, now()))
            db.commit()
            flash("Redemption submitted for admin review.", "success")
    except Exception:
        db.rollback()
        raise
    return redirect(url_for("dashboard"))


@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    stats = {
        "generated": db.execute("SELECT COUNT(*) FROM reward_codes").fetchone()[0],
        "claimed": db.execute("SELECT COUNT(*) FROM reward_codes WHERE claimed_by IS NOT NULL").fetchone()[0],
        "points_issued": db.execute("SELECT COALESCE(SUM(points),0) FROM ledger WHERE points>0").fetchone()[0],
        "points_redeemed": -db.execute("SELECT COALESCE(SUM(points),0) FROM ledger WHERE points<0").fetchone()[0],
        "customers": db.execute("SELECT COUNT(*) FROM users WHERE role='customer' AND is_blocked=0").fetchone()[0],
        "suspicious": db.execute("SELECT COUNT(*) FROM claim_attempts WHERE result IN ('invalid','rate_limited','already_claimed')").fetchone()[0],
    }
    batches = db.execute("""SELECT b.*,p.name product_name,COUNT(c.id) code_count,
        SUM(CASE WHEN c.claimed_by IS NOT NULL THEN 1 ELSE 0 END) claimed_count
        FROM code_batches b JOIN products p ON p.id=b.product_id LEFT JOIN reward_codes c ON c.batch_id=b.id
        GROUP BY b.id ORDER BY b.id DESC""").fetchall()
    redemptions = db.execute("""SELECT r.*,u.name customer,w.name reward_name FROM redemptions r
        JOIN users u ON u.id=r.user_id JOIN rewards w ON w.id=r.reward_id
        WHERE r.status='pending' ORDER BY r.id""").fetchall()
    attempts = db.execute("SELECT a.*,u.email FROM claim_attempts a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 15").fetchall()
    return render_template("admin.html", stats=stats, batches=batches, redemptions=redemptions, attempts=attempts,
                           products=db.execute("SELECT * FROM products ORDER BY name").fetchall(),
                           rewards=db.execute("SELECT * FROM rewards ORDER BY points_cost").fetchall(),
                           customers=db.execute("SELECT id,name,email,is_blocked FROM users WHERE role='customer' ORDER BY id DESC LIMIT 30").fetchall())


@app.route("/admin/product", methods=["POST"])
@admin_required
def add_product():
    name, sku = request.form.get("name", "").strip(), request.form.get("sku", "").strip()
    try:
        points = int(request.form.get("points_per_box", "0"))
        if not name or points <= 0: raise ValueError()
        get_db().execute("INSERT INTO products(name,sku,points_per_box) VALUES(?,?,?)", (name, sku or None, points))
        get_db().commit()
        flash("Product added.", "success")
    except (ValueError, sqlite3.IntegrityError):
        flash("Invalid product details or duplicate SKU.", "danger")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/reward", methods=["POST"])
@admin_required
def add_reward():
    name, desc = request.form.get("name", "").strip(), request.form.get("description", "").strip()
    try:
        cost = int(request.form.get("points_cost", "0"))
        if not name or cost <= 0: raise ValueError()
        get_db().execute("INSERT INTO rewards(name,description,points_cost) VALUES(?,?,?)", (name, desc, cost))
        get_db().commit()
        flash("Reward added.", "success")
    except ValueError:
        flash("Enter a reward name and positive point cost.", "danger")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/batch", methods=["POST"])
@admin_required
def create_batch():
    db = get_db()
    name = request.form.get("name", "").strip()
    try:
        product_id, quantity = int(request.form["product_id"]), int(request.form["quantity"])
        if not name or quantity < 1 or quantity > 10000: raise ValueError()
        product = db.execute("SELECT id FROM products WHERE id=? AND is_active=1", (product_id,)).fetchone()
        if not product: raise ValueError()
        cur = db.execute("INSERT INTO code_batches(name,product_id,quantity,created_at) VALUES(?,?,?,?)",
                         (name, product_id, quantity, now()))
        batch_id = cur.lastrowid
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["one_time_code"])
        for _ in range(quantity):
            # 18 random bytes = 144 bits of entropy; plaintext is exported once, never stored.
            code = secrets.token_urlsafe(18).replace("-", "").replace("_", "").upper()[:24]
            db.execute("INSERT INTO reward_codes(code_hash,batch_id) VALUES(?,?)", (code_digest(code), batch_id))
            writer.writerow([code])
        db.commit()
        response = make_response(output.getvalue())
        response.headers["Content-Type"] = "text/csv"
        response.headers["Content-Disposition"] = f'attachment; filename="batch-{batch_id}-codes.csv"'
        return response
    except (ValueError, KeyError, sqlite3.IntegrityError):
        db.rollback()
        flash("Could not create batch. Check product and quantity (1–10,000).", "danger")
        return redirect(url_for("admin_dashboard"))


@app.route("/admin/batch/<int:batch_id>/void", methods=["POST"])
@admin_required
def void_batch(batch_id):
    db = get_db()
    db.execute("UPDATE code_batches SET is_void=1 WHERE id=?", (batch_id,))
    db.execute("UPDATE reward_codes SET is_void=1 WHERE batch_id=?", (batch_id,))
    db.commit()
    flash("Batch and all its codes voided.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/code/void", methods=["POST"])
@admin_required
def void_code():
    code = request.form.get("code", "").strip()
    cur = get_db().execute("UPDATE reward_codes SET is_void=1 WHERE code_hash=?", (code_digest(code),))
    get_db().commit()
    flash("Code voided." if cur.rowcount else "Code not found.", "success" if cur.rowcount else "danger")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/redemption/<int:redemption_id>/<decision>", methods=["POST"])
@admin_required
def review_redemption(redemption_id, decision):
    if decision not in ("approve", "reject"): abort(400)
    db = get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        item = db.execute("SELECT * FROM redemptions WHERE id=? AND status='pending'", (redemption_id,)).fetchone()
        if not item:
            db.rollback()
            flash("Redemption is no longer pending.", "warning")
        elif decision == "approve":
            db.execute("UPDATE redemptions SET status='approved',reviewed_at=?,reviewed_by=? WHERE id=?",
                       (now(), current_user()["id"], redemption_id))
            db.commit()
            flash("Redemption approved.", "success")
        else:
            db.execute("UPDATE redemptions SET status='rejected',reviewed_at=?,reviewed_by=? WHERE id=?",
                       (now(), current_user()["id"], redemption_id))
            db.execute("UPDATE users SET points_balance=points_balance+? WHERE id=?", (item["points_cost"], item["user_id"]))
            db.execute("INSERT INTO ledger(user_id,points,entry_type,description,reference_id,created_at) VALUES(?,?,?,?,?,?)",
                       (item["user_id"], item["points_cost"], "adjustment", "Refund for rejected redemption", redemption_id, now()))
            db.commit()
            flash("Redemption rejected and points refunded.", "success")
    except Exception:
        db.rollback()
        raise
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/customer/<int:user_id>/<action>", methods=["POST"])
@admin_required
def customer_action(user_id, action):
    if action not in ("block", "unblock"): abort(400)
    get_db().execute("UPDATE users SET is_blocked=? WHERE id=? AND role='customer'", (1 if action == "block" else 0, user_id))
    get_db().commit()
    flash(f"Customer {action}ed.", "success")
    return redirect(url_for("admin_dashboard"))


@app.cli.command("init-db")
def init_db_command():
    init_db()
    print("Database initialized.")


@app.cli.command("create-admin")
def create_admin_command():
    init_db()
    email = os.getenv("ADMIN_EMAIL", "admin@example.com")
    password = os.getenv("ADMIN_PASSWORD", "")
    if not password:
        raise SystemExit("Set ADMIN_PASSWORD in your environment before running this command.")
    try:
        create_user("System Admin", email, password, "admin")
        print(f"Admin created: {email}")
    except sqlite3.IntegrityError:
        print("Admin email already exists.")


@app.cli.command("seed-demo")
def seed_demo_command():
    init_db()
    db = get_db()
    if not db.execute("SELECT id FROM products LIMIT 1").fetchone():
        db.execute("INSERT INTO products(name,sku,points_per_box) VALUES('Demo Product','DEMO-001',10)")
    if not db.execute("SELECT id FROM rewards LIMIT 1").fetchone():
        db.execute("INSERT INTO rewards(name,description,points_cost) VALUES('₹100 voucher','Demo reward voucher',100)")
    db.commit()
    print("Demo product and reward added.")


if __name__ == "__main__":
    with app.app_context():
        init_db()
    app.run(debug=os.getenv("FLASK_DEBUG", "0") == "1")
