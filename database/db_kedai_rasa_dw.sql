-- phpMyAdmin SQL Dump
-- version 5.2.3
-- https://www.phpmyadmin.net/
--
-- Host: localhost:3306
-- Generation Time: Dec 12, 2026 at 11:29 AM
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
-- Database: `db_kedai_rasa_dw`
--

-- --------------------------------------------------------

--
-- Table structure for table `dim_pengiriman`
--

CREATE TABLE `dim_pengiriman` (
  `metode_pengantaran` text,
  `metode_pembayaran` text,
  `id_pengiriman` bigint DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `dim_pengiriman`
--

INSERT INTO `dim_pengiriman` (`metode_pengantaran`, `metode_pembayaran`, `id_pengiriman`) VALUES
('Delivery', 'Tunai (Cash Only)', 1),
('Pickup', 'Tunai (Cash Only)', 2);

-- --------------------------------------------------------

--
-- Table structure for table `dim_produk`
--

CREATE TABLE `dim_produk` (
  `id_produk` bigint DEFAULT NULL,
  `nama_produk` text,
  `kategori` text
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `dim_produk`
--

INSERT INTO `dim_produk` (`id_produk`, `nama_produk`, `kategori`) VALUES
(1, 'Nesmilk', 'Minuman'),
(2, 'Nana Crispy Coklat', 'Makanan'),
(3, 'Nana Crispy Strawberry', 'Makanan'),
(4, 'Nana Crispy Tiramisu', 'Makanan');

-- --------------------------------------------------------

--
-- Table structure for table `dim_waktu`
--

CREATE TABLE `dim_waktu` (
  `tanggal` datetime DEFAULT NULL,
  `hari` text,
  `bulan` text,
  `tahun` int DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

--
-- Dumping data for table `dim_waktu`
--

INSERT INTO `dim_waktu` (`tanggal`, `hari`, `bulan`, `tahun`) VALUES
('2026-12-12 00:00:00', 'Saturday', 'December', 2026);

-- --------------------------------------------------------

--
-- Table structure for table `fact_penjualan`
--

CREATE TABLE `fact_penjualan` (
  `tanggal` datetime DEFAULT NULL,
  `id_produk` bigint DEFAULT NULL,
  `id_pengiriman` bigint DEFAULT NULL,
  `nama_batch` text,
  `varian_gula` text,
  `qty_terjual` bigint DEFAULT NULL,
  `total_omzet` bigint DEFAULT NULL,
  `total_profit` bigint DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
COMMIT;

/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
