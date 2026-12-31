#!/usr/bin/env bash
# Only the explicitly approved public synthetic source job; no server or user credentials.
set -euo pipefail; set +x; umask 077
test "${GITHUB_ACTIONS:-}" = true
test "$GITHUB_REPOSITORY" = potallllll/newpet
test "$GITHUB_EVENT_NAME" = push
# Reserve the complete job window inside this one-time owner authorization.
test "$(( $(date -u +%s) + 2400 ))" -lt "$(date -u -d 2026-12-31T14:00:00Z +%s)"
test "${SOURCE_RUNNER_CLASS:-}" = github-hosted
test "$(id -u)" -ne 0
test -d "$RUNNER_TEMP"
test -n "$NEWPET_AB_APPROVED_RECIPIENT_SHA"
mkdir -m 700 "$RUNNER_TEMP/newpet-synthetic-wire" "$RUNNER_TEMP/newpet-vendor" "$RUNNER_TEMP/newpet-source-deps"
export NEWPET_AB_OUT="$RUNNER_TEMP/newpet-synthetic-wire" NEWPET_AB_RECIPIENT_PEM="$PWD/qa-gh-ab/recipient-spki.pem" NEWPET_SYNTHETIC_R1=YES
export PYTHONPATH="$PWD/qa-gh-ab:$PWD/tests:$PWD/tools/isolated-private-media"
cd "$RUNNER_TEMP/newpet-vendor"
curl --silent --show-error --fail --location --proto '=https' --proto-redir '=https' --retry 2 --max-time 180 -o vendor.deb https://github.com/Cisco-Talos/clamav/releases/download/clamav-1.4.7/clamav-1.4.7.linux.x86_64.deb
echo '3bbb8ac72e9f9238d51ec6d52d8c34ab78967061ce6d15908fcbe4c4fb2bea3a  vendor.deb' | sha256sum -c -
dpkg-deb -x vendor.deb vendor
v="$PWD/vendor/usr/local"; export LD_LIBRARY_PATH="$v/lib"; mkdir -m 700 database
cat > freshclam.cfg <<CFG
DatabaseDirectory $PWD/database
DatabaseMirror database.clamav.net
DatabaseOwner $(id -un)
Foreground yes
TestDatabases yes
CFG
"$v/bin/freshclam" --config-file="$PWD/freshclam.cfg" --datadir="$PWD/database" --stdout > "$RUNNER_TEMP/newpet-source-deps/freshclam-diagnostic.txt"
cd database
sha256sum -c <<'HASH'
0b2182d229f46981ec8f535382222f7c9dfdd656b250ad47988b910a8d302365  main.cvd
26c87812416795d73f26f2c2b1ad4eaf4aba8c393de31ac489c30f254e43d6a6  daily.cvd
6d4aa01f219e988060fc419f495d07f27e0cdf1a2cccc065971da922c76f7ffb  bytecode.cvd
HASH
for f in main.cvd daily.cvd bytecode.cvd; do "$v/bin/sigtool" --info "$f" | grep -q 'Verification OK'; done
unset LD_LIBRARY_PATH
cd "$GITHUB_WORKSPACE"
for p in \
 'mysql:8.0.46 mysql@sha256:7dcddc01f13bab2f15cde676d44d01f61fc9f99fe7785e86196dfc07d358ae2b' \
 'redis:7.4.11-alpine redis@sha256:d9436322172a5b482c187bf1f363d3c4fea086fcca6b9c8a94de8f0f39ed3193' \
 'eclipse-temurin:21-jre-noble eclipse-temurin@sha256:24993b031606539deb2743c4623a63285995177fcabbf8f99378a241dddab5f7' \
 'python:3.12-slim-bookworm python@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2'; do
  read -r tag digest <<< "$p"; docker pull --quiet "$digest" >/dev/null; docker tag "$digest" "$tag"
