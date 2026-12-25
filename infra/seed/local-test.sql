-- K1 fixtures for newpet_dev. Run explicitly with scripts/seed_local.py after migration.
SET time_zone = '+00:00';
CREATE TEMPORARY TABLE newpet_k1_guard (
  ok BOOLEAN NOT NULL CHECK (ok = TRUE)
);
INSERT INTO newpet_k1_guard VALUES (DATABASE() = 'newpet_dev');
INSERT INTO newpet_k1_guard VALUES (GET_LOCK('newpet_dev:k1-local-seed', 10) = 1);
INSERT INTO newpet_k1_guard
  SELECT COUNT(*) = 2 FROM flyway_schema_history
  WHERE version IN ('001','002','1','2') AND success;

START TRANSACTION;
SET @seed_now = UTC_TIMESTAMP(3);

INSERT INTO auth_wechat_app(appid, app_audience, open_platform_namespace, enabled)
VALUES ('YOUR_UNIFIED_APPID', 'customer', 'newpet-k1-local', TRUE)
ON DUPLICATE KEY UPDATE appid = auth_wechat_app.appid;

INSERT INTO auth_miniapp_issuer(singleton_id,appid) VALUES(1,'YOUR_UNIFIED_APPID')
ON DUPLICATE KEY UPDATE appid=auth_miniapp_issuer.appid;
INSERT INTO newpet_k1_guard SELECT COUNT(*)=1 FROM auth_miniapp_issuer WHERE appid='YOUR_UNIFIED_APPID';

INSERT INTO platform_user(platform_user_id, verified_mobile, mobile_verified_at, created_at)
VALUES (910001, '+8619900000001', @seed_now, @seed_now),
       (910002, '+8619900000002', @seed_now, @seed_now)
ON DUPLICATE KEY UPDATE platform_user_id = platform_user.platform_user_id;

INSERT INTO wechat_binding(appid, openid, platform_user_id, bound_at)
VALUES ('YOUR_UNIFIED_APPID', 'newpet-k1-customer', 910001, @seed_now),
       ('YOUR_UNIFIED_APPID', 'newpet-k1-owner', 910002, @seed_now)
ON DUPLICATE KEY UPDATE appid = wechat_binding.appid;

SET @seed_hours = (
  SELECT JSON_ARRAYAGG(JSON_OBJECT('weekday', weekdays.n, 'local_start', '09:00', 'local_end', '20:00'))
  FROM (SELECT 1 AS n UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4
        UNION ALL SELECT 5 UNION ALL SELECT 6 UNION ALL SELECT 7) AS weekdays
);

INSERT INTO store(store_id, merchant_id, store_name, store_address, registered_mobile,
                  store_business_hours, store_temporary_closures, store_profile_activated_at, created_at)
VALUES (910001, 910001, 'NewPet K1 测试门店', '合成地址', '+8619900000002', @seed_hours, JSON_ARRAY(), @seed_now, @seed_now)
ON DUPLICATE KEY UPDATE store_id = store.store_id;

-- Upgrade the original K1 fixture to a published profile when replayed.
UPDATE store SET store_profile_activated_at=created_at
 WHERE store_id=910001 AND merchant_id=910001 AND store_name='NewPet K1 测试门店'
   AND registered_mobile='+8619900000002' AND store_profile_activated_at IS NULL;

INSERT INTO staff(staff_id, store_id, platform_user_id, staff_role, staff_status, staff_display_name, created_at)
VALUES (910001, 910001, 910002, 'merchant_owner', 'active', 'K1 测试老板', @seed_now)
ON DUPLICATE KEY UPDATE staff_id = staff.staff_id;

INSERT INTO active_staff_membership(platform_user_id, store_id, staff_id, staff_role)
VALUES (910002, 910001, 910001, 'merchant_owner')
ON DUPLICATE KEY UPDATE platform_user_id = active_staff_membership.platform_user_id;

INSERT INTO service_item(service_item_id, store_id, business_item_category, service_item_name, reference_price)
VALUES (910001, 910001, 'wash', 'K1 基础洗护', 80.00),
       (910002, 910001, 'wash', 'K1 深度洗护', 120.00)
