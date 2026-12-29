"""One-hour companion for PR 4. The PR4 source tree is immutable."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess as sp
import sys
import threading
from time import perf_counter as clock, perf_counter_ns as ns
import traceback
import zipfile
import review

BASE = Path(__file__).resolve().parent
SRC = BASE / "PR4"
sys.path.insert(0, str(SRC))
sys.dont_write_bytecode = True

def stamp():
    return datetime.now(timezone.utc).isoformat()

def write(p, value):
    temp = p.with_suffix(".part")
    temp.write_text(json.dumps(value, sort_keys=True, indent=2), encoding="utf8")
    os.replace(temp, p)

def append(path, row):
    with path.open("a", encoding="utf8") as f:
        f.write(json.dumps(row, separators=(",", ":")) + "\n")
        f.flush()

def check_pin():
    pin = json.loads((BASE/"PIN.json").read_bytes())
    review.require(pin["commit"] == review.HEAD and pin["tree"] == review.TREE, "wrong PR")
    names = {p.relative_to(BASE).as_posix() for p in SRC.rglob("*") if p.is_file()
             and p.relative_to(SRC).parts[0] not in ("target", "evidence")
             and "__pycache__" not in p.parts}
    review.require(names == {k for k in pin["files"] if k.startswith("PR4/")} and len(names) == 57,
                   "unexpected PR files")
    for name, digest in pin["files"].items():
        p = (BASE/name).resolve()
        review.require(p.is_relative_to(BASE) and review.sha(p.read_bytes()) == digest, "drift "+name)
    return pin

class Hour:
    def __init__(self, smoke):
        self.smoke = smoke
        self.name = "DEV05_" + ("SMOKE_" if smoke else "1H_") + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        self.d = BASE / "evidence" / self.name
        self.d.mkdir(parents=True)
        self.state = dict(schema="rc13.dev05.hour.v1", mode="smoke" if smoke else "hour",
                          target_seconds=0 if smoke else 3600, start_utc=stamp(), gates=[], blocks=0,
                          status="HOLD", owner_acceptance="pending", commit=review.HEAD)
        self.stop = threading.Event()
        self.phase = "verify release"
        self.clock = None
        self.mon = None
        self.start = clock()
        self.phase_at = self.start
        self.events = self.d/"progress.jsonl"
        self.errors = self.d/"failures.jsonl"
        self.errors.touch()
        self.samples = []
        self.heartbeat = threading.Thread(target=self.pulse,daemon=True)
        self.owned = {"PIN.json","progress.jsonl","failures.jsonl","build.log","cases05.json",
                      "report.json","telemetry.jsonl","blocks.jsonl","summary.json","core.log",
                      "summary.txt","opt04.stderr.log","opt05.stderr.log"}
        self.current = ""
        self.work = []

    def info(self, detail):
        ts = datetime.now(timezone.utc)
        local = ts.astimezone(timezone(timedelta(hours=-6)))
        s = 0 if self.clock is None else clock()-self.clock
        left = "setup" if self.clock is None else ("smoke" if self.smoke else f"{max(0,3600-s):.0f}s left")
        sample = self.mon.latest if self.mon else {}
        print(f"[{local:%H:%M:%S} UTC-6 | {ts:%H:%M:%S}Z] {left} | {detail} | "
              f"host CPU {sample.get('cpu_pct','-')}% | free {sample.get('available_MiB','-')} MiB",flush=True)
        append(self.events, dict(utc=ts.isoformat(),wall=round(clock()-self.start,3),active=round(s,3),
                                 phase=self.phase,detail=detail,blocks=self.state["blocks"]))

    def pulse(self):
        while not self.stop.wait(20):
            self.info(f"{self.phase} | {self.current} | {self.state['blocks']} completed blocks")

    def gate(self, name, fn):
        self.phase = name
        self.current = ""
        t = clock()
        self.info(name)
        row = dict(index=len(self.state["gates"])+1,name=name,start_utc=stamp(),status="FAIL")
        try:
            result = fn()
            row["status"] = "PASS"
            return result
        finally:
            row["seconds"] = round(clock()-t,4)
            self.state["gates"].append(row)
            write(self.d/"summary.json",self.state)
            self.info(f"{name} {row['status']} in {row['seconds']}s")

    def call(self,args,log="build.log",timeout=600):
        with (self.d/log).open("ab") as f:
            f.write(("> "+" ".join([Path(args[0]).name,*args[1:]])+"\n").encode())
            f.flush()
            try:
                sp.run(args, cwd=SRC, stdout=f, stderr=sp.STDOUT, check=True, timeout=timeout)
            except BaseException:
                f.flush()
                print((self.d/log).read_bytes()[-1800:].decode(errors="replace"), flush=True)
                raise

    def tools(self):
        for name in ("cargo","rustc"):
            review.require(shutil.which(name),name+" missing")
        rust = sp.check_output(["rustc","-vV"],text=True,cwd=SRC,timeout=30)
        host = next(line.split()[1] for line in rust.splitlines() if line.startswith("host:"))
        self.state.update(rust_host=host,python=platform.python_version(),machine=platform.machine(),
                          logical_cpus=os.cpu_count() or 1,system=platform.system(),
                          disk_free_mib=shutil.disk_usage(BASE).free//(1024*1024))
        print(host, platform.python_version(), self.state["logical_cpus"],"logical processors")
        review.require(self.smoke or (os.name=="nt" and host=="aarch64-pc-windows-msvc"),"native Windows ARM64 host required")
        # Ensure a fresh, host-targeted build and predictable executable paths.
        for k in ["CARGO_BUILD_TARGET","RUSTFLAGS","CARGO_ENCODED_RUSTFLAGS","RUSTC_WRAPPER",
                  "RUSTC_WORKSPACE_WRAPPER","RUSTC","PYTHONOPTIMIZE","PYTHONPATH","PYTHONHOME"]:
            os.environ.pop(k,None)
        os.environ["CARGO_TARGET_DIR"]=str(SRC/"target")
        os.environ["PYTHONDONTWRITEBYTECODE"]="1"
        review.require(not (SRC/"target").exists() and not (SRC/"evidence").exists(),"use a fresh extraction")
        review.require(not sys.flags.optimize,"disable Python optimization")

    def build(self):
        self.call(["cargo","build","--release","--bins","--locked","--offline"])
        self.exes = {a:SRC/"target"/"release"/(n+(".exe" if os.name=="nt" else "")) for a,n in self.b.ARMS.items()}
        if not self.smoke:
            for exe in self.exes.values():
                data=exe.read_bytes()
                pe=int.from_bytes(data[60:64],"little")
                review.require(data[:2]==b"MZ" and data[pe:pe+6]==b"PE\x00\x00\x64\xaa","not ARM64 PE")
        self.state["binary_sha256"]={a:review.sha(p.read_bytes()) for a,p in self.exes.items()}

    def baseline(self):
        self.call([sys.executable,"-B","-u","bench05.py"],"core.log",1200)
        sub,=(SRC/"evidence").glob("DEV05_*")
        for n in ("cases05.json","report.json"):
            shutil.copyfile(sub/n,self.d/n)
        self.first=json.loads((self.d/"report.json").read_bytes())
        rows=json.loads((self.d/"cases05.json").read_bytes())
        review.check_reference(self.first,rows,self.state)
        self.cases=[self.b.sample(i) for i in range(6000)]
        review.require(self.b._digest(self.cases)==review.GRAPH,"graph mismatch")
        self.batches=[self.cases[i:i+24] for i in range(0,6000,24)]
        self.info("6,000 graphs checked | actual opt04/opt05 | initial median ms "+json.dumps(self.first["median"]))

    def cycle(self,width,index):
        b=self.b
        rec=dict(index=index,width=width,started=stamp(),native={},pool={})
        for limit in b.BUDGETS:
            k=str(limit)
            self.current=f"cycle {index} | native paired | limit {limit}"
            rec["native"][k]=b.timed_native(self.exes["B"],self.batches,limit,self.first["counts"]["totals"][k])
        def pool(a):
            client=b.OptPool(self.exes[a],width,None,self.d)
            client.log=self.d/(b.ARMS[a]+".stderr.log")
            return client
        with pool("A") as a,pool("B") as other:
            clients={"A":a,"B":other}
            for limit in b.BUDGETS:
                k=str(limit)
                entries=rec["pool"][k]=[]
                for rnd in (1,2):
                    for arm in ("AB" if rnd==1 else "BA"):
                        c=clients[arm]
                        self.mon.native(c.proc.pid)
                        timing=[]
                        jobs=[0]*width
                        digests=[]
                        for i,batch in enumerate(self.batches):
                            if i%25==0:
                                self.current=f"cycle {index} | width {width} | {arm} | limit {limit} | {i*24}/6000"
                            start=ns()
                            replies=c.run(batch,limit)
                            timing.append(ns()-start)
                            for r in replies:
                                w=r["worker"]
                                review.require(type(w) is int and 0<=w<width,"invalid worker")
                                jobs[w]+=1
                                r["worker"]=0
                            digest=b._digest(replies)
                            review.require(digest==self.first["proof_batch_sha256"][k][arm][i],
                                           f"proof drift {arm} budget {limit} batch {i}")
                            digests.append(digest)
                        entries.append(dict(round=rnd,arm=arm,ns=sum(timing),worker_jobs=jobs,
                                            proof_commitment=b._digest(digests),batch_ns=timing))
            self.mon.native(None)
        rec["elapsed"]=round(clock()-self.clock,6)
        rec["end"]=stamp()
        review.check_cycle(rec,self.first,index,self.state)
        append(self.d/"blocks.jsonl",rec)
        self.work.append(rec)
        self.state.update(blocks=index,experiment_seconds=rec["elapsed"])
        write(self.d/"summary.json",self.state)
        x=b.summarize(rec["native"]["20000"])
        self.info(f"block {index} durable | width {width} | native full A {x['A_ms']} ms B {x['B_ms']} ms")

    def duration(self):
        widths=list(dict.fromkeys([min(10,self.state["logical_cpus"]),1,min(4,self.state["logical_cpus"])]))
        self.state["widths"]=widths
        while not self.work or (not self.smoke and clock()-self.clock<3600):
            i=len(self.work)
            self.cycle(widths[i%len(widths)],i+1)
        self.state.update(experiment_seconds=round(clock()-self.clock,6),measurement_end=stamp(),
                          comparisons=review.results(self.work))

    def final_identity(self):
        check_pin()
        review.require(self.state["binary_sha256"]=={a:review.sha(p.read_bytes()) for a,p in self.exes.items()},
                       "changed binary")

    def experiment(self):
        self.gate("01 Source manifest",check_pin)
        shutil.copyfile(BASE/"PIN.json",self.d/"PIN.json")
        self.gate("02 Native environment",self.tools)
        import bench05
        import telemetry04
        self.b=bench05
        self.mon=telemetry04.Monitor(self.d).start()
        py=[sys.executable,"-B","-m","unittest"]
        fail=[]
        for name,args in [("03 Reference tests",py+["discover","-s","tests","-v"]),
                          ("04 Proof tests",py+["test_cert04","test_cert05","-v"]),
                          ("05 Rust tests",["cargo","test","--offline","--locked"])]:
            try:
                self.gate(name,lambda:self.call(args))
            except Exception as exc:
                append(self.errors,dict(utc=stamp(),stage=name,reason=str(exc)))
                fail.append(name)
        self.gate("06 Locked release",self.build)
        review.require(not fail,"benchmark blocked by "+str(fail))
        self.clock=clock()
        self.state["measurement_start"]=stamp()
        self.gate("07 PR 4 official comparison",self.baseline)
        self.gate("08 Repeated paired timings",self.duration)
        self.gate("09 Source and binary readback",self.final_identity)

    def pack(self):
        out=self.d.with_name(self.name+"_audit.zip")
        files={p.name:p.read_bytes() for p in self.d.iterdir() if p.name in self.owned and p.is_file()}
        checks={k:review.sha(v) for k,v in files.items()}
        tmp=out.with_suffix(".partial")
        with zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED) as z:
            for name,data in sorted(files.items()):
                z.writestr(name,data)
            z.writestr("sha256.json",json.dumps(checks,sort_keys=True))
        review.read_archive(tmp)
        os.replace(tmp,out)
        return out

    def finish(self):
        self.stop.set()
        self.heartbeat.join()
        if self.mon:
            self.state["telemetry"]=self.mon.stop()
        self.state["end_utc"]=stamp()
        self.state["total_seconds"]=round(clock()-self.start,4)
        self.state["telemetry_scope"]="Host and controller. Native PID only during repeated persistent pool measurements."
        write(self.d/"summary.json",self.state)
        out=self.pack()
        if self.state["status"]!="HOLD":
            try:
                sp.run([sys.executable,"-B",str(BASE/"review.py"),str(out)],check=True,timeout=360)
            except BaseException as exc:
                self.state["status"]="HOLD"
                append(self.errors,dict(utc=stamp(),stage="audit replay",reason=str(exc)))
                write(self.d/"summary.json",self.state)
                out=self.pack()
        digest=review.sha(out.read_bytes())
        out.with_suffix(".sha256").write_text(digest+"  "+out.name+"\n",encoding="ascii")
        print("\nRC13 DEV05 COMPLETE -",self.state["status"],flush=True)
        print("RETURN AUDIT ZIP",out,flush=True)
        print("SHA256",digest,flush=True)
        print("Keep raw audit private. Owner acceptance remains separate.",flush=True)
        return int(self.state["status"]=="HOLD")

    def run(self):
        self.heartbeat.start()
        try:
            self.experiment()
            self.state["status"]="SMOKE_PASS" if self.smoke else "PASS"
        except (Exception,KeyboardInterrupt) as exc:
            traceback.print_exc()
            append(self.errors,dict(utc=stamp(),stage=self.phase,reason=repr(exc)))
        return self.finish()

if __name__ == "__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--smoke",action="store_true")
    sys.exit(Hour(ap.parse_args().smoke).run())
