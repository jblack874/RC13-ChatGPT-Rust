"""Audit a sealed DEV05 run. Does not execute code from the supplied ZIP."""
from collections import Counter
from pathlib import Path
from statistics import median
import hashlib
import json
import sys
import zipfile

HEAD="143886eb35cd6bae13387ac125a0bd67992f927a"
TREE="0ec0aea951868d7d4a0460fbb40e9a5a1785a92d"
GRAPH="539cc47a6cd32c73d7f98c2c40c38e18f165ebe9e3c3a78b9a30bb51155d8147"
ROWS="ed3e9849596bccf73270406ab1feed948275bc72225174ca3770547bbb1a8161"
BASE=Path(__file__).resolve().parent

def require(ok, why):
    if not ok:
        raise ValueError(why)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def digest(value):
    return sha(json.dumps(value,sort_keys=True,separators=(",",":")).encode())

def read_archive(p):
    with zipfile.ZipFile(p) as z:
        names=z.namelist()
        require(len(set(names))==len(names) and len(names)<=24 and all(
            n==Path(n).name and "/" not in n and chr(92) not in n for n in names),"unexpected member")
        require(sum(i.file_size for i in z.infolist()) <= 192*1024**2,"oversized archive")
        data={n:z.read(n) for n in names}
    hashes=json.loads(data.pop("sha256.json"))
    require(hashes=={k:sha(v) for k,v in data.items()},"manifest mismatch")
    return data

def check_native(rows,totals):
    require(len(rows)==14,"native pair count")
    for i,row in enumerate(rows):
        r=i//2
        a=("AB" if r%2 else "BA")[i%2]
        require(row["round"]==r and row["arm"]==a and row["ns"]>0,"native schedule")
        require(all(row[k]==v for k,v in totals[a].items()),"native counter mismatch")

def check_pool(rows,pairs):
    require(len(rows)==pairs*2,"pool pair count")
    for i,row in enumerate(rows):
        r=i//2+1
        require(row["round"]==r and row["arm"]==("AB" if r%2 else "BA")[i%2],"pool schedule")
        samples=row["batch_ns"]
        require(len(samples)==250 and min(samples)>0 and row["ns"]==sum(samples),"batch timings")

def check_reference(report,rows,state):
    require(report["status"]=="PASS" and report["width"]==1 and report["batch_size"]==24 and
            report["rounds"]==6 and report["graph_sha256"]==GRAPH and report["rows_sha256"]==ROWS,
            "reference profile")
    require(len(rows)==6000 and digest(rows)==ROWS,"per-seed commitments")
    require(report["metadata"]["binary_sha256"]==state["binary_sha256"],"binary digest")
    counts=report["counts"]
    require((counts["graphs"],counts["improved"],counts["new_closed"])==(6000,1052,599),"bound counts")
    for k in ("0","20000"):
        full=k=="20000"
        for j,a in enumerate("AB"):
            total=Counter()
            for item in rows:
                lo,hi=(item[4],item[4]) if full else (item[1],item[2+j])
                total.update(proof_nodes=item[5+2*j] if full else 1,expanded=item[6+2*j] if full else 0,
                             certified=int(lo==hi),sum_lower=lo,sum_upper=hi)
            require(dict(total)==counts["totals"][k][a],"reference totals")
            proofs=report["proof_batch_sha256"][k][a]
            require(len(proofs)==250 and all(len(x)==64 for x in proofs),"proof record count")
        check_native(report["raw"]["native"][k],counts["totals"][k])
        check_pool(report["raw"]["pool"][k],6)
        for phase in ("native","pool"):
            series=report["raw"][phase][k]
            a,b=[median(r["ns"] for r in series if r["arm"]==arm and r["round"]) for arm in "AB"]
            require(report["median"][phase][k]==dict(A_ms=round(a/1e6,4),B_ms=round(b/1e6,4),
                    ratio_A_over_B=round(a/b,5)),"median mismatch")

