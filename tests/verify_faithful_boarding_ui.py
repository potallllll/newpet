"""Staff boarding R12 regression; genuine temporary MySQL / Redis and actual UI."""
import os,subprocess
from verify_k2 import main,ROOT
from verify_faithful_desk import seed
def scenario(base,sql):
    seed(base,sql)
    subprocess.run(["node",str(ROOT/"tests/verify_faithful_boarding_build.cjs"),base],cwd=ROOT,check=True,timeout=45)
    subprocess.run(["node",str(ROOT/"tests/verify_miniapp_design_ui.cjs"),base],cwd=ROOT,env={**os.environ,"UI_DESIGN_SCENARIO":"boarding-journey"},check=True,timeout=150)
if __name__=="__main__":
    main(scenario,client_probe=None)
