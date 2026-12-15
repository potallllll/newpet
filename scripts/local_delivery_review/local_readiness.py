"""Offline, read-only projection of independently approved 75f051d receipt summaries.

This program reports historical evidence. It cannot start an application,
probe a target or grant deployment permission. It has no dependency on Git.
"""
import argparse
from collections import Counter
import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

# Load only the trusted adjacent repository module, including under Python -I.
_support_spec = spec_from_file_location("approved_local_manifest", Path(__file__).with_name("approved_manifest.py"))
approved = module_from_spec(_support_spec)
_support_spec.loader.exec_module(approved)

REVISION = approved.REVISION
Rejected = approved.Rejected
check = approved.need
RECEIPT_KEYS = {"backend": "local_backend", "gates": "local_gates",
                "entry": "local_mini", "page_note": "local_page_note"}


def validate_base(b, g, pins, jar_sha256, snapshot):
    for receipt in (b, g):
        check(receipt["revision"] == REVISION
              and receipt["source_zip_sha256"] == pins["source"][2]
              and receipt["server_zip_sha256"] == pins["server"][2]
              and receipt["server_jar_sha256"] == jar_sha256, "BASELINE_MISMATCH")
    check(b["date_Asia_Shanghai"] == snapshot and g["finished_utc_plus_08"].startswith(snapshot)
          and g["started_utc_plus_08"].startswith(snapshot), "WRONG_SNAPSHOT")
    check(b["tracked_diff"] is g["track_diff"] is False
          and b["byte_identical_checkout_files"] == g["checked_source_files"] == 408
          and b["byte_identical_test_files"] == 88, "SOURCE_DRIFT")
    check(b["package_server_test_verify"] == {
        "release_ready": False, "service_started": False, "environment_shape": "not_checked"
    }, "PACKAGE_SCOPE")


def validate_backend(b):
    counts = b["counts"]
    records = b["cases"]
    passed = [r for r in records if r["pass"] is True]
    failed = [r for r in records if r["pass"] is False]
    check(len(records) == counts["attempts"] == 35
          and len(failed) == counts["assertion_retries"] == 1
          and len(passed) == counts["inline_cleanup_receipts"] == 34, "ATTEMPT_COUNTS")
    check(failed[0]["suite"] == "k4" and failed[0]["runner_revision"] == "initial"
          and [r["runner_revision"] for r in passed if r["suite"] == "k4"] == ["retained-fk"],
          "RETRY_NOT_ACCOUNTED")
    native = [r["suite"] for r in passed if r["runner_revision"] == "C1-native"]
    vue = [name for r in passed for name in r["vue"]]
    check(sorted(native) == ["c1_cache", "c1_lock"]
          and len(native) == counts["passed_native_additions"] == 2
          and len(passed) - len(native) == counts["passed_original_scenarios"] == 32
          and len(vue) == len(set(vue)) == counts["original_vue_entrypoints_included"] == 15,
          "INCLUDED_CASE_COUNTS")
    check(counts["after_all_tmp_dbs"] == counts["after_all_owned_processes"] == 0
          and all(r["ready"] is True and r["postcheck_external_channel_rows"] == 0
                  and r["clean"]["listeners_remaining"] == 0 and r["clean"]["scratch_absent"] is True
                  for r in passed), "BACKEND_POSTCHECK")
    return {"passed": len(passed), "original": len(passed) - len(native),
            "windows_additions": len(native), "attempts": len(records),
            "harness_failed_before_retry": len(failed), "vue_included": len(vue)}


def validate_gates(g):
    cases = g["scenarios"]
    check(set(cases) == {"c1_input_gate_native", "c2_closed_config_local"}
          and g["scratch_removed"] is True and g["raw_logs_persisted"] is False
          and all(c["passed"] is True and c["external_channel_delivery_rows"] == 0
                  and c["cleanup"]["listeners_remaining"] == 0
                  and c["cleanup"]["temporary_scenario_directory_removed"] is True
                  for c in cases.values()), "GATE_POSTCHECK")
    locks = cases["c1_input_gate_native"]["native_lock_checks"]
    check(sorted(c["rows_held"] for c in locks) == [4, 5]
          and all(0 <= c["elapsed_seconds"] < c["limit_seconds"] == 9.5 for c in locks),
          "C1_LOCK_REPLAY")
    c2 = cases["c2_closed_config_local"]
    cfg = c2["configurations"]
    check(len(cfg) == 4 and {c["case"] for c in cfg} == {
        "switch-default-absent", "switch-false", "fixture-login-off",
        "fixture-login-off-and-auth-mode-not-local"
    } and all(c["spring_profile"] == "local" and c["status"] == 503
              and c["code"] == "DEPENDENCY_UNAVAILABLE"
              and c["healthy_dependencies"] is True and c["snapshot_unchanged"] is True
              for c in cfg), "C2_CLOSED_CONFIG")
    control = c2["control"]
    check(control["status"] == 201 and control["new_posted_amount"] == "3.00"
          and control["paid_amount"] == "13.00"
          and control["supplements"] == control["audit_entries"] == control["idempotency_receipts"] == 1
          and control["same_key_same_receipt"] is True
          and control["original_initial_payments_preserved"] is True, "C2_POSITIVE_CONTROL")
    return {"supplemental_groups": len(cases), "c2_closed_configs": len(cfg),
            "c2_posted_once": control["new_posted_amount"], "c2_total": control["paid_amount"]}


