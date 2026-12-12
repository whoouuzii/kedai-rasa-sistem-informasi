import os
import re
import json
from datetime import date
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
import pandas as pd
import plotly.express as px
import plotly.io as pio
from sqlalchemy import create_engine, text
from etl import jalankan_etl

app = Flask(__name__)
app.secret_key = "kedai_rasa_secret_key_2026"

UPLOAD_FOLDER = os.path.join(app.root_path, "static", "img")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}

DB_USER = os.getenv("DB_USER", "root")
DB_PASS = os.getenv("DB_PASS", "")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_OLTP = os.getenv("DB_OLTP", "db_kedai_rasa_oltp")
DB_DW   = os.getenv("DB_DW", "db_kedai_rasa_dw")

engine_oltp = create_engine(f"mysql+mysqlconnector://{DB_USER}:{DB_PASS}@{DB_HOST}/{DB_OLTP}")
engine_dw   = create_engine(f"mysql+mysqlconnector://{DB_USER}:{DB_PASS}@{DB_HOST}/{DB_DW}")


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def get_static_images():
    if not os.path.exists(UPLOAD_FOLDER):
        return []
    return sorted([f for f in os.listdir(UPLOAD_FOLDER) if allowed_file(f)])


def is_hashed(pw):
    return isinstance(pw, str) and (pw.startswith("scrypt:") or pw.startswith("pbkdf2:"))

def validasi_kekuatan_password(pw):
    if len(pw) < 8:
        return False, "Password minimal harus 8 karakter."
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
                flash("Akses ditolak! Halaman ini khusus untuk Admin Kedai Rasa.")
                return redirect(url_for("index"))
            return fn(*args, **kwargs)
        return decorated_view
    return wrapper


# ==========================================
# 1. AUTHENTICATION & KELOLA PROFIL
# ==========================================
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        with engine_oltp.connect() as conn:
            user = conn.execute(
                text("SELECT * FROM users WHERE username = :u"),
                {"u": username}
            ).mappings().first()

        if user:
            stored_pw = user["password"]
            valid = False

            if is_hashed(stored_pw):
                valid = check_password_hash(stored_pw, password)
            else:
                # Kompatibilitas akun lama sebelum di-hash -> otomatis di-hash saat login berhasil
                if stored_pw == password:
                    valid = True
                    new_hash = generate_password_hash(password)
                    with engine_oltp.begin() as conn:
                        conn.execute(
                            text("UPDATE users SET password = :pw WHERE id_user = :uid"),
                            {"pw": new_hash, "uid": user["id_user"]}
                        )

            if valid:
                session["user_id"] = user["id_user"]
                session["nama_lengkap"] = user["nama_lengkap"]
                session["username"] = user["username"]
                session["no_telepon"] = user["no_telepon"] or ""
                session["role"] = user["role"]

                if user["role"] == "admin":
                    flash(f"Selamat datang, {user['nama_lengkap']} (Admin)!")
                    return redirect(url_for("admin_panel"))
                else:
                    flash(f"Selamat datang, {user['nama_lengkap']}!")
                    return redirect(url_for("index"))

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

        with engine_oltp.connect() as conn:
            # Cek apakah username baru sudah dipakai user lain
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

        # Jika user mengisi password baru, validasi password lama dan konfirmasi
        if pw_baru or pw_lama or konfirmasi_pw:
            if not pw_lama or not pw_baru or not konfirmasi_pw:
                flash("Untuk mengganti password, isi Password Lama, Password Baru, dan Konfirmasi Password.")
                return redirect(url_for("kelola_profil"))

            stored_pw = user_db["password"]
            cocok = check_password_hash(stored_pw, pw_lama) if is_hashed(stored_pw) else (stored_pw == pw_lama)
            if not cocok:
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
            # Jika tidak mengganti password, pastikan password lama tetap tersimpan dalam format hash
            stored_pw = user_db["password"]
            password_final = stored_pw if is_hashed(stored_pw) else generate_password_hash(stored_pw)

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


@app.route("/logout")
def logout():
    session.clear()
    flash("Anda telah keluar dari sistem.")
    return redirect(url_for("index"))


# ==========================================
# 2. HALAMAN PELANGGAN (KATALOG, ORDER & RIWAYAT)
# ==========================================
def cek_status_po():
    df_batch = pd.read_sql("SELECT * FROM batch_po WHERE status_aktif = 1 LIMIT 1", engine_oltp)
    if df_batch.empty:
        return None, False, 0

    batch_info = df_batch.iloc[0].to_dict()
    tgl_kirim = pd.to_datetime(batch_info.get("tanggal_pengiriman")).date() if batch_info.get("tanggal_pengiriman") else None

    q_terpakai = text("""
        SELECT COALESCE(SUM(d.qty), 0) AS terpakai
        FROM detail_pesanan d
        JOIN pesanan p ON d.id_pesanan = p.id_pesanan
        WHERE p.id_batch = :id_batch AND p.status_pesanan != 'Dibatalkan'
    """)
    with engine_oltp.connect() as conn:
        terpakai = conn.execute(q_terpakai, {"id_batch": batch_info["id_batch"]}).scalar()

    sisa_slot = max(0, int(batch_info["kuota_slot"]) - int(terpakai))
    po_buka = bool(tgl_kirim and date.today() < tgl_kirim and sisa_slot > 0)
    return batch_info, po_buka, sisa_slot


