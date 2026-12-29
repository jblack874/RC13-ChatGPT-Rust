"""Same-workload wall-clock benchmark. No speed claims until native execution."""
from itertools import combinations
from statistics import median
import random
import time
import os
from .gate02 import job
from .dev02 import oracle,run_batch,verify_result

def workload():
    rng=random.Random(13202)
    out=[]
    # Nontrivial bipartite graphs and independent random fixed-anchor problems.
    # All inputs use fresh synthetic orders, never historical target IDs.
    for n in (10,12,14,16):
        for _ in range(8):
            split=n//2
            edges=[(a,b) for a in range(split) for b in range(split,n) if rng.random()<.42]
            out.append(job("graph",n,edges,split,20_000))
            out.append(job("anchor",n,edges,(n-4)//2,20_000,anchors=rng.sample(range(n),4)))
    return out

def run_benchmark(repeats=3):
    if type(repeats) is not int or not 1<=repeats<=5:
        raise ValueError("repeats 1..5")
    jobs=workload()
    workers=max(1,min(8,os.cpu_count() or 1,4))
    expected=[oracle(j) for j in jobs]
    a=run_batch(jobs,1)
    b=run_batch(jobs,workers)
    if a["results"]!=b["results"]:
        raise AssertionError("benchmark parallel drift")
    for j,r,e in zip(jobs,a["results"],expected):
        verify_result(j,r,e,require_complete=True)
    samples={"python_oracle":[],"rust_serial":[],"rust_parallel":[]}
    for i in range(repeats):
        # Rotate timing order to limit warm-cache ordering bias.
        methods=[("python_oracle",lambda:[oracle(j) for j in jobs]),
                 ("rust_serial",lambda:run_batch(jobs,1)["results"]),
                 ("rust_parallel",lambda:run_batch(jobs,workers)["results"])]
        for name,f in methods[i%3:]+methods[:i%3]:
            t=time.perf_counter()
            r=f()
            samples[name].append(time.perf_counter()-t)
            if name=="python_oracle":
                if r!=expected: raise AssertionError("reference benchmark drift")
            elif r!=a["results"]:
                raise AssertionError("native benchmark drift")
    med={name:median(times) for name,times in samples.items()}
    return dict(status="PASS",cases=len(jobs),repeats=repeats,workers_used=b["workers_used"],
                median_seconds=med,all_samples_seconds=samples,
                cases_per_second={name:len(jobs)/t for name,t in med.items()},
                python_over_rust_serial=med["python_oracle"]/med["rust_serial"],
                rust_serial_over_parallel=med["rust_serial"]/med["rust_parallel"],
                disclaimer="Wall-clock, matched problem set, different exact algorithms. Rust includes subprocess launch, validation and JSON. Not a language-only comparison; no RAM or RC12 production claim.")

if __name__=="__main__":
    import json
    print(json.dumps(run_benchmark(),indent=2))
