import os
import re
import json
import time
import secrets
import sqlite3
import hashlib
from urllib.parse import quote
from collections import defaultdict
from datetime import date, datetime, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
import pandas as pd
import plotly.express as px
import plotly.io as pio
from sqlalchemy import create_engine, text
from etl import jalankan_etl
from init_sqlite import init_oltp, init_dw

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SECRET_FILE = os.path.join(BASE_DIR, ".secret_key")


def get_secret_key():
    env_key = os.getenv("SECRET_KEY")
    if env_key:
        return env_key
    if os.path.exists(SECRET_FILE):
        with open(SECRET_FILE, "r", encoding="utf-8") as f:
            key = f.read().strip()
            if key:
                return key
    new_key = secrets.token_hex(32)
    with open(SECRET_FILE, "w", encoding="utf-8") as f:
        f.write(new_key)
    return new_key


app.secret_key = get_secret_key()
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=2),
    MAX_CONTENT_LENGTH=2 * 1024 * 1024,  # Maksimal upload gambar 2 MB
)

UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "img")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}

DB_OLTP_PATH = os.path.join(BASE_DIR, "database", "kedai_rasa_oltp.db")
DB_DW_PATH   = os.path.join(BASE_DIR, "database", "kedai_rasa_dw.db")

# Pastikan file database SQLite, tabel, dan migrasi otomatis dijalankan saat startup
init_oltp()
init_dw()

# Pastikan kolom alasan_batal tersedia pada tabel pesanan
def pastikan_kolom_alasan_batal():
    with sqlite3.connect(DB_OLTP_PATH) as c:
        cols = [r[1] for r in c.execute("PRAGMA table_info(pesanan)").fetchall()]
        if "alasan_batal" not in cols:
            c.execute("ALTER TABLE pesanan ADD COLUMN alasan_batal TEXT")
            c.commit()

pastikan_kolom_alasan_batal()

engine_oltp = create_engine(f"sqlite:///{DB_OLTP_PATH}", connect_args={"check_same_thread": False})
engine_dw   = create_engine(f"sqlite:///{DB_DW_PATH}", connect_args={"check_same_thread": False})

# Pembatasan percobaan login (anti brute-force sederhana)
LOGIN_ATTEMPTS = defaultdict(list)
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 300  # 5 menit

# Batas waktu pelanggan dapat membatalkan pesanan sendiri (ubah ke 15 jika diinginkan)
BATAS_BATAL_MENIT = 20

VALID_USERNAME = re.compile(r"^[A-Za-z0-9_.-]{3,50}$")
VALID_TELP = re.compile(r"^[0-9+\-\s]{8,20}$")


def get_csrf_token():
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["csrf_token"] = token
    return token


def validasi_csrf():
    token_session = session.get("csrf_token", "")
    token_form = request.form.get("csrf_token", "")
    return bool(token_session and token_form and secrets.compare_digest(token_session, token_form))


def hash_reset_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def format_wa_number(telp):
    digits = re.sub(r"\D", "", telp or "")
    if digits.startswith("0"):
        return "62" + digits[1:]
    if digits.startswith("8"):
        return "62" + digits
    return digits


@app.context_processor
def inject_csrf():
    return {"csrf_token": get_csrf_token}


@app.after_request
def add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.errorhandler(413)
def file_terlalu_besar(e):
    flash("Ukuran file gambar terlalu besar. Maksimal 2 MB.")
    return redirect(url_for("admin_panel"))


def get_client_ip():
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "unknown"


def is_login_blocked(key):
    now = time.time()
    LOGIN_ATTEMPTS[key] = [t for t in LOGIN_ATTEMPTS[key] if now - t < LOCKOUT_SECONDS]
    return len(LOGIN_ATTEMPTS[key]) >= MAX_LOGIN_ATTEMPTS


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def validasi_gambar_asli(file_storage):
    header = file_storage.stream.read(12)
    file_storage.stream.seek(0)
    if header.startswith(b"\xff\xd8\xff"):
        return True
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if header.startswith((b"GIF87a", b"GIF89a")):
        return True
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return True
    return False


def get_static_images():
    if not os.path.exists(UPLOAD_FOLDER):
        return []
    return sorted([f for f in os.listdir(UPLOAD_FOLDER) if allowed_file(f)])


def is_hashed(pw):
    return isinstance(pw, str) and (pw.startswith("scrypt:") or pw.startswith("pbkdf2:"))


def validasi_kekuatan_password(pw):
    if len(pw) < 8:
        return False, "Password minimal harus 8 karakter."
    if len(pw) > 128:
        return False, "Password maksimal 128 karakter."
    if not re.search(r"[A-Z]", pw):
        return False, "Password wajib mengandung minimal 1 huruf kapital (A-Z)."
    if not re.search(r"[0-9]", pw):
        return False, "Password wajib mengandung minimal 1 angka (0-9)."
    return True, "Valid"


# ==========================================
# DECORATOR HAK AKSES (ADMIN & PELANGGAN)
# ==========================================
def role_required(*roles):
    def wrapper(fn):
        @wraps(fn)
        def decorated_view(*args, **kwargs):
            if "user_id" not in session:
                flash("Silakan login terlebih dahulu untuk mengakses halaman tersebut.")
                return redirect(url_for("login"))
            if session.get("role") not in roles:
                flash("Akses ditolak! Halaman ini khusus untuk Admin Kedai Teman Rasa.")
                return redirect(url_for("index"))
            return fn(*args, **kwargs)
        return decorated_view
    return wrapper


