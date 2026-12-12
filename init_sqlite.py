import os
import sqlite3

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
    """)

    # Isi data awal batch_po jika masih kosong
    cur.execute("SELECT COUNT(*) FROM batch_po")
    if cur.fetchone()[0] == 0:
        cur.execute("""
            INSERT INTO batch_po (id_batch, nama_batch, jadwal_kirim, kuota_slot, status_aktif, tanggal_pengiriman)
            VALUES (1, 'Batch #8', 'Pengiriman Jumat Ini', 20, 1, '2026-12-18')
        """)

    # Isi data awal produk jika masih kosong
    cur.execute("SELECT COUNT(*) FROM produk")
    if cur.fetchone()[0] == 0:
        produk_awal = [
            (1, 'Nesmilk', 'Minuman', 'Perpaduan antara kopi dengan susu yang membuat rasa kopi menjadi lebih creamy dan nikmat',
             '100% Biji Kopi Arabika-Robusta Lokal Kurasi, Susu UHT Full Cream, Gula Aren Organik, Es Batu Kristal.', 10000, 4500, 1, 'nesmilk.jpg'),
            (2, 'Nana Crispy Coklat', 'Makanan', 'Pisang renyah luar dalam dengan lumeran sauce cokelat manis melimpah',
             'Pisang Kepok Pilihan, Tepung Crispy Rahasia Kedai Rasa, Glaze Cokelat Belgia Lumer, Taburan Crumble Cokelat.', 15000, 7000, 0, 'nana_coklat.jpg'),
            (3, 'Nana Crispy Strawberry', 'Makanan', 'Pisang goreng balut tepung crispy disiram glazur rasa strawberry yang segar',
             'Pisang Kepok Pilihan, Tepung Crispy Renyah, Glaze Stroberi Segar, Potongan Buah Stroberi Kering.', 15000, 7000, 0, 'nana_strawberry.jpg'),
            (4, 'Nana Crispy Tiramisu', 'Makanan', 'Renyahnya pisang berpadu lezatnya rasa tiramisu khas cafe',
             'Pisang Kepok Pilihan, Tepung Crispy Renyah, Krim Keju Mascarpone Tiramisu, Bubuk Kakao.', 15000, 7500, 0, 'nana_tiramisu.jpg'),
        ]
        cur.executemany("""
            INSERT INTO produk (id_produk, nama_produk, kategori, deskripsi, komposisi, harga_jual, harga_modal, is_best_seller, gambar)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, produk_awal)

    # Isi data awal users jika masih kosong
    cur.execute("SELECT COUNT(*) FROM users")
    if cur.fetchone()[0] == 0:
        users_awal = [
            (1, 'Owner Kedai Rasa', 'admin',
             'scrypt:32768:8:1$HT7x65g7KfW2u5sX$ec6949a461df0f8c585a92cb932c75d472bb46e416181ebcb4319976e6f8a9d41ae830bb06fbd7137fb0289731450588c64919a1439f2fb3c7d035f9239d33e1',
             '081234567890', None, 'admin'),
            (4, 'Muhammad Fauzi Saftari', 'fzsftr',
             'scrypt:32768:8:1$VXQ97RoFWOlH8svB$9d4ca18b3008298e92f115b77dbc7f0ff2705f0092964def08913922057ac20aef1d9f44f62fb34307bfaea268bc9f52c6fcd19b7e0173e2f8d7848b73be136c',
             '085780786372', None, 'pelanggan'),
        ]
        cur.executemany("""
            INSERT INTO users (id_user, nama_lengkap, username, password, no_telepon, alamat_tersimpan, role)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, users_awal)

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


if __name__ == "__main__":
    init_oltp()
    init_dw()
    print(f"Database SQLite siap di:\n- {OLTP_PATH}\n- {DW_PATH}")