def check_cycle(rec,initial,i,state):
    widths=state["widths"]
    w=widths[(i-1)%len(widths)]
    require(rec["index"]==i and rec["width"]==w and rec["elapsed"]>0,"cycle identity")
    for k in ("0","20000"):
        check_native(rec["native"][k],initial["counts"]["totals"][k])
        check_pool(rec["pool"][k],2)
        for r in rec["pool"][k]:
            jobs=r["worker_jobs"]
            require(len(jobs)==w and min(jobs)>0 and sum(jobs)==6000,"worker census")
            require(r["proof_commitment"]==digest(initial["proof_batch_sha256"][k][r["arm"]]),
                    "batch commitment mismatch")

def results(blocks):
    groups={}
    for row in blocks:
        for phase in ("native","pool"):
            w=1 if phase=="native" else row["width"]
            for k in ("0","20000"):
                key=f"{phase}_w{w}_budget{k}"
                t=groups.setdefault(key,{"A":[],"B":[]})
                for trial in row[phase][k]:
                    if trial["round"]:
                        t[trial["arm"]].append(trial["ns"])
    out={}
    for key,t in groups.items():
        a,b=median(t["A"]),median(t["B"])
        out[key]=dict(pairs=len(t["A"]),A_ms=round(a/1e6,4),B_ms=round(b/1e6,4),
                      percent_time_saved=round(100*(1-b/a),3))
    return out

def audit(path):
    d=read_archive(path)
    summary=json.loads(d["summary.json"])
    smoke=summary["mode"]=="smoke"
    require(summary["commit"]==HEAD and summary["status"]==("SMOKE_PASS" if smoke else "PASS"),"incomplete")
    require(summary["mode"] in ("hour","smoke") and (smoke or
            (summary["target_seconds"]==3600 and summary["experiment_seconds"]>=3600
             and summary["rust_host"]=="aarch64-pc-windows-msvc")),"duration or architecture")
    require([row["index"] for row in summary["gates"]]==list(range(1,10)) and
            all(row["status"]=="PASS" for row in summary["gates"]) and not d["failures.jsonl"].strip(),
            "failure or missing gate")
    pin=json.loads(d["PIN.json"])
    require(pin["commit"]==HEAD and pin["tree"]==TREE and d["PIN.json"]==(BASE/"PIN.json").read_bytes(),"source manifest")
    for name,h in pin["files"].items():
        require(sha((BASE/name).read_bytes())==h,"review source drift")
    report=json.loads(d["report.json"])
    rows=json.loads(d["cases05.json"])
    check_reference(report,rows,summary)
    for name,h in report["metadata"]["source_sha256"].items():
        require(h==pin["files"]["PR4/"+name],"reported source mismatch")
    blocks=[json.loads(line) for line in d["blocks.jsonl"].splitlines()]
    require(len(blocks)==summary["blocks"]>0 and blocks[-1]["elapsed"]<=summary["experiment_seconds"] and
            (smoke or blocks[-1]["elapsed"]>=3599.9),"clock coverage")
    last=0
    for i,rec in enumerate(blocks,1):
        check_cycle(rec,report,i,summary)
        require(rec["elapsed"]>last,"reordered clocks")
        last=rec["elapsed"]
    require(results(blocks)==summary["comparisons"],"aggregate timing mismatch")
    samples=[json.loads(x) for x in d["telemetry.jsonl"].splitlines()]
    ok=[x for x in samples if "cpu_pct" in x and "available_MiB" in x]
    require(len(ok)==summary["telemetry"]["samples"] and len(ok)>=max(1,summary["target_seconds"]*.8),
            "insufficient telemetry")
    require(any("native_rss_MiB" in x for x in samples) or smoke,"native sampling unavailable")
    sys.path.insert(0,str(BASE/"PR4"))
    import whole04,cert04,cert05
    cases=[whole04.sample(i) for i in range(6000)]
    require(digest(cases)==GRAPH,"generator mismatch")
    for i,case in enumerate(cases):
        expected=[i,cert05.greedy(case).bit_count(),*cert05.bounds(case),cert04.solve(case)]
        require(rows[i][:5]==expected,f"oracle mismatch at {i}")
        if (i+1)%1500==0:
            print(f"Offline audit replay {i+1}/6000",flush=True)
    print(json.dumps(summary["comparisons"],indent=2))
    print("ARCHIVE REPLAY VERIFIED",summary["mode"],summary["blocks"],"blocks",len(ok),"host samples")
    return 0

if __name__=="__main__":
    sys.exit(audit(Path(sys.argv[1])))
