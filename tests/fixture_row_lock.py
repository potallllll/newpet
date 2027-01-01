"""Deterministically hold one existing row in the disposable K2 MySQL project only."""
from contextlib import contextmanager
import re,secrets,subprocess,time
from fixture_teardown import OwnedChild

@contextmanager
def held_fixture_row(sql,table,identifier,*,native,compose,env,work,mysql_port,password):
    cols={'store_pet':'store_pet_id','product_sku':'sku_id'}
    if table not in cols or not re.fullmatch(r'[1-9][0-9]{0,19}',str(identifier)):raise ValueError('unsupported test lock')
    column=cols[table];row=str(identifier)
    if sql(f'SELECT COUNT(*) FROM {table} WHERE {column}={row}')!='1':raise AssertionError('fixture row missing')
    marker='newpet-qa-held-'+secrets.token_hex(10)
    if native:
        if not native.verified:raise RuntimeError('fixture is not verified')
        argv=[str(native.client),'--no-defaults','--protocol=TCP','-h127.0.0.1','-P'+str(mysql_port),'-unewpet_dev','-N','-B','--unbuffered','newpet_dev']
        child_env={**env,'MYSQL_PWD':password}
    else:
        argv=compose+['exec','-T','mysql','sh','-c','export MYSQL_PWD="$MYSQL_PASSWORD"; exec mysql --protocol=TCP -h127.0.0.1 -unewpet_dev -N -B --unbuffered newpet_dev']
        child_env=env
    child=OwnedChild.start(argv,cwd=work,env=child_env,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    proc=child.handle
    try:
        proc.stdin.write((f'START TRANSACTION; SELECT {column} FROM {table} WHERE {column}={row} FOR UPDATE; '
                          f"SELECT GET_LOCK('{marker}',0);\n").encode('ascii'));proc.stdin.flush()
        expiry=time.monotonic()+15
        while time.monotonic()<expiry:
            if proc.poll() is not None:raise AssertionError('disposable holder exited before acquiring its row')
            connection=sql(f"SELECT IS_USED_LOCK('{marker}')")
            if connection.isdigit():break
            time.sleep(.05)
        else:raise AssertionError('disposable lock acquisition not observed')
        yield int(connection)
        if proc.poll() is not None:raise AssertionError('holder ended before the driver released it')
    finally:
        try:
            if proc.poll() is None:
                proc.communicate((f"ROLLBACK; SELECT RELEASE_LOCK('{marker}');\n").encode('ascii'),timeout=12)
                if proc.returncode or sql(f"SELECT IS_USED_LOCK('{marker}')")!='NULL':raise AssertionError('fixture lock release failed')
        finally:
            if proc.poll() is None:child.stop(proc)
            if proc.stdin and not proc.stdin.closed:proc.stdin.close()
            if proc.stderr and not proc.stderr.closed:proc.stderr.close()