def validate_client(e, note, pair_sha256, marker):
    check(e["result"] == "PASS" and e["source"] == REVISION and e["pair_sha256"] == pair_sha256
          and e["profile"] == "synthetic" and e["actual_WeChat"] is False
          and e["real_network"] is False and e["release_ready"] is False, "MINI_SCOPE")
    rows = e["cases"]
    check(e["files"] == 123 and len(rows) == e["count"] == 8
          and len({(c["role"], c["scenario"]) for c in rows}) == 8
          and Counter(c["role"] for c in rows) == {"customer": 3, "staff": 5}
          and sum(c["requests"] for c in rows) == e["simulated_requests"] == 77, "MINI_ENTRIES")
    check(REVISION in note and pair_sha256 in note and marker in note, "PAGE_SUMMARY")
    return {"entry_groups": len(rows), "simulated_requests": e["simulated_requests"],
            "page_checks_markdown_only": approved.PAGE_CHECKS}


# These limits are policy and coverage statements, not upgradable fields from a receipt.
LIMITS = (
    ("NOT_RUN", "C1 缓存不可用", "重启后空缓存回放不等于中断期间的业务验证。"),
    ("NOT_RUN", "C2 身份与来源", "仅验四组本机关闭条件，不覆盖所有身份与来源组合。"),
    ("NOT_RUN", "Docker 原启动器", "Windows 原生适配不是完整 Docker 回归。"),
    ("MANUAL", "APP-02 历史 503", "缺同一请求的诊断与事务证据；正常配置拒绝不是故障修复证据。"),
    ("MANUAL", "微信开发者工具", "编译产物事件模拟没有验证原生渲染、点击或返回栈。"),
    ("TARGET_ONLY", "测试服务器与真实配置", "目标 TLS、域名、C2 环境组合、迁移及恢复回退未验证。"),
    ("TARGET_ONLY", "微信双端真机与外部服务", "无真实设备登录、服务调用或外部送达验收。"),
    ("MANUAL", "发布验收", "未签收正式环境、G12 和 M5 验收；禁止据此部署或发布。"),
)


def project(raw_root, revision, manifest_path, expected_manifest_sha256):
    report = {"schema": "newpet-local-evidence/v2", "revision": REVISION,
              "snapshot_date": None, "scope": "archived_windows_synthetic_only",
              "release_ready": False, "target_verified": False, "deployment_authorized": False,
              "full_local_acceptance": False, "app02_fixed_verified": False,
              "docker_original_verified": False, "wechat_device_verified": False,
              "c2_all_boundaries_verified": False, "services_started_by_report": False,
              "local_core": "UNVERIFIED", "checks": [], "receipts_checked": 0,
              "limits": [{"state": state, "item": item, "reason": reason}
                         for state, item, reason in LIMITS]}
    which = "snapshot"
    try:
        check(revision == REVISION, "EXPECTED_REVISION_MISMATCH")
        which = "manifest"
        root, pins, jar_sha256, snapshot, marker = approved.load_manifest(raw_root, manifest_path, expected_manifest_sha256)
        inputs = {}
        for which, key in RECEIPT_KEYS.items():
            raw = approved.pinned(root, pins[key])
            decoded = raw.decode("utf-8")
            inputs[which] = decoded if which == "page_note" else json.loads(decoded)
        which = "snapshot"
        validate_base(inputs["backend"], inputs["gates"], pins, jar_sha256, snapshot)
        backend = validate_backend(inputs["backend"])
        gates = validate_gates(inputs["gates"])
        mini = validate_client(inputs["entry"], inputs["page_note"], pins["mini_index"][2], marker)
        report["checks"] = [
            {"item": "Windows 后端业务", "state": "PASS", "receipt": "backend", "counts": backend},
            {"item": "C1 输入与 C2 本机开关补测", "state": "PASS", "receipt": "gates", "counts": gates},
            {"item": "双端编译入口模拟", "state": "PASS", "receipt": "entry",
             "counts": {k: v for k, v in mini.items() if k != "page_checks_markdown_only"}},
            {"item": "双端页面逻辑（文字回执）", "state": "PASS", "receipt": "page_note",
             "counts": {"page_checks_markdown_only": mini["page_checks_markdown_only"]}},
        ]
        report["snapshot_date"] = snapshot
        report["receipts_checked"] = len(RECEIPT_KEYS)
        report["local_core"] = "PASS"
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, Rejected) as exc:
        code = str(exc) if isinstance(exc, Rejected) else "MISSING_OR_UNREADABLE"
        report["error"] = {"item": which, "code": code}
    return report


