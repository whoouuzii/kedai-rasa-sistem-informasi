import os
import re
import getpass
import sqlite3
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "database")
os.makedirs(DB_DIR, exist_ok=True)

OLTP_PATH = os.path.join(DB_DIR, "kedai_rasa_oltp.db")
DW_PATH = os.path.join(DB_DIR, "kedai_rasa_dw.db")


def init_oltp():
    conn = sqlite3.connect(OLTP_PATH)
    cur = conn.cursor()

    cur.executescript("""
    CREATE TABLE IF NOT EXISTS batch_po (
        id_batch INTEGER PRIMARY KEY AUTOINCREMENT,
        nama_batch TEXT,
        jadwal_kirim TEXT,
        kuota_slot INTEGER,
        status_aktif INTEGER DEFAULT 1,
        tanggal_pengiriman TEXT
    );

    CREATE TABLE IF NOT EXISTS detail_pesanan (
        id_detail INTEGER PRIMARY KEY AUTOINCREMENT,
        id_pesanan INTEGER,
        id_produk INTEGER,
        varian_gula TEXT,
        varian_es TEXT,
        qty INTEGER,
        subtotal INTEGER
    );

    CREATE TABLE IF NOT EXISTS pesanan (
        id_pesanan INTEGER PRIMARY KEY AUTOINCREMENT,
        id_batch INTEGER,
        id_user INTEGER,
        tanggal_pesan TEXT DEFAULT (datetime('now', 'localtime')),
        nama_pelanggan TEXT,
        no_telepon TEXT,
        metode_pengantaran TEXT,
        alamat_pengantaran TEXT,
        metode_pembayaran TEXT,
        catatan TEXT,
        total_bayar INTEGER,
        status_pesanan TEXT DEFAULT 'Menunggu Konfirmasi'
    );

    CREATE TABLE IF NOT EXISTS produk (
        id_produk INTEGER PRIMARY KEY AUTOINCREMENT,
        nama_produk TEXT,
        kategori TEXT CHECK(kategori IN ('Minuman', 'Makanan')),
        deskripsi TEXT,
        komposisi TEXT,
        harga_jual INTEGER,
        harga_modal INTEGER,
        is_best_seller INTEGER DEFAULT 0,
        gambar TEXT
    );

    CREATE TABLE IF NOT EXISTS users (
        id_user INTEGER PRIMARY KEY AUTOINCREMENT,
        nama_lengkap TEXT NOT NULL,
        username TEXT NOT NULL UNIQUE,
        password TEXT NOT NULL,
        no_telepon TEXT,
        alamat_tersimpan TEXT,
        role TEXT CHECK(role IN ('admin', 'pelanggan')) DEFAULT 'pelanggan'
    );

    CREATE TABLE IF NOT EXISTS password_reset_tokens (
        id_token INTEGER PRIMARY KEY AUTOINCREMENT,
        id_user INTEGER NOT NULL,
        token_hash TEXT NOT NULL UNIQUE,
        expires_at TEXT NOT NULL,
        used INTEGER DEFAULT 0
    );
    """)

    # Isi data awal batch_po jika masih kosong
    cur.execute("SELECT COUNT(*) FROM batch_po")
    if cur.fetchone()[0] == 0:
        cur.execute("""
            INSERT INTO batch_po (id_batch, nama_batch, jadwal_kirim, kuota_slot, status_aktif, tanggal_pengiriman)
            VALUES (1, 'Batch #1', 'Pengiriman Jumat Ini', 20, 1, '2026-12-26')
        """)

    # Isi data awal produk jika masih kosong (pakai file .jpeg terbaru)
    cur.execute("SELECT COUNT(*) FROM produk")
    if cur.fetchone()[0] == 0:
        produk_awal = [
            (1, 'Nesmilk', 'Minuman', 'Perpaduan antara kopi dengan susu yang membuat rasa kopi menjadi lebih creamy dan nikmat',
             '100% Biji Kopi Arabika-Robusta Lokal Kurasi, Susu UHT Full Cream, Gula Aren Organik, Es Batu Kristal.', 10000, 4500, 1, 'nesmilk.jpeg'),
            (2, 'Nana Crispy Coklat', 'Makanan', 'Pisang renyah luar dalam dengan lumeran sauce cokelat manis melimpah',
             'Pisang Kepok Pilihan, Tepung Crispy Rahasia Kedai Teman Rasa, Glaze Cokelat Belgia Lumer, Taburan Crumble Cokelat.', 15000, 7000, 0, 'pisang.jpeg'),
            (3, 'Nana Crispy Strawberry', 'Makanan', 'Pisang goreng balut tepung crispy disiram glazur rasa strawberry yang segar',
             'Pisang Kepok Pilihan, Tepung Crispy Renyah, Glaze Stroberi Segar, Potongan Buah Stroberi Kering.', 15000, 7000, 0, 'stpsg.jpeg'),
            (4, 'Nana Crispy Tiramisu', 'Makanan', 'Renyahnya pisang berpadu lezatnya rasa tiramisu khas cafe',
             'Pisang Kepok Pilihan, Tepung Crispy Renyah, Krim Keju Mascarpone Tiramisu, Bubuk Kakao.', 15000, 7500, 0, 'pisang.jpeg'),
        ]
        cur.executemany("""
            INSERT INTO produk (id_produk, nama_produk, kategori, deskripsi, komposisi, harga_jual, harga_modal, is_best_seller, gambar)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, produk_awal)

    # Migrasi aman: ganti nama file foto lama (.jpg) ke foto baru (.jpeg) pada DB yang sudah ada
    migrasi_gambar = [
        ("nesmilk.jpeg", "nesmilk.jpg"),
        ("pisang.jpeg", "nana_coklat.jpg"),
        ("stpsg.jpeg", "nana_strawberry.jpg"),
        ("pisang.jpeg", "nana_tiramisu.jpg"),
    ]
    cur.executemany("UPDATE produk SET gambar = ? WHERE gambar = ?", migrasi_gambar)

    # Migrasi aman: perbarui nama toko pada data produk & akun admin bawaan
    cur.execute("""
        UPDATE produk
        SET komposisi = REPLACE(komposisi, 'Kedai Rasa', 'Kedai Teman Rasa')
        WHERE komposisi LIKE '%Kedai Rasa%'
    """)
    cur.execute("""
        UPDATE produk
        SET deskripsi = REPLACE(deskripsi, 'Kedai Rasa', 'Kedai Teman Rasa')
        WHERE deskripsi LIKE '%Kedai Rasa%'
    """)
    cur.execute("""
        UPDATE users
        SET nama_lengkap = 'Owner Kedai Teman Rasa'
        WHERE nama_lengkap = 'Owner Kedai Rasa'
    """)

    # Buat akun admin pertama HANYA lewat variabel lingkungan (tanpa password/data asli di repo)
    cur.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'")
    if cur.fetchone()[0] == 0:
        admin_pw = os.getenv("ADMIN_INIT_PASSWORD")
        if admin_pw:
            cur.execute("""
                INSERT INTO users (nama_lengkap, username, password, no_telepon, role)
                VALUES (?, ?, ?, ?, 'admin')
            """, ("Owner Kedai Teman Rasa", os.getenv("ADMIN_INIT_USERNAME", "admin"),
                  generate_password_hash(admin_pw), os.getenv("ADMIN_INIT_PHONE", "-")))

    conn.commit()
    conn.close()


def init_dw():
    conn = sqlite3.connect(DW_PATH)
    cur = conn.cursor()

    cur.executescript("""
    CREATE TABLE IF NOT EXISTS dim_pengiriman (
        metode_pengantaran TEXT,
        metode_pembayaran TEXT,
        id_pengiriman INTEGER
    );

    CREATE TABLE IF NOT EXISTS dim_produk (
        id_produk INTEGER,
        nama_produk TEXT,
        kategori TEXT
    );

    CREATE TABLE IF NOT EXISTS dim_waktu (
        tanggal TEXT,
        hari TEXT,
        bulan TEXT,
        tahun INTEGER
    );

    CREATE TABLE IF NOT EXISTS fact_penjualan (
        tanggal TEXT,
        id_produk INTEGER,
        id_pengiriman INTEGER,
        nama_batch TEXT,
        varian_gula TEXT,
        qty_terjual INTEGER,
        total_omzet INTEGER,
        total_profit INTEGER
    );
    """)

    conn.commit()
    conn.close()


def setup_admin_interaktif():
    conn = sqlite3.connect(OLTP_PATH)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'")
    ada_admin = cur.fetchone()[0] > 0

    if not ada_admin:
        print("\nBelum ada akun admin di database.")
        username = input("Username admin baru (default: admin): ").strip() or "admin"
        while True:
            pw = getpass.getpass("Password admin baru (min. 8 karakter, ada huruf besar & angka): ")
            if len(pw) >= 8 and re.search(r"[A-Z]", pw) and re.search(r"[0-9]", pw):
                break
            print("Password belum memenuhi syarat keamanan.")
        cur.execute("""
            INSERT INTO users (nama_lengkap, username, password, no_telepon, role)
            VALUES (?, ?, ?, '-', 'admin')
        """, ("Owner Kedai Teman Rasa", username, generate_password_hash(pw)))
        conn.commit()
        print(f"Akun admin '{username}' berhasil dibuat.")
    conn.close()


if __name__ == "__main__":
    init_oltp()
    init_dw()
    setup_admin_interaktif()
    print(f"Database SQLite siap di:\n- {OLTP_PATH}\n- {DW_PATH}")