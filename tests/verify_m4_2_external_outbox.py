"""Opt-in NewPet v0.2 regression using local Windows binaries, no persistent services or external sender."""
from contextlib import ExitStack
from pathlib import Path
import argparse, hashlib, json, os, secrets, socket, subprocess, sys, tempfile, time
import pymysql
from urllib.request import build_opener, HTTPRedirectHandler, install_opener, ProxyHandler, urlopen

p=argparse.ArgumentParser(description=__doc__)
for k in ("java","mysql-root","mysql-client","redis"):
    p.add_argument("--"+k,required=True,type=Path)
args=p.parse_args()
if os.name != "nt":
    p.error("this optional fixture needs local Windows MySQL and Redis binaries; it is not part of Linux CI")
root=Path(__file__).resolve().parents[1]
here=root/"tests"/"m42_external_outbox"
temp_parent=Path(tempfile.gettempdir()).resolve(strict=True)
head=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
jar=root/"backend/target/newpet-backend-0.1.0-SNAPSHOT.jar"
server=args.mysql_root/"bin/mysqld.exe"
client_script=here/"probe_external_outbox_v02.py"
admin_client=args.mysql_client.with_name("mysqladmin.exe")
for f in [server,args.mysql_client,admin_client,args.redis,args.java,client_script,jar]:
    assert f.is_file(), str(f)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        raise RuntimeError("redirect denied in synthetic loopback fixture")
install_opener(build_opener(ProxyHandler({}),NoRedirect()))
sys.path.insert(0,str(here))
from probe_external_outbox_v02 import exercise

# Pass system settings only; do not inherit real app, cloud, proxy, or repository credentials.
os_settings={"SYSTEMROOT","WINDIR","SYSTEMDRIVE","PATH","PATHEXT","COMSPEC","OS","PROCESSOR_ARCHITECTURE",
             "USERPROFILE","HOMEDRIVE","HOMEPATH","LOCALAPPDATA","APPDATA","PROGRAMDATA"}
baseenv={k:v for k,v in os.environ.items() if k.upper() in os_settings}
hidden={"creationflags":getattr(subprocess,"CREATE_NO_WINDOW",0)}

def execute(argv,**kw):
    return subprocess.run(list(map(str,argv)),check=True,timeout=kw.pop("timeout",80),**hidden,**kw)

def check(cond,why):
    if not cond: raise RuntimeError(why)

def spawn(stack,work,label,args,env):
    log=stack.enter_context((work/(label+".log")).open("wb"))
    child=subprocess.Popen(list(map(str,args)),env=env,cwd=work,stdout=log,stderr=log,**hidden)
    def stop():
        if child.poll() is None:
            child.terminate()
            try: child.wait(timeout=8)
            except subprocess.TimeoutExpired: child.kill();child.wait(timeout=6)
    stack.callback(stop)
    return child

def wait_for(probe,child,seconds):
    end=time.monotonic()+seconds
    while time.monotonic()<end and child.poll() is None:
        try:
            if probe(): return
        except Exception: pass
        time.sleep(.25)
    raise RuntimeError("owned loopback fixture readiness failed (process "+str(child.poll())+")")

def resp(s,*words):
    frame=f"*{len(words)}\r\n".encode()
    for w in words:
        x=w.encode();frame+=("$"+str(len(x))+"\r\n").encode()+x+b"\r\n"
    s.sendall(frame)

def redis_probe(port,passwd):
    with socket.create_connection(("127.0.0.1",port),timeout=2) as s:
        with s.makefile("rb") as f:
            resp(s,"AUTH",passwd)
            if f.readline()!=b"+OK\r\n": return False
            resp(s,"PING")
            return f.readline()==b"+PONG\r\n"

def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()

