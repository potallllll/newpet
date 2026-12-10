#!/usr/bin/env bash
# Only fixture archives and a synthetic curl are used here; the next CI
# command performs the actual cold download and checks the repository pin.
set -euo pipefail
root="$(pwd)/.github/scripts/bootstrap-maven.sh"
scratch="$(mktemp -d -- "${RUNNER_TEMP:?}/newpet-maven-test.XXXXXX")"
fake="$scratch/fakebin"
mkdir -p "$fake"
python - "$scratch" <<'PY'
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo
root = Path(sys.argv[1])
for name, maven, java in [('good', '3.9.16', '21.0.1'), ('wrong-maven', '3.9.160', '21.0.1'), ('wrong-java', '3.9.16', '17.0.1')]:
    with ZipFile(root / f'{name}.zip', 'w') as zip:
        info = ZipInfo('apache-maven-3.9.16/bin/mvn')
        info.create_system = 3
        info.external_attr = 0o100755 << 16
        zip.writestr(info, f'#!/bin/sh\nprintf "\\033[0mApache Maven {maven}\\nJava version: {java}\\n"\n')
PY
cat > "$fake/curl" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
[[ "$1" == --disable ]]
flags=" $* "
for arg in " --proto =https " " --tlsv1.2 " " --max-time 45 " " --connect-timeout 8 "; do
  [[ "$flags" == *"$arg"* ]]
done
[[ "$flags" != *" --location "* && "$flags" != *" --insecure "* ]]
while [[ $# -gt 1 ]]; do
  case "$1" in --output) target=$2; shift ;; esac
  shift
done
case "$1" in
  https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/3.9.16/apache-maven-3.9.16-bin.zip) host=central ;;
  https://dlcdn.apache.org/maven/maven-3/3.9.16/binaries/apache-maven-3.9.16-bin.zip) host=cdn ;;
  *) exit 97 ;;
esac
printf '%s\n' "$host" >> "$ATTEMPTS"
case "$TEST_CASE:$host" in
  central-429:central|both-429:*) echo '429'; exit 22 ;;
  partial:central) printf 'incomplete' > "$target"; echo '200'; exit 28 ;;
  tls-error:central) echo '000'; exit 60 ;;
  missing:central) echo '404'; exit 22 ;;
  redirect:central) echo '302'; exit 0 ;;
  bad-checksum:*) printf 'unverified bytes' > "$target" ;;
  *) cp -- "$FIXTURE_ARCHIVE" "$target" ;;
esac
echo '200'
SH
chmod +x "$fake/curl"

verify() {
  local name=$1 expected=$2 attempts=$3 message=$4 fixture=good sha url
  local dir="$scratch/$name" code=0
  mkdir -p "$dir/backend/.mvn/wrapper" "$dir/runner"
  case "$name" in wrong-maven|wrong-java) fixture=$name ;; esac
  url='https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/3.9.16/apache-maven-3.9.16-bin.zip'
  [[ "$name" != wrong-url ]] || url='http://repo.maven.apache.org/not-the-pinned-url.zip'
  sha="$(sha256sum < "$scratch/$fixture.zip")"
  {
    printf 'distributionUrl=%s\n' "$url"
    [[ "$name" == no-checksum ]] || printf 'distributionSha256Sum=%s\n' "${sha%% *}"
    if [[ "$name" == duplicate-pin ]]; then printf 'distributionSha256Sum=%s\n' "${sha%% *}"; fi
  } > "$dir/backend/.mvn/wrapper/maven-wrapper.properties"
  : > "$dir/attempts"
  : > "$dir/job.env"
  (
    cd "$dir"
    PATH="$fake:$PATH" RUNNER_TEMP="$dir/runner" GITHUB_ENV="$dir/job.env" \
      TEST_CASE="$name" ATTEMPTS="$dir/attempts" FIXTURE_ARCHIVE="$scratch/$fixture.zip" \
      bash "$root"
  ) > "$dir/job.log" 2>&1 || code=$?
  if [[ "$code" != "$expected" || "$(paste -sd, "$dir/attempts")" != "$attempts" ]] ||
     ! grep -Fq "$message" "$dir/job.log"; then
    cat "$dir/job.log"
    printf 'FAILED %s (exit %s; requested %s)\n' "$name" "$code" "$(paste -sd, "$dir/attempts")" >&2
    exit 1
  fi
  if [[ "$expected" == 0 ]]; then
    IFS= read -r bin < "$dir/job.env"
    bin="${bin#NEWPET_CI_MAVEN_BIN=}"
    [[ "$bin" == "$dir"/runner/newpet-maven.*/apache-maven-3.9.16/bin/mvn && -x "$bin" ]]
  else
    [[ ! -s "$dir/job.env" ]]
  fi
  printf 'PASS Maven bootstrap fixture: %s\n' "$name"
}

verify primary-ok   0 central     'from Maven Central (SHA-256 OK)'
verify central-429  0 central,cdn 'from Apache Maven CDN (SHA-256 OK)'
verify partial      0 central,cdn 'from Apache Maven CDN (SHA-256 OK)'
verify both-429     1 central,cdn 'no Maven installed'
verify bad-checksum 1 central     'SHA-256 mismatch'
verify wrong-maven  1 central     'Expected Maven 3.9.16.'
verify wrong-java   1 central     'Expected Java 21.'
verify tls-error    1 central     'not eligible for fallback'
verify missing      1 central     'not eligible for fallback'
verify redirect     1 central     'not eligible for fallback'
verify wrong-url    1 ''          'pinned Maven Central URL'
verify no-checksum  1 ''          'one pinned Maven SHA-256'
verify duplicate-pin 1 ''         'one pinned Maven SHA-256'
