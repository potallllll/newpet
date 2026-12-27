-- Restricted WeChat identity sessions are deliberately not Platform User sessions.
-- No migration/guessing of legacy challenge evidence or historical account linkage.
CREATE TABLE auth_wechat_session (
  token_digest BINARY(32) NOT NULL,
  appid VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  session_epoch BINARY(16) NOT NULL,
  identity_digest BINARY(32) NULL,
  sealed_context VARBINARY(4096) NULL,
  issued_at DATETIME(3) NOT NULL,
  idle_expires_at DATETIME(3) NOT NULL,
  hard_expires_at DATETIME(3) NOT NULL,
  revoked_at DATETIME(3) NULL,
  phone_attempt_digest BINARY(32) NULL,
  rebind_token_digest BINARY(32) NULL,
  rebind_expires_at DATETIME(3) NULL,
  target_platform_user_id BIGINT UNSIGNED NULL,
  expected_auth_version BIGINT UNSIGNED NULL,
  phone_proof_digest BINARY(32) NULL,
  PRIMARY KEY(token_digest),
  UNIQUE KEY uq_wechat_rebind_token(rebind_token_digest),
  KEY ix_wechat_session_identity(appid,identity_digest),
  KEY ix_wechat_session_expiry(idle_expires_at,token_digest),
  CONSTRAINT fk_wechat_session_app FOREIGN KEY(appid) REFERENCES auth_wechat_app(appid),
  CONSTRAINT fk_wechat_session_rebind_user FOREIGN KEY(target_platform_user_id) REFERENCES platform_user(platform_user_id),
  CHECK (hard_expires_at=DATE_ADD(issued_at,INTERVAL 12 HOUR)),
  CHECK (idle_expires_at>issued_at AND idle_expires_at<=hard_expires_at),
  CHECK ((revoked_at IS NULL AND identity_digest IS NOT NULL AND sealed_context IS NOT NULL
    AND OCTET_LENGTH(sealed_context)>16) OR (revoked_at IS NOT NULL AND revoked_at>=issued_at
    AND identity_digest IS NULL AND sealed_context IS NULL AND phone_attempt_digest IS NULL
    AND rebind_token_digest IS NULL)),
  CHECK ((rebind_token_digest IS NULL AND rebind_expires_at IS NULL AND target_platform_user_id IS NULL
    AND expected_auth_version IS NULL AND phone_proof_digest IS NULL)
    OR (rebind_token_digest IS NOT NULL AND rebind_expires_at IS NOT NULL AND target_platform_user_id IS NOT NULL
    AND expected_auth_version IS NOT NULL AND expected_auth_version>0 AND phone_proof_digest IS NOT NULL
    AND phone_attempt_digest IS NULL AND rebind_expires_at<=hard_expires_at))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- V002/V004 challenge bearer credentials are not login sessions. Cutover is offline:
-- invalidate and clear all still-live old proofs, retaining no usable former challenge.
UPDATE auth_wechat_challenge SET consumed_at=GREATEST(issued_at,UTC_TIMESTAMP(3)),seal_key_ref=NULL,sealed_context=NULL
  WHERE consumed_at IS NULL AND expires_at>UTC_TIMESTAMP(3);