print(f"Checkout {head}; local backend JAR SHA256 {sha(jar)}",flush=True)
with tempfile.TemporaryDirectory(prefix="newpet-m42-fixture-synthetic-",dir=str(temp_parent),ignore_cleanup_errors=False) as folder:
    work=Path(folder).resolve()
    assert work.parent==temp_parent and work.name.startswith("newpet-m42-fixture-synthetic-")
    data=work/"db"
    env={**baseenv,"PYTHONIOENCODING":"utf-8","TEMP":str(work),"TMP":str(work)}
    password=secrets.token_hex(24); rootpw=secrets.token_hex(24); redispw=secrets.token_hex(24)
    with ExitStack() as stack:
        reserves=[]
        for _ in range(3):
            s=stack.enter_context(socket.socket())
            if hasattr(socket,"SO_EXCLUSIVEADDRUSE"): s.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            s.bind(("127.0.0.1",0));reserves.append(s)
        mp,rp,hp=[s.getsockname()[1] for s in reserves]
        if len(set([mp,rp,hp])) != 3: raise RuntimeError("isolated listener ports must differ")
        children=[]
        opts=[server,"--no-defaults","--no-monitor","--basedir="+str(args.mysql_root),"--datadir="+str(data),
              "--lc-messages-dir="+str(args.mysql_root/"share"),"--innodb-buffer-pool-size=64M"]
        execute(opts+["--initialize-insecure"],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,cwd=work,env=env)
        init=work/"bootstrap.sql"
        init.write_text(f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{rootpw}';\nCREATE DATABASE newpet_dev;\n"
                        +f"CREATE USER 'newpet_dev'@'localhost' IDENTIFIED BY '{password}';\n"
                        +"GRANT ALL ON newpet_dev.* TO 'newpet_dev'@'localhost';\n",encoding="ascii")
        def sql(q):
            c=[args.mysql_client,"--no-defaults","--no-login-paths","--protocol=TCP","--host=127.0.0.1",f"--port={mp}",
               "--connect-timeout=3","--batch","--raw","--skip-column-names","--default-character-set=utf8mb4",
               "--user=newpet_dev","newpet_dev"]
            try:
                result=execute(c,input=q.encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={**env,"MYSQL_PWD":password},cwd=work)
            except subprocess.CalledProcessError as ex:
                clean=ex.stderr.decode("utf-8","replace").replace(password,"[redacted]") if ex.stderr else ""
                raise RuntimeError("independent SQL fixture failed: "+clean[:430]) from None
            return result.stdout.decode("utf-8").strip()
        reserves[0].close()
        mysql=spawn(stack,work,"mysql",opts+["--bind-address=127.0.0.1","--port="+str(mp),"--mysqlx=OFF",
                   "--skip-log-bin","--init-file="+init.as_posix(),"--console"],env)
        children.append(mysql)
        wait_for(lambda:sql("SELECT 1")=="1",mysql,55)
        probe=sql("SELECT @@datadir,@@port,DATABASE(),VERSION(),@@bind_address").split("\t")
        check(Path(probe[0]).resolve()==data.resolve() and int(probe[1])==mp and probe[2]=="newpet_dev"
              and probe[3].startswith("8.0.") and probe[4]=="127.0.0.1","unexpected mysql data target")
        def stop_mysql_clean():
            if mysql.poll() is None:
                shutdown=[admin_client,"--no-defaults","--no-login-paths","--protocol=TCP","--host=127.0.0.1",f"--port={mp}",
                          "--connect-timeout=3","--user=root","shutdown"]
                try:
                    execute(shutdown,timeout=12,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env={**env,"MYSQL_PWD":rootpw},cwd=work)
                    mysql.wait(timeout=8)
                except (subprocess.SubprocessError,OSError): pass
        stack.callback(stop_mysql_clean)
        init.unlink()
        print(f"MySQL {probe[3]}: empty independent datadir, role, database and loopback bind verified",flush=True)
        reserves[1].close()
        redis=spawn(stack,work,"redis",[args.redis,"--bind","127.0.0.1","--port",str(rp),"--protected-mode","yes",
                    "--save","","--appendonly","no","--requirepass",redispw],env)
        children.append(redis)
        wait_for(lambda:redis_probe(rp,redispw),redis,30)
        version=execute([args.redis,"--version"],capture_output=True,env=env,cwd=work).stdout.decode().strip()
        print("Redis verified loopback AUTH/PONG ("+version.split()[2]+"); no installed service reused",flush=True)
        reserves[2].close()
        app_env={**env,"NEWPET_DB_USER":"newpet_dev","NEWPET_DB_PASSWORD":password,"NEWPET_MYSQL_PORT":str(mp),
            "NEWPET_DB_URL":f"jdbc:mysql://127.0.0.1:{mp}/newpet_dev?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true",
            "NEWPET_REDIS_HOST":"127.0.0.1","NEWPET_REDIS_PORT":str(rp),"SPRING_DATA_REDIS_PASSWORD":redispw,
            "NEWPET_BACKEND_PORT":str(hp),"NEWPET_BIND_ADDRESS":"127.0.0.1","SPRING_PROFILES_ACTIVE":"local",
            "NEWPET_AUTH_ENVIRONMENT":"local","NEWPET_MOCK_AUTH_ENABLED":"true"}
        app=spawn(stack,work,"app",[args.java,"-Xmx448m","-jar",jar],app_env)
        children.append(app)
        endpoint=f"http://127.0.0.1:{hp}/api/v1"
        try:
            def health():
                with urlopen(f"http://127.0.0.1:{hp}/actuator/health/readiness",timeout=3) as r:
                    return json.load(r)["status"]=="UP"
            wait_for(health,app,65)
            sql((root/"infra/seed/local-test.sql").read_text(encoding="utf-8"))
            def connect():
                if mysql.poll() is not None:
                    raise RuntimeError("isolated MySQL stopped")
                return pymysql.connect(host="127.0.0.1",port=mp,user="newpet_dev",password=password,database="newpet_dev",
                                       connect_timeout=3,read_timeout=12,write_timeout=12,
                                       autocommit=False,charset="utf8mb4",cursorclass=pymysql.cursors.DictCursor)
            exercise(endpoint,connect)
        except Exception:
            for name in ["app","redis"]:
                f=work/(name+".log")
                for l in f.read_text(encoding="utf-8",errors="replace").splitlines()[-36:]:
                    if any(k in l for k in ("ERROR","Caused by:","SQLState","RedisConnectionFailure")):
                        for secret in (password,rootpw,redispw):l=l.replace(secret,"[redacted]")
                        print(l[:300],flush=True)
            raise
    check(all(c.poll() is not None for c in children),"orphan fixture process")
    for port in [mp,rp,hp]:
        with socket.socket() as s:
            s.settimeout(.4)
            check(s.connect_ex(("127.0.0.1",port))!=0,"fixture listener still open")
check(not work.exists(),"fixture directory should have been deleted")
print("PASS own 3 processes and listeners stopped, temporary data directory deleted; no WSL or external services",flush=True)
