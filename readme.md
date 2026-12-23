# Kedai Teman Rasa — Sistem Pre-Order (PO) & Dashboard Business Intelligence

Aplikasi web _full-stack_ berbasis **Python (Flask)** yang mengintegrasikan sistem pemesanan **Pre-Order (PO)** berbasis kuota (_batch_) untuk produk kopi dan _snack_ dengan proses **ETL (Extract, Transform, Load)** serta visualisasi **Business Intelligence & Data Warehouse (OLAP)**.

---

## Fitur Utama

### 1. Portal Pelanggan

- **Katalog & Detail Komposisi:** Menampilkan daftar menu kategori Minuman dan Makanan beserta modal detail komposisi bahan dan isian tiap produk.
- **Sistem Pre-Order Berbasis Batch & Kuota:** Pemesanan otomatis dibuka atau ditutup berdasarkan tanggal hari pengiriman (_Hari H_) dan sisa kuota slot yang tersedia.
- **Keranjang Persisten Per Akun:** Isi keranjang tersimpan otomatis per akun pengguna selama batch PO masih aktif dan kuota tersedia, sehingga aman saat berpindah halaman maupun _logout/login_ ulang.
- **Pengiriman Dinamis & Riwayat Alamat:** Mendukung metode **Pickup** dan **Delivery** dengan penyimpanan otomatis hingga 5 riwayat alamat terakhir pada masing-masing akun pelanggan.
- **Pelacakan Status Real-Time:** Halaman riwayat pesanan dengan _progress bar_ status (`Menunggu Konfirmasi` $\rightarrow$ `Diproses` $\rightarrow$ `Selesai Dibuat` $\rightarrow$ `Pesanan Selesai`).

### 2. Panel Admin Terpadu

- **Manajemen & Verifikasi Pesanan:** Memantau rincian item, metode pengantaran, alamat tujuan, total tagihan tunai, serta memperbarui status pesanan secara langsung.
- **Pengaturan Jadwal Batch PO:** Mengatur nama batch, teks jadwal kirim, tanggal batas otomatis (_Hari H_), dan kuota slot pesanan.
- **Manajemen Katalog Produk:** Menambah produk baru (lengkap dengan harga jual, harga modal, deskripsi, komposisi bahan, label _Best Seller_, dan unggah gambar ke `static/img/`) serta menghapus produk.

### 3. Keamanan & Manajemen Profil Akun

- **Password Hashing & Validasi Kekuatan:** Seluruh password dienkripsi menggunakan `werkzeug.security` dengan aturan minimal 8 karakter, minimal 1 huruf kapital, dan minimal 1 angka disertai indikator keamanan _real-time_.
- **Kelola Profil:** Pengguna (Admin maupun Pelanggan) dapat memperbarui `username`, nomor telepon, dan mengganti password melalui modal verifikasi.

### 4. Business Intelligence & Data Warehouse (OLAP)

- **Sinkronisasi ETL Satu Klik:** Mengekstrak transaksi berstatus `Pesanan Selesai` dari database transaksional (`db_kedai_rasa_oltp`), menghitung omzet serta profit bersih, dan memuatnya ke skema bintang (_Star Schema_) pada `db_kedai_rasa_dw`.
- **Dashboard Analitik Interaktif:** Menampilkan kartu KPI (Total Omzet, Total Profit, Total Item Terjual), grafik perbandingan omzet vs profit per menu, proporsi penjualan kategori, omzet per metode pengantaran (Plotly), dan tabel fakta penjualan (`fact_penjualan`).

---

## Arsitektur & Teknologi

- **Backend:** Python 3.11+, Flask, SQLAlchemy, Werkzeug Security
- **Data Processing & Visualisasi:** Pandas, Plotly
- **Database:** MySQL (`db_kedai_rasa_oltp` untuk OLTP & `db_kedai_rasa_dw` untuk Data Warehouse)
- **Frontend:** HTML5, CSS3, Bootstrap 5, Vanilla JavaScript (`localStorage`)

---

## Struktur Direktori

```text
kedai_rasa_bi/
├── app.py                  # Aplikasi utama Flask (Routing, Auth, Profil, Admin, BI)
├── etl.py                  # Skrip pipeline ETL dari OLTP ke Data Warehouse
├── requirements.txt        # Daftar dependensi Python
├── .gitignore              # Pengecualian file lokal untuk Git
├── README.md               # Dokumentasi proyek
├── database/
│   ├── db_kedai_rasa_oltp.sql  # Skema & data awal database transaksional (OLTP)
│   └── db_kedai_rasa_dw.sql    # Skema bintang (Star Schema) Data Warehouse
├── static/
│   └── img/                # Aset gambar produk katalog
└── templates/
    ├── index.html          # Beranda katalog menu, detail produk & keranjang PO
    ├── login.html          # Halaman login pengguna
    ├── register.html       # Halaman registrasi pelanggan baru
    ├── profil.html         # Halaman kelola profil & modal ubah password
    ├── riwayat.html        # Halaman riwayat & pelacakan pesanan pelanggan
    ├── admin.html          # Panel admin terpadu (Pesanan, Batch PO, Produk)
    └── dashboard.html      # Dashboard BI & Data Warehouse (OLAP)
```

## Cara Instalasi & Menjalankan Aplikasi

1. **Clone Repositori**

   ```bash
   git clone https://github.com/whoouuzii/kedai-rasa-sistem-informasi
   cd kedai-rasa-bi
   ```

2. **Instal Dependensi Utama**

   ```bash
   pip install Flask mysql-connector-python pandas plotly SQLAlchemy Werkzeug
   ```

   _(Atau jalankan `pip install -r requirements.txt` untuk menyamakan seluruh versi paket sesuai environment pengembangan)._

3. **Konfigurasi Database MySQL**
   - Jalankan layanan **MySQL** (via XAMPP atau Laragon).
   - Buka **phpMyAdmin** dan buat dua database kosong: `db_kedai_rasa_oltp` dan `db_kedai_rasa_dw`.
   - Import masing-masing file dari folder `database/`:
     - Import `database/db_kedai_rasa_oltp.sql` ke database `db_kedai_rasa_oltp`.
     - Import `database/db_kedai_rasa_dw.sql` ke database `db_kedai_rasa_dw`.
   - Pastikan kredensial koneksi di `app.py` dan `etl.py` sesuai dengan MySQL lokal:
     ```python
     engine_oltp = create_engine("mysql+mysqlconnector://root:@localhost/db_kedai_rasa_oltp")
     engine_dw = create_engine("mysql+mysqlconnector://root:@localhost/db_kedai_rasa_dw")
     ```

4. **Jalankan Server Aplikasi**
   ```bash
   python app.py
   ```
   Buka browser dan akses `[http://127.0.0.1:5000](http://127.0.0.1:5000)`.
