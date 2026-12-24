"""Check one compiled WeChat mini program against protected production metadata."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import subprocess


APPID = re.compile(r"wx[0-9a-f]{16}", re.ASCII)


# Never accept built-in fixtures as production identities, even if a protected
# policy accidentally repeats them. Keep in sync with package_server_test.py.
SYNTHETIC_APPIDS = frozenset({
    "wx0000000000000001", "wx0000000000000002", "wx0000000000000003",
    "wx7100000000000011", "wx7200000000000022",
})


class GateError(ValueError):
    pass


def unique_object(items):
    result = dict(items)
    if len(result) != len(items):
        raise GateError("ambiguous JSON key")
    return result


def read_object(path):
    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    if not isinstance(value, dict):
        raise GateError("release inputs must be JSON objects")
    return value


def inspect_artifact(root):
    if not root.is_dir() or root.is_symlink():
        raise GateError("compiled artifact must be a regular directory")
    entries = sorted(root.rglob("*"), key=lambda path: path.relative_to(root).as_posix())
    for entry in entries:
        if entry.is_symlink() or (not entry.is_file() and not entry.is_dir()):
            raise GateError("compiled artifact contains a link or a special file")
        if entry.name.lower() == "project.private.config.json":
            raise GateError("compiled artifact contains a private project override")
    project = read_object(root / "project.config.json")
    settings = project.get("setting")
    if not isinstance(settings, dict) or settings.get("urlCheck") is not True:
        raise GateError("WeChat domain verification must be enabled")
    if project.get("miniprogramRoot", "./") not in ("", ".", "./"):
        raise GateError("the compiled project must use the checked root")
    app = read_object(root / "app.json")
    pages = app.get("pages")
    if (not isinstance(pages, list) or not pages or any(
            not isinstance(page, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*", page)
            for page in pages) or len(set(pages)) != len(pages)
            or app.get("entryPagePath", pages[0]) not in pages):
        raise GateError("missing or invalid WeChat page registration")
    for file in ["app.js", *(page + ext for page in pages for ext in (".js", ".wxml"))]:
        target = root / file
        if not target.is_file() or not target.read_bytes().strip():
            raise GateError("missing or empty compiled WeChat entry")

    manifest = []
    for entry in entries:
        if entry.is_file():
            with entry.open("rb") as handle:
                digest = sha256()
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            manifest.append([entry.relative_to(root).as_posix(), digest.hexdigest()])
    content_id = sha256(json.dumps(manifest, separators=(",", ":")).encode("utf-8")).hexdigest()
    return project.get("appid"), content_id


def required(ok, message):
    if not ok:
        raise GateError(message)


def api_target(value):
    import urllib.parse
    required(isinstance(value,str),"missing approved API base")
    host = urllib.parse.urlsplit(value).hostname or ""
    required(re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}",host)
             and value=="https://"+host+"/api/v1" and len(host)<=253 and all(len(s)<=63 for s in host.split("."))
             and not host.endswith((".internal",".localhost",".example",".test",".invalid",".local"))
             and not any(host==d or host.endswith("."+d) for d in ("example.com","example.org","example.net")),
             "approved public HTTPS API base required")
    return value


def inspect_unified(root, base):
    import posixpath
    identity, digest = inspect_artifact(root)
    project=read_object(root/"project.config.json")
    required(project.get("compileType")=="miniprogram" and project["setting"].get("ignoreDevUnusedFiles") is False,
             "unexpected project type/pruning")
    app=read_object(root/"app.json")
    groups=app.get("subPackages",app.get("subpackages"))
    required(not ("subPackages" in app and "subpackages" in app) and isinstance(groups,list) and len(groups)==1,
             "one workbench subpackage required")
    required(app["pages"]==["pages/index/index"] and isinstance(groups[0],dict) and groups[0].get("root")=="workbench"
             and groups[0].get("independent",False) is False and groups[0].get("pages")==["pages/index/index","pages/entry/index"],
             "missing or unexpected customer, workbench or enrollment entry")
    pages=[app["pages"][0]]+["workbench/"+p for p in groups[0]["pages"]]
    anchors=[{"customer-wallet","customer-history","customer-products","customer-coupons"},
             {"staff-wallet","staff-performance","staff-boarding","staff-refunds","staff-stock","owner-coupon-templates"},set()]
    queue=[(p,False) for p in pages]; seen=set()
    while queue:
        path,component=queue.pop()
        if (path,component) in seen: continue
        seen.add((path,component))
        for suffix in (".js",".wxml",".json"):
            target=root/(path+suffix)
            required(target.is_file() and target.read_bytes().strip(),"missing native page/component entry")
        meta=read_object(root/(path+".json"))
        required(meta.get("component",False) is component,"incorrect native registration kind")
        refs=meta.get("usingComponents",{})
        required(isinstance(refs,dict),"invalid component edges")
        if path in pages:
            required(anchors[pages.index(path)]<=set(refs),"missing customer/workbench functionality")
        for target in refs.values():
            required(isinstance(target,str) and re.fullmatch(r"[A-Za-z0-9_./-]+",target),"invalid native component path")
            dest=posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join(posixpath.dirname(path),target))
            required(not dest.startswith("../") and dest!=".." and (path.startswith("workbench/") or not dest.startswith("workbench/")),
                     "component escapes main package")
            queue.append((dest,True))
    sizes={"main":0,"workbench":0}
    for entry in root.rglob("*"):
        if not entry.is_file(): continue
        required(entry.stat().st_nlink==1 and entry.suffix in {".js",".json",".wxml",".wxss"} and not entry.name.startswith("."),
                 "unexpected package file or hard link")
        sizes["workbench" if entry.relative_to(root).parts[0]=="workbench" else "main"]+=entry.stat().st_size
        raw=entry.read_bytes()
        required(not re.search(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|NEWPET_(?:[A-Z]+_)*APP_SECRET|(?:^|[^A-Za-z])gh[pousr]_[A-Za-z0-9]{24}",raw),
                 "credential marker in native project")
    # Conservative raw-byte budget, before IDE compression; official backend validation remains required.
    required(max(sizes.values())<=2*1024**2,"a main/subpackage exceeds the conservative 2 MiB budget")
    vendor=(root/"common/vendor.js").read_bytes()
    required(re.search(rb"""(?:const |,)[A-Za-z_$][\w$]*=([\x22\x27])"""+re.escape(base.encode())+rb"""\1\.replace\(/""",vendor),
             "compiled request base differs from approved HTTPS URL")
    return identity,digest,sizes


def check_release(mode, artifact, release_policy, backend_effective, phase, approved_receipt, trusted_signoff_key=None, receipt_signature=None):
    required(mode=="release" and phase in {"build","upload"},"release mode required")
    required(release_policy.resolve()!=backend_effective.resolve(),"independent policy and backend evidence required")
    paths=[release_policy,backend_effective]+([approved_receipt] if approved_receipt else [])
    for p in paths:
        required(not p.resolve().is_relative_to(artifact.resolve()) and not p.is_symlink(),"untrusted metadata location")
    policy,backend=map(read_object,[release_policy,backend_effective])
    required(set(policy)=={"environment","official_appid","known_test_appids","known_test_api_bases","api_base","approval_key_sha256","source_commit"} and policy["environment"]=="production",
             "invalid protected release policy")
    official=policy["official_appid"]; known=policy["known_test_appids"]
    required(isinstance(official,str) and APPID.fullmatch(official) and isinstance(known,list) and
             all(isinstance(v,str) and APPID.fullmatch(v) for v in known) and len(set(known))==len(known),"invalid app identity")
    registry=read_object(Path(__file__).resolve().parents[1]/"infra/wechat/development-appids.json")["known_test_appids"]
    required(set(registry)<=set(known) and official not in SYNTHETIC_APPIDS|set(known),"incomplete inventory or known test AppID")
    base=api_target(policy["api_base"])
    required(isinstance(policy["known_test_api_bases"],list) and all(isinstance(x,str) for x in policy["known_test_api_bases"])
             and base not in policy["known_test_api_bases"],"known test endpoint or missing inventory")
    required(isinstance(policy["source_commit"],str) and re.fullmatch("[0-9a-f]{40}",policy["source_commit"])
             and isinstance(policy["approval_key_sha256"],str) and re.fullmatch("[0-9a-f]{64}",policy["approval_key_sha256"]),
             "independent approved key and source commit required")
    required(set(backend)=={"auth_environment","mock_auth_enabled","appid","api_base","source_commit"} and
             backend["auth_environment"]=="production" and backend["mock_auth_enabled"] is False
             and backend["appid"]==official and backend["api_base"]==base and backend["source_commit"]==policy["source_commit"],"effective backend differs from approved identity/base")
    # An approved initializer is not enough if a second bundle also ships an old test endpoint.
    from urllib.parse import urlsplit
    deny_hosts={"api.fixture.invalid"}
    for item in policy["known_test_api_bases"]:
        u=urlsplit(item)
        required(u.scheme in ("http","https") and u.hostname and not u.username and not u.password
                 and u.path.rstrip("/")=="/api/v1" and not u.fragment and not u.query,
                 "invalid known test API inventory")
        deny_hosts.add(u.hostname.lower())
    required(urlsplit(base).hostname not in deny_hosts,"approved host is also a test host")
    identity,digest,sizes=inspect_unified(artifact,base)
    for f in artifact.rglob("*.js"):
        data=f.read_bytes().lower()
        required(not any(host.encode("ascii") in data for host in deny_hosts),"test host compiled into native application")
        for h in re.findall(rb"https?://([a-z0-9.-]+)(?::[0-9]+)?/api/v1",data):
            required(h==urlsplit(base).hostname.encode("ascii"),
                     "secondary API origin in native application")
    required(identity==official,"compiled AppID differs from approved identity")
    result={"artifact_tree_sha256":digest,"policy_sha256":sha256(release_policy.read_bytes()).hexdigest(),
            "effective_sha256":sha256(backend_effective.read_bytes()).hexdigest(),"raw_bytes":sizes,"receipt_version":1,"source_commit":policy["source_commit"]}
    if phase=="upload":
        required(approved_receipt is not None and read_object(approved_receipt)==result,"approved build receipt missing or changed")
        required(trusted_signoff_key is not None and receipt_signature is not None,"independent release signature required")
        for f in (trusted_signoff_key,receipt_signature):
            required(f.is_file() and not f.is_symlink() and f.stat().st_size<=16384 and not f.resolve().is_relative_to(artifact.resolve()),"invalid signoff input")
        key=trusted_signoff_key.read_bytes()
        required(key.startswith(b"-----BEGIN PUBLIC KEY-----") and sha256(key).hexdigest()==policy["approval_key_sha256"],"untrusted signoff key")
        verified=subprocess.run(["openssl","dgst","-sha256","-verify",str(trusted_signoff_key.resolve()),
                                 "-signature",str(receipt_signature.resolve()),str(approved_receipt.resolve())],
                                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
        required(verified.returncode==0,"release signoff signature invalid")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True)
    parser.add_argument("--phase", choices=("build", "upload"), default="build")
    parser.add_argument("--approved-receipt", type=Path)
    parser.add_argument("--artifact",type=Path,required=True)
    parser.add_argument("--release-policy", type=Path, required=True)
    parser.add_argument("--backend-effective", type=Path, required=True)
    parser.add_argument("--trusted-signoff-key",type=Path)
    parser.add_argument("--receipt-signature",type=Path)
    args = parser.parse_args()
    try:
        result = check_release(**vars(args))
    except GateError as exc:
        print(f"Release rejected: {exc}", file=sys.stderr)
        return 1
    except (OSError, UnicodeError, ValueError):
        print("Release rejected: a required artifact or JSON input is absent or invalid.", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
