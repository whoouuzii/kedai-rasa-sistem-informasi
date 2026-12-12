-- phpMyAdmin SQL Dump
-- version 5.2.3
-- https://www.phpmyadmin.net/
--
-- Host: localhost:3306
-- Generation Time: Dec 12, 2026 at 11:30 AM
-- Server version: 8.4.3
-- PHP Version: 8.3.30

SET SQL_MODE = "NO_AUTO_VALUE_ON_ZERO";
START TRANSACTION;
SET time_zone = "+00:00";


/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;

--
-- Database: `db_kedai_rasa_oltp`
--

-- --------------------------------------------------------

--
-- Table structure for table `batch_po`
--

CREATE TABLE `batch_po` (
  `id_batch` int NOT NULL,
  `nama_batch` varchar(50) DEFAULT NULL,
  `jadwal_kirim` varchar(50) DEFAULT NULL,
  `kuota_slot` int DEFAULT NULL,
  `status_aktif` tinyint(1) DEFAULT '1',
  `tanggal_pengiriman` date DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `batch_po`
--

INSERT INTO `batch_po` (`id_batch`, `nama_batch`, `jadwal_kirim`, `kuota_slot`, `status_aktif`, `tanggal_pengiriman`) VALUES
(1, 'Batch #8', 'Pengiriman Jumat Ini', 20, 1, '2026-12-18');

-- --------------------------------------------------------

--
-- Table structure for table `detail_pesanan`
--

CREATE TABLE `detail_pesanan` (
  `id_detail` int NOT NULL,
  `id_pesanan` int DEFAULT NULL,
  `id_produk` int DEFAULT NULL,
  `varian_gula` varchar(30) DEFAULT NULL,
  `varian_es` varchar(30) DEFAULT NULL,
  `qty` int DEFAULT NULL,
  `subtotal` int DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- --------------------------------------------------------

--
-- Table structure for table `pesanan`
--

CREATE TABLE `pesanan` (
  `id_pesanan` int NOT NULL,
  `id_batch` int DEFAULT NULL,
  `id_user` int DEFAULT NULL,
  `tanggal_pesan` datetime DEFAULT CURRENT_TIMESTAMP,
  `nama_pelanggan` varchar(100) DEFAULT NULL,
  `no_telepon` varchar(20) DEFAULT NULL,
  `metode_pengantaran` varchar(30) DEFAULT NULL,
  `alamat_pengantaran` text,
  `metode_pembayaran` varchar(30) DEFAULT NULL,
  `catatan` text,
  `total_bayar` int DEFAULT NULL,
  `status_pesanan` varchar(50) DEFAULT 'Menunggu Konfirmasi'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- --------------------------------------------------------

--
-- Table structure for table `produk`
--

CREATE TABLE `produk` (
  `id_produk` int NOT NULL,
  `nama_produk` varchar(100) DEFAULT NULL,
  `kategori` enum('Minuman','Makanan') DEFAULT NULL,
  `deskripsi` text,
  `komposisi` text,
  `harga_jual` int DEFAULT NULL,
  `harga_modal` int DEFAULT NULL,
  `is_best_seller` tinyint(1) DEFAULT '0',
  `gambar` varchar(100) DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `produk`
--

INSERT INTO `produk` (`id_produk`, `nama_produk`, `kategori`, `deskripsi`, `komposisi`, `harga_jual`, `harga_modal`, `is_best_seller`, `gambar`) VALUES
(1, 'Nesmilk', 'Minuman', 'Perpaduan antara kopi dengan susu yang membuat rasa kopi menjadi lebih creamy dan nikmat', '100% Biji Kopi Arabika-Robusta Lokal Kurasi, Susu UHT Full Cream, Gula Aren Organik, Es Batu Kristal.', 10000, 4500, 1, 'nesmilk.jpg'),
(2, 'Nana Crispy Coklat', 'Makanan', 'Pisang renyah luar dalam dengan lumeran sauce cokelat manis melimpah', 'Pisang Kepok Pilihan, Tepung Crispy Rahasia Kedai Rasa, Glaze Cokelat Belgia Lumer, Taburan Crumble Cokelat.', 15000, 7000, 0, 'nana_coklat.jpg'),
(3, 'Nana Crispy Strawberry', 'Makanan', 'Pisang goreng balut tepung crispy disiram glazur rasa strawberry yang segar', 'Pisang Kepok Pilihan, Tepung Crispy Renyah, Glaze Stroberi Segar, Potongan Buah Stroberi Kering.', 15000, 7000, 0, 'nana_strawberry.jpg'),
(4, 'Nana Crispy Tiramisu', 'Makanan', 'Renyahnya pisang berpadu lezatnya rasa tiramisu khas cafe', 'Pisang Kepok Pilihan, Tepung Crispy Renyah, Krim Keju Mascarpone Tiramisu, Bubuk Kakao.', 15000, 7500, 0, 'nana_tiramisu.jpg');

-- --------------------------------------------------------

--
-- Table structure for table `users`
--

CREATE TABLE `users` (
  `id_user` int NOT NULL,
  `nama_lengkap` varchar(100) NOT NULL,
  `username` varchar(50) NOT NULL,
  `password` varchar(255) NOT NULL,
  `no_telepon` varchar(20) DEFAULT NULL,
  `alamat_tersimpan` text,
  `role` enum('admin','pelanggan') DEFAULT 'pelanggan'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `users`
--

INSERT INTO `users` (`id_user`, `nama_lengkap`, `username`, `password`, `no_telepon`, `alamat_tersimpan`, `role`) VALUES
(1, 'Owner Kedai Rasa', 'admin', 'scrypt:32768:8:1$HT7x65g7KfW2u5sX$ec6949a461df0f8c585a92cb932c75d472bb46e416181ebcb4319976e6f8a9d41ae830bb06fbd7137fb0289731450588c64919a1439f2fb3c7d035f9239d33e1', '081234567890', NULL, 'admin'),
(4, 'Muhammad Fauzi Saftari', 'fzsftr', 'scrypt:32768:8:1$VXQ97RoFWOlH8svB$9d4ca18b3008298e92f115b77dbc7f0ff2705f0092964def08913922057ac20aef1d9f44f62fb34307bfaea268bc9f52c6fcd19b7e0173e2f8d7848b73be136c', '085780786372', NULL, 'pelanggan');

--
-- Indexes for dumped tables
--

--
-- Indexes for table `batch_po`
--
ALTER TABLE `batch_po`
  ADD PRIMARY KEY (`id_batch`);

--
-- Indexes for table `detail_pesanan`
--
ALTER TABLE `detail_pesanan`
  ADD PRIMARY KEY (`id_detail`);

--
-- Indexes for table `pesanan`
--
ALTER TABLE `pesanan`
  ADD PRIMARY KEY (`id_pesanan`);

--
-- Indexes for table `produk`
--
ALTER TABLE `produk`
  ADD PRIMARY KEY (`id_produk`);

--
-- Indexes for table `users`
--
ALTER TABLE `users`
  ADD PRIMARY KEY (`id_user`),
  ADD UNIQUE KEY `username` (`username`);

--
-- AUTO_INCREMENT for dumped tables
--

--
-- AUTO_INCREMENT for table `batch_po`
--
ALTER TABLE `batch_po`
  MODIFY `id_batch` int NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=2;

--
-- AUTO_INCREMENT for table `detail_pesanan`
--
ALTER TABLE `detail_pesanan`
  MODIFY `id_detail` int NOT NULL AUTO_INCREMENT;

--
-- AUTO_INCREMENT for table `pesanan`
--
ALTER TABLE `pesanan`
  MODIFY `id_pesanan` int NOT NULL AUTO_INCREMENT;

--
-- AUTO_INCREMENT for table `produk`
--
ALTER TABLE `produk`
  MODIFY `id_produk` int NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=5;

--
-- AUTO_INCREMENT for table `users`
--
ALTER TABLE `users`
  MODIFY `id_user` int NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=5;
COMMIT;

/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