ON DUPLICATE KEY UPDATE service_item_id = service_item.service_item_id;

INSERT INTO owner_pet(owner_pet_id, platform_user_id, pet_name, species, breed, profile_json, created_at)
VALUES (910001, 910001, 'K1 豆豆', 'dog', '混种', JSON_OBJECT(), @seed_now)
ON DUPLICATE KEY UPDATE owner_pet_id = owner_pet.owner_pet_id;

INSERT INTO store_customer(customer_id, store_id, platform_user_id, customer_name,
                           customer_contact_mobile, binding_state, created_at)
VALUES (910001, 910001, 910001, 'K1 测试顾客', '+8619900000001', 'bound', @seed_now)
ON DUPLICATE KEY UPDATE customer_id = store_customer.customer_id;

INSERT INTO store_pet(store_pet_id, store_id, customer_id, owner_pet_id, owner_platform_user_id,
                      pet_name, species, breed, created_at)
VALUES (910001, 910001, 910001, 910001, 910001, 'K1 豆豆', 'dog', '混种', @seed_now)
ON DUPLICATE KEY UPDATE store_pet_id = store_pet.store_pet_id;

-- A conflicting record aborts the entire transaction. Existing rows are never reset.
INSERT INTO newpet_k1_guard
SELECT COUNT(*) = 2
FROM auth_wechat_app app
JOIN wechat_binding binding ON binding.appid = app.appid
JOIN platform_user account ON account.platform_user_id = binding.platform_user_id
WHERE app.enabled AND app.open_platform_namespace = 'newpet-k1-local' AND account.account_status = 'active'
  AND ((app.appid = 'YOUR_UNIFIED_APPID' AND app.app_audience = 'customer'
    AND binding.openid = 'newpet-k1-customer' AND account.platform_user_id = 910001
    AND account.verified_mobile = '+8619900000001')
  OR (app.appid = 'YOUR_UNIFIED_APPID' AND app.app_audience = 'customer'
    AND binding.openid = 'newpet-k1-owner' AND account.platform_user_id = 910002
    AND account.verified_mobile = '+8619900000002'));

INSERT INTO newpet_k1_guard
SELECT COUNT(*) = 1 FROM store shop
JOIN active_staff_membership membership ON membership.store_id = shop.store_id
JOIN staff worker ON worker.staff_id = membership.staff_id
WHERE shop.store_id = 910001 AND shop.merchant_id = 910001 AND shop.store_status = 'active'
  AND shop.store_name = 'NewPet K1 测试门店' AND shop.registered_mobile = '+8619900000002'
  AND membership.platform_user_id = 910002 AND worker.staff_id = 910001
  AND worker.staff_role = 'merchant_owner' AND worker.staff_status = 'active';

INSERT INTO newpet_k1_guard
SELECT COUNT(*) = 2 FROM service_item
WHERE store_id = 910001 AND business_item_category = 'wash' AND service_item_enabled
  AND ((service_item_id = 910001 AND service_item_name = 'K1 基础洗护')
    OR (service_item_id = 910002 AND service_item_name = 'K1 深度洗护'));

INSERT INTO newpet_k1_guard
SELECT COUNT(*) = 1 FROM store_pet pet
JOIN owner_pet owned ON owned.owner_pet_id = pet.owner_pet_id
JOIN store_customer customer ON customer.customer_id = pet.customer_id AND customer.store_id = pet.store_id
WHERE pet.store_pet_id = 910001 AND pet.store_id = 910001
  AND customer.customer_id = 910001 AND customer.platform_user_id = 910001
  AND customer.customer_name = 'K1 测试顾客' AND customer.binding_state = 'bound'
  AND owned.owner_pet_id = 910001 AND owned.platform_user_id = 910001 AND owned.pet_name = 'K1 豆豆'
  AND pet.archived_at IS NULL;

COMMIT;
DO RELEASE_LOCK('newpet_dev:k1-local-seed');
SELECT 'K1 fixtures ready: 2 apps, 1 store, 1 owner, 2 wash items, 1 customer, 1 pet';
