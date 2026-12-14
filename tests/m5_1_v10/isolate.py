"""Local evidence runner: separate, freshly initialized portable MySQL and Redis; never use existing services."""
import argparse, json, os, secrets, socket, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.request import urlopen, build_opener, ProxyHandler, install_opener
from urllib.error import HTTPError
from datetime import datetime, timezone
import hashlib
from contextlib import ExitStack

PIN="25c6ba35e4e41ef6c26ec279ce7323c258f2bdce"
p=argparse.ArgumentParser(description="M5.1 synthetic proof on Windows; never connect to an existing service.")
p.add_argument("--repo",required=True,type=Path)
p.add_argument("--case",choices=("payment","inbox","read"),required=True)
for k in ("mysql-root","mysql-client","redis","java"):
    p.add_argument("--"+k,required=True,type=Path)
p.add_argument("--expect-jar",help="Require a known prior test artifact digest. For a fresh build leave unset and record the new digest.")
args=p.parse_args()
if not __debug__: raise RuntimeError("Assertions are required; never use -O.")
root=args.repo.resolve()
def git(*argv):
    return subprocess.check_output(["git","-C",str(root),*argv],text=True,timeout=15).strip()
def check_source():
    assert git("rev-parse","HEAD")==PIN
    assert not git("status","--porcelain","--untracked-files=all"), "Exact clean Git baseline required."
check_source()
jar=root/"backend/target/newpet-backend-0.1.0-SNAPSHOT.jar"
assert jar.is_file(), "Build the exact clean checkout before this run."
for k in tuple(os.environ):
    if k.upper() in {"HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NODE_OPTIONS","NODE_USE_ENV_PROXY","DOCKER_HOST","DOCKER_CONTEXT","JAVA_TOOL_OPTIONS","JDK_JAVA_OPTIONS","_JAVA_OPTIONS","JDK_JAVAC_OPTIONS"} or k.startswith(("NEWPET_","SPRING_","MYSQL_","COMPOSE_","SERVER_","MANAGEMENT_")):
        os.environ.pop(k,None)
