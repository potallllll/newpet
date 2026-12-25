"""Run only WeChatIdentityEntryIT in fresh, loopback-only Windows MySQL/Redis; no WeChat I/O."""
from argparse import ArgumentParser
from contextlib import ExitStack
from pathlib import Path
import base64
import os
import secrets
import socket
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

def need(ok, reason):
    if not ok:
        raise RuntimeError(reason)

def port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]

def poll(proc, fn, limit=45):
    end = time.monotonic() + limit
    while time.monotonic() < end and proc.poll() is None:
        try:
            if fn():
                return
        except (ConnectionError, OSError, RuntimeError):
            pass
        time.sleep(.15)
    raise RuntimeError("The new local fixture did not become ready")

def redis_command(port_no, password, command):
    def frame(*args):
        parts = [v.encode("ascii") for v in args]
        return (b"*%d\r\n" % len(parts)) + b"".join(
            (b"$%d\r\n" % len(v)) + v + b"\r\n" for v in parts)
    with socket.create_connection(("127.0.0.1",port_no), timeout=2) as s:
        with s.makefile("rb") as f:
            s.sendall(frame("AUTH",password))
            need(f.readline() == b"+OK\r\n", "Not the owned Redis")
            s.sendall(frame(*command))
            return f.readline()

def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("java-home","maven","mysql-root","mysql-client","redis"):
        parser.add_argument("--"+name, type=Path, required=True)
    a = parser.parse_args()
    if os.name != "nt":
        parser.error("this runner needs local Windows portable binaries")
    root = Path(__file__).resolve().parents[1]
    mysqld = a.mysql_root.resolve(strict=True) / "bin/mysqld.exe"
    client = a.mysql_client.resolve(strict=True)
    redis = a.redis.resolve(strict=True)
    maven = a.maven.resolve(strict=True)
    java = a.java_home.resolve(strict=True)
    need(mysqld.is_file() and (java/"bin/javac.exe").is_file(), "portable tools are incomplete")
    # External endpoints and previous service/Java options must not carry over into this run.
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith((
        "NEWPET_","SPRING_","MYSQL_","REDIS","SERVER_","MANAGEMENT_",
        "MAVEN_","JAVA_TOOL_OPTIONS","JDK_JAVA_OPTIONS","_JAVA_OPTIONS","JDK_JAVAC_OPTIONS",
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","JAVA_HOME"))}
    env.update(JAVA_HOME=str(java), PATH=str(java/"bin")+os.pathsep+env.get("PATH",""),
               NO_PROXY="127.0.0.1,localhost", MAVEN_OPTS="-Xmx512m")
    hidden = dict(creationflags=subprocess.CREATE_NO_WINDOW)
    def run(args, **kw):
        args = [str(x) for x in args]
        return subprocess.run(args, timeout=kw.pop("timeout",50), **hidden, **kw)
    with tempfile.TemporaryDirectory(prefix="newpet-wxit-") as tmp:
        work = Path(tmp).resolve()
        data = work/"data"
        mp, rp = port(), port()
        while rp == mp:
            rp = port()
        nonce = secrets.token_hex(8)
        schema = "wxit_" + nonce
        admin, dbpass, redispass = (secrets.token_hex(24) for _ in range(3))
        def sql(q, privileged=False):
            cli = [client,"--no-defaults","--protocol=TCP","--host=127.0.0.1",
                   "--port="+str(mp),"--connect-timeout=2","--batch","--raw","--skip-column-names",
                   "--user="+("root" if privileged else schema), schema]
            res = run(cli, input=q.encode("ascii"),capture_output=True,cwd=work,
                      env={**env,"MYSQL_PWD":admin if privileged else dbpass},timeout=7)
            need(res.returncode == 0,"Query against the owned database did not complete")
            return res.stdout.decode("utf-8").strip()
        args = [mysqld,"--no-defaults","--basedir="+str(a.mysql_root.resolve()),
                "--datadir="+str(data),"--lc-messages-dir="+str(a.mysql_root.resolve()/"share"),
                "--innodb-buffer-pool-size=64M"]
        run(args+["--initialize-insecure"], cwd=work,env=env,capture_output=True,check=True)
        init = work/"bootstrap.sql"
        init.write_text(f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{admin}';\n"
                    +f"CREATE DATABASE {schema};\nCREATE USER '{schema}'@'localhost' IDENTIFIED BY '{dbpass}';\n"
                    +f"GRANT ALL ON {schema}.* TO '{schema}'@'localhost';\n",encoding="ascii")
        def launch(stack, commands):
            p = subprocess.Popen(list(map(str, commands)),cwd=work, env=env,stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, **hidden)
            def stop():
                if p.poll() is None:
                    p.terminate()
                    try: p.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        p.kill(); p.wait(timeout=10)
            stack.callback(stop)
            return p
        with ExitStack() as stack:
            db = launch(stack,args+["--bind-address=127.0.0.1","--port="+str(mp),
                "--mysqlx=OFF","--skip-log-bin","--init-file="+init.as_posix(),"--console"])
            poll(db,lambda: sql("SELECT 1") == "1")
            datadir, actual_port, actual_db, version = sql(
                "SELECT @@datadir,@@port,DATABASE(),VERSION()").split("\t")
            need(Path(datadir).resolve()==data.resolve() and int(actual_port)==mp and actual_db==schema
                 and version.startswith("8.0."),"Refused: unexpected database, directory, port or version")
            need(sql("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()")=="0",
                 "Not an empty database")
            def stop_db():
                need(Path(sql("SELECT @@datadir",True)).resolve()==data.resolve(),"Database identity changed")
                sql("SHUTDOWN",True); db.wait(timeout=20)
            stack.callback(stop_db)
            init.unlink()  # Only the file created above for this disposable instance.
            redis_cfg = work/"wxit-redis.conf"
            redis_cfg.write_text(f'bind 127.0.0.1\nport {rp}\nsave ""\nappendonly no\n'
                                 +f'protected-mode yes\nrequirepass {redispass}\n', encoding="ascii")
            cache = launch(stack,[redis,redis_cfg.name])
            poll(cache,lambda: redis_command(rp,redispass,("PING",)) == b"+PONG\r\n")
            redis_cfg.unlink()
            def stop_cache():
                redis_command(rp,redispass,("SHUTDOWN","NOSAVE")); cache.wait(timeout=12)
            stack.callback(stop_cache)
            runtime = {**env,"NEWPET_WX_IDENTITY_IT":nonce,"NEWPET_DB_USER":schema,"NEWPET_DB_PASSWORD":dbpass,
                "NEWPET_DB_URL":f"jdbc:mysql://127.0.0.1:{mp}/{schema}?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true",
                "NEWPET_REDIS_HOST":"127.0.0.1","NEWPET_REDIS_PORT":str(rp),
                "SPRING_DATA_REDIS_PASSWORD":redispass,"NEWPET_AUTH_KEY":base64.b64encode(secrets.token_bytes(32)).decode(),
                "NEWPET_SESSION_EPOCH":base64.b64encode(secrets.token_bytes(16)).decode()}
            # Do not emit request/response bodies, JDBC URLs, generated credentials or raw framework logs.
            m = run([maven,"-o","-B","-Dtest=WeChatIdentityEntryIT","test"],cwd=root/"backend",
                    env=runtime, capture_output=True, timeout=240)
            report = root/"backend/target/surefire-reports/TEST-com.newpet.auth.WeChatIdentityEntryIT.xml"
            if m.returncode != 0:
                # Do not echo Maven's potentially sensitive output or error bodies.
                import re
                lines = m.stdout.decode("utf-8","replace").splitlines()
                for line in lines:
                    if (re.fullmatch(r"\[ERROR] Tests run: .*|\[ERROR] COMPILATION ERROR .*",line)
                        or re.fullmatch(r"\s*at com\.newpet\.auth\.WeChatIdentityEntryIT[\w.$() :]+",line)):
                        print(line)
                raise RuntimeError("Local Maven entry suite failed")
            suite = ET.parse(report).getroot()
            need(all(int(suite.attrib[k])==v for k,v in {"tests":1,"failures":0,"errors":0,"skipped":0}.items()),
                 "Unexpected dedicated suite result")
            need(sql("SELECT COUNT(*) FROM outbox_channel_delivery")=="0", "Unexpected external delivery row")
            print("PASS actual Spring HTTP, mock provider, MySQL "+version+"; one application at a time: legacy exact proof, missing proof denial, preserved original subject and revoked old sessions; external-channel rows 0")
        for pn in (mp,rp):
            with socket.socket() as sock:
                sock.settimeout(.25)
                need(sock.connect_ex(("127.0.0.1",pn))!=0,"Owned service still listening")
    print("CLEAN private MySQL/Redis stopped and temporary fixture deleted")

if __name__ == "__main__":
    main()