done
# Use the exact Temurin 21.0.13.1+2 release verified against Adoptium's release manifest.
j="$RUNNER_TEMP/newpet-source-deps/jdk";mkdir -m 700 "$j"
curl --silent --show-error --fail --location --proto '=https' --proto-redir '=https' --retry 2 --max-time 220 -o "$j/jdk.tgz" 'https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jdk_x64_linux_hotspot_21.0.13.1_2.tar.gz'
echo "bb8a93f9ae6e7a693b2b721e85dbeff26ae1a77447985a8d7afcdd9c7cf6222e  $j/jdk.tgz" | sha256sum -c -
tar -xzf "$j/jdk.tgz" --strip-components=1 -C "$j"
export JAVA_HOME="$j" PATH="$j/bin:$PATH"
bash .github/scripts/bootstrap-maven.sh
mvn_bin=$(sed -n 's/^NEWPET_CI_MAVEN_BIN=//p' "$GITHUB_ENV"|tail -1)
test -x "$mvn_bin"; java -version
build_root="$RUNNER_TEMP/newpet-source-deps/audited-build"
python3 qa-gh-ab/build_copy.py "$PWD" "$build_root"
# Reproduce the audited Maven-generated pom.properties EOL and ZIP NTFS extra timestamps.
# Keep this packaging profile scoped to Maven. Runtime and integrity checks remain unchanged.
archive_args="$RUNNER_TEMP/newpet-source-deps/audited-archive.args"
printf '%s\n' '-Duser.timezone=Asia/Shanghai' '"-Dline.separator=\r\n"' > "$archive_args"
TZ=Asia/Shanghai MAVEN_OPTS="${MAVEN_OPTS:+$MAVEN_OPTS }@$archive_args" "$mvn_bin" --batch-mode --no-transfer-progress -f "$build_root/backend/pom.xml" -Dproject.build.outputTimestamp=2026-12-31T00:00:00Z -DskipTests clean package > "$RUNNER_TEMP/newpet-source-deps/build.log"
jar="$(find "$build_root/backend/target" -maxdepth 1 -name 'newpet-backend-*.jar' -type f)"; test "$(printf '%s\n' "$jar" | wc -l)" = 1 && test -f "$jar"
# The code tree and resulting standard-JAR digest are recorded; official sign-off must
# match the approved source. If a byte-pinned release JAR is required, establish reproducible
# upstream build or provision the audited artifact via an approved private read-only path.
printf 'SOURCE_A_JAR_SHA256=%s\n' "$(sha256sum "$jar" | cut -d' ' -f1)"
test -n "${NEWPET_AB_APPROVED_JAR_SHA:-}" && echo "$NEWPET_AB_APPROVED_JAR_SHA  $jar" | sha256sum -c -
# Only the hash-verified public program is readable on the non-root, read-only bind mount.
chmod 0444 -- "$jar"
python3 -m venv "$RUNNER_TEMP/newpet-source-deps/py"
py="$RUNNER_TEMP/newpet-source-deps/py/bin/python"
"$py" -m pip install --disable-pip-version-check --require-hashes -r qa-gh-ab/approved-py-requirements.txt > "$RUNNER_TEMP/newpet-source-deps/pypi.log"
driver=$("$py" qa-gh-ab/add_source_hook.py)
"$py" - "$driver" <<'PREFLIGHT'
from pathlib import Path
import sys
p=Path(sys.argv[1]);s=p.read_text();old="   jstart();poll(ready)"
if s.count(old)!=1:raise SystemExit("STOP: reviewed readiness anchor changed")
new="""   if dc('exec','-u','npapi',me,'sh','-c','test -r /input/app.jar && test ! -w /input/app.jar && head -c4 /input/app.jar >/dev/null',check=False).returncode:raise RuntimeError('SOURCE_JAR_ROLE_CHECK_FAILED')
   print('PASS actual npapi can read but cannot write the approved JAR',flush=True)
   jstart()
   try:poll(ready)
   except RuntimeError:
    def flag(*argv):return dc('exec',me,*argv,check=False).returncode==0
    log='/tmp/newpet-media-it-api.log'
    flags={'jvm_alive':flag('pgrep','-u','npapi','-x','java'),'jar_access_error':flag('grep','-Fq','Unable to access jarfile',log),'boot_error_marker':flag('grep','-Eq','APPLICATION FAILED TO START|Application run failed',log),'sql_error_marker':flag('grep','-Eq','Communications link failure|Access denied for user|Flyway.*Exception',log),'jvm_oom_marker':flag('grep','-Fq','OutOfMemoryError',log)}
    flags.update({label:out('inspect','-f','{{.State.Running}}',obj,check=False)=='true' for label,obj in [('app_running',me),('db_running',db),('redis_running',rd)]})
    print('READINESS_FLAGS '+json.dumps(flags,sort_keys=True),flush=True);raise"""
p.write_text(s.replace(old,new),encoding='utf-8',newline=chr(10))
PREFLIGHT
"$py" -u "$driver" --jar "$jar" --deb "$RUNNER_TEMP/newpet-vendor/vendor.deb" --db "$RUNNER_TEMP/newpet-vendor/database" --runtime-lock qa-gh-ab/runtime-lock-qa.json --check-saves
"$py" - <<'PY'
import io,json,os,stat,zipfile
from verify_artifact import check_zip
from pathlib import Path
p=Path(os.environ['NEWPET_AB_OUT']);names={'snapshot.aead','wrapped-key.bin','receipt.json','a-wire.json','transfer.json'}
assert {f.name for f in p.iterdir()}==names
assert all(f.is_file() and not f.is_symlink() and f.stat().st_nlink==1 for f in p.iterdir())
t=json.loads((p/'transfer.json').read_bytes());assert t['synthetic_only'] is True and t['head_sha']==os.environ['GITHUB_SHA']
assert (p/'wrapped-key.bin').stat().st_size==384 and (p/'snapshot.aead').stat().st_size<=64*1024*1024+64
outer=io.BytesIO()
with zipfile.ZipFile(outer,'w',zipfile.ZIP_STORED) as z:
 for name in names:z.write(p/name,name)
check_zip(outer.getvalue(),os.environ['GITHUB_RUN_ID'],os.environ['GITHUB_RUN_ATTEMPT'],os.environ['GITHUB_SHA'],os.environ['NEWPET_AB_APPROVED_JAR_SHA'])
print("PASS private source directories not exported; exact five names, metadata schemas, approved fingerprint and JAR, digests and bounds")
PY
