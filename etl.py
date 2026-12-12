import os
import pandas as pd
from sqlalchemy import create_engine

DB_USER = os.getenv("DB_USER", "root")
DB_PASS = os.getenv("DB_PASS", "")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_OLTP = os.getenv("DB_OLTP", "db_kedai_rasa_oltp")
DB_DW   = os.getenv("DB_DW", "db_kedai_rasa_dw")

engine_oltp = create_engine(f"mysql+mysqlconnector://{DB_USER}:{DB_PASS}@{DB_HOST}/{DB_OLTP}")
engine_dw   = create_engine(f"mysql+mysqlconnector://{DB_USER}:{DB_PASS}@{DB_HOST}/{DB_DW}")

def jalankan_etl():
    # 1. EXTRACT
    df_produk = pd.read_sql("SELECT id_produk, nama_produk, kategori, harga_jual, harga_modal FROM produk", engine_oltp)
    query_trx = """
    SELECT p.id_pesanan, DATE(p.tanggal_pesan) AS tanggal, b.nama_batch,
           p.metode_pengantaran, p.metode_pembayaran,
           d.id_produk, d.varian_gula, d.qty, d.subtotal
    FROM pesanan p
    JOIN detail_pesanan d ON p.id_pesanan = d.id_pesanan
    LEFT JOIN batch_po b ON p.id_batch = b.id_batch
    WHERE p.status_pesanan = 'Pesanan Selesai'
    """
    df_trx = pd.read_sql(query_trx, engine_oltp)

    # Load dim_produk selalu dijalankan agar master produk tersedia
    df_produk[['id_produk', 'nama_produk', 'kategori']].to_sql('dim_produk', engine_dw, if_exists='replace', index=False)

    if df_trx.empty:
        return "Belum ada pesanan berstatus 'Selesai' untuk diproses ke Data Warehouse."

    # 2. TRANSFORM
    # Dimensi Pengiriman & Pembayaran
    dim_pengiriman = df_trx[['metode_pengantaran', 'metode_pembayaran']].drop_duplicates().reset_index(drop=True)
    dim_pengiriman['id_pengiriman'] = dim_pengiriman.index + 1

    # Dimensi Waktu
    df_trx['tanggal'] = pd.to_datetime(df_trx['tanggal'])
    dim_waktu = pd.DataFrame({'tanggal': df_trx['tanggal'].unique()})
    dim_waktu['hari'] = dim_waktu['tanggal'].dt.day_name()
    dim_waktu['bulan'] = dim_waktu['tanggal'].dt.month_name()
    dim_waktu['tahun'] = dim_waktu['tanggal'].dt.year

    # Gabungkan untuk tabel fakta & hitung profit
    df_fact = df_trx.merge(df_produk[['id_produk', 'harga_jual', 'harga_modal']], on='id_produk')
    df_fact = df_fact.merge(dim_pengiriman, on=['metode_pengantaran', 'metode_pembayaran'])
    df_fact['total_omzet'] = df_fact['qty'] * df_fact['harga_jual']
    df_fact['total_profit'] = df_fact['qty'] * (df_fact['harga_jual'] - df_fact['harga_modal'])

    fact_penjualan = df_fact[['tanggal', 'id_produk', 'id_pengiriman', 'nama_batch', 'varian_gula', 'qty', 'total_omzet', 'total_profit']].rename(
        columns={'qty': 'qty_terjual'}
    )

    # 3. LOAD
    dim_pengiriman.to_sql('dim_pengiriman', engine_dw, if_exists='replace', index=False)
    dim_waktu.to_sql('dim_waktu', engine_dw, if_exists='replace', index=False)
    fact_penjualan.to_sql('fact_penjualan', engine_dw, if_exists='replace', index=False)

    return f"ETL Berhasil! {len(fact_penjualan)} baris transaksi dimuat ke Data Warehouse."

if __name__ == "__main__":
    print(jalankan_etl())