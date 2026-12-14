"""Offline integrity check of the fixed source rows, classifications and de-identified evidence. No connection."""
import argparse,csv,hashlib,io,json,re
from collections import Counter
from pathlib import Path

PIN="25c6ba35e4e41ef6c26ec279ce7323c258f2bdce"
BLOB="fac56380e0d3822d61a912b3f2acbec270b5146b"
HEADERS=["编号","原表行","原表动作和前置","原表预期","原表验收层","v0.4历史标识","v0.5历史标识",
         "v0.6至v0.7及合并历史","本版状态","本版子证或未跑","仍缺的下一步","正式签收"]
COUNTS={"AUTH":11,"APP":8,"SVC":6,"BRD":6,"PAY":8,"WAL":4,"CPN":4,"SKU":4,"TECH":7,"READ":1}
STATES={"APP-02":"阻塞：初次并发提交 503","APP-07":"本机部分：两方向拒绝",
        "PAY-03":"本机部分：锁定与补收","PAY-08":"本机部分：首结及现金补收",
        "TECH-02":"本机部分：站内消息","READ-01":"已合并修复；本机复验"}
CASES={"payment":["PAY-03","PAY-08"],"inbox":["TECH-02"],"read":["READ-01"]}
def require(ok,reason):
    if not ok: raise ValueError(reason)

def lf(b): return b.replace(b"\r\n",b"\n")
def filehash(path):
    # Delivered scripts are LF; normalize native Windows checkout for a portable source comparison.
    return hashlib.sha256(lf(path.read_bytes())).hexdigest()

def check(repo,artifact):
    doc=repo/"docs/08-acceptance-matrix.md"
    source=lf(doc.read_bytes())
    gitblob=hashlib.sha1(b"blob "+str(len(source)).encode()+b"\0"+source).hexdigest()
    require(gitblob==BLOB,"Different official matrix; use the fixed source revision.")
    official=[]
    for n,line in enumerate(source.decode("utf-8").splitlines(),1):
        parts=[v.strip() for v in line.strip().strip("|").split("|")]
        if re.fullmatch(r"[A-Z]+-\d{2}",parts[0]):
            require(len(parts)==4,"Unexpected matrix shape on row "+str(n))
            official.append([parts[0],str(n),*parts[1:]])
    csvpath=artifact/"docs/execution/m5-1-business-regression-v10.csv"
    f=csv.DictReader(io.StringIO(csvpath.read_text("utf-8-sig")))
    require(f.fieldnames==HEADERS,"CSV header mismatch")
    matrix=list(f)
    require(len(matrix)==59 and len(official)==59 and len({v[0] for v in official})==59,"Not the 59 unique official cases")
    require(Counter(x[0].split("-")[0] for x in official)==COUNTS,"Per-family counts differ")
    for src,row in zip(official,matrix):
        require(src==[row[key] for key in HEADERS[:5]],"Official row/order/content drift: "+src[0])
        require(row["正式签收"]=="未签" and row["仍缺的下一步"].strip(),"No implicit acceptance or empty next step")
        require(row["本版状态"]==STATES.get(src[0],"本版未重跑"),"Unbound result: "+src[0])
        if src[0]=="READ-01":
            require("#41" in row["v0.6至v0.7及合并历史"] and "v0.6" in row["v0.6至v0.7及合并历史"],"Missing READ-01 timeline")
    testdir=artifact/"tests/m5_1_v10"
    e=json.loads((testdir/"evidence.json").read_bytes())
    require(e["baseline_commit"]==PIN and e["official_matrix_blob"]==BLOB and e["target_accepted_count"]==0,"Formal boundary")
    require(set(e["safe_runs"])==set(CASES),"Unexpected run keys")
    all_jars=set()
    checked=0
    for name,rows in CASES.items():
        run=e["safe_runs"][name]
        require(run["source_commit"]==PIN and run["result"]=="PASS" and run["fixture_stopped_and_removed"],"Run invalid "+name)
        require(run["mysql"].startswith("8.0.46") and run["redis"]=="7.4.11" and '"21.' in run["java"],"Fixture versions")
        require(run["migration_versions_verified"]==["V001","V002","V003"],"Migration set")
        for filename in ("cases.py","isolate.py"):
            require(run["test_files_sha256"][filename]==filehash(testdir/filename),"Runner hash drift "+filename)
        checks=run["assertion_result"]
        require(checks["verdict"]=="PASS" and checks["rows"]==rows and sum(checks["operation_status"].values())==checks["checked_http_after_case_setup"],"Run attribution "+name)
        checked+=checks["checked_http_after_case_setup"]
        all_jars.add(run["app_jar_sha256"])
    p=e["safe_runs"]["payment"]["assertion_result"];m=e["safe_runs"]["inbox"]["assertion_result"];r=e["safe_runs"]["read"]["assertion_result"]
    require([p["locked_initial"],p["appended_cash"],p["final_customer_paid"]]==["10.00","3.00","13.00"] and
            [p[x] for x in ("concurrent_identical_requests","later_replays","supplement_headers","supplement_splits","supplement_audits")]==[2,1,1,1,1] and
            p["original_initial_material_unchanged"] and p["duplicate_split_statuses"]==[400,400] and p["extra_above_verified_total"]==409,"Payment evidence mismatch")
    require(m["visible_while_deferred"]==0 and m["visible_after_replay"]==2 and m["attempts_per_event_after_replay"]==[2,2] and
            m["original_ids_content_read_state_and_ledger_unchanged"] and m["formal_channel_deliveries"]==0,"In-app evidence mismatch")
    require(r["formats_by_storage_and_lookup"]==4 and r["exact_date_cells"]==8 and r["all_original_ids_match"] and
            r["total_records_each_query"]==[2,2] and r["records_per_date"]==[1,1] and not r["auth_mobile_used_as_fallback"],"READ-01 evidence mismatch")
    q=e["appointments_aggregate"];first=q["first_fixture"];second=q["later_fixture"]
    require(q["current_status"]=="HOLD" and first["observed"]==503 and first["expected"]==201 and not first["retry_or_database_diagnostics_from_this_attempt"],"Strict failure removed")
    require(sorted(second["initial_http_by_applicant"])==[201,503] and second["same_key_retries"]==1 and second["first_attempt_clean"] is False,"Partial recovery must not pass")
    require(second["checked_http_after_case_setup"]==sum(second["operation_status"].values()) and second["pending_at_user_retry_end"]==2
            and second["originals_preserved"]==2 and second["newly_pending_same_time_after_reopen"]==1 and second["same_request_log_correlation_proven"] is False,"Scheduling boundary")
    require(first["app_jar_sha256"]==second["app_jar_sha256"] and len(all_jars)==1 and next(iter(all_jars))==first["app_jar_sha256"],"Different tested artifact")
    require(e["build"]=={"java_major":21,"tests":69,"failures":0,"errors":0,"skipped":0,"mode":"offline clean verify"},"Build evidence")
    require(checked==90 and second["checked_http_after_case_setup"]==38,"HTTP counts; not case counts")
    print("PASS index integrity, not business acceptance: 59/59 official rows; 6 with new evidence (APP-02 HOLD), 53 not rerun, formal 0/59.")
    print("Current public fixtures: 3; validated business HTTP: 90. Appointment observation separately: 38 validated plus 1 initial 503; prior strict 503 retained.")
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--repo",type=Path,required=True,help="Source tree with pinned docs/08-acceptance-matrix.md")
    p.add_argument("--artifact-root",type=Path,default=Path(__file__).resolve().parents[2])
    a=p.parse_args()
    check(a.repo.resolve(),a.artifact_root.resolve())
