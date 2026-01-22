CREATE DATABASE IF NOT EXISTS airmap CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE airmap;

DROP TABLE IF EXISTS region_stats_2020;

CREATE TABLE region_stats_2020 (
  id INT AUTO_INCREMENT PRIMARY KEY,
  region_code VARCHAR(16) NOT NULL,
  region_name VARCHAR(128) NOT NULL,
  emissions_tons DOUBLE NOT NULL,
  pollution_index DOUBLE NOT NULL,
  dominant_pollutant VARCHAR(128) NOT NULL,
  dominant_pollutant_tons DOUBLE NOT NULL,
  top_municipality VARCHAR(256) NOT NULL,
  top_municipality_emissions_tons DOUBLE NOT NULL,
  rank_by_emissions INT NOT NULL,
  UNIQUE KEY uq_region_code (region_code),
  KEY idx_rank (rank_by_emissions),
  KEY idx_region_name (region_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
