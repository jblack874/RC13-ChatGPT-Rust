"""DEV04. Offline exact mathematics, reproducible seeds and a private return archive."""
import argparse
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import multiprocessing as mp
import os
from pathlib import Path
import platform
import statistics
import subprocess as sp
import sys
import time
import traceback
import threading
import shutil
import optpool04, optgates04, transitions04, research04
import zipfile

from catalog04 import census
from compare04 import check, update
from corpus04 import controls, sample
from cover04 import solve
from protocol04 import Pool
from sprint import stamp, sha, save, append, gate
from telemetry04 import Monitor

ROOT = Path(__file__).resolve().parent
E = ROOT / "evidence"
EXE = ROOT / "target" / "release" / ("math04.exe" if os.name == "nt" else "math04")
OPT = EXE.with_name('opt04'+EXE.suffix)
BATCH = 128
clock = time.monotonic


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def sources():
    release = ROOT / "DEV04_RELEASE.json"
    if release.exists():
        spec = json.loads(release.read_text(encoding="utf8"))
        names = set(spec["files"])
        for name in names:
            p = (ROOT / name).resolve()
            require(p.is_relative_to(ROOT) and sha(p) == spec["files"][name], f"source drift: {name}")
        actual = {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*")
                  if not set(p.relative_to(ROOT).parts) & {".git", "target", "evidence", "__pycache__"}
                  and p.suffix in (".py", ".rs", ".toml", ".lock") and p.is_file()}
        require(actual <= names, f"unexpected sources: {actual-names}")
    else:
        def git(*args):
            return sp.check_output(["git", *args], text=True, timeout=15).strip()
        spec = dict(commit=git("rev-parse","HEAD"), tree=git("rev-parse","HEAD^{tree}"),
                    files={n: sha(ROOT/n) for n in git("ls-files").splitlines()})
    return spec


@contextmanager
def exclusive():
    E.mkdir(exist_ok=True)
    with (E/"active04.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Cannot lock DEV04. Check for an active sprint in this folder.") from exc
        yield


def prepare(start):
    # Executed in spawned Python processes. Only the coordinator owns Rust pipes.
    cases = [sample(i) for i in range(start, start+BATCH)]
    results = [solve(c["n"], c["edges"], c["anchors"]) for c in cases]
    return cases, results, os.getpid(), time.process_time()


def checked(pool, cases, d, refs=None, start=None):
    rows = pool.run(cases)
    answers = []
    for i, (c, row) in enumerate(zip(cases, rows, strict=True)):
        try:
            require(0 <= row["worker"] < pool.workers, "unknown Rust worker")
            answers.append(check(c, row, None if refs is None else refs[i]))
        except Exception:
            append(d/"mismatches.jsonl", dict(seed=None if start is None else start+i,
                   case=c, native=row, error=traceback.format_exc()))
            raise
    return rows, answers


def known(pool, d):
    cases = list(controls())
    native, refs = checked(pool, cases, d)
    save(d/"controls.json", [dict(case=c, native=r, reference=ref)
                             for c,r,ref in zip(cases, native, refs)])
    require(len(cases) == 13, "control count")
    return dict(checked=len(cases))


def predecessor(d):
    # Challenge the previous decision solver at every retained size of each control.
    from rc13.dev02 import run_batch, verify_result
    jobs = []
    for c in controls():
        ref = solve(c["n"], c["edges"], c["anchors"])
        for k,count in enumerate(ref["profile"]):
            j = dict(kind="anchor", n=c["n"], edges=c["edges"], anchors=c["anchors"],
                     k=k, budget=200_000)
            jobs.append((j, "FOUND" if count else "EXHAUSTED"))
    rows = []
    for s in range(0,len(jobs),10):
        part = jobs[s:s+10]
        native = run_batch([j for j,_ in part], workers=2)["results"]
        for (j,expected), actual in zip(part,native,strict=True):
            verify_result(j, actual, require_complete=True)
            require(actual["status"] == expected, "old decision solver disagrees with profile")
            rows.append(dict(job=j, expected=expected, result=actual))
    save(d/"decision_replay.json", rows)
    return dict(checked=len(rows))


