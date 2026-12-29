"""One command: all regression tests, native build, DEV-02 gate, benchmark and optional UI."""
import argparse,hashlib,json,os,platform,shutil,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)

def invoke(argv):
    print("+"," ".join(map(str,argv)),flush=True)
    subprocess.run(argv,check=True,timeout=180)

def main():
    if sys.version_info<(3,10): raise RuntimeError("Python 3.10+ required")
    start=time.monotonic()
    invoke([sys.executable,"-m","unittest","discover","-s","tests","-v"])
    cargo=shutil.which("cargo")
    rustc=shutil.which("rustc")
    if not cargo or not rustc:
        raise RuntimeError("Cargo/rustc not found. Install native Rust and restart VS Code. No Python fallback.")
    invoke([cargo,"--version"])
    rust_version=subprocess.check_output([rustc,"-vV"],text=True,timeout=10)
    print(rust_version,flush=True)
    if platform.system()=="Windows" and (platform.machine().upper()=="ARM64" or os.environ.get("PROCESSOR_ARCHITEW6432","").upper()=="ARM64") and "host: aarch64-pc-windows-msvc" not in rust_version:
        raise RuntimeError("Native Windows ARM64 MSVC Rust toolchain required on this host")
    invoke([cargo,"test","--offline","--locked"])
    invoke([cargo,"build","--release","--offline","--locked"])
    from rc13.verify import run_gate as regression_gate
    from rc13.gate02 import run_gate
    from rc13.benchmark import run_benchmark
    from rc13.native import NATIVE
    print("DEV-01 regression gate...",flush=True)
    regression=regression_gate()
    print(json.dumps(regression,indent=2),flush=True)
    print("DEV-02 native serial/parallel gate...",flush=True)
    new=run_gate()
    print(json.dumps(new,indent=2),flush=True)
    print("DEV-02 comparative benchmark...",flush=True)
    bench=run_benchmark()
    print(json.dumps(bench,indent=2),flush=True)
    invoke([sys.executable,"-m","rc13.batch_cli","fixtures/batch_example.json","--workers","4"])
    result=dict(status="PASS",release="RC13-DEV-02",dev01_regression=regression,dev02=new,
                benchmark=bench,platform=platform.platform(),machine=platform.machine(),
                python=platform.python_version(),rustc=rust_version.strip(),
                elapsed_seconds=round(time.monotonic()-start,3),
                native_sha256=hashlib.sha256(NATIVE.read_bytes()).hexdigest(),
                utc=datetime.now(timezone.utc).isoformat(),
                scope="Fresh synthetic RC13 workloads only; RC12 historical holds unchanged")
    path=ROOT/"evidence"
    path.mkdir(exist_ok=True)
    target=path/("RC13_DEV02_"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with target.open("x",encoding="utf-8") as f: json.dump(result,f,indent=2); f.write("\n")
    print("Evidence:",target,flush=True)
    print("RC13-DEV-02 PASS — DEV-01 regression complete; synthetic scope only.",flush=True)
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description="RC13-DEV-02 development acceptance")
    p.add_argument("--workbench",action="store_true",help="launch local browser workbench after PASS")
    args=p.parse_args()
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print("RC13 GATE NOT PASSED:",e,file=sys.stderr)
        sys.exit(1)
    if args.workbench:
        from rc13.workbench import serve
        try: serve()
        except Exception as e:
            print("WORKBENCH NOT STARTED; successful gate evidence preserved:",e,file=sys.stderr)
            sys.exit(2)
