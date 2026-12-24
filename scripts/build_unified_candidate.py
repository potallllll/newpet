"""Build ONE unsigned native candidate from a pinned Git tree. Never reads AppSecret or uploads."""
import argparse, hashlib, json, os, re, shutil, sys, tempfile
from pathlib import Path
from check_miniapp_release import APPID, SYNTHETIC_APPIDS, GateError, api_target, inspect_unified, read_object, required
from miniapp_test_pair import ROOT, export_inputs, build_env, run, source_commit

def build(revision,policy_path,out):
    required(source_commit()==revision and re.fullmatch(r"[0-9a-f]{40}",revision),"reviewed HEAD required")
    required(not out.exists() and not out.resolve().is_relative_to(ROOT) and out.parent.is_dir(),"new external directory required")
    required(not policy_path.resolve().is_relative_to(ROOT) and not policy_path.is_symlink(),"external protected policy required")
    policy=read_object(policy_path)
    required(set(policy)=={"environment","official_appid","known_test_appids","known_test_api_bases","api_base","approval_key_sha256","source_commit"} and policy["environment"]=="production",
             "protected policy schema")
    app=policy["official_appid"]; inventory=policy["known_test_appids"]
    registry=json.loads(run(["git","show",revision+":infra/wechat/development-appids.json"],"cannot read pinned registry"))
    required(isinstance(app,str) and APPID.fullmatch(app) and isinstance(inventory,list)
             and all(isinstance(x,str) and APPID.fullmatch(x) for x in inventory) and len(set(inventory))==len(inventory)
             and set(registry["known_test_appids"])<=set(inventory)
             and app not in SYNTHETIC_APPIDS|set(inventory),"unapproved application identity")
    api=api_target(policy["api_base"])
    required(policy["source_commit"]==revision and isinstance(policy["known_test_api_bases"],list)
             and api not in policy["known_test_api_bases"] and re.fullmatch(r"[0-9a-f]{64}",policy["approval_key_sha256"]),
             "policy source, domain or key mismatch")
    with tempfile.TemporaryDirectory(prefix="newpet-candidate-",dir=out.parent) as temp:
        temp=Path(temp);src=temp/"src"; export_inputs(revision,src)
        env=build_env(src,app,api); del env["NEWPET_TEST_APPID"];env["NEWPET_BUILD_APPID"]=app
        npm=shutil.which("npm.cmd" if os.name=="nt" else "npm")
        required(npm and run(["node","-v"],"Node missing",src,env).startswith(b"v22."),"Node 22 required")
        run([npm,"ci","--offline","--ignore-scripts","--no-fund","--no-audit"],"locked offline dependencies required",src,env)
        run([npm,"run","build:miniapp"],"unified build failed",src,env)
        artifact=src/"apps/miniapp/dist/build/mp-weixin"
        identity,digest,sizes=inspect_unified(artifact,api);required(identity==app,"compiled identity mismatch")
        stage=temp/"ready";stage.mkdir();artifact.rename(stage/"miniapp")
        (stage/"candidate.json").write_text(json.dumps({"source_commit":revision,
            "source_tree":run(["git","rev-parse",revision+"^{tree}"],"missing tree").decode().strip(),
            "raw_bytes":sizes,"artifact_tree_sha256":digest,"policy_sha256":hashlib.sha256(policy_path.read_bytes()).hexdigest(),
            "release_ready":False,"classification":"unsigned-build-only"},indent=2)+"\n",encoding="utf8")
        stage.rename(out)
    return digest

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit",required=True);parser.add_argument("--policy",type=Path,required=True);parser.add_argument("--out",type=Path,required=True)
    a=parser.parse_args()
    try: print("Unsigned candidate only:",build(a.commit,a.policy,a.out))
    except (ValueError,OSError,KeyError,TypeError) as e:
        print("HOLD: required build evidence missing or invalid",file=sys.stderr);sys.exit(1)
