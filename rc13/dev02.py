"""DEV-02 Python orchestration and independent exact synthetic oracle."""
from itertools import combinations
from pathlib import Path
import json
import subprocess
from .reference import validate, graph_reference, brute_force
from .native import NATIVE

MAX_JOBS = 512
MAX_WORKERS = 8
MAX_BATCH_NODES = 2_000_000
MAX_INPUT = 524_288

def normalize(job):
    if not isinstance(job, dict):
        raise ValueError("job must be an object")
    kind=job.get("kind")
    if kind not in ("graph","anchor"):
        raise ValueError("kind must be graph or anchor")
    n=job.get("n")
    k=job.get("k")
    budget=job.get("budget",100_000)
    edges=validate(n,job.get("edges",[]),k,budget)
    out=dict(kind=kind,n=n,k=k,budget=budget,edges=edges)
    if kind=="anchor":
        anchors=job.get("anchors")
        if n<4 or k>n-4 or not isinstance(anchors,(list,tuple)) or len(anchors)!=4:
            raise ValueError("fixed-anchor search requires four anchors and k<=n-4")
        if any(type(v) is not int or not 0<=v<n for v in anchors) or len(set(anchors))!=4:
            raise ValueError("invalid anchor vertices")
        out["anchors"]=sorted(anchors)
    return out

def mask(vs):
    return sum(1<<v for v in vs)

def vertices(m,n):
    return [i for i in range(n) if m & (1<<i)]

def make_request(jobs,workers=1):
    if type(workers) is not int or not 1<=workers<=MAX_WORKERS:
        raise ValueError("workers must be 1..8")
    if not isinstance(jobs,(list,tuple)) or not 1<=len(jobs)<=MAX_JOBS:
        raise ValueError("batch size must be 1..512")
    jobs=[normalize(j) for j in jobs]
    if sum(j["budget"] for j in jobs)>MAX_BATCH_NODES:
        raise ValueError("aggregate node budget exceeded")
    lines=[f"RC13_BATCH_V2 {len(jobs)} {workers}"]
    for j in jobs:
        tokens=["G" if j["kind"]=="graph" else "A",j["n"],j["k"],j["budget"]]
        if j["kind"]=="anchor":
            tokens.append(mask(j["anchors"]))
        tokens.append(len(j["edges"]))
        tokens.extend(v for e in j["edges"] for v in e)
        lines.append(" ".join(map(str,tokens)))
    request="\n".join(lines)+"\n"
    if len(request.encode("ascii"))>MAX_INPUT:
        raise ValueError("batch input too large")
    return jobs,request

def run_batch(jobs,workers=1):
    jobs,request=make_request(jobs,workers)
    if not NATIVE.is_file():
        raise RuntimeError("Rust executable missing. Run python start.py first.")
    proc=subprocess.run([str(NATIVE)],input=request,text=True,capture_output=True,timeout=90,check=False)
    if proc.returncode:
        raise RuntimeError(f"Rust batch exited {proc.returncode}: {proc.stderr.strip()}")
    ans=json.loads(proc.stdout)
    if ans.get("schema")!="rc13.batch.v2" or ans.get("backend")!="rust":
        raise RuntimeError("Unexpected native batch protocol")
    results=ans.get("results")
    used=ans.get("workers_used")
    chunk=(len(jobs)+workers-1)//workers
    expected=(len(jobs)+chunk-1)//chunk
    if ans.get("count")!=len(jobs) or not isinstance(results,list) or len(results)!=len(jobs) or type(used) is not int or used!=expected:
        raise RuntimeError("Native batch envelope mismatch")
    if any(not isinstance(r,dict) or r.get("kind")!=j["kind"] or r.get("n")!=j["n"] for j,r in zip(jobs,results)):
        raise RuntimeError("Native batch ordering or job identity mismatch")
    return ans