def render(r):
    lines = ["# NewPet | 本机证据核对", "",
             f"固定版本 {r['revision']}。",
             f"证据日期：{r['snapshot_date'] or '未核实'}（北京时间）。",
             "只复核既有回执，不重跑测试，不代表全部本地验收、服务器或发布放行。", ""]
    if r["local_core"] != "PASS":
        lines.append("UNVERIFIED | {} / {}。没有签收本机结果。".format(
            r["error"]["item"], r["error"]["code"]))
    else:
        b, g, e, n = [c["counts"] for c in r["checks"]]
        lines += [
            "## 有本机通过证据",
            f"- PASS 后端：{b['passed']} 个场景（{b['original']} 个原场景＋{b['windows_additions']} 个本机补充），"
            f"已含 {b['vue_included']} 个 Vue 入口。{b['attempts']} 次尝试中首次 K4 适配器断言未过，重跑通过。",
            f"- PASS 另列 {g['supplemental_groups']} 组门禁补测：C1 输入与回放；C2 本机关闭配置 "
            f"{g['c2_closed_configs']}/4 拒绝且未写入，开启后补记 {g['c2_posted_once']} 元，"
            f"累计 {g['c2_total']} 元，同键重试未重复记账。",
            f"- PASS 顾客端和店员端入口：{e['entry_groups']} 组、{e['simulated_requests']} 次模拟请求。",
            f"- PASS 页面逻辑：{n['page_checks_markdown_only']} 项，按文字回执列示，不与编译入口相加。",
        ]
    lines.extend(["", "## 仍未签收", ""])
    lines.extend(f"- {c['state']} | {c['item']}：{c['reason']}" for c in r["limits"])
    return "\n".join(lines)


class StoreOnce(argparse.Action):
    """Store an option exactly once; the parser omits absent options."""
    def __call__(self, parser, namespace, values, option_string=None):
        if hasattr(namespace, self.dest):
            parser.error("repeated option")
        setattr(namespace, self.dest, True if self.nargs == 0 else values)


CLI_ARGUMENT_ERROR = "参数错误。运行 --help 查看用法。"


class LocalArgumentParser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        super().__init__(allow_abbrev=False, add_help=False, **kwargs)
        self.add_argument("-h", "--help", action=StoreOnce, nargs=0, default=argparse.SUPPRESS,
                          help="显示用法（须单独使用）")
        self.add_argument("--root", action=StoreOnce, default=argparse.SUPPRESS,
                          help="包含附件的本机绝对目录，必须显式提供")
        self.add_argument("--manifest", action=StoreOnce, default=argparse.SUPPRESS,
                          help="独立批准清单的本机绝对路径，须在附件根目录之外")
        self.add_argument("--expect-manifest-sha256", action=StoreOnce, default=argparse.SUPPRESS,
                          help="从独立批准记录取得的清单完整 SHA-256")

    def error(self, _message):
        # argparse messages can include the argument value; output only a fixed diagnostic.
        self.exit(2, CLI_ARGUMENT_ERROR + "\n")

    def parse_args(self, args=None, namespace=None):
        raw = list(sys.argv[1:] if args is None else args)
        parsed = super().parse_args(raw, namespace)
        if getattr(parsed, "help", False):
            if raw not in (["--help"], ["-h"]):
                self.error("help must stand alone")
            self.print_help()
            self.exit()
        return parsed


def configure_output():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def main():
    configure_output()
    parser = LocalArgumentParser(prog="local_readiness.py", description="只读核对 NewPet 已冻结的本机回执。")
    parser.add_argument("--expect-revision", action=StoreOnce, default=argparse.SUPPRESS,
                        help="期望的完整 Git 提交号")
    parser.add_argument("--json", action=StoreOnce, nargs=0, default=argparse.SUPPRESS,
                        help="输出结构化 JSON，默认输出中文 Markdown")
    args = parser.parse_args()
    revision = getattr(args, "expect_revision", REVISION)
    if not revision.strip():
        parser.error("revision is empty")
    r = project(getattr(args, "root", None), revision, getattr(args, "manifest", None),
                getattr(args, "expect_manifest_sha256", None))
    print(json.dumps(r, ensure_ascii=False, indent=2) if getattr(args, "json", False) else render(r))
    return 0 if r["local_core"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