@app.route("/", methods=["GET"])
def index():
    df_produk = pd.read_sql("SELECT * FROM produk", engine_oltp)
    batch_info, po_buka, sisa_slot = cek_status_po()
    produk_list = df_produk.to_dict(orient="records")

    daftar_alamat = []
    if "user_id" in session:
        with engine_oltp.connect() as conn:
            raw_alamat = conn.execute(
                text("SELECT alamat_tersimpan FROM users WHERE id_user = :uid"),
                {"uid": session["user_id"]}
            ).scalar()
        if raw_alamat:
            try:
                daftar_alamat = json.loads(raw_alamat)
            except Exception:
                daftar_alamat = [raw_alamat]

    return render_template("index.html", produk_list=produk_list, batch=batch_info,
                           tampilkan_po=po_buka, po_buka=po_buka, sisa_slot=sisa_slot,
                           daftar_alamat=daftar_alamat)


@app.route("/checkout", methods=["POST"])
def checkout():
    if "user_id" not in session:
        return {"status": "error", "message": "Silakan login terlebih dahulu sebelum memesan."}, 401

    batch_info, po_buka, sisa_slot = cek_status_po()
    if not po_buka:
        return {"status": "error", "message": "Maaf, pemesanan Pre-Order (PO) untuk batch ini sudah ditutup."}, 400

    data = request.get_json()
    items = data.get("items", [])
    nama = data.get("nama", "").strip()
    telp = data.get("no_telepon", "").strip()
    antar = data.get("metode_pengantaran", "").strip()
    alamat = data.get("alamat_pengantaran", "").strip()
    catatan = data.get("catatan", "").strip()

    if not items:
        return {"status": "error", "message": "Keranjang masih kosong."}, 400
    if not nama or not telp or not antar:
        return {"status": "error", "message": "Nama, Nomor Telepon, dan Metode Pengantaran wajib diisi."}, 400

    if antar == "Delivery":
        if not alamat:
            return {"status": "error", "message": "Alamat pengantaran wajib diisi untuk metode Delivery."}, 400
    else:
        alamat = ""

    total_qty = sum(int(item["qty"]) for item in items)
    if total_qty > sisa_slot:
        return {"status": "error", "message": f"Sisa slot PO hanya tersisa {sisa_slot} item."}, 400

    total_bayar = sum(item["harga"] * item["qty"] for item in items)

    with engine_oltp.begin() as conn:
        res = conn.execute(text("""
            INSERT INTO pesanan (id_batch, id_user, nama_pelanggan, no_telepon, metode_pengantaran, alamat_pengantaran, metode_pembayaran, catatan, total_bayar, status_pesanan)
            VALUES (:id_batch, :id_user, :nama, :telp, :antar, :alamat, 'Tunai', :catatan, :total, 'Menunggu Konfirmasi')
        """), {
            "id_batch": batch_info["id_batch"],
            "id_user": session["user_id"],
            "nama": nama,
            "telp": telp,
            "antar": antar,
            "alamat": alamat,
            "catatan": catatan,
            "total": total_bayar
        })
        id_pesanan_baru = res.lastrowid

        for item in items:
            conn.execute(text("""
                INSERT INTO detail_pesanan (id_pesanan, id_produk, varian_gula, varian_es, qty, subtotal)
                VALUES (:id_pesanan, :id_produk, :gula, :es, :qty, :subtotal)
            """), {
                "id_pesanan": id_pesanan_baru,
                "id_produk": item["id_produk"],
                "gula": item.get("varian_gula", "-"),
                "es": item.get("varian_es", "-"),
                "qty": item["qty"],
                "subtotal": item["harga"] * item["qty"]
            })

        if antar == "Delivery" and alamat:
            raw_alamat = conn.execute(
                text("SELECT alamat_tersimpan FROM users WHERE id_user = :uid"),
                {"uid": session["user_id"]}
            ).scalar()
            try:
                list_alamat = json.loads(raw_alamat) if raw_alamat else []
            except Exception:
                list_alamat = [raw_alamat] if raw_alamat else []

            if alamat not in list_alamat:
                list_alamat.insert(0, alamat)
                list_alamat = list_alamat[:5]
                conn.execute(
                    text("UPDATE users SET alamat_tersimpan = :al WHERE id_user = :uid"),
                    {"al": json.dumps(list_alamat), "uid": session["user_id"]}
                )

    return {"status": "success", "id_pesanan": id_pesanan_baru}