os.environ.update(NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
install_opener(build_opener(ProxyHandler({})))
sys.path.insert(0,str(root/"tests"))
import importlib
module,exercise="cases",args.case
LOCAL={"NEWPET_COUPONFOUNDATION_ENABLED":"true","NEWPET_COUPONFOUNDATION_SETTLEMENTPOSTING":"true",
       "NEWPET_WALLET_LOCAL_RECHARGE_ENABLED":"true","NEWPET_COUPONFOUNDATION_SWEEPINITIALDELAY":"1h"}
if args.case=="payment":
    from verify_m3_2_c2 import LOCAL
started=datetime.now(timezone.utc).isoformat(timespec="seconds")
art={"case":args.case,"source_commit":PIN,"source_tree":git("rev-parse","HEAD^{tree}"),"started_at_utc":started,
     "app_jar_sha256":hashlib.sha256(jar.read_bytes()).hexdigest()}
art["test_files_sha256"]={name:hashlib.sha256((Path(__file__).resolve().parent/name).read_bytes()).hexdigest() for name in ("cases.py","isolate.py")}
if args.expect_jar:
    assert art["app_jar_sha256"]==args.expect_jar
jv=subprocess.check_output([str(args.java),"-version"],stderr=subprocess.STDOUT,text=True,timeout=10).splitlines()[0]
rv=subprocess.check_output([str(args.redis),"--version"],stderr=subprocess.STDOUT,text=True,timeout=10).strip()
assert '"21.' in jv and "v=7.4.11" in rv, (jv,rv)
art["java"]=jv
art["redis"]="7.4.11"
def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        return s.getsockname()[1]
def require(cond,why):
    if not cond: raise RuntimeError(why)
newenv={k:v for k,v in os.environ.items() if k.upper() in {"PATH","PATHEXT","SYSTEMROOT","WINDIR","TEMP","TMP","COMSPEC","USERPROFILE","HOMEDRIVE","HOMEPATH","JAVA_HOME","PROGRAMFILES","PROGRAMFILES(X86)","NO_PROXY","LANG","PYTHONUTF8"}}
newenv["PYTHONIOENCODING"]="utf-8"
hidden={"creationflags":getattr(subprocess,"CREATE_NO_WINDOW",0)}
def run(argv,**kwargs):
    return subprocess.run(list(map(str,argv)),timeout=kwargs.pop("timeout",80),check=True,**hidden,**kwargs)
def cli(password,user,db=None):
    cmd=[args.mysql_client,"--no-defaults","--protocol=TCP","--host=127.0.0.1",f"--port={mp}",
         "--connect-timeout=3","--batch","--skip-column-names","--default-character-set=utf8mb4","--user="+user]
    return cmd+([db] if db else []),{**newenv,"MYSQL_PWD":password}
def fetch(stmt,user="newpet_dev",database="newpet_dev",*,admin=False):
    if admin: user="root"
    cmd,env=cli(pw if user=="newpet_dev" else rootpw,user,database)
    result=subprocess.run(list(map(str,cmd)),input=stmt.encode("utf-8"),capture_output=True,env=env,
                          cwd=str(work),timeout=40,**hidden)
    if result.returncode: raise RuntimeError("isolated mysql client error",result.returncode)
    return result.stdout.decode("utf-8","strict").replace("\r\n","\n").strip()
def spawn(stack,label,argv,env):
    log=stack.enter_context((work/(label+".log")).open("wb"))
    proc=subprocess.Popen(list(map(str,argv)),env=env,cwd=work,stdout=log,stderr=log,**hidden)
    def stop():
        if proc.poll() is None:
            proc.terminate()
            try: proc.wait(timeout=10)
            except subprocess.TimeoutExpired: proc.kill();proc.wait(timeout=6)
    stack.callback(stop)
    return proc
def ready(test,proc,seconds):
    end=time.monotonic()+seconds
    while time.monotonic()<end and proc.poll() is None:
        try:
            if test():return
        except Exception:pass
        time.sleep(.3)
    raise RuntimeError("dedicated fixture readiness failed (process status "+str(proc.poll())+")")
with tempfile.TemporaryDirectory(prefix="m51-v10-owned-",dir=Path(__file__).resolve().parent) as folder:
    work=Path(folder); data=work/"mysql-data"
    reserved=set()
    while len(reserved)<3: reserved.add(port())
    mp,rp,hp=reserved
    pw=secrets.token_hex(24); rootpw=secrets.token_hex(24); redis_pw=secrets.token_hex(24)
    env={**newenv,**LOCAL,"NEWPET_DB_USER":"newpet_dev","NEWPET_DB_PASSWORD":pw,"NEWPET_MYSQL_PORT":str(mp),
      "NEWPET_DB_URL":f"jdbc:mysql://127.0.0.1:{mp}/newpet_dev?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true",
      "NEWPET_REDIS_HOST":"127.0.0.1","NEWPET_REDIS_PORT":str(rp),"SPRING_DATA_REDIS_PASSWORD":redis_pw,
      "NEWPET_BACKEND_PORT":str(hp),"NEWPET_BIND_ADDRESS":"127.0.0.1","SPRING_PROFILES_ACTIVE":"local",
      "NEWPET_AUTH_ENVIRONMENT":"local","NEWPET_MOCK_AUTH_ENABLED":"true"}
    server=args.mysql_root/"bin/mysqld.exe"
    mysqlargs=[server,"--no-defaults","--basedir="+str(args.mysql_root),"--datadir="+str(data),
               "--lc-messages-dir="+str(args.mysql_root/"share"),"--innodb-buffer-pool-size=64M"]
    run(mysqlargs+["--initialize-insecure"],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,env=newenv,cwd=work)
    # Bootstrap random passwords before accepting TCP. Nothing from the local host's MySQL config is read.
    init=work/"bootstrap.sql"
    init.write_text(f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{rootpw}';\nCREATE DATABASE newpet_dev;\n"
                  +f"CREATE USER 'newpet_dev'@'localhost' IDENTIFIED BY '{pw}';\nGRANT ALL ON newpet_dev.* TO 'newpet_dev'@'localhost';\n",encoding="ascii")
    with ExitStack() as stack:
        mysql=spawn(stack,"isolated-mysql",mysqlargs+["--bind-address=127.0.0.1","--port="+str(mp),"--mysqlx=OFF",
             "--skip-log-bin","--init-file="+init.as_posix(),"--console"],newenv)
        ready(lambda: fetch("SELECT 1")=="1",mysql,55)
        probe=fetch("SELECT @@datadir,@@port,DATABASE(),VERSION()").split("\t")
        require(Path(probe[0].replace("\\\\","\\")).resolve()==data.resolve() and int(probe[1])==mp and probe[2]=="newpet_dev",
                "unexpected DB target: no schema was touched by application")
        require(probe[3].startswith("8.0.46"),"unexpected MySQL version")
        art["mysql"]=probe[3]
        print("Dedicated MySQL "+probe[3]+": new datadir and loopback port verified, no existing server",flush=True)
        def no_listener(port):
            until=time.monotonic()+18
            while time.monotonic()<until:
                with socket.socket() as client:
                    client.settimeout(.25)
                    if client.connect_ex(("127.0.0.1",port))!=0: return
                time.sleep(.25)
            raise RuntimeError("dedicated fixture still has a listener at shutdown")
        def shutdown_owned_mysql():
            here=fetch("SELECT @@datadir",user="root")
            require(Path(here.replace("\\\\","\\")).resolve()==data.resolve(),"refusing shutdown: wrong datadir")
            fetch("SHUTDOWN",user="root")
            no_listener(mp)
            mysql.wait(timeout=20)
            print("PASS verified own MySQL graceful shutdown",flush=True)
        stack.callback(shutdown_owned_mysql)
        # Own process/password/loopback only. No cache command is ever applied to a shared service.
        redis_process=None
        redis_generation=0
        def redis_send(sock,*bits):
            def part(v):
                v=v.encode("ascii")
                return b"$"+str(len(v)).encode()+b"\r\n"+v+b"\r\n"
            sock.sendall(b"*"+str(len(bits)).encode()+b"\r\n"+b"".join(map(part,bits)))
        def redis_connection():
            so=socket.create_connection(("127.0.0.1",rp),timeout=1.5)
            try:
                redis_send(so,"AUTH",redis_pw)
                require(so.recv(256).startswith(b"+OK"),"not own authenticated Redis")
                return so
            except BaseException:
                so.close()
                raise
        def redis_ping():
            with redis_connection() as so:
                redis_send(so,"PING")
                return so.recv(128).startswith(b"+PONG")
        def start_redis():
            # This helper is evaluated in module scope; ownership is still by this Popen and secret.
            global redis_process, redis_generation
            require(redis_process is None, "own Redis was not closed before restart")
            redis_generation += 1
            log=stack.enter_context((work/f"isolated-redis-{redis_generation}.log").open("wb"))
            redis_process=subprocess.Popen(list(map(str,[args.redis,"--bind","127.0.0.1",
                "--port",rp,"--save","","--appendonly","no","--requirepass",redis_pw])),
                cwd=work,env=newenv,stdout=log,stderr=log,**hidden)
            ready(redis_ping,redis_process,18)
        def stop_redis():
            global redis_process
            if redis_process is None:
                return
            proc=redis_process
            if proc.poll() is None:
                try:
                    with redis_connection() as so:
                        redis_send(so,"SHUTDOWN","NOSAVE")
                        try:
                            so.recv(128)
                        except ConnectionResetError:
                            pass  # authenticated shutdown may close the Windows socket mid-read
                    no_listener(rp)
                    proc.wait(timeout=10)
                finally:
                    if proc.poll() is None:
                        proc.terminate()
                        proc.wait(timeout=6)
            no_listener(rp)
            redis_process=None
            print("PASS verified own Redis shutdown",flush=True)
        stack.callback(stop_redis)
        start_redis()
        stack.callback(no_listener,hp)
        app=spawn(stack,"isolated-app",[args.java,"-XX:ActiveProcessorCount=3","-Xmx448m","-jar",jar],env)
        class Fixture:
            def readiness(self):
                try:
                    response=urlopen(f"http://127.0.0.1:{hp}/actuator/health/readiness",timeout=6)
                except HTTPError as exc:
                    response=exc
                with response:
                    return response.status,json.load(response)["status"]
        fixture=Fixture()
        try:
            ready(lambda: fixture.readiness()==(200,"UP"),app,75)
            fetch((root/"infra/seed/local-test.sql").read_text(encoding="utf-8"))
            assert fetch("SELECT COUNT(*) FROM flyway_schema_history WHERE version IN ('001','002','003','1','2','3') AND success")=="3"
            art["migration_versions_verified"]=["V001","V002","V003"]
            endpoint=f"http://127.0.0.1:{hp}/api/v1"
            val=getattr(importlib.import_module(module),exercise)(endpoint,fetch)
            art["source_module"]=module
            art["exercise"]=exercise
            art["assertion_result"]=val if isinstance(val,dict) else None
            # Read only this newly owned application log; export bounded class/codes, never IDs or raw lines.
            import re
            from collections import Counter
            pattern=r"exception_type=([A-Za-z0-9_$]{1,96}), sql_state=([A-Za-z0-9]{5}|none), vendor_code=(-?[0-9]{1,10}|none)"
            text=(work/"isolated-app.log").read_text(encoding="utf-8",errors="replace")
            art["dependency_diagnostic_classes"] = dict(sorted(Counter("/".join(x) for x in re.findall(pattern,text)).items()))
        except Exception:
            raise
assert not Path(folder).exists(), "Fixture directory was not cleaned."
assert hashlib.sha256(jar.read_bytes()).hexdigest()==art["app_jar_sha256"]
check_source()
art["finished_at_utc"]=datetime.now(timezone.utc).isoformat(timespec="seconds")
art.update(result=val["verdict"], fixture_stopped_and_removed=True,
           boundary="bounded Windows local regression, not target environment, load, deployment, or formal acceptance")
print("M51_V10_RESULT "+json.dumps(art,ensure_ascii=False),flush=True)
if art["result"] != "PASS": sys.exit(2)
