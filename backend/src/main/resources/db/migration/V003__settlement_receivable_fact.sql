-- C2: one append-only chain of verified receivable facts per existing settlement.
-- A version remains historical when it has a successor. No old row must be updated
-- to switch the current fact; a withdrawn chain tip means new recording is closed.
CREATE TABLE settlement_receivable_fact (
  fact_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  store_id BIGINT UNSIGNED NOT NULL,
  order_id BIGINT UNSIGNED NOT NULL,
  settlement_id BIGINT UNSIGNED NOT NULL,
  verified_fact_ref VARBINARY(191) NOT NULL,
  fact_version BIGINT UNSIGNED NOT NULL,
  supersedes_fact_id BIGINT UNSIGNED NULL,
  predecessor_version BIGINT UNSIGNED NULL,
  source_kind VARCHAR(48) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  source_audit_id BIGINT UNSIGNED NOT NULL,
  source_version BIGINT UNSIGNED NOT NULL,
  source_snapshot_digest BINARY(32) NOT NULL,
  verified_receivable_amount DECIMAL(19,2) NOT NULL,
  cause_code VARCHAR(48) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  fact_status VARCHAR(12) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  verified_by_staff_id BIGINT UNSIGNED NOT NULL,
  verified_at DATETIME(3) NOT NULL DEFAULT (UTC_TIMESTAMP(3)),
  genesis_guard BIGINT UNSIGNED GENERATED ALWAYS AS
    (CASE WHEN supersedes_fact_id IS NULL THEN settlement_id END) STORED,
  PRIMARY KEY (fact_id),
  UNIQUE KEY uq_receivable_fact_ref (verified_fact_ref),
  UNIQUE KEY uq_receivable_fact_version (store_id,order_id,settlement_id,fact_version),
  UNIQUE KEY uq_receivable_fact_identity (store_id,order_id,settlement_id,fact_id,fact_version),
  UNIQUE KEY uq_receivable_fact_genesis (genesis_guard),
  UNIQUE KEY uq_receivable_fact_successor (store_id,order_id,settlement_id,supersedes_fact_id),
  CONSTRAINT fk_receivable_fact_settlement FOREIGN KEY (store_id,order_id,settlement_id)
    REFERENCES order_settlement (store_id,order_id,settlement_id),
  CONSTRAINT fk_receivable_fact_predecessor
    FOREIGN KEY (store_id,order_id,settlement_id,supersedes_fact_id,predecessor_version)
    REFERENCES settlement_receivable_fact (store_id,order_id,settlement_id,fact_id,fact_version),
  CONSTRAINT fk_receivable_fact_staff FOREIGN KEY (store_id,verified_by_staff_id)
    REFERENCES staff (store_id,staff_id),
  CONSTRAINT fk_receivable_fact_audit FOREIGN KEY (source_audit_id) REFERENCES audit_log (audit_log_id),
  CHECK (OCTET_LENGTH(verified_fact_ref)>0 AND source_version>0),
  CHECK (verified_receivable_amount>0 AND CHAR_LENGTH(cause_code)>0),
  CHECK (fact_status IN ('verified','withdrawn')),
  CHECK ((fact_version=1 AND supersedes_fact_id IS NULL AND predecessor_version IS NULL AND fact_status='verified')
    OR (fact_version>1 AND supersedes_fact_id IS NOT NULL AND predecessor_version IS NOT NULL
       AND predecessor_version=fact_version-1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