@app.route("/riwayat")
def riwayat_pesanan():
    if "user_id" not in session:
        flash("Silakan login terlebih dahulu untuk melihat riwayat pesanan Anda.")
        return redirect(url_for("login"))

    query = text("""
        SELECT p.*, b.nama_batch, b.jadwal_kirim,
               GROUP_CONCAT(CONCAT(pr.nama_produk, ' (', d.qty, 'x - ', d.varian_gula, ', ', d.varian_es, ')') SEPARATOR ', ') AS rincian_menu
        FROM pesanan p
        LEFT JOIN batch_po b ON p.id_batch = b.id_batch
        LEFT JOIN detail_pesanan d ON p.id_pesanan = d.id_pesanan
        LEFT JOIN produk pr ON d.id_produk = pr.id_produk
        WHERE p.id_user = :uid
        GROUP BY p.id_pesanan
        ORDER BY p.tanggal_pesan DESC
    """)
    with engine_oltp.connect() as conn:
        df = pd.read_sql(query, conn, params={"uid": session["user_id"]})

    pesanan_list = df.to_dict(orient="records")
    return render_template("riwayat.html", pesanan_list=pesanan_list)


# ==========================================
# 3. PANEL ADMIN TERPADU (KEUANGAN, PO & PRODUK)
# ==========================================
@app.route("/admin")
@role_required("admin")
def admin_panel():
    query_pesanan = """
    SELECT p.*, GROUP_CONCAT(CONCAT(pr.nama_produk, ' (', d.qty, 'x - ', d.varian_gula, ', ', d.varian_es, ')') SEPARATOR ', ') AS rincian_menu
    FROM pesanan p
    LEFT JOIN detail_pesanan d ON p.id_pesanan = d.id_pesanan
    LEFT JOIN produk pr ON d.id_produk = pr.id_produk
    GROUP BY p.id_pesanan
    ORDER BY p.tanggal_pesan DESC
    """
    pesanan_list = pd.read_sql(query_pesanan, engine_oltp).to_dict(orient="records")
    total_uang_masuk = sum(int(p["total_bayar"]) for p in pesanan_list if p["status_pesanan"] == "Pesanan Selesai")

    produk_list = pd.read_sql("SELECT * FROM produk", engine_oltp).to_dict(orient="records")
    df_batch = pd.read_sql("SELECT * FROM batch_po WHERE status_aktif = 1 LIMIT 1", engine_oltp)
    batch = df_batch.iloc[0].to_dict() if not df_batch.empty else {}
    daftar_gambar = get_static_images()

    return render_template("admin.html", pesanan_list=pesanan_list, total_uang_masuk=total_uang_masuk,
                           produk_list=produk_list, batch=batch, daftar_gambar=daftar_gambar)


@app.route("/admin/status/<int:id_pesanan>/<path:status_baru>")
@role_required("admin")
def update_status(id_pesanan, status_baru):
    status_valid = ["Menunggu Konfirmasi", "Diproses", "Selesai Dibuat", "Pesanan Selesai", "Dibatalkan"]
    if status_baru not in status_valid:
        flash("Status tidak valid.")
        return redirect(url_for("admin_panel"))

    with engine_oltp.begin() as conn:
        conn.execute(text("UPDATE pesanan SET status_pesanan = :st WHERE id_pesanan = :id"), {"st": status_baru, "id": id_pesanan})
    flash(f"Status pesanan #{id_pesanan} diubah menjadi: {status_baru}.")
    return redirect(url_for("admin_panel"))


@app.route("/admin/update-po", methods=["POST"])
@role_required("admin")
def update_po():
    nama_batch = request.form.get("nama_batch")
    jadwal_kirim = request.form.get("jadwal_kirim")
    tanggal_pengiriman = request.form.get("tanggal_pengiriman")
    kuota_slot = int(request.form.get("kuota_slot", 20))

    with engine_oltp.begin() as conn:
        conn.execute(text("""
            UPDATE batch_po
            SET nama_batch = :nb, jadwal_kirim = :jk, tanggal_pengiriman = :tp, kuota_slot = :ks
            WHERE status_aktif = 1
        """), {"nb": nama_batch, "jk": jadwal_kirim, "tp": tanggal_pengiriman, "ks": kuota_slot})

    flash("Jadwal PO, Tanggal Hari H & Kuota Slot berhasil diperbarui!")
    return redirect(url_for("admin_panel"))


@app.route("/admin/tambah-produk", methods=["POST"])
@role_required("admin")
def tambah_produk():
    nama = request.form.get("nama_produk")
    kategori = request.form.get("kategori")
    deskripsi = request.form.get("deskripsi")
    komposisi = request.form.get("komposisi", "")
    harga_jual = int(request.form.get("harga_jual", 0))
    harga_modal = int(request.form.get("harga_modal", 0))
    is_best = 1 if request.form.get("is_best_seller") else 0

    file_upload = request.files.get("gambar_baru")
    gambar_pilihan = request.form.get("gambar_lama", "").strip()

    if file_upload and file_upload.filename != "" and allowed_file(file_upload.filename):
        nama_file_aman = secure_filename(file_upload.filename)
        file_upload.save(os.path.join(UPLOAD_FOLDER, nama_file_aman))
        gambar_final = nama_file_aman
    elif gambar_pilihan:
        gambar_final = gambar_pilihan
    else:
        gambar_final = "nesmilk.jpg"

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


@app.route("/admin/hapus-produk/<int:id_produk>")
@role_required("admin")
def hapus_produk(id_produk):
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
    app.run(debug=True)