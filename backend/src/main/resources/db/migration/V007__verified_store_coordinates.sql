-- Verified public storefront pins only. Never store customer/device coordinates here.
-- No defaults for existing stores, no geocoding from a text address, no business-data backfill.
CREATE TABLE store_geo_pin (
  pin_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  store_id BIGINT UNSIGNED NOT NULL,
  verified_profile_version BIGINT UNSIGNED NOT NULL,
  verified_address VARCHAR(255) NOT NULL,
  store_gcj02_latitude DECIMAL(9,6) NULL,
  store_gcj02_longitude DECIMAL(9,6) NULL,
  verification_reference VARCHAR(128) NOT NULL,
  recorded_by VARCHAR(288) NOT NULL,
  recorded_at DATETIME(3) NOT NULL,
  PRIMARY KEY(pin_id),
  UNIQUE KEY uq_store_geo_evidence(store_id,verification_reference),
  KEY ix_store_geo_pin_current(store_id,pin_id),
  CONSTRAINT fk_store_geo_pin_store FOREIGN KEY(store_id) REFERENCES store(store_id),
  CONSTRAINT ck_store_geo_pin_pair CHECK (
    (store_gcj02_latitude IS NULL AND store_gcj02_longitude IS NULL) OR
    (store_gcj02_latitude IS NOT NULL AND store_gcj02_longitude IS NOT NULL
     AND store_gcj02_latitude BETWEEN -90 AND 90 AND store_gcj02_longitude BETWEEN -180 AND 180
     AND NOT (store_gcj02_latitude=0 AND store_gcj02_longitude=0))),
  CHECK (verified_profile_version>0 AND CHAR_LENGTH(TRIM(verified_address))>0
    AND CHAR_LENGTH(TRIM(verification_reference))>0 AND CHAR_LENGTH(TRIM(recorded_by))>0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
