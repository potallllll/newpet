-- One atomic MySQL 8 DDL. Existing phone values/IDs are not changed. Refuse
-- installation (without merging records) if legacy values collide after normalization.
ALTER TABLE platform_user
  MODIFY verified_mobile VARCHAR(20) CHARACTER SET ascii COLLATE ascii_bin NULL,
  MODIFY mobile_verified_at DATETIME(3) NULL,
  ADD self_reported_mobile VARCHAR(20) CHARACTER SET ascii COLLATE ascii_bin NULL,
  ADD mobile_claim_key VARCHAR(20) CHARACTER SET ascii COLLATE ascii_bin
    GENERATED ALWAYS AS (CASE
      WHEN CHAR_LENGTH(verified_mobile)=11 AND LEFT(verified_mobile,1)='1' THEN CONCAT('+86',verified_mobile)
      ELSE COALESCE(verified_mobile,self_reported_mobile) END) STORED,
  ADD CONSTRAINT ck_platform_mobile_proof CHECK (
    (verified_mobile IS NOT NULL AND mobile_verified_at IS NOT NULL AND self_reported_mobile IS NULL) OR
    (verified_mobile IS NULL AND mobile_verified_at IS NULL AND self_reported_mobile IS NOT NULL
     AND self_reported_mobile REGEXP '^[+]861[3-9][0-9]{9}$')
  ),
  ADD UNIQUE KEY uq_platform_mobile_claim(mobile_claim_key);
