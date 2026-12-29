"""Whole-graph optimization and independent certificate replay for the DEV04 sprint."""
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import multiprocessing as mp
import os
from pathlib import Path
import shutil
from time import monotonic as clock, process_time

import cert04
from optpool04 import BUDGET, OptPool
from sprint import save, append, stamp
import whole04

BATCH = 24
CEILING = 1_200_000


def identity(obj):
    return sha256(json.dumps(obj,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def progress_row(telemetry, **fields):
    # Sample time and time of writing the progress entry are different clocks.
    return dict(telemetry, sample_utc=telemetry.get("utc"), utc=stamp(), **fields)


def confirm(cases,answers):
    t = process_time()
    statuses = []
    for case,row in zip(cases,answers,strict=True):
        if row['nodes'] != len(row['proof']) or not 0 <= row['expanded'] <= BUDGET:
            raise ValueError("native accounting mismatch")
        status = cert04.verify(case,row)
        opt = cert04.solve(case)
        if not row['lower'] <= opt <= row['upper']:
            raise ValueError("proof contradicts independent optimum")
        statuses.append((status,opt))
    return statuses,process_time()-t


def check_totals(state):
    total = 0
    for f in state["families"].values():
        if f["checked"] != f["certified"]+f["holds"] or sum(f["optima"].values()) != f["checked"]:
            raise ValueError("whole-graph accounting")
        total += f["checked"]
    if total != state["next"] or total % BATCH or not 0 <= total <= CEILING:
        raise ValueError("whole-graph cursor mismatch")
    for rec in state["records"]:
        if rec["seed"] >= total or whole04.sample(rec["seed"]) != rec["case"]:
            raise ValueError("specimen seed mismatch")
        confirm([rec["case"]],[rec["answer"]])


def research(exe,width,limit,mon,d,key,remaining,resume):
    ck = d.parent / "whole04_checkpoint.json"
    state = dict(key=key,next=0,complete=False,families={},records=[],elapsed=0,
                 node_total=0,expanded=0,verify_cpu_s=0,native_roundtrip_s=0)
    if resume and ck.exists():
        prev = json.loads(ck.read_text())
        if prev["state"]["key"] == key and not prev["state"]["complete"]:
            if identity(prev["state"]) != prev["digest"]:
                raise ValueError("whole-graph checkpoint integrity failure")
            state = prev["state"]
            check_totals(state)
            save(d/"whole_resumed.json",prev)
    state["run"] = d.name
    start = clock()
    spent = state["elapsed"]
    seconds = max(4,remaining-spent)
    first = state["next"]
    best = {rec["case"]["family"]:rec for rec in state["records"]}
    previous = start
    counts = [0]*width
    def persist(done=False):
        state.update(elapsed=round(spent+clock()-start,4),complete=done,records=list(best.values()))
        save(ck,dict(state=state,digest=identity(state)))
        save(d/"whole_search.json",state)
    def room():
        return mon.latest.get("available_MiB",4096) >= 768
    nproc = max(1,limit-1)
    if not room():
        nproc = max(1,nproc//2)
    print(f"  Whole graph | start {first:,} | {width} Rust workers | {nproc} checkers | {seconds:.0f}s target",flush=True)
    # Submit only bounded batches. Commit a contiguous prefix in deterministic order.
    pending = deque()
    cursor = first
    with OptPool(exe,width,mon,d) as pool, ProcessPoolExecutor(nproc,mp_context=mp.get_context("spawn")) as workers:
        try:
            while cursor < CEILING or pending:
                while (cursor < CEILING and len(pending) < (min(12,nproc+1) if room() else 1)
                       and (clock()-start < seconds or cursor == first)):
                    batch = [whole04.sample(i) for i in range(cursor,cursor+BATCH)]
                    t = clock()
                    try:
                        rows = pool.run(batch)
                        if any(not 0 <= r["worker"] < width for r in rows):
                            raise ValueError("invalid opt04 worker")
                    except Exception:
                        save(d/"failed_request.json",dict(first_seed=cursor,cases=batch))
                        raise
                    dt = clock()-t
                    pending.append((cursor,batch,rows,dt,workers.submit(confirm,batch,rows)))
                    cursor += BATCH
                if not pending:
                    break
                s,batch,rows,dt,job = pending.popleft()
                if s != state["next"]:
                    raise ValueError("noncontiguous result")
                try:
                    passed,cpu = job.result(timeout=90)
                except Exception:
                    save(d/"failed_certificate_batch.json",dict(first_seed=s,cases=batch,answers=rows))
                    raise
                for i,(case,ans,(status,opt)) in enumerate(zip(batch,rows,passed,strict=True)):
                    family = case["family"]
                    f = state["families"].setdefault(family,dict(checked=0,certified=0,holds=0,
                                        optima={},max_nodes=0,max_gap=0,by_order={}))
                    f["checked"] += 1
                    f["certified" if status=="CERTIFIED" else "holds"] += 1
                    for hist,value in ((f["optima"],str(opt)),(f["by_order"],str(case["n"]))):
                        hist[value] = hist.get(value,0)+1
                    counts[ans["worker"]] += 1
                    state["node_total"] += ans["nodes"]
                    state["expanded"] += ans["expanded"]
                    gap = ans["upper"]-ans["lower"]
                    if family not in best or (gap,ans["nodes"]) > (f["max_gap"],best[family]["answer"]["nodes"]):
                        best[family] = dict(seed=s+i,case=case,answer=ans,independent=opt,status=status)
                    f["max_nodes"] = max(f["max_nodes"],ans["nodes"])
                    f["max_gap"] = max(f["max_gap"],gap)
                    if gap:
                        append(d/"unresolved.jsonl",dict(seed=s+i,lower=ans["lower"],upper=ans["upper"],reference=opt))
                state["next"] += len(batch)
                state["native_roundtrip_s"] += dt
                state["verify_cpu_s"] += cpu
                now = clock()
                if now-previous >= 5 or s == first:
                    previous = now
                    persist()
                    if shutil.disk_usage(d).free < (64 << 20):
                        raise OSError("Insufficient storage reserve for the audit. Last batch saved.")
                    elapsed = now-start
                    telemetry = mon.latest
                    certified = sum(f["certified"] for f in state["families"].values())
                    row = progress_row(telemetry,elapsed=round(elapsed,2),remaining=round(max(0,seconds-elapsed),2),
                               next_seed=state["next"],certified=certified,unresolved=state["next"]-certified,
                               rate=round((state["next"]-first)/elapsed,2),proof_nodes=state["node_total"],
                               workers=width,checked_jobs_by_worker=counts,queued=len(pending),
                               family=case["family"],n=case["n"])
                    append(d/"whole_progress.jsonl",row)
                    print(f"  OPT | {row['elapsed']:.0f}s | {certified:,} certified | {row['unresolved']} held | "
                          f"{row['rate']:.0f}/s | {state['node_total']:,} proof nodes | {row['family']} n={row['n']} | "
                          f"CPU {row.get('cpu_pct','-')}% | free {row.get('available_MiB','-')} MiB | "
                          f"{row['remaining']:.0f}s left",flush=True)
        finally:
            for _,_,_,_,job in pending:
                job.cancel()
    persist()
    check_totals(state)
    if len(best)!=6 or sum(counts)!=state["next"]-first:
        raise ValueError("missing family or lost result")
    # Repeat the hardest cases serially and in reverse order.
    with OptPool(exe,1,mon,d) as single:
        records = list(reversed(state["records"]))
        for rec,repeated in zip(records,single.run([r["case"] for r in records]),strict=True):
            if dict(repeated,worker=0) != dict(rec["answer"],worker=0):
                raise ValueError("serial proof drift")
    persist(True)
    holds = sum(f["holds"] for f in state["families"].values())
    return dict(first_seed=first,next_seed=state["next"],certified=state["next"]-holds,
                unresolved=holds,proof_nodes=state["node_total"],expanded=state["expanded"],
                replayed=len(best),worker_jobs=counts,native_roundtrip_s=round(state["native_roundtrip_s"],4),
                verify_cpu_s=round(state["verify_cpu_s"],4),scope="seeded, with possible isomorphisms")


def write_report(d,summary):
    status = summary["status"]
    rows = summary["gates"]
    report = [f"# RC13 DEV04.1 | {status}", "", "## Scope and recommendation","",
              "Synthetic simple K4-free graphs, orders 0 through 20. Original maximal edges and triangles stay fixed during deletion. Isolates are free. Four-anchor profiles use only constraints touching an anchor.",
              "", "Ready for independent review. Owner acceptance remains pending." if status=="PASS" else
              "Keep the run on hold. Inspect failed or blocked gates and partial results before acceptance.",
              "", "## Evidence",""]
    for row in rows:
        if row["status"]!="PASS":
            continue
        r = row.get("result") or {}
        if row["gate"]=="Whole graph census":
            report.append(f"- Exhaustively checked {r['certified']:,} labeled K4-free graphs through order 6, excluding {r['excluded_k4']:,} graphs with a four-clique.")
        if row["gate"]=="One-edge transitions":
            report.append(f"- Finite edge additions examined {r['total_additions']:,}. Change in maximum retention by frequency {r['delta_counts']}. See transitions.json for witness transfers and examples.")
        if row["gate"]=="Whole graph proof search":
            report.append(f"- Seed sample produced {r['certified']:,} equal, checked bounds and {r['unresolved']:,} intervals. Every interval remains open for the native prover.")
        if row["gate"]=="Finite census and direct subset checks":
            report.append(f"- Anchor catalogues produced {r['evaluations']:,} evaluations across overlapping labeled families.")
        if row["gate"]=="Five-family seeded search":
            report.append(f"- Observed maximum residual matching gap {r['largest_gap']} across {r['next_seed']:,} seeded profiles. This is a sample maximum.")
    report += ["","A feasible witness is a lower bound. The checked upper bound uses disjoint packing, exhaustive omission branches or independent component sums. Python also computes a separate optimum by subset transforms. Both Python methods share their constraint builder. Direct small-order tests check that boundary.",
               "", "## Run register", "", "| Gate | Outcome | Seconds |","| --- | --- | ---: |"]
    report += [f"| {r['gate']} | {r['status']} | {r['seconds']} |" for r in rows]
    report += ["","## Reproduction","",f"Run `{summary['command']}` in the original package. Review summary.json, whole_search.json and search.json. Use review04.py on this ZIP for independent offline replay. Only selected proofs are retained. Times and seed counts vary by host.",
               "", "Next, compare bound gaps by component structure. Investigate any held seeds before expanding the graph order."]
    (d/"findings.md").write_text("\n".join(report)+"\n",encoding="utf8")
