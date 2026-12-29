"""Independent DEV-02 differential, fail-closed and parallel determinism gate."""
from itertools import combinations
import random
import subprocess
from .dev02 import oracle,run_batch,verify_result,normalize
from .native import NATIVE

def job(kind,n,edges,k,budget=10_000,anchors=None):
    j=dict(kind=kind,n=n,edges=list(edges),k=k,budget=budget)
    if kind=="anchor":
        j["anchors"]=list(range(4)) if anchors is None else list(anchors)
    return j

def cases():
    # Newly generated identity namespace: RC13-DEV02, not RC12 targets.
    for n in (4,5):
        possible=list(combinations(range(n),2))
        for bits in range(1<<len(possible)):
            edges=[e for i,e in enumerate(possible) if bits & (1<<i)]
            # Vary anchor sets and cardinality on every graph on 4 and 5 vertices.
            anchors=list(range(4)) if n==4 else [v for v in range(5) if v!=bits%5]
            yield job("anchor",n,edges,bits%(n-3),anchors=anchors)
            if n==4 or bits%8==0:
                yield job("graph",n,edges,bits%(n+1))
    rng=random.Random(13002)
    for n in range(6,13):
        for density in (.12,.32,.65):
            for _ in range(6):
                edges=[e for e in combinations(range(n),2) if rng.random()<density]
                yield job("graph",n,edges,rng.randrange(n+1))
                yield job("anchor",n,edges,rng.randrange(n-3),anchors=rng.sample(range(n),4))
    # Exhaustion certificate, witness and HOLD negative controls.
    yield job("anchor",6,[(0,1)],0,0)
    yield job("anchor",6,[(0,4),(1,5)],1,0)
    yield job("anchor",6,[(0,4),(0,5),(4,5)],2,0)
    yield job("anchor",6,[(0,4),(0,5),(4,5)],1,0)
    yield job("anchor",6,[(0,4),(0,5),(4,5)],1,1)
    yield job("graph",5,[(0,1),(0,2),(1,2),(3,4)],3,0)
    yield job("graph",5,[(0,1),(0,2),(1,2),(3,4)],3,1)

def run_gate():
    fixtures=list(cases())
    counts={}
    anchor_count=graph_count=0
    for offset in range(0,len(fixtures),64):
        batch=fixtures[offset:offset+64]
        expectations=[oracle(j) for j in batch]
        a=run_batch(batch,workers=1)["results"]
        b=run_batch(batch,workers=4)["results"]
        if a!=b: raise AssertionError(f"parallel result drift at offset {offset}")
        for j,r,e in zip(batch,a,expectations):
            verify_result(j,r,e,require_complete=j["budget"]>=10_000)
            counts[r["status"]]=counts.get(r["status"],0)+1
            if j["kind"]=="anchor":
                anchor_count+=1
                counts["anchor_method_"+r["method"]]=counts.get("anchor_method_"+r["method"],0)+1
            else:
                graph_count+=1
    invalid=[
        "RC13_BATCH_V2 0 1",
        "RC13_BATCH_V2 1 9 G 0 0 0 0",
        "RC13_BATCH_V2 1 1 G 21 0 1 0",
        "RC13_BATCH_V2 1 1 G 3 1 1 1 0 0",
        "RC13_BATCH_V2 1 1 A 6 1 100 7 0",
        "RC13_BATCH_V2 3 1 G 0 0 1000000 0 G 0 0 1000000 0 G 0 0 1000000 0",
        "RC13_BATCH_V2 1 1 G 0 0 0 0 extra",
    ]
    for raw in invalid:
        p=subprocess.run([str(NATIVE)],input=raw,text=True,capture_output=True,timeout=10)
        if p.returncode==0 or p.stdout.strip():
            raise AssertionError("malformed input not rejected atomically")
    return dict(status="PASS",distinct_synthetic_cases=len(fixtures),
                graph_cases=graph_count,anchor_cases=anchor_count,
                native_evaluations=2*len(fixtures),parallel_workers_requested=4,
                native_negative_controls=len(invalid),dispositions=counts,
                scope="RC13-DEV-02 fresh synthetic cases only; legacy RC12 holds unchanged")

if __name__=="__main__":
    import json
    print(json.dumps(run_gate(),indent=2))
