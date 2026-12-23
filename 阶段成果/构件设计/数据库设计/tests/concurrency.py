"""在独立空白测试库中运行，DSN 使用环境变量 SF_TEST_DSN。依赖 psycopg2。"""
import os, time, uuid
from concurrent.futures import ThreadPoolExecutor
import psycopg2

def run(dsn):
    applicant, reviewer, person, portal, claim = (str(uuid.uuid4()) for _ in range(5))
    def connect():
        c=psycopg2.connect(dsn)
        with c, c.cursor() as cur:
            cur.execute("SET search_path=scholar,pg_catalog")
            cur.execute("SET lock_timeout='8s'")
        return c
    a,b=connect(),connect()
    try:
        with a, a.cursor() as x:
            x.execute("SELECT count(*) FROM user_account")
            if x.fetchone()[0]:
                raise RuntimeError('只允许使用空白测试库')
            x.execute("INSERT INTO user_account(id,login_name,credential_ref,roles) VALUES(%s,'test-a','local','{researcher}'),(%s,'test-r','local','{reviewer}')",(applicant,reviewer))
            x.execute("INSERT INTO scholar(id,name) VALUES(%s,'测试人员')",(person,))
            x.execute("INSERT INTO scholar_portal(id,scholar_id) VALUES(%s,%s)",(portal,person))
            x.execute("INSERT INTO claim_application(id,portal_id,applicant_id,statement) VALUES(%s,%s,%s,'申请本人门户')",(claim,portal,applicant))
            x.execute("INSERT INTO claim_submission VALUES(%s,%s,1,'local','申请本人门户','{https://example.org/person}',now(),NULL,'https://example.org/person',NULL,true)",(claim,applicant))
            for status in ('submitted','verifying','reviewing'):
                x.execute("UPDATE claim_application SET state=%s,version=version+1 WHERE id=%s",(status,claim))
        sql="SELECT decide_claim(%s,4,%s,%s,'本地并发验证',%s)"
        def other():
            try:
                with b,b.cursor() as y:
                    y.execute(sql,(claim,reviewer,'approved',str(uuid.uuid4())))
                    return y.fetchone()
            except psycopg2.Error as exc:
                return exc.diag.message_primary
        with ThreadPoolExecutor(max_workers=1) as pool:
            with a,a.cursor() as x:
                x.execute(sql,(claim,applicant,'withdrawn',str(uuid.uuid4())))
                assert x.fetchone()==(5,)
                waiter=pool.submit(other)
                for _ in range(150):
                    x.execute('SELECT pg_backend_pid()=ANY(pg_blocking_pids(%s))',(b.get_backend_pid(),))
                    if x.fetchone()[0]:break
                    time.sleep(.02)
                else:raise AssertionError('未观察到第二个连接等待行锁')
            assert waiter.result()=='CONFLICT'
        with a,a.cursor() as x:
            x.execute('SELECT state,c.version,owner_id FROM claim_application c JOIN scholar_portal p ON p.id=c.portal_id WHERE c.id=%s',(claim,))
            assert x.fetchone()==('withdrawn',5,None)
            x.execute("SELECT count(*) FROM notification_event WHERE target_id=%s",(claim,))
            assert x.fetchone()==(1,)
        print('PASS: withdrawal holds lock; stale approval returns CONFLICT; version 5, owner NULL, only 1 notification')
    finally:
        a.close();b.close()

if __name__=='__main__':
    if os.getenv('SF_EMPTY_LAB')!='yes':
        raise SystemExit('并发测试会在空白测试库中提交样例。请指定 SF_TEST_DSN 并设置 SF_EMPTY_LAB=yes。')
    run(os.environ['SF_TEST_DSN'])
