#!/usr/bin/env bash
# Real, disposable DB/cache/Spring + source Vue in Chromium. No deploy or secrets.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"
: "${UI_CHROME_BIN:=$(command -v google-chrome || command -v chromium || command -v chromium-browser)}"
test -x "$UI_CHROME_BIN"
export UI_CHROME_BIN
# Use an unobstructed Chromium pointer for named buttons. Native widget payloads
# are separately recorded as host events, not real WeChat authorizations.
export UI_POINTER_INPUT=1
py="${NEWPET_TEST_PYTHON:-python}"
# Each Python suite creates and tears down its own infra, account sessions and records.
# Serial here to avoid starving MySQL/Chromium in a shared hosted runner.
suites=(switch_ui boarding_ui pet_ui onboarding_ui wallet_inbox_ui appointment_ui arrival_ui service_ui owner_ui cash_ui stock_ui shop report_ui coupon_ui customer_stay_ui directory_ui member_assets_ui refund_ui current_ui pet_history_ui booking_entry_ui store_switch_ui workbench_hub_ui walkin_ui interrupt_ui admission_ui commerce_paths_ui stock_paths_ui identity_inbox_paths_ui owner_filters_ui booking_paths_ui hours_temp_ui shop_estimates_ui boarding_snack_paths_ui customer_hub_paths_ui asset_history_ui)
# Fail before a long run if a runnable original UI suite or its evidence mapping
# is omitted, duplicated, or silently stopped being part of CI.
"$py" -B tests/verify_fidelity_suite_inventory.py "${suites[@]}"
commit=$(git rev-parse --verify HEAD)
node tests/verify_fidelity_provenance.cjs
node tests/verify_coupon_terms_receipt.cjs
node tests/verify_product_reference_estimate.cjs
node tests/verify_order_pet_title.cjs
node tests/verify_confirmation_scope.cjs
if [[ -n "${UI_EVIDENCE_ROOT:-}" ]]; then
  mkdir -p "$UI_EVIDENCE_ROOT"
  if [[ -n "$(find "$UI_EVIDENCE_ROOT" -mindepth 1 -maxdepth 1 -print -quit)" || -n "$(git status --porcelain)" ]]; then
    echo "Evidence requires a clean checkout and fresh output directory" >&2; exit 1
  fi
fi
for suite in "${suites[@]}"; do
  echo "::group::verify_faithful_${suite}"
  if [[ -n "${UI_EVIDENCE_ROOT:-}" ]]; then
    mkdir -p "$UI_EVIDENCE_ROOT/$suite"
    UI_SCREENSHOT_DIR="$UI_EVIDENCE_ROOT/$suite" "$py" -Bu "tests/verify_faithful_${suite}.py"
  else
    "$py" -Bu "tests/verify_faithful_${suite}.py"
  fi
  echo '::endgroup::'
done
test "$(git rev-parse HEAD)" = "$commit"
if [[ -n "${UI_EVIDENCE_ROOT:-}" ]]; then
  test -z "$(git status --porcelain)"
  printf '%s\n' "$commit" > "$UI_EVIDENCE_ROOT/source-commit.txt"
  printf '%s\n' "${suites[@]}" > "$UI_EVIDENCE_ROOT/passed-suites.txt"
fi