def catalogue(pool, d):
    result = census(lambda cases: checked(pool, cases, d)[1], lambda s: print("  "+s, flush=True))
    save(d/"census.json", result)
    require(result["checked"] == 34876 and result["first_positive_cone"]["outside"] == 5
            and result["minimal_positive_cone_count"] == 12, "unexpected finite census")
    print(result["conclusion"], flush=True)
    return dict(evaluations=result["checked"], first_positive_cone=result["first_positive_cone"])


def calibrate(limit, mon, d):
    cases = [sample(10**9+i) for i in range(384)]
    results = {}
    baseline = None
    for w in sorted({1,min(4,limit),limit}):
        with Pool(EXE,w,mon,d) as pool:
            rows, _ = checked(pool, cases, d)
            def identity(items):
                return [{k:v for k,v in x.items() if k != "worker"} for x in items]
            if baseline is None:
                baseline = identity(rows)
            require(identity(rows) == baseline, "worker width changed mathematical output")
            times = []
            load = [0]*w
            for _ in range(5):
                t = clock()
                batch = pool.run(cases)
                times.append(round(1000*(clock()-t),4))
                require(identity(batch) == baseline, "nondeterministic native answers")
                for r in batch:
                    require(0 <= r["worker"] < w, "bad worker")
                    load[r["worker"]] += 1
            results[w] = dict(ms=times, median_ms=statistics.median(times), jobs=load)
            print(f"  {w} Rust workers, median {statistics.median(times):.2f} ms / 384 profiles",flush=True)
    best = min(results, key=lambda w: results[w]["median_ms"])
    save(d/"calibration.json", dict(measurement="IPC + Rust + JSON decoding", widths=results,
                                  selected=best, input_sha256=digest(cases), output_sha256=digest(baseline)))
    return dict(selected=best, widths=list(results))


def reflect(case):
    n = case["n"]
    return dict(n=n, family=case["family"], anchors=sorted(n-1-a for a in case["anchors"]),
                edges=sorted([n-1-v,n-1-u] for u,v in case["edges"]))


