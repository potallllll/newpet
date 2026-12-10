#!/usr/bin/env bash
# Install only the checked-in, verified Maven distribution for this CI job.
set -euo pipefail

fail() { printf '::error::%s\n' "$*" >&2; exit 1; }
readonly version=3.9.16
readonly file="apache-maven-$version-bin.zip"
readonly central="https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/$version/$file"
readonly apache="https://dlcdn.apache.org/maven/maven-3/$version/binaries/$file"
readonly props='backend/.mvn/wrapper/maven-wrapper.properties'
[[ -f "$props" ]] || fail 'Missing Maven Wrapper pins.'
mapfile -t urls < <(sed -n 's/\r$//;s/^distributionUrl=//p' "$props")
mapfile -t sums < <(sed -n 's/\r$//;s/^distributionSha256Sum=//p' "$props")
[[ ${#urls[@]} == 1 && ${urls[0]} == "$central" ]] || fail 'Expected exactly the pinned Maven Central URL.'
[[ ${#sums[@]} == 1 && ${sums[0]} =~ ^[a-f0-9]{64}$ ]] || fail 'Expected exactly one pinned Maven SHA-256.'

: "${RUNNER_TEMP:?RUNNER_TEMP is required}"
: "${GITHUB_ENV:?GITHUB_ENV is required}"
[[ "$RUNNER_TEMP" == /* && "$RUNNER_TEMP" != *$'\n'* && "$RUNNER_TEMP" != *$'\r'* && -d "$RUNNER_TEMP" ]] ||
  fail 'Expected an absolute CI temporary directory.'
[[ -f "$GITHUB_ENV" && -w "$GITHUB_ENV" ]] || fail 'The CI environment file is not writable.'
for tool in curl unzip sha256sum timeout; do
  command -v "$tool" >/dev/null || fail "Missing CI prerequisite: $tool"
done

work="$(mktemp -d -- "${RUNNER_TEMP%/}/newpet-maven.XXXXXX")"
zip="$work/$file"
download_once() {
  local label=$1 url=$2 rc=0 metrics code
  rm -f -- "$zip" || fail 'Could not clear the incomplete transfer.'
  # Do not consult ~/.curlrc, follow redirects, downgrade TLS or accept a partial file.
  metrics="$(curl --disable --fail --silent --show-error --proto '=https' --tlsv1.2 \
    --connect-timeout 8 --max-time 45 --max-filesize 20000000 --output "$zip" \
    --write-out '%{http_code} dns=%{time_namelookup}s tcp=%{time_connect}s tls=%{time_appconnect}s total=%{time_total}s bytes=%{size_download}' \
    -- "$url")" || rc=$?
  code="${metrics%% *}"
  printf '%s: curl_exit=%s HTTP=%s\n' "$label" "$rc" "${metrics:-000}"
  [[ "$rc:$code" == 0:200 ]] && return 0
  case "$rc:$code" in
    # 75 means an availability failure, not that the downloaded bytes are trustworthy.
    22:408|22:429|22:5[0-9][0-9]|5:*|6:*|7:*|16:*|18:*|28:*|52:*|55:*|56:*|92:*) return 75 ;;
    *) return 1 ;;
  esac
}

if download_once 'Maven Central' "$central"; then
  origin='Maven Central'
else
  rc=$?
  [[ "$rc" == 75 ]] || fail 'Maven Central response was not eligible for fallback.'
  # Do not send another request to a rate-limited origin. Apache publishes
  # this exact release on its own CDN; both sources must match the same pin.
  download_once 'Apache Maven CDN' "$apache" || fail 'The Apache Maven CDN did not provide a complete download; no Maven installed.'
  origin='Apache Maven CDN'
fi

digest="$(sha256sum < "$zip")"
[[ "${digest%% *}" == "${sums[0]}" ]] ||
  fail 'Maven ZIP SHA-256 mismatch; refusing to extract or try another source.'
unzip -q "$zip" -d "$work" || fail 'Could not extract the verified Maven ZIP.'
bin="$work/apache-maven-$version/bin/mvn"
[[ -f "$bin" && -x "$bin" && ! -L "$bin" ]] || fail 'Verified Maven ZIP is missing the expected launcher.'
version_info="$(MAVEN_SKIP_RC=true timeout --kill-after=5s 30s "$bin" --batch-mode -Dstyle.color=never --version 2>&1)" ||
  fail 'The verified Maven launcher did not report its version.'
# Strip only SGR sequences; match the version as a complete token.
version_info="$(printf '%s\n' "$version_info" | sed -E 's/\x1B\[[0-9;]*m//g')"
version_regex="${version//./\\.}"
grep -Eq "^Apache Maven $version_regex([[:space:]]|$)" <<< "$version_info" || fail "Expected Maven $version."
grep -Eq '^Java version: 21(\.|,|[[:space:]]|$)' <<< "$version_info" || fail 'Expected Java 21.'
rm -f -- "$zip"
printf 'NEWPET_CI_MAVEN_BIN=%s\n' "$bin" >> "$GITHUB_ENV"
printf 'Verified Maven %s and Java 21 from %s (SHA-256 OK).\n' "$version" "$origin"
