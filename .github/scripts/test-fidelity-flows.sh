#!/usr/bin/env bash
# Real, disposable DB/cache/Spring + source Vue in Chromium. No deploy or secrets.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"
: "${UI_CHROME_BIN:=$(command -v google-chrome || command -v chromium || command -v chromium-browser)}"
test -x "$UI_CHROME_BIN"
export UI_CHROME_BIN
py="${NEWPET_TEST_PYTHON:-python}"
# Each Python suite creates and tears down its own infra, account sessions and records.
# Serial here to avoid starving MySQL/Chromium in a shared hosted runner.
for suite in boarding_ui pet_ui onboarding_ui wallet_inbox_ui appointment_ui arrival_ui; do
  echo "::group::verify_faithful_${suite}"
  if [[ -n "${UI_EVIDENCE_ROOT:-}" ]]; then
    mkdir -p "$UI_EVIDENCE_ROOT/$suite"
    UI_SCREENSHOT_DIR="$UI_EVIDENCE_ROOT/$suite" "$py" -Bu "tests/verify_faithful_${suite}.py"
  else
    "$py" -Bu "tests/verify_faithful_${suite}.py"
  fi
  echo '::endgroup::'
done