# ==========================================
# 1. AUTHENTICATION, PROFIL & LUPA KATA SANDI
# ==========================================
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        attempt_key = f"{get_client_ip()}:{username.lower()}"

        if is_login_blocked(attempt_key):
            flash("Terlalu banyak percobaan login gagal. Silakan tunggu 5 menit lalu coba lagi.")
            return render_template("login.html"), 429

        with engine_oltp.connect() as conn:
            user = conn.execute(
                text("SELECT * FROM users WHERE username = :u"),
                {"u": username}
            ).mappings().first()

        if user and is_hashed(user["password"]) and check_password_hash(user["password"], password):
            LOGIN_ATTEMPTS.pop(attempt_key, None)
            session.clear()
            session.permanent = True
            session["user_id"] = user["id_user"]
            session["nama_lengkap"] = user["nama_lengkap"]
            session["username"] = user["username"]
            session["no_telepon"] = user["no_telepon"] or ""
            session["role"] = user["role"]
            get_csrf_token()

            if user["role"] == "admin":
                flash(f"Selamat datang, {user['nama_lengkap']} (Admin)!")
                return redirect(url_for("admin_panel"))
            else:
                flash(f"Selamat datang, {user['nama_lengkap']}!")
                return redirect(url_for("index"))

        LOGIN_ATTEMPTS[attempt_key].append(time.time())
        flash("Username atau password salah!")

    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        nama = request.form.get("nama_lengkap", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        telp = request.form.get("no_telepon", "").strip()

        if not nama or not username or not password or not telp:
            flash("Semua kolom pendaftaran wajib diisi.")
            return redirect(url_for("register"))

        if len(nama) > 100:
            flash("Nama lengkap maksimal 100 karakter.")
            return redirect(url_for("register"))

        if not VALID_USERNAME.fullmatch(username):
            flash("Username harus 3–50 karakter dan hanya boleh huruf, angka, titik, strip, atau underscore.")
            return redirect(url_for("register"))

        if not VALID_TELP.fullmatch(telp):
            flash("Format nomor telepon tidak valid.")
            return redirect(url_for("register"))

        valid_pw, pesan_pw = validasi_kekuatan_password(password)
        if not valid_pw:
            flash(pesan_pw)
            return redirect(url_for("register"))

        hashed_pw = generate_password_hash(password)

        try:
            with engine_oltp.begin() as conn:
                conn.execute(text("""
                    INSERT INTO users (nama_lengkap, username, password, no_telepon, role)
                    VALUES (:nama, :u, :p, :telp, 'pelanggan')
                """), {"nama": nama, "u": username, "p": hashed_pw, "telp": telp})
            flash("Registrasi berhasil! Silakan login menggunakan akun baru Anda.")
            return redirect(url_for("login"))
        except Exception:
            flash("Username sudah digunakan, silakan pilih username lain.")

    return render_template("register.html")


@app.route("/profil", methods=["GET", "POST"])
def kelola_profil():
    if "user_id" not in session:
        flash("Silakan login terlebih dahulu untuk mengelola profil.")
        return redirect(url_for("login"))

    uid = session["user_id"]

    if request.method == "POST":
        username_baru = request.form.get("username", "").strip()
        telp_baru = request.form.get("no_telepon", "").strip()
        pw_lama = request.form.get("password_lama", "").strip()
        pw_baru = request.form.get("password_baru", "").strip()
        konfirmasi_pw = request.form.get("konfirmasi_password", "").strip()

        if not username_baru or not telp_baru:
            flash("Username dan Nomor Telepon tidak boleh kosong!")
            return redirect(url_for("kelola_profil"))

        if not VALID_USERNAME.fullmatch(username_baru):
            flash("Username harus 3–50 karakter dan hanya boleh huruf, angka, titik, strip, atau underscore.")
            return redirect(url_for("kelola_profil"))

        if not VALID_TELP.fullmatch(telp_baru):
            flash("Format nomor telepon tidak valid.")
            return redirect(url_for("kelola_profil"))

        with engine_oltp.connect() as conn:
            cek_user = conn.execute(
                text("SELECT id_user FROM users WHERE username = :u AND id_user != :uid"),
                {"u": username_baru, "uid": uid}
            ).first()
            if cek_user:
                flash("Username tersebut sudah digunakan akun lain, silakan pilih username berbeda.")
                return redirect(url_for("kelola_profil"))

            user_db = conn.execute(
                text("SELECT * FROM users WHERE id_user = :uid"),
                {"uid": uid}
            ).mappings().first()

        if not user_db:
            session.clear()
            return redirect(url_for("login"))

        if pw_baru or pw_lama or konfirmasi_pw:
            if not pw_lama or not pw_baru or not konfirmasi_pw:
                flash("Untuk mengganti password, isi Password Lama, Password Baru, dan Konfirmasi Password.")
                return redirect(url_for("kelola_profil"))

            stored_pw = user_db["password"]
            if not is_hashed(stored_pw) or not check_password_hash(stored_pw, pw_lama):
                flash("Password lama yang Anda masukkan salah!")
                return redirect(url_for("kelola_profil"))

            if pw_baru == pw_lama:
                flash("Password baru tidak boleh sama dengan password lama!")
                return redirect(url_for("kelola_profil"))

            valid_pw, pesan_pw = validasi_kekuatan_password(pw_baru)
            if not valid_pw:
                flash(pesan_pw)
                return redirect(url_for("kelola_profil"))

            if pw_baru != konfirmasi_pw:
                flash("Konfirmasi password baru tidak cocok!")
                return redirect(url_for("kelola_profil"))

            password_final = generate_password_hash(pw_baru)
        else:
            password_final = user_db["password"]

        with engine_oltp.begin() as conn:
            conn.execute(text("""
                UPDATE users
                SET username = :u, no_telepon = :telp, password = :pw
                WHERE id_user = :uid
            """), {"u": username_baru, "telp": telp_baru, "pw": password_final, "uid": uid})

        session["username"] = username_baru
        session["no_telepon"] = telp_baru
        flash("Profil akun berhasil diperbarui!")
        return redirect(url_for("kelola_profil"))

    with engine_oltp.connect() as conn:
        user_data = conn.execute(
            text("SELECT id_user, nama_lengkap, username, no_telepon, role FROM users WHERE id_user = :uid"),
            {"uid": uid}
        ).mappings().first()

    return render_template("profil.html", user=user_data)


@app.route("/lupa-password")
def lupa_password():
    with engine_oltp.connect() as conn:
        admin_telp = conn.execute(
            text("SELECT no_telepon FROM users WHERE role = 'admin' ORDER BY id_user ASC LIMIT 1")
        ).scalar()
    wa_admin = format_wa_number(admin_telp)
    pesan_wa = quote(
        "Halo Admin Kedai Teman Rasa, saya lupa kata sandi akun pelanggan saya. "
        "Mohon bantuan pengiriman link reset kata sandi."
    )
    wa_url = f"https://wa.me/{wa_admin}?text={pesan_wa}" if wa_admin else ""
    return render_template("lupa_password.html", wa_url=wa_url)


@app.route("/admin/buat-reset-link/<int:id_user>", methods=["POST"])
@role_required("admin")
def buat_reset_link(id_user):
    if not validasi_csrf():
        flash("Permintaan tidak valid atau sesi kedaluwarsa. Silakan muat ulang halaman.")
        return redirect(url_for("admin_panel"))

    with engine_oltp.connect() as conn:
        user = conn.execute(
            text("SELECT id_user, nama_lengkap, username, no_telepon FROM users WHERE id_user = :uid AND role = 'pelanggan'"),
            {"uid": id_user}
        ).mappings().first()

    if not user:
        flash("Akun pelanggan tidak ditemukan.")
        return redirect(url_for("admin_panel"))

    token = secrets.token_urlsafe(32)
    token_hash = hash_reset_token(token)
    expires_at = (datetime.now() + timedelta(minutes=30)).isoformat(timespec="seconds")

    with engine_oltp.begin() as conn:
        conn.execute(text("DELETE FROM password_reset_tokens WHERE id_user = :uid"), {"uid": id_user})
        conn.execute(text("""
            INSERT INTO password_reset_tokens (id_user, token_hash, expires_at, used)
            VALUES (:uid, :th, :exp, 0)
        """), {"uid": id_user, "th": token_hash, "exp": expires_at})

    scheme = "https" if app.config.get("SESSION_COOKIE_SECURE") else None
    reset_url = url_for("reset_password", token=token, _external=True, _scheme=scheme)
    wa_digits = format_wa_number(user["no_telepon"])
    pesan_wa = quote(
        f"Halo {user['nama_lengkap']}, berikut link reset kata sandi akun Kedai Teman Rasa "
        f"(username: {user['username']}). Link berlaku 30 menit & hanya sekali pakai:\n{reset_url}"
    )
    session["reset_link_info"] = {
        "nama": user["nama_lengkap"],
        "username": user["username"],
        "url": reset_url,
        "expires_at": expires_at.replace("T", " "),
        "wa_url": f"https://wa.me/{wa_digits}?text={pesan_wa}" if wa_digits else "",
    }
    flash(f"Link reset untuk '{user['username']}' berhasil dibuat (berlaku 30 menit).")
    return redirect(url_for("admin_panel"))


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    token_hash = hash_reset_token(token)
    with engine_oltp.connect() as conn:
        data = conn.execute(text("""
            SELECT t.id_token, t.id_user, t.expires_at, t.used, u.username, u.nama_lengkap
            FROM password_reset_tokens t
            JOIN users u ON t.id_user = u.id_user
            WHERE t.token_hash = :th AND t.used = 0
            LIMIT 1
        """), {"th": token_hash}).mappings().first()

    if not data or datetime.now() > datetime.fromisoformat(data["expires_at"]):
        flash("Link reset kata sandi tidak valid atau sudah kedaluwarsa. Silakan minta link baru ke Admin.")
        return redirect(url_for("login"))

    if request.method == "POST":
        if not validasi_csrf():
            flash("Sesi formulir kedaluwarsa. Silakan muat ulang halaman dan coba lagi.")
            return redirect(url_for("reset_password", token=token))

        pw_baru = request.form.get("password_baru", "").strip()
        konfirmasi_pw = request.form.get("konfirmasi_password", "").strip()

        valid_pw, pesan_pw = validasi_kekuatan_password(pw_baru)
        if not valid_pw:
            flash(pesan_pw)
            return render_template("reset_password.html", user=data, token=token)

        if pw_baru != konfirmasi_pw:
            flash("Konfirmasi kata sandi baru tidak cocok.")
            return render_template("reset_password.html", user=data, token=token)

        pw_hash = generate_password_hash(pw_baru)
        with engine_oltp.begin() as conn:
            updated = conn.execute(text("""
                UPDATE password_reset_tokens
                SET used = 1
                WHERE id_token = :id_tok AND used = 0
            """), {"id_tok": data["id_token"]})
            if updated.rowcount != 1:
                flash("Link reset kata sandi ini sudah digunakan.")
                return redirect(url_for("login"))

            conn.execute(text("UPDATE users SET password = :pw WHERE id_user = :uid"),
                         {"pw": pw_hash, "uid": data["id_user"]})
            conn.execute(text("UPDATE password_reset_tokens SET used = 1 WHERE id_user = :uid"),
                         {"uid": data["id_user"]})

        flash("Kata sandi berhasil diperbarui! Silakan login dengan kata sandi baru Anda.")
        return redirect(url_for("login"))

    return render_template("reset_password.html", user=data, token=token)


@app.route("/logout")
def logout():
    session.clear()
    flash("Anda telah keluar dari sistem.")
    return redirect(url_for("index"))


# ==========================================
# 2. HALAMAN PELANGGAN (KATALOG, ORDER & RIWAYAT)
# ==========================================
def cek_status_po():
    with engine_oltp.connect() as conn:
        batch_row = conn.execute(
            text("SELECT * FROM batch_po WHERE status_aktif = 1 LIMIT 1")
        ).mappings().first()
        if not batch_row:
            return None, False, 0

        batch_info = dict(batch_row)
        tgl_raw = batch_info.get("tanggal_pengiriman")
        try:
            tgl_kirim = pd.to_datetime(tgl_raw).date() if tgl_raw else None
        except Exception:
            tgl_kirim = None

        terpakai = conn.execute(text("""
            SELECT COALESCE(SUM(d.qty), 0) AS terpakai
            FROM detail_pesanan d
            JOIN pesanan p ON d.id_pesanan = p.id_pesanan
            WHERE p.id_batch = :id_batch AND p.status_pesanan != 'Dibatalkan'
        """), {"id_batch": batch_info["id_batch"]}).scalar() or 0

        sisa_slot = max(0, int(batch_info["kuota_slot"]) - int(terpakai))
        po_buka = bool(tgl_kirim and date.today() < tgl_kirim and sisa_slot > 0)
        return batch_info, po_buka, sisa_slot


@app.route("/", methods=["GET"])
def index():
    df_produk = pd.read_sql("SELECT * FROM produk", engine_oltp)
    batch_info, po_buka, sisa_slot = cek_status_po()
    produk_list = df_produk.to_dict(orient="records")

    daftar_alamat = []
    with engine_oltp.connect() as conn:
        admin_telp = conn.execute(
            text("SELECT no_telepon FROM users WHERE role = 'admin' ORDER BY id_user ASC LIMIT 1")
        ).scalar()
        if "user_id" in session:
            raw_alamat = conn.execute(
                text("SELECT alamat_tersimpan FROM users WHERE id_user = :uid"),
                {"uid": session["user_id"]}
            ).scalar()
            if raw_alamat:
                try:
                    parsed = json.loads(raw_alamat)
                    daftar_alamat = parsed if isinstance(parsed, list) else [str(parsed)]
                except Exception:
                    daftar_alamat = [raw_alamat]

    nomor_admin = (admin_telp or "").strip()
    if nomor_admin == "-":
        nomor_admin = ""

    return render_template("index.html", produk_list=produk_list, batch=batch_info,
                           tampilkan_po=po_buka, po_buka=po_buka, sisa_slot=sisa_slot,
                           daftar_alamat=daftar_alamat, nomor_admin=nomor_admin,
                           batas_batal_menit=BATAS_BATAL_MENIT)


@app.route("/checkout", methods=["POST"])
def checkout():
    if "user_id" not in session:
        return {"status": "error", "message": "Silakan login terlebih dahulu sebelum memesan."}, 401

    data = request.get_json(silent=True) or {}
    items = data.get("items", [])
    nama = str(data.get("nama", "")).strip()[:100]
    telp = str(data.get("no_telepon", "")).strip()
    antar = str(data.get("metode_pengantaran", "")).strip()
    alamat = str(data.get("alamat_pengantaran", "")).strip()[:500]
    catatan = str(data.get("catatan", "")).strip()[:300]

    if not isinstance(items, list) or not items:
        return {"status": "error", "message": "Keranjang masih kosong."}, 400
    if not nama or not telp or not antar:
        return {"status": "error", "message": "Nama, Nomor Telepon, dan Metode Pengantaran wajib diisi."}, 400
    if not VALID_TELP.fullmatch(telp):
        return {"status": "error", "message": "Format nomor telepon tidak valid."}, 400
    if antar not in ("Delivery", "Pickup"):
        return {"status": "error", "message": "Metode pengantaran tidak valid."}, 400

    if antar == "Delivery":
        if not alamat:
            return {"status": "error", "message": "Alamat pengantaran wajib diisi untuk metode Delivery."}, 400
    else:
        alamat = ""

    validated_items = []
    for item in items:
        if not isinstance(item, dict):
            return {"status": "error", "message": "Format item pesanan tidak valid."}, 400
        try:
            id_produk = int(item.get("id_produk"))
            qty = int(item.get("qty"))
        except (TypeError, ValueError):
            return {"status": "error", "message": "ID produk atau jumlah pesanan tidak valid."}, 400

        if qty < 1 or qty > 100:
            return {"status": "error", "message": "Jumlah pesanan per menu harus antara 1 sampai 100."}, 400

        validated_items.append({
            "id_produk": id_produk,
            "varian_gula": str(item.get("varian_gula", "-")).strip()[:30] or "-",
            "varian_es": str(item.get("varian_es", "-")).strip()[:30] or "-",
            "qty": qty,
        })

    # Penguncian tulis SQLite (BEGIN IMMEDIATE) agar pengecekan kuota dan penyimpanan atomik
    raw_conn = sqlite3.connect(DB_OLTP_PATH, timeout=15, isolation_level=None)
    raw_conn.row_factory = sqlite3.Row
    try:
        cur = raw_conn.cursor()
        cur.execute("BEGIN IMMEDIATE")

        batch_row = cur.execute(
            "SELECT * FROM batch_po WHERE status_aktif = 1 LIMIT 1"
        ).fetchone()
        if not batch_row:
            cur.execute("ROLLBACK")
            return {"status": "error", "message": "Maaf, belum ada batch Pre-Order (PO) yang aktif."}, 400

        tgl_raw = batch_row["tanggal_pengiriman"]
        try:
            tgl_kirim = pd.to_datetime(tgl_raw).date() if tgl_raw else None
        except Exception:
            tgl_kirim = None

        terpakai = cur.execute("""
            SELECT COALESCE(SUM(d.qty), 0) AS terpakai
            FROM detail_pesanan d
            JOIN pesanan p ON d.id_pesanan = p.id_pesanan
            WHERE p.id_batch = ? AND p.status_pesanan != 'Dibatalkan'
        """, (batch_row["id_batch"],)).fetchone()[0] or 0

        sisa_slot = max(0, int(batch_row["kuota_slot"]) - int(terpakai))
        po_buka = bool(tgl_kirim and date.today() < tgl_kirim and sisa_slot > 0)
        if not po_buka:
            cur.execute("ROLLBACK")
            return {"status": "error", "message": "Maaf, pemesanan Pre-Order (PO) untuk batch ini sudah ditutup."}, 400

        total_qty = sum(item["qty"] for item in validated_items)
        if total_qty > sisa_slot:
            cur.execute("ROLLBACK")
            return {"status": "error", "message": f"Sisa slot PO hanya tersisa {sisa_slot} item."}, 400

        total_bayar = 0
        for item in validated_items:
            produk_row = cur.execute(
                "SELECT harga_jual FROM produk WHERE id_produk = ?",
                (item["id_produk"],)
            ).fetchone()
            if not produk_row:
                cur.execute("ROLLBACK")
                return {"status": "error", "message": "Salah satu produk tidak ditemukan di katalog."}, 400
            subtotal = int(produk_row["harga_jual"]) * item["qty"]
            item["subtotal"] = subtotal
            total_bayar += subtotal

        cur.execute("""
            INSERT INTO pesanan (id_batch, id_user, nama_pelanggan, no_telepon, metode_pengantaran, alamat_pengantaran, metode_pembayaran, catatan, total_bayar, status_pesanan)
            VALUES (?, ?, ?, ?, ?, ?, 'Tunai', ?, ?, 'Menunggu Konfirmasi')
        """, (
            batch_row["id_batch"],
            session["user_id"],
            nama,
            telp,
            antar,
            alamat,
            catatan,
            total_bayar
        ))
        id_pesanan_baru = cur.lastrowid

        for item in validated_items:
            cur.execute("""
                INSERT INTO detail_pesanan (id_pesanan, id_produk, varian_gula, varian_es, qty, subtotal)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                id_pesanan_baru,
                item["id_produk"],
                item["varian_gula"],
                item["varian_es"],
                item["qty"],
                item["subtotal"]
            ))

        if antar == "Delivery" and alamat:
            row_alamat = cur.execute(
                "SELECT alamat_tersimpan FROM users WHERE id_user = ?",
                (session["user_id"],)
            ).fetchone()
            raw_alamat = row_alamat[0] if row_alamat else None
            try:
                parsed = json.loads(raw_alamat) if raw_alamat else []
                list_alamat = parsed if isinstance(parsed, list) else [str(parsed)]
            except Exception:
                list_alamat = [raw_alamat] if raw_alamat else []

            if alamat not in list_alamat:
                list_alamat.insert(0, alamat)
                list_alamat = list_alamat[:5]
                cur.execute(
                    "UPDATE users SET alamat_tersimpan = ? WHERE id_user = ?",
                    (json.dumps(list_alamat), session["user_id"])
                )

        cur.execute("COMMIT")
    except sqlite3.OperationalError:
        if raw_conn.in_transaction:
            raw_conn.execute("ROLLBACK")
        return {"status": "error", "message": "Server sedang sibuk memproses pesanan lain. Silakan coba beberapa detik lagi."}, 503
    except Exception:
        if raw_conn.in_transaction:
            raw_conn.execute("ROLLBACK")
        raise
    finally:
        raw_conn.close()

    return {
        "status": "success",
        "id_pesanan": id_pesanan_baru,
        "total_bayar": total_bayar,
        "nama_pelanggan": nama,
        "metode_pengantaran": antar,
    }


@app.route("/riwayat")
def riwayat_pesanan():
    if "user_id" not in session:
        flash("Silakan login terlebih dahulu untuk melihat riwayat pesanan Anda.")
        return redirect(url_for("login"))

    query = text("""
        SELECT p.*, b.nama_batch, b.jadwal_kirim,
               GROUP_CONCAT(pr.nama_produk || ' (' || d.qty || 'x - ' || d.varian_gula || ', ' || d.varian_es || ')', ', ') AS rincian_menu
        FROM pesanan p
        LEFT JOIN batch_po b ON p.id_batch = b.id_batch
        LEFT JOIN detail_pesanan d ON p.id_pesanan = d.id_pesanan
        LEFT JOIN produk pr ON d.id_produk = pr.id_produk
        WHERE p.id_user = :uid
        GROUP BY p.id_pesanan
        ORDER BY p.tanggal_pesan DESC, p.id_pesanan DESC
    """)
    with engine_oltp.connect() as conn:
        df = pd.read_sql(query, conn, params={"uid": session["user_id"]})

    sekarang = datetime.now()
    pesanan_menunggu = []
    pesanan_diproses = []
    pesanan_selesai = []
    pesanan_dibatalkan = []

    for row in df.to_dict(orient="records"):
        status = row.get("status_pesanan") or "Menunggu Konfirmasi"
        row["bisa_batal"] = False
        row["sisa_detik_batal"] = 0
        row["alasan_tidak_batal"] = ""

        if status == "Menunggu Konfirmasi":
            try:
                tgl_str = str(row["tanggal_pesan"])[:19].replace("T", " ")
                tgl_pesan = datetime.strptime(tgl_str, "%Y-%m-%d %H:%M:%S")
                batas_waktu = tgl_pesan + timedelta(minutes=BATAS_BATAL_MENIT)
                sisa_detik = int((batas_waktu - sekarang).total_seconds())
                if sisa_detik > 0:
                    row["bisa_batal"] = True
                    row["sisa_detik_batal"] = sisa_detik
                else:
                    row["alasan_tidak_batal"] = f"Batas pembatalan {BATAS_BATAL_MENIT} menit telah lewat."
            except Exception:
                row["alasan_tidak_batal"] = "Waktu pesanan tidak dapat diverifikasi."
            pesanan_menunggu.append(row)
        elif status in ("Diproses", "Selesai Dibuat"):
            row["alasan_tidak_batal"] = "Pesanan sudah mulai diproses oleh admin."
            pesanan_diproses.append(row)
        elif status == "Pesanan Selesai":
            pesanan_selesai.append(row)
        elif status == "Dibatalkan":
            pesanan_dibatalkan.append(row)
        else:
            pesanan_menunggu.append(row)

    active_tab = request.args.get("tab", "menunggu")
    if active_tab not in ("menunggu", "diproses", "selesai", "dibatalkan"):
        active_tab = "menunggu"

    return render_template(
        "riwayat.html",
        pesanan_menunggu=pesanan_menunggu,
        pesanan_diproses=pesanan_diproses,
        pesanan_selesai=pesanan_selesai,
        pesanan_dibatalkan=pesanan_dibatalkan,
        batas_batal_menit=BATAS_BATAL_MENIT,
        active_tab=active_tab,
    )


@app.route("/pesanan/batal/<int:id_pesanan>", methods=["POST"])
def batalkan_pesanan_pelanggan(id_pesanan):
    if "user_id" not in session:
        flash("Silakan login terlebih dahulu.")
        return redirect(url_for("login"))

    if not validasi_csrf():
        flash("Sesi formulir kedaluwarsa. Silakan muat ulang halaman dan coba lagi.")
        return redirect(url_for("riwayat_pesanan"))

    with engine_oltp.begin() as conn:
        pesanan = conn.execute(
            text("""
                SELECT id_pesanan, id_user, tanggal_pesan, status_pesanan
                FROM pesanan
                WHERE id_pesanan = :id AND id_user = :uid
                LIMIT 1
            """),
            {"id": id_pesanan, "uid": session["user_id"]},
        ).mappings().first()

        if not pesanan:
            flash("Pesanan tidak ditemukan.")
            return redirect(url_for("riwayat_pesanan"))

        if pesanan["status_pesanan"] != "Menunggu Konfirmasi":
            flash(f"Pesanan #{id_pesanan} tidak dapat dibatalkan karena statusnya sudah '{pesanan['status_pesanan']}'.")
            return redirect(url_for("riwayat_pesanan"))

        try:
            tgl_str = str(pesanan["tanggal_pesan"])[:19].replace("T", " ")
            tgl_pesan = datetime.strptime(tgl_str, "%Y-%m-%d %H:%M:%S")
        except Exception:
            flash("Waktu pemesanan tidak valid untuk pembatalan mandiri. Silakan hubungi admin.")
            return redirect(url_for("riwayat_pesanan"))

        if datetime.now() > tgl_pesan + timedelta(minutes=BATAS_BATAL_MENIT):
            flash(f"Batas waktu pembatalan mandiri ({BATAS_BATAL_MENIT} menit) telah lewat.")
            return redirect(url_for("riwayat_pesanan"))

        updated = conn.execute(
            text("""
                UPDATE pesanan
                SET status_pesanan = 'Dibatalkan',
                    alasan_batal = 'Dibatalkan oleh pelanggan'
                WHERE id_pesanan = :id AND id_user = :uid AND status_pesanan = 'Menunggu Konfirmasi'
            """),
            {"id": id_pesanan, "uid": session["user_id"]},
        )
        if updated.rowcount != 1:
            flash(f"Pesanan #{id_pesanan} tidak dapat dibatalkan karena baru saja diproses admin.")
            return redirect(url_for("riwayat_pesanan"))

    flash(f"Pesanan #{id_pesanan} berhasil dibatalkan. Kuota PO otomatis dikembalikan.")
    return redirect(url_for("riwayat_pesanan", tab="dibatalkan"))


# ==========================================
# 3. PANEL ADMIN TERPADU (KEUANGAN, PO, PRODUK & PELANGGAN)
# ==========================================
@app.route("/admin")
@role_required("admin")
def admin_panel():
    query_pesanan = """
    SELECT p.*, GROUP_CONCAT(pr.nama_produk || ' (' || d.qty || 'x - ' || d.varian_gula || ', ' || d.varian_es || ')', ', ') AS rincian_menu
    FROM pesanan p
    LEFT JOIN detail_pesanan d ON p.id_pesanan = d.id_pesanan
    LEFT JOIN produk pr ON d.id_produk = pr.id_produk
    GROUP BY p.id_pesanan
    ORDER BY p.tanggal_pesan DESC, p.id_pesanan DESC
    """
    pesanan_list = pd.read_sql(query_pesanan, engine_oltp).to_dict(orient="records")
    total_uang_masuk = sum(int(p["total_bayar"] or 0) for p in pesanan_list if p["status_pesanan"] == "Pesanan Selesai")

    produk_list = pd.read_sql("SELECT * FROM produk", engine_oltp).to_dict(orient="records")
    df_batch = pd.read_sql("SELECT * FROM batch_po WHERE status_aktif = 1 LIMIT 1", engine_oltp)
    batch = df_batch.iloc[0].to_dict() if not df_batch.empty else {}
    daftar_gambar = get_static_images()

    pelanggan_list = pd.read_sql(
        "SELECT id_user, nama_lengkap, username, no_telepon FROM users WHERE role = 'pelanggan' ORDER BY id_user DESC",
        engine_oltp
    ).to_dict(orient="records")
    reset_link_info = session.pop("reset_link_info", None)

    return render_template("admin.html", pesanan_list=pesanan_list, total_uang_masuk=total_uang_masuk,
                           produk_list=produk_list, batch=batch, daftar_gambar=daftar_gambar,
                           pelanggan_list=pelanggan_list, reset_link_info=reset_link_info)


@app.route("/admin/status/<int:id_pesanan>", methods=["POST"])
@role_required("admin")
def update_status(id_pesanan):
    if not validasi_csrf():
        flash("Permintaan tidak valid atau sesi kedaluwarsa. Silakan muat ulang halaman.")
        return redirect(url_for("admin_panel"))

    status_baru = request.form.get("status_baru", "").strip()
    status_valid = ["Menunggu Konfirmasi", "Diproses", "Selesai Dibuat", "Pesanan Selesai", "Dibatalkan"]
    if status_baru not in status_valid:
        flash("Status tidak valid.")
        return redirect(url_for("admin_panel"))

    alasan_batal = None
    if status_baru == "Dibatalkan":
        pilihan_alasan = request.form.get("alasan_pilihan", "").strip()
        alasan_lainnya = request.form.get("alasan_lainnya", "").strip()[:250]

        if pilihan_alasan == "Lainnya":
            if not alasan_lainnya:
                flash("Mohon isi alasan pembatalan pada kolom teks.")
                return redirect(url_for("admin_panel"))
            alasan_batal = alasan_lainnya
        elif pilihan_alasan:
            alasan_batal = pilihan_alasan
        else:
            flash("Silakan pilih alasan pembatalan terlebih dahulu.")
            return redirect(url_for("admin_panel"))

    with engine_oltp.begin() as conn:
        updated = conn.execute(
            text("""
                UPDATE pesanan
                SET status_pesanan = :st,
                    alasan_batal = CASE WHEN :st = 'Dibatalkan' THEN :alasan ELSE alasan_batal END
                WHERE id_pesanan = :id AND status_pesanan NOT IN ('Pesanan Selesai', 'Dibatalkan')
            """),
            {"st": status_baru, "alasan": alasan_batal, "id": id_pesanan},
        )
        if updated.rowcount != 1:
            cek = conn.execute(
                text("SELECT status_pesanan FROM pesanan WHERE id_pesanan = :id"),
                {"id": id_pesanan},
            ).scalar()
            if cek:
                flash(f"Pesanan #{id_pesanan} sudah berstatus akhir '{cek}' dan tidak dapat diubah lagi.")
            else:
                flash(f"Pesanan #{id_pesanan} tidak ditemukan.")
            return redirect(url_for("admin_panel"))

    flash(f"Status pesanan #{id_pesanan} diubah menjadi: {status_baru}.")
    return redirect(url_for("admin_panel"))


@app.route("/admin/update-po", methods=["POST"])
@role_required("admin")
def update_po():
    if not validasi_csrf():
        flash("Permintaan tidak valid atau sesi kedaluwarsa. Silakan muat ulang halaman.")
        return redirect(url_for("admin_panel"))

    aksi = request.form.get("aksi", "update").strip()
    nama_batch = request.form.get("nama_batch", "").strip()[:50]
    jadwal_kirim = request.form.get("jadwal_kirim", "").strip()[:50]
    tanggal_pengiriman = request.form.get("tanggal_pengiriman", "").strip()

    try:
        kuota_slot = int(request.form.get("kuota_slot", 20))
        if kuota_slot < 1 or kuota_slot > 10000:
            raise ValueError()
    except ValueError:
        flash("Kuota slot harus berupa angka bulat positif.")
        return redirect(url_for("admin_panel"))

    try:
        date.fromisoformat(tanggal_pengiriman)
    except (TypeError, ValueError):
        flash("Format tanggal pengiriman tidak valid (gunakan YYYY-MM-DD).")
        return redirect(url_for("admin_panel"))

    if not nama_batch or not jadwal_kirim:
        flash("Nama batch dan jadwal kirim wajib diisi.")
        return redirect(url_for("admin_panel"))

    with engine_oltp.begin() as conn:
        batch_aktif = conn.execute(
            text("SELECT id_batch, nama_batch FROM batch_po WHERE status_aktif = 1 LIMIT 1")
        ).mappings().first()

        if aksi == "batch_baru" or not batch_aktif:
            if batch_aktif and nama_batch.lower() == (batch_aktif["nama_batch"] or "").lower():
                flash("Gunakan nama batch yang berbeda untuk membuka batch baru.")
                return redirect(url_for("admin_panel"))

            conn.execute(text("UPDATE batch_po SET status_aktif = 0 WHERE status_aktif = 1"))
            conn.execute(text("""
                INSERT INTO batch_po (nama_batch, jadwal_kirim, tanggal_pengiriman, kuota_slot, status_aktif)
                VALUES (:nb, :jk, :tp, :ks, 1)
            """), {"nb": nama_batch, "jk": jadwal_kirim, "tp": tanggal_pengiriman, "ks": kuota_slot})
            flash(f"Batch baru '{nama_batch}' berhasil dibuka! Data pesanan & BI batch lama tetap aman.")
        else:
            jumlah_pesanan = conn.execute(
                text("SELECT COUNT(*) FROM pesanan WHERE id_batch = :idb"),
                {"idb": batch_aktif["id_batch"]}
            ).scalar() or 0

            if nama_batch != batch_aktif["nama_batch"] and jumlah_pesanan > 0:
                flash(
                    f"Tidak dapat mengubah nama '{batch_aktif['nama_batch']}' karena sudah ada {jumlah_pesanan} pesanan di batch ini. "
                    "Klik tombol '+ Buka sebagai Batch Baru' agar riwayat batch lama tidak berubah."
                )
                return redirect(url_for("admin_panel"))

            conn.execute(text("""
                UPDATE batch_po
                SET nama_batch = :nb, jadwal_kirim = :jk, tanggal_pengiriman = :tp, kuota_slot = :ks
                WHERE id_batch = :idb
            """), {"nb": nama_batch, "jk": jadwal_kirim, "tp": tanggal_pengiriman, "ks": kuota_slot,
                   "idb": batch_aktif["id_batch"]})
            flash("Jadwal PO, Tanggal Hari H & Kuota Slot batch saat ini berhasil diperbarui!")

    return redirect(url_for("admin_panel"))


@app.route("/admin/tambah-produk", methods=["POST"])
@role_required("admin")
def tambah_produk():
    if not validasi_csrf():
        flash("Permintaan tidak valid atau sesi kedaluwarsa. Silakan muat ulang halaman.")
        return redirect(url_for("admin_panel"))

    nama = request.form.get("nama_produk", "").strip()[:100]
    kategori = request.form.get("kategori", "").strip()
    deskripsi = request.form.get("deskripsi", "").strip()[:1000]
    komposisi = request.form.get("komposisi", "").strip()[:1000]
    is_best = 1 if request.form.get("is_best_seller") else 0

    if not nama or kategori not in ("Minuman", "Makanan"):
        flash("Nama produk wajib diisi dan kategori harus Minuman atau Makanan.")
        return redirect(url_for("admin_panel"))

    try:
        harga_jual = int(request.form.get("harga_jual", 0))
        harga_modal = int(request.form.get("harga_modal", 0))
        if harga_jual < 0 or harga_modal < 0:
            raise ValueError()
    except ValueError:
        flash("Harga jual dan harga modal harus berupa angka bulat tidak negatif.")
        return redirect(url_for("admin_panel"))

    file_upload = request.files.get("gambar_baru")
    gambar_pilihan = os.path.basename(request.form.get("gambar_lama", "").strip())

    if file_upload and file_upload.filename != "":
        if not allowed_file(file_upload.filename) or not validasi_gambar_asli(file_upload):
            flash("File yang diunggah harus berupa gambar asli (PNG, JPG, JPEG, WEBP, atau GIF).")
            return redirect(url_for("admin_panel"))

        nama_file_aman = secure_filename(file_upload.filename)
        if not nama_file_aman or "." not in nama_file_aman:
            flash("Nama file gambar tidak valid.")
            return redirect(url_for("admin_panel"))

        target_path = os.path.join(UPLOAD_FOLDER, nama_file_aman)
        if os.path.exists(target_path):
            stem, ext = os.path.splitext(nama_file_aman)
            nama_file_aman = f"{stem}_{secrets.token_hex(4)}{ext}"
            target_path = os.path.join(UPLOAD_FOLDER, nama_file_aman)

        file_upload.save(target_path)
        gambar_final = nama_file_aman
    elif gambar_pilihan and gambar_pilihan in get_static_images():
        gambar_final = gambar_pilihan
    else:
        gambar_final = "nesmilk.jpeg"

    with engine_oltp.begin() as conn:
        conn.execute(text("""
            INSERT INTO produk (nama_produk, kategori, deskripsi, komposisi, harga_jual, harga_modal, is_best_seller, gambar)
            VALUES (:nama, :kat, :desk, :komp, :hj, :hm, :best, :img)
        """), {
            "nama": nama, "kat": kategori, "desk": deskripsi, "komp": komposisi,
            "hj": harga_jual, "hm": harga_modal, "best": is_best, "img": gambar_final
        })

    flash(f"Produk baru '{nama}' berhasil ditambahkan dengan gambar '{gambar_final}'!")
    return redirect(url_for("admin_panel"))


@app.route("/admin/hapus-produk/<int:id_produk>", methods=["POST"])
@role_required("admin")
def hapus_produk(id_produk):
    if not validasi_csrf():
        flash("Permintaan tidak valid atau sesi kedaluwarsa. Silakan muat ulang halaman.")
        return redirect(url_for("admin_panel"))

    with engine_oltp.begin() as conn:
        conn.execute(text("DELETE FROM produk WHERE id_produk = :id"), {"id": id_produk})
    flash("Produk berhasil dihapus dari katalog.")
    return redirect(url_for("admin_panel"))


# ==========================================
# 4. ETL & DASHBOARD BI (KHUSUS ADMIN)
# ==========================================
@app.route("/run-etl", methods=["POST"])
@role_required("admin")
def run_etl_route():
    if not validasi_csrf():
        flash("Permintaan tidak valid atau sesi kedaluwarsa. Silakan muat ulang halaman.")
        return redirect(url_for("admin_panel"))

    pesan = jalankan_etl()
    flash(pesan)
    return redirect(url_for("dashboard"))


@app.route("/dashboard")
@role_required("admin")
def dashboard():
    query_olap = """
    SELECT f.tanggal, p.nama_produk, p.kategori, pg.metode_pengantaran, pg.metode_pembayaran,
           f.nama_batch, f.varian_gula, f.qty_terjual, f.total_omzet, f.total_profit
    FROM fact_penjualan f
    JOIN dim_produk p ON f.id_produk = p.id_produk
    JOIN dim_pengiriman pg ON f.id_pengiriman = pg.id_pengiriman
    """
    try:
        df = pd.read_sql(query_olap, engine_dw)
    except Exception:
        df = pd.DataFrame()

    if df.empty:
        return render_template("dashboard.html", kosong=True, total_omzet=0, total_profit=0, total_qty=0,
                               chart_produk="", chart_kategori="", chart_pengiriman="", tabel_fakta=[])

    total_omzet = int(df["total_omzet"].sum())
    total_profit = int(df["total_profit"].sum())
    total_qty = int(df["qty_terjual"].sum())

    df_prod = df.groupby("nama_produk", as_index=False)[["total_omzet", "total_profit"]].sum()
    fig_prod = px.bar(df_prod, x="nama_produk", y=["total_omzet", "total_profit"], barmode="group",
                      title="Perbandingan Omzet vs Profit per Menu",
                      color_discrete_sequence=["#3E2723", "#D4E157"])
    chart_produk = pio.to_html(fig_prod, full_html=False)

    df_kat = df.groupby("kategori", as_index=False)["qty_terjual"].sum()
    fig_kat = px.pie(df_kat, names="kategori", values="qty_terjual", hole=0.45,
                     title="Proporsi Penjualan (Minuman vs Makanan)",
                     color_discrete_sequence=["#4E342E", "#A1887F"])
    chart_kategori = pio.to_html(fig_kat, full_html=False)

    df_kirim = df.groupby("metode_pengantaran", as_index=False)["total_omzet"].sum()
    fig_kirim = px.bar(df_kirim, x="metode_pengantaran", y="total_omzet",
                       title="Omzet Berdasarkan Metode Pengantaran",
                       color_discrete_sequence=["#5D4037"])
    chart_pengiriman = pio.to_html(fig_kirim, full_html=False)

    tabel_fakta = df.to_dict(orient="records")
    return render_template("dashboard.html", kosong=False, total_omzet=total_omzet, total_profit=total_profit,
                           total_qty=total_qty, chart_produk=chart_produk, chart_kategori=chart_kategori,
                           chart_pengiriman=chart_pengiriman, tabel_fakta=tabel_fakta)


if __name__ == "__main__":
    app.run(debug=False)