def anchor_oracle(job,graph=None):
    """Independent direct adjacency/set reconstruction, exhaustive outside subsets.
    No call to original RC12 or native certificate implementation."""
    j=normalize(job)
    if j["kind"]!="anchor":
        raise ValueError("anchor job required")
    n=j["n"]
    a=set(j["anchors"])
    outside=set(range(n))-a
    g=graph if graph is not None else graph_reference(n,j["edges"],j["k"],j["budget"])
    base=dict(n=n,anchors=mask(a),outside_size=j["k"],deletion_budget=len(outside)-j["k"])
    if not g["k4_free"]:
        return dict(base,status="NOT_APPLICABLE",projected=[],forced=0,internal=False,residual=[],witness=None)
    neighbors=[set() for _ in range(n)]
    for u,v in j["edges"]:
        neighbors[u].add(v)
        neighbors[v].add(u)
    # Direct local-neighbor characterization of maximal 2/3 cliques
    projected=set()
    for v in a:
        for u in neighbors[v]:
            if not neighbors[v]&neighbors[u]:
                projected.add(mask({v,u}-a))
        for u,w in combinations(sorted(neighbors[v]),2):
            if w in neighbors[u]:
                projected.add(mask({v,u,w}-a))
    forced=0
    for p in projected:
        if p.bit_count()==1: forced |= p
    residual=sorted(p for p in projected if p.bit_count()==2 and not p & forced)
    witness=None
    for choice in combinations(sorted(outside),j["k"]):
        w=mask(choice)
        if all(w & p != p for p in projected):
            witness=w
            break
    return dict(base,status="FOUND" if witness is not None else "EXHAUSTED",
                projected=sorted(projected),forced=forced,internal=0 in projected,
                residual=residual,witness=witness)

def oracle(job):
    j=normalize(job)
    g=graph_reference(j["n"],j["edges"],j["k"],j["budget"])
    if j["kind"]=="anchor":
        return anchor_oracle(j,g)
    w=brute_force(j["n"],g["maximal_23"],j["k"]) if g["k4_free"] else None
    return dict(g,status="NOT_APPLICABLE" if not g["k4_free"] else "FOUND" if w is not None else "EXHAUSTED",witness=w)

def verify_result(job,actual,expected=None,require_complete=False):
    """Check certificate validity, result semantics and budget; HOLD never equals exhaustion."""
    j=normalize(job)
    expected=expected if expected is not None else oracle(j)
    if actual.get("kind")!=j["kind"] or actual.get("n")!=j["n"]:
        raise AssertionError("job identity mismatch")
    status=actual.get("status")
    w=actual.get("witness")
    nodes=actual.get("nodes")
    if type(nodes) is not int or not 0<=nodes<=j["budget"]:
        raise AssertionError("node budget violation")
    if j["kind"]=="graph":
        for key in ("n","degrees","triangle_counts","triangles","support","k4_free","maximal_23"):
            if actual.get(key)!=expected[key]:
                raise AssertionError(f"graph mismatch: {key}")
        forbidden=expected["maximal_23"]
        allowed=(1<<j["n"])-1
        cert=False
    else:
        for key in ("anchors","outside_size","deletion_budget","forced","internal"):
            if actual.get(key)!=expected[key]:
                raise AssertionError(f"anchor mismatch: {key}")
        matching=actual.get("matching")
        if not isinstance(matching,list):
            raise AssertionError("missing certificate matching")
        used=expected["forced"]
        for p in matching:
            if type(p) is not int or p not in expected["residual"] or p & used:
                raise AssertionError("invalid disjoint matching certificate")
            used |= p
        lower=expected["forced"].bit_count()+len(matching)
        if actual.get("lower_bound")!=lower:
            raise AssertionError("incorrect certificate lower bound")
        cert=expected["internal"] or lower>expected["deletion_budget"]
        method=actual.get("method")
        method_expected="not_applicable" if expected["status"]=="NOT_APPLICABLE" else "certificate" if cert else "search"
        if method!=method_expected:
            raise AssertionError("certificate disposition mismatch")
        if cert and (status!="EXHAUSTED" or nodes!=0):
            raise AssertionError("certified exhaustion not honored")
        forbidden=expected["projected"]
        allowed=((1<<j["n"])-1) & ~expected["anchors"]
    if expected["status"]=="NOT_APPLICABLE":
        if (status,w,nodes)!=("NOT_APPLICABLE",None,0):
            raise AssertionError("K4 scope not enforced")
        return
    if j["budget"]==0 and not cert and (status,w,nodes)!=("HOLD_BUDGET",None,0):
        raise AssertionError("zero budget should hold")
    if status=="FOUND":
        if expected["status"]!="FOUND" or type(w) is not int or w<0 or w & ~allowed or w.bit_count()!=j["k"] or any(w&p==p for p in forbidden):
            raise AssertionError("invalid witness")
    elif status=="EXHAUSTED":
        if w is not None or expected["status"]!="EXHAUSTED":
            raise AssertionError("false exhaustion")
    elif status=="HOLD_BUDGET":
        if w is not None or nodes!=j["budget"] or require_complete:
            raise AssertionError("invalid or unexpected HOLD")
    else:
        raise AssertionError("unknown status")
