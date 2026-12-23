-- 仅在隔离库执行。下列字符串是检查触发器用的占位符，不能用于登录。
BEGIN;
SET LOCAL search_path=scholar,pg_catalog;
SET LOCAL plpgsql.check_asserts=on;
DO $$
DECLARE a uuid:=gen_random_uuid(); other_id uuid:=gen_random_uuid();
BEGIN
 INSERT INTO user_account(id,login_name,credential_ref) VALUES(a,'Ada_01',a::text),(other_id,'Ada_02',other_id::text);
 ASSERT (SELECT roles=ARRAY['researcher'] AND enabled AND version=1 FROM user_account WHERE id=a);
 BEGIN
   INSERT INTO user_account(login_name,credential_ref) VALUES(' ada_01 ','duplicate');
   RAISE EXCEPTION '重复的登录名未被拒绝';
 EXCEPTION WHEN unique_violation THEN NULL; END;
 BEGIN
   INSERT INTO account_credential(account_id,credential_ref,password_hash) VALUES(a,other_id::text,'$argon2id$fixture');
   RAISE EXCEPTION '凭据引用不匹配';
 EXCEPTION WHEN foreign_key_violation THEN NULL; END;
 INSERT INTO account_credential(account_id,credential_ref,password_hash) VALUES(a,a::text,'$argon2id$fixture');
 INSERT INTO access_session(account_id,token_digest,expires_at) VALUES
  (a,repeat('a',64),now()+interval '7 days'),(a,repeat('b',64),now()+interval '30 days'),
  (other_id,repeat('c',64),now()+interval '7 days');
 UPDATE user_account SET display_name='Ada' WHERE id=a AND version=1;
 ASSERT (SELECT count(*)=2 FROM valid_session WHERE account_id=a);
 UPDATE account_credential SET password_hash='$argon2id$changed' WHERE account_id=a;
 ASSERT (SELECT version=3 FROM user_account WHERE id=a);
 ASSERT NOT EXISTS(SELECT FROM valid_session WHERE account_id=a);
 INSERT INTO access_session(account_id,token_digest,expires_at) VALUES(a,repeat('d',64),now()+interval '7 days');
 UPDATE user_account SET roles=ARRAY['reviewer'] WHERE id=a;
 ASSERT NOT EXISTS(SELECT FROM valid_session WHERE account_id=a);
 INSERT INTO access_session(account_id,token_digest,expires_at) VALUES(a,repeat('e',64),now()+interval '2 hours');
 UPDATE user_account SET enabled=false WHERE id=a;
 UPDATE user_account SET enabled=true WHERE id=a;
 ASSERT NOT EXISTS(SELECT FROM valid_session WHERE account_id=a);
 ASSERT EXISTS(SELECT FROM valid_session WHERE account_id=other_id);
END $$;
ROLLBACK;
