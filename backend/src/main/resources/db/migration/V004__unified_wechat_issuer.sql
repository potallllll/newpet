-- Upgrade offline after quiescing both prior applications. The registry is intentionally empty:
-- selecting an official issuer is a separate, protected operation. No historical binding is inferred.
CREATE TABLE auth_miniapp_issuer (
  singleton_id TINYINT UNSIGNED NOT NULL,
  appid VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  PRIMARY KEY(singleton_id),
  UNIQUE KEY uq_active_miniapp_appid(appid),
  CONSTRAINT ck_single_miniapp CHECK(singleton_id=1),
  CONSTRAINT fk_active_miniapp FOREIGN KEY(appid) REFERENCES auth_wechat_app(appid)
) ENGINE=InnoDB;

-- app_audience remains the immutable session context, not an intrinsic property of its issuer.
ALTER TABLE auth_miniapp_session
  DROP FOREIGN KEY fk_session_app_audience,
  ADD CONSTRAINT fk_miniapp_session_issuer FOREIGN KEY (appid) REFERENCES auth_wechat_app(appid),
  ADD CONSTRAINT ck_miniapp_session_context CHECK (app_audience IN ('customer','staff'));

-- Never reactivate a credential from before cutover, even when the selected AppID stays the same.
UPDATE auth_miniapp_session SET revoked_at=GREATEST(issued_at,UTC_TIMESTAMP(3)) WHERE revoked_at IS NULL;
UPDATE auth_wechat_challenge SET consumed_at=GREATEST(issued_at,UTC_TIMESTAMP(3)),seal_key_ref=NULL,sealed_context=NULL
 WHERE consumed_at IS NULL AND expires_at>UTC_TIMESTAMP(3);
