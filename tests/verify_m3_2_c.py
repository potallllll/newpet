"""Local-only verified settlement SLICE, not full M3.2-C acceptance. Requires applied M3.2-B."""
import argparse, os, subprocess, sys
from pathlib import Path
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--java",default="java")
    args=ap.parse_args()
    tests=Path(__file__).resolve().parent
    for name,extra in [
            ("verify_m3_2_c_input_gate.py",{}),
            ("verify_m3_2_c_foundation.py",{}),
            ("verify_m3_2_c_cache.py",{}),
            ("verify_m3_2_c_posting.py",{"NEWPET_C_WITH_B":"1","NEWPET_C_CLIENT_REGRESSION":"1","NEWPET_C_SCOPED_ONLY":"0"}),
            ("verify_m3_2_c_posting.py",{"NEWPET_C_WITH_B":"1","NEWPET_C_CLIENT_REGRESSION":"0","NEWPET_C_SCOPED_ONLY":"1"})]:
        print("Running",name,flush=True)
        subprocess.run([sys.executable,"-B",str(tests/name),"--java",args.java],cwd=tests.parent,
                       env={**os.environ,**extra},check=True)
    print("PASS: local settlement slice only. Supplements unavailable; no production activation or full-stage signoff.")
if __name__=="__main__":main()
