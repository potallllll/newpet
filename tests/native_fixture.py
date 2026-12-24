"""Alternative disposable local binaries for machines without Docker. Never connect to an existing DB."""
from pathlib import Path
import os, secrets, socket, subprocess, time
from fixture_teardown import OwnedChild, assert_closed_loopback_port, cleanup_steps

class MysqlFixtureError(RuntimeError): pass

class DisposableServices:
    def __init__(self, work, mysql, redis, password):
        try:
            import mysql.connector as connector
        except ImportError as exc:
            raise RuntimeError("native test fixture requires tests/requirements-native.txt") from exc
        self.connector=connector
        self.dir=work.resolve()
        self.bin=Path(os.environ["NEWPET_NATIVE_MYSQL_BIN"]).resolve(strict=True)
        self.redis=Path(os.environ["NEWPET_NATIVE_REDIS_SERVER"]).resolve(strict=True)
        self.mysql_port,self.redis_port,self.password=mysql,redis,password
        self.ext=".exe" if os.name=="nt" else ""
        self.client=Path(os.environ.get("NEWPET_NATIVE_MYSQL_CLIENT",self.bin/("mysql"+self.ext))).resolve(strict=True)
        self.admin=secrets.token_hex(32)
        self.redis_secret=secrets.token_hex(24)
        self.processes=[]
        self.owned={}
        self.verified=False
        self.log=None

    def start(self):
        data=self.dir/"isolated-mysql"
        data.mkdir(exist_ok=False)
        init=self.dir/"initialize.sql"
        init.write_text(f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{self.admin}';\nCREATE DATABASE newpet_dev;\n"
                        f"CREATE USER 'newpet_dev'@'%' IDENTIFIED BY '{self.password}';\n"
                        "GRANT ALL ON newpet_dev.* TO 'newpet_dev'@'%';\n",encoding="ascii")
        mysql=[str(self.bin/("mysqld"+self.ext)),"--no-defaults","--basedir="+str(self.bin.parent),"--datadir="+str(data)]
        self.log=(self.dir/"native.log").open("wb")
        subprocess.run(mysql+["--initialize-insecure"],cwd=self.dir,check=True,timeout=90,stdout=self.log,stderr=self.log)
        def add(argv):
            owned=OwnedChild.start(argv,cwd=self.dir,stdout=self.log,stderr=self.log)
            self.owned[owned.handle]=owned
            self.processes.append(owned.handle)
        add(mysql+["--bind-address=127.0.0.1","--port="+str(self.mysql_port),
            "--mysqlx=OFF","--default-time-zone=+00:00","--console","--skip-log-bin","--innodb-buffer-pool-size=64M","--init-file="+str(init)])
        add([str(self.redis),"--bind","127.0.0.1","--port",str(self.redis_port),
            "--requirepass",self.redis_secret,"--appendonly","no","--save",""])
        for _ in range(160):
            if any(p.poll() is not None for p in self.processes): raise RuntimeError("isolated service did not bind")
            try:
                confirmed=self.sql("SELECT @@datadir",True)
                if Path(confirmed).resolve()!=data: raise RuntimeError("database does not belong to this fixture")
                with socket.create_connection(("127.0.0.1",self.redis_port),.5) as sock:
                    sock.sendall(("AUTH "+self.redis_secret+"\r\nPING\r\n").encode("ascii"))
                    with sock.makefile("rb") as r:
                        if r.readline()!=b"+OK\r\n" or r.readline()!=b"+PONG\r\n": raise RuntimeError("Redis does not belong to fixture")
                self.verified=True
                init.unlink(); return
            except (ConnectionError,TimeoutError,MysqlFixtureError): time.sleep(.25)
        raise RuntimeError("isolated dependencies not ready")

    def sql(self,stmt,admin=False):
        if not self.processes or self.processes[0].poll() is not None:raise RuntimeError("owned database not running")
        # Match mysql -N -B output, but read each real MySQL result/OK/error packet
        # directly. Windows mysql.exe sometimes exits 0 with no output for a
        # non-empty scalar SELECT. Never retry writes or infer success from EOF.
        def cell(value):
            if value is None:return "NULL"
            return (bytes(value).decode("utf8").replace("\\","\\\\").replace("\0","\\0")
                    .replace("\t","\\t").replace("\n","\\n"))
        try:
            with self.connector.connect(host="127.0.0.1",port=self.mysql_port,database="newpet_dev",
                    user="root" if admin else "newpet_dev",password=self.admin if admin else self.password,
                    charset="utf8mb4",connection_timeout=2,read_timeout=60,write_timeout=60,
                    allow_local_infile=False,use_pure=True,autocommit=True) as conn:
                lines=[]
                with conn.cursor(raw=True) as cur:
                    cur.execute(stmt)
                    while True:
                        if cur.with_rows:
                            lines.extend("\t".join(cell(v) for v in row) for row in cur.fetchall())
                        if not cur.nextset():break
                return "\n".join(lines).strip()
        except self.connector.Error as exc:
            message=str(exc)[:500].replace(self.password,"***").replace(self.admin,"***")
            raise MysqlFixtureError(message) from None

    def stop(self):
        def shutdown_mysql():
            if not self.processes: return
            p=self.processes[0]
            if p not in self.owned or not self.owned[p].matches(p):
                raise RuntimeError("database process identity does not belong to this fixture")
            if p.poll() is not None: return
            try:
                if Path(self.sql("SELECT @@datadir",True)).resolve()==self.dir/"isolated-mysql":
                    self.sql("SHUTDOWN",True)
                    p.wait(timeout=25)
            except (OSError,subprocess.SubprocessError,MysqlFixtureError):
                # A successful server shutdown can itself close the client connection.
                # All recorded OS handles and the verified loopback endpoints are still checked below.
                pass

        def stop_child(p):
            if p not in self.owned:
                raise RuntimeError("unknown native process; refusing to send a signal")
            self.owned[p].stop(p)

        steps=[("owned MySQL shutdown",shutdown_mysql)]
        steps.extend(("owned native process",lambda p=p:stop_child(p)) for p in reversed(self.processes))
        if self.verified:  # never probe an unverified listener from a failed startup
            steps.extend(("verified endpoint", lambda port=port:assert_closed_loopback_port(port))
                         for port in (self.mysql_port,self.redis_port))
        if self.log: steps.append(("fixture log",self.log.close))
        cleanup_steps(steps)
