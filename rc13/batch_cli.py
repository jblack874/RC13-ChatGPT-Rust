"""Run a JSON list of jobs through the native batch interface and independently verify."""
import argparse,json
from pathlib import Path
from .dev02 import run_batch,verify_result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("input",type=Path)
    p.add_argument("--workers",type=int,default=4)
    a=p.parse_args()
    if a.input.stat().st_size>524288: p.error("input too large")
    jobs=json.loads(a.input.read_text(encoding="utf-8"))
    r=run_batch(jobs,a.workers)
    for j,result in zip(jobs,r["results"]): verify_result(j,result)
    r["independent_consistency_check"]="PASS"
    print(json.dumps(r,indent=2))
if __name__=="__main__": main()
