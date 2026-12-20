-- Helixia : schéma MySQL 8 (utf8mb4). Aucun profil brut n'est stocké : uniquement empreintes et résultats.
CREATE DATABASE IF NOT EXISTS cellid CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE cellid;
CREATE TABLE users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  email VARCHAR(190) NOT NULL UNIQUE,
  pw_hash VARCHAR(100) NOT NULL,
  role ENUM('analyste','admin') NOT NULL DEFAULT 'analyste',
  failed_attempts INT NOT NULL DEFAULT 0,
  locked_until DATETIME NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;
CREATE TABLE analyses (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  hash_a CHAR(64) NOT NULL,
  hash_b CHAR(64) NOT NULL,
  verdict VARCHAR(120) NOT NULL,
  identical TINYINT NOT NULL, discordant TINYINT NOT NULL, missing TINYINT NOT NULL,
  log10_lr DOUBLE NOT NULL,
  p_value DOUBLE NOT NULL,
  anomaly TINYINT NOT NULL,
  ml_json JSON NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  INDEX idx_user_date (user_id, created_at)
) ENGINE=InnoDB;
CREATE TABLE audit_log (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NULL,
  action VARCHAR(190) NOT NULL,
  prev_hash CHAR(64) NOT NULL,
  hash CHAR(64) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;
-- Compte applicatif à moindres privilèges (remplacer le mot de passe) :
-- CREATE USER 'cellid'@'localhost' IDENTIFIED BY 'MOT_DE_PASSE';
-- GRANT SELECT, INSERT, UPDATE ON cellid.* TO 'cellid'@'localhost';