def budget(mon, limit):
    ram = mon.latest.get("available_MiB")
    if ram is not None and ram < 768:
        return max(1, limit//2)
    return limit


def audit_stats(state):
    total = 0
    for name,f in state["families"].items():
        total += f["cases"]
        require(f["internal"] == 0, f"unexpected internal violation in {name}")
        for metric in ("gap","greedy_loss","optimal_count"):
            hist = f[metric+"_hist"]
            best = f["best_"+metric]
            require(all(type(v) is int and v > 0 for v in hist.values()) and sum(hist.values()) == f["cases"]
                    and max(map(int,hist)) == best["value"], "invalid metric totals")
            require(0 <= best["seed"] < state["next"] and sample(best["seed"]) == best["case"]
                    and best["case"]["family"] == name, "seed mismatch")
    require(total == state["next"] == state["batches"]*BATCH, "cursor or aggregate mismatch")
    require(state["relabels"] == state["batches"], "missing relabel tests")


def sweep(pool, mon, d, key, limit, seconds, start_time, resume, continuing=False):
    checkpoint = E/"resume04.json"
    state = dict(key=key, next=0, batches=0, relabels=0, families={}, spent=0, complete=False)
    if resume and checkpoint.exists():
        envelope = json.loads(checkpoint.read_text())
        prev = envelope["state"]
        if prev["key"] == key and (not prev["complete"] or continuing):
            require(digest(prev) == envelope["sha256"], "checkpoint checksum")
            audit_stats(prev)
            save(d/"resumed_from.json", envelope)
            state = prev
            if prev["complete"]:
                save(d/"search.json",state)
                return dict(first_seed=state["next"],next_seed=state["next"],new_cases=0,
                            relabels=state["relabels"],largest_gap=max(x["best_gap"]["value"]
                            for x in state["families"].values()),reused_completed_phase=True)
            print(f"  Resuming at seed {state['next']:,}",flush=True)
    state["run"] = d.name
    cursor = state["next"]
    begin = clock()
    spent = state["spent"]
    target = max(3.0, seconds - (begin-start_time) - spent)
    next_log = begin + 5
    cpu = {}
    distribution = [0]*pool.workers
    max_gap = max((x["best_gap"]["value"] for x in state["families"].values()),default=0)
    def snapshot(done):
        state.update(spent=round(spent+clock()-begin,3),complete=done)
        envelope = dict(state=state,sha256=digest(state))
        save(checkpoint,envelope)
        save(d/"search.json",state)
    workers = budget(mon, max(1,limit-1))
    print(f"  {workers} Python reference processes, {pool.workers} Rust threads, target {target:.0f} s", flush=True)
    # A bounded queue overlaps independent reference generation with Rust.
    with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn")) as executor:
        pending = deque()
        next_seed = cursor
        try:
            while True:
                while len(pending) < 2*budget(mon,workers):
                    pending.append(executor.submit(prepare,next_seed))
                    next_seed += BATCH
                cases, refs, pid, cpu_seconds = pending.popleft().result(timeout=90)
                cpu[str(pid)] = round(cpu_seconds,3)
                s = state["next"]
                rows, answers = checked(pool,cases,d,refs,s)
                # Check one case per batch under label reversal, including the anchors.
                rev = checked(pool,[reflect(cases[0])],d)[1][0]
                require(rev["profile"] == refs[0]["profile"] and
                        len(rev["matching"]) == len(refs[0]["matching"]), f"relabel mismatch at {s}")
                for i,(c,r,a) in enumerate(zip(cases,rows,answers)):
                    update(state["families"],s+i,c,r,a)
                    distribution[r["worker"]] += 1
                state.update(next=s+BATCH,batches=state["batches"]+1,relabels=state["relabels"]+1)
                elapsed = clock()-begin
                done = elapsed >= target or state["next"] >= 262144
                if clock() >= next_log or done or s == cursor:
                    snapshot(False)
                    next_log = clock()+5
                    max_gap = max(x["best_gap"]["value"] for x in state["families"].values())
                    rate = (state["next"]-cursor)/elapsed
                    latest = mon.latest
                    remaining = max(0,target-elapsed)
                    progress = dict(utc=stamp(),next_seed=state["next"],rate=round(rate,2),best_gap=max_gap,
                                    reference_cpu_s=cpu,rust_jobs=distribution,remaining_s=round(remaining,2),
                                    queue_limit=2*budget(mon,workers))
                    append(d/"progress.jsonl",progress)
                    print(f"  {state['next']:,} seeded | {rate:,.0f}/s | gap {max_gap} | "
                          f"CPU {latest.get('cpu_pct','-')}% | free {latest.get('available_MiB','-')} MiB | "
                          f"{remaining:.0f}s left",flush=True)
                if done:
                    break
        finally:
            for job in pending:
                job.cancel()
    audit_stats(state)
    require(len(state["families"]) == 5 and sum(distribution) == state["next"]-cursor, "incomplete search")
    snapshot(True)
    return dict(first_seed=cursor, next_seed=state["next"], new_cases=state["next"]-cursor,
                relabels=state["relabels"], largest_gap=max_gap, reference_cpu_s=cpu, rust_jobs=distribution)


def replay(pool,d):
    state = json.loads((d/"search.json").read_text())
    audit_stats(state)
    require(state["complete"], "incomplete seed window")
    bests = [f["best_"+metric] for f in state["families"].values()
             for metric in ("gap","greedy_loss","optimal_count")]
    cases = [sample(b["seed"]) for b in bests]
    rows, refs = checked(pool,cases,d)
    for b,r,a in zip(bests,rows,refs):
        require(dict(a,greedy=r["greedy"]) == b["certificate"], "extremum replay mismatch")
    return dict(replayed=len(bests), workers=1)


def package(d):
    paths = sorted(p for p in d.iterdir() if p.is_file() and p.name != "manifest.json")
    manifest = {p.name:sha(p) for p in paths}
    save(d/"manifest.json",manifest)
    archive = d.with_name(d.name+"_audit.zip")
    tmp = archive.with_suffix(".partial")
    with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for p in paths+[d/"manifest.json"]:
            z.write(p,p.name)
    with zipfile.ZipFile(tmp) as z:
        require(z.testzip() is None and set(z.namelist()) == set(manifest)|{"manifest.json"}
                and json.loads(z.read("manifest.json")) == manifest, "bad audit contents")
        for k,v in manifest.items():
            require(hashlib.sha256(z.read(k)).hexdigest() == v, f"audit mismatch: {k}")
    os.replace(tmp,archive)
    return archive


def run(args):
    os.chdir(ROOT)
    os.environ["CARGO_TARGET_DIR"] = str(ROOT/"target")
    d = E/("DEV04_"+stamp())
    d.mkdir()
    start_time = clock()
    rows = []
    limit = min(os.cpu_count() or 1, 60) if args.workers == "auto" else int(args.workers)
    print(f"RC13 DEV04 | {args.seconds}s target | {limit} logical CPU budget | {d}", flush=True)
    mon = Monitor(d).start()
    def stage(name,fn,ready=True):
        finished = threading.Event()
        def heartbeat():
            while not finished.wait(7):
                if name not in ("Whole graph proof search","Five-family seeded search"):
                    host = mon.latest
                    print(f"  {name} | elapsed {clock()-start_time:.0f}s | CPU {host.get('cpu_pct','-')}% | "
                          f"free {host.get('available_MiB','-')} MiB", flush=True)
        worker = threading.Thread(target=heartbeat,daemon=True)
        worker.start()
        try:
            return gate(d,rows,name,fn,ready)
        finally:
            finished.set()
            worker.join()
    def command(*cmd):
        with (d/"commands.log").open("ab") as log:
            log.write(("+ "+" ".join(cmd)+"\n").encode())
            log.flush()
            sp.run(cmd,stdout=log,stderr=sp.STDOUT,check=True,timeout=240)
        return dict(exit=0)
    def build():
        command("cargo","build","--release","--bins","--offline","--locked")
        return binaries()
    def binaries():
        from rc13.native import NATIVE
        return {f.name:sha(f) for f in (EXE,NATIVE,OPT)}
    def tools():
        rust = sp.check_output(["rustc","-vV"],text=True,timeout=15)
        cargo = sp.check_output(["cargo","-V"],text=True,timeout=15).strip()
        host = next(s.split(": ",1)[1] for s in rust.splitlines() if s.startswith("host: "))
        arch = (platform.machine()+os.getenv("PROCESSOR_ARCHITEW6432","")+
                os.getenv("PROCESSOR_ARCHITECTURE","")).upper()
        if os.name == "nt" and ("ARM64" in arch or "AARCH64" in arch):
            require(host == "aarch64-pc-windows-msvc", "need Windows ARM64 MSVC Rust")
        print(f"  {host} | Python {platform.python_version()} | {cargo}")
        return dict(rustc=rust, cargo=cargo,host=host,free_disk_MiB=shutil.disk_usage(d).free//(1<<20))
    def check_source():
        spec = sources()
        save(d/"source.json",spec)
        return dict(commit=spec["commit"],tree=spec["tree"],files=len(spec["files"]),digest=digest(spec))
    def prior1():
        from rc13.verify import run_gate
        result = run_gate()
        require(result["synthetic_differential_cases"] == 416, "DEV01 count")
        return result
    def prior2():
        from rc13.gate02 import run_gate
        result = run_gate()
        require(result["distinct_synthetic_cases"] == 1539, "DEV02 count")
        return result
    def with_pool(w,fn):
        with Pool(EXE,w,mon,d) as pool:
            return fn(pool)
    def with_opt(w,fn):
        with optpool04.OptPool(OPT,w,mon,d) as pool:
            return fn(pool,d)
    def unchanged():
        require(digest(sources()) == source_digest and binaries() == binary_sha, "source or binary changed")
        return dict(verified=True)
    def verify_telemetry():
        require(telemetry.get("samples",0) and telemetry.get("python_samples",0) and
                telemetry.get("native_samples",0) and telemetry.get("native_cpu_samples",0),
                "missing host or process samples")
        return telemetry
    error = None
    source_digest = None
    binary_sha = None
    try:
        source_ok = stage("Source identity",check_source)
        if source_ok:
            source_digest = rows[-1]["result"]["digest"]
        tool_ok = stage("Toolchain",tools)
        stage("Existing Python tests",lambda: command(sys.executable,"-m","unittest","discover","-s","tests","-v"))
        stage("DEV04 Python tests",lambda: command(sys.executable,"-m","unittest","-v",
                                                    "test_cover04","test_corpus04","test_math_sprint",
                                                    "test_cert04","test_whole04","test_transitions04"))
        stage("Locked Rust tests",lambda: command("cargo","test","--locked","--offline"))
        built = stage("Locked release build",build,source_ok and tool_ok)
        if built:
            binary_sha = rows[-1]["result"]
        stage("DEV01 differential",prior1,built)
        stage("DEV02 differential",prior2,built)
        stage("Hand-solvable profiles",lambda: with_pool(1, lambda p: known(p,d)),built)
        stage("Every control size vs decision kernel",lambda: predecessor(d),built)
        stage("Finite census and direct subset checks",
              lambda: with_pool(min(limit,4),lambda p: catalogue(p,d)),built)
        stage("Whole graph controls and tamper checks",lambda: with_opt(1,optgates04.controls_gate),built)
        stage("Whole graph census",lambda: with_opt(min(4,limit),optgates04.census_gate),built)
        stage("One-edge transitions",lambda: transitions04.run(d))
        matched = stage("Optimum worker calibration",lambda: optpool04.calibrate(OPT,limit,mon,d),built)
        optw = rows[-1]["result"]["selected"] if matched else 1
        calibrated = stage("Rust worker calibration",lambda: calibrate(limit,mon,d),built)
        width = rows[-1]["result"]["selected"] if calibrated else 1
        if args.workers != "auto":
            width = limit
        key = digest([source_digest,binary_sha,args.seconds,args.workers,limit,platform.python_version()])
        session = E/"pending04.json"
        continuing = args.resume and session.exists() and session.read_text().strip() == key
        if built:
            session.write_text(key)
        quota = min(180, max(3, args.seconds*0.15))
        searched = stage("Five-family seeded search",
                         lambda: with_pool(budget(mon,width),
                         lambda p: sweep(p,mon,d,key,limit,quota,clock(),continuing,continuing)),built)
        stage("Single-worker replay of extrema",lambda: with_pool(1,lambda p: replay(p,d)),searched)
        remaining = args.seconds-(clock()-start_time)
        if continuing and searched and (d/"resumed_from.json").exists():
            remaining -= json.loads((d/"resumed_from.json").read_text())["state"]["spent"]
        proof = stage("Whole graph proof search",lambda: research04.research(
                      OPT,budget(mon,optw),limit,mon,d,key,remaining,continuing),built)
        interval_count = rows[-1]["result"]["unresolved"] if proof else None
        stage("All sampled optimality gaps closed",lambda: require(interval_count==0,
              f"{interval_count} unresolved intervals. See unresolved.jsonl."),proof)
        stage("Final source and binary reconciliation",unchanged,built)
    except BaseException as exc:
        error = "Interrupted" if isinstance(exc,KeyboardInterrupt) else traceback.format_exc()
        print(error,flush=True)
    finally:
        telemetry = mon.stop()
        stage("Telemetry coverage",verify_telemetry)
        ok = error is None and len(rows)==22 and all(r["status"]=="PASS" for r in rows)
        status = "PASS" if ok else "HOLD"
        summary = dict(schema="rc13.dev04.audit.v2",version="0.4.1",
                       repository="jblack874/RC13-ChatGPT-Rust",branch="dev04",
                       predecessor="8360957b78dedc4aada30f54a764d1238fdba6c7",
                       run_mode="research" if args.seconds >= 1200 else "smoke",
                       command=f"python -u math_sprint.py --seconds {args.seconds} --workers {args.workers}"+
                               (" --resume" if args.resume else ""),status=status,run=d.name,utc=stamp(),
                       elapsed_seconds=round(clock()-start_time,3),target_seconds=args.seconds,
                       host=platform.platform(),machine=platform.machine(),python=platform.python_version(),
                       logical_cpus=os.cpu_count(),workers=args.workers, source_digest=source_digest,
                       error=error,gates=rows,telemetry=telemetry,
                       scope="Synthetic K4-free graphs only. Whole graphs 0 to 20, four anchors 4 to 20. No historical promotion.")
        save(d/"summary.json",summary)
        research04.write_report(d,summary)
        archive = package(d)
        if ok:
            session.unlink(missing_ok=True)
        print(f"RC13 DEV04 COMPLETE | {status} | {summary['elapsed_seconds']}s",flush=True)
        print(f"RETURN AUDIT: {archive}\nSHA256: {sha(archive)}",flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds",type=int,default=1500)
    parser.add_argument("--workers",default="auto")
    parser.add_argument("--resume",action="store_true")
    opts = parser.parse_args()
    if opts.seconds < 1 or (opts.workers != "auto" and
                           (not opts.workers.isdigit() or not 1 <= int(opts.workers) <= 60)):
        parser.error("positive seconds, workers auto or 1..60")
    with exclusive():
        sys.exit(run(opts))
