"""RC13 DEV-03. Only synthetic workloads. No installs or network access."""
import argparse, ctypes as c, hashlib, json, os, platform, statistics, subprocess as sp
import sys, threading, time, traceback, zipfile
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic as clock

ROOT=Path(__file__).resolve().parent
E=ROOT/'evidence'
def stamp(): return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,obj):
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,indent=2),encoding='utf8')
    os.replace(tmp,p)
def append(p,obj):
    with p.open('a',encoding='utf8') as f: print(json.dumps(obj),file=f)
def sample():
    if os.name=='nt':
        k=c.windll.kernel32
        t=[c.c_ulonglong() for _ in range(3)]
        buf=(c.c_ulonglong*8)()
        buf[0]=64
        if not k.GetSystemTimes(*(c.byref(x) for x in t)) or not k.GlobalMemoryStatusEx(c.byref(buf)):
            raise OSError('Windows counters unavailable')
        return t[1].value+t[2].value,t[0].value,buf[2]//1048576
    cpu=list(map(int,Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
    mem=Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0]
    return sum(cpu),cpu[3]+cpu[4],int(mem)//1024

def measure(stop,folder,stats):
    last=None
    while not stop.is_set():
        try:
            total,idle,ram=sample()
            if last and total>last[0]:
                util=round(100*(1-(idle-last[1])/(total-last[0])),2)
                stats.append((util,ram))
                append(folder/'host.jsonl',dict(utc=stamp(),cpu_pct=util,available_MiB=ram))
            last=total,idle
        except Exception as e:
            append(folder/'warnings.jsonl',dict(error=str(e)))
            return
        stop.wait(1)

def gate(folder,rows,name,fn,ready=True):
    start=clock()
    r=dict(index=len(rows)+1,gate=name,utc=stamp(),status='BLOCKED')
    print(f"[{r['index']:02}] {name}",flush=True)
    if ready:
        try:
            r['result']=fn()
            r['status']='PASS'
        except Exception:
            r.update(status='FAIL',error=traceback.format_exc())
            print(r['error'][-700:])
    r['seconds']=round(clock()-start,3)
    rows.append(r)
    append(folder/'gates.jsonl',r)
    print(name,r['status'],r['seconds'],'s',flush=True)
    return r['status']=='PASS'

def run(seconds,workers,resume):
    os.chdir(ROOT)
    os.environ['CARGO_TARGET_DIR']=str(ROOT/'target')
    d=E/('DEV03_'+stamp())
    d.mkdir(parents=True)
    print('Evidence',d)
    start=clock()
    rows=[]; stats=[]; state=E/'resume03.json'
    stop=threading.Event()
    monitor=threading.Thread(target=measure,args=(stop,d,stats),daemon=True)
    monitor.start()
    exe='.exe' if os.name=='nt' else ''
    rust=ROOT/'target'/'release'/('sweep'+exe)
    kernel=rust.with_name('rc13-kernel'+exe)
    def check(name,fn,ready=True): return gate(d,rows,name,fn,ready)
    def command(*args):
        with (d/'commands.log').open('a') as log:
            print('+',*args,file=log,flush=True)
            sp.run(args,stdout=log,stderr=sp.STDOUT,check=True,timeout=180)
    def tools():
        v=sp.check_output(['rustc','-vV'],timeout=10,text=True)
        if os.name=='nt' and 'ARM64' in (platform.machine()+os.getenv('PROCESSOR_ARCHITEW6432','')).upper() and 'host: aarch64-pc-windows-msvc' not in v:
            raise RuntimeError('Need ARM64 MSVC')
        return v
    def build():
        command('cargo','build','--release','--offline','--locked','--bins')
        return dict(kernel=sha(kernel),sweep=sha(rust))
    def legacy():
        from rc13.verify import run_gate
        return run_gate()
    def batch():
        from rc13.gate02 import run_gate
        return run_gate()
    def bench():
        from rc13.benchmark import run_benchmark
        return run_benchmark()
    def larger():
        from rc13.gate02 import job
        from rc13.dev02 import oracle,run_batch,verify_result
        jobs=[]
        for n in range(16,21):
            for i in range(8):
                edges=[(a,b) for a in range(4) for b in range(4,n) if (a*7+b+i)%5==0 and b!=n-1]
                jobs.append(job('anchor',n,edges,i+1))
        a=run_batch(jobs,1)['results']
        if len(a)!=40 or a!=run_batch(jobs,min(workers,8))['results']: raise ValueError('batch drift')
        for j,r in zip(jobs,a): verify_result(j,r,oracle(j),require_complete=True)
        save(d/'anchors.json',dict(jobs=jobs,results=a))
        return len(a)
    def chunk(seed,count,w):
        t=clock()
        result=sp.check_output([str(rust),str(seed),str(count),str(w)],text=True,timeout=60,stderr=sp.STDOUT)
        x,y,z,nodes=map(int,result.split())
        if (x,y,z)!=(seed,count,w) or nodes<count: raise ValueError(result)
        return dict(seed=x,count=y,workers=z,nodes=nodes,seconds=clock()-t)
    def tune():
        times={}; baseline=None
        for w in sorted({1,min(4,workers),workers}):
            runs=[chunk(0,512,w) for _ in range(3)]
            for r in runs:
                append(d/'calibration.jsonl',r)
                if baseline is None: baseline=r['nodes']
                if r['nodes']!=baseline: raise ValueError('node drift')
            times[w]=statistics.median(r['seconds'] for r in runs)
        print('Median seconds for 512 jobs',times)
        return dict(medians=times,best=min(times,key=times.get))
    def sweep():
        key=[sha(rust),sha(Path(__file__)),seconds,workers]
        seed=0; spent=0
        if resume and state.exists():
            old=json.loads(state.read_text())
            if old['key']==key:
                seed,spent=old['next'],old['spent']
                save(d/'resumed_from.json',old)
                print('Resuming at seed',seed)
        limit=max(1,seconds-spent-(clock()-start))
        begin=last=clock()
        first=seed; count=512; w=workers; changes=0
        while seed==first or clock()-begin<limit:
            if stats:
                ram=stats[-1][1]
                new=max(1,workers//2) if ram<768 else workers if ram>1152 else w
                if w!=new:
                    w=new; changes+=1
                    print('Memory adjustment, workers',w)
            r=chunk(seed,count,w)
            append(d/'sweep.jsonl',r)
            seed+=count
            elapsed=clock()-begin
            if clock()-last>=5 or elapsed>=limit:
                save(state,dict(key=key,next=seed,spent=spent+elapsed,run=d.name))
                print(f'RUNNING | {elapsed:.0f}/{limit:.0f}s sweep | next seed {seed:,} | {w} workers | host CPU %, free MiB {stats[-1] if stats else "pending"}',flush=True)
                last=clock()
            count=max(128,min(16384,int(count*min(2,0.7/max(.001,r['seconds'])))))
        return dict(first=first,next=seed,cases=seed-first,worker_changes=changes)
    def audit():
        if not stats: raise ValueError('No telemetry samples')
        return dict(samples=len(stats),mean_host_cpu=statistics.mean(x for x,_ in stats),
                    peak_host_cpu=max(x for x,_ in stats),min_available_MiB=min(y for _,y in stats))
    interrupted=False
    try:
        check('Toolchain',tools)
        check('Python tests',lambda:command(sys.executable,'-m','unittest','discover','-s','tests','-v'))
        check('Rust tests',lambda:command('cargo','test','--locked','--offline'))
        ok=check('Release build',build)
        for name,fn in [('DEV01',legacy),('DEV02',batch),('Large anchors',larger),('Benchmark',bench),('Calibration',tune),('Native sweep',sweep)]:
            check(name,fn,ok)
    except KeyboardInterrupt:
        interrupted=True
    finally:
        if not stats and not interrupted: time.sleep(1.1)
        stop.set()
        monitor.join(2)
    check('Telemetry',audit)
    status='INTERRUPTED' if interrupted else 'PASS' if all(r['status']=='PASS' for r in rows) else 'HOLD'
    report=dict(release='DEV03',status=status,scope='Synthetic only',host=platform.platform(),
                python=sys.version,workers=workers,target_seconds=seconds,elapsed=clock()-start,gates=rows)
    save(d/'report.json',report)
    (d/'postmortem.md').write_text('# DEV03 '+status+'\n\n'+
        '\n'.join(f"- {r['index']} {r['gate']} {r['status']} ({r['seconds']} s)" for r in rows)+
        '\n\nSee report.json for metrics and exceptions, commands.log for compiler and unit tests. Host counters include other apps.\n')
    save(d/'sha256.json',{p.name:sha(p) for p in d.iterdir()})
    out=E/(d.name+'_audit.zip')
    with zipfile.ZipFile(out,'x',zipfile.ZIP_DEFLATED) as z:
        for p in d.iterdir(): z.write(p,p.name)
    with zipfile.ZipFile(out) as z:
        if z.testzip(): raise IOError('audit ZIP failed')
    if status=='PASS': state.unlink(missing_ok=True)
    print('Audit:',out)
    print('DEV03', 'INTERRUPTED' if interrupted else 'COMPLETE',status)
    return 0 if status=='PASS' else 2

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--seconds',type=int,default=600)
    p.add_argument('--workers',default='auto')
    p.add_argument('--resume',action='store_true')
    a=p.parse_args()
    cores=(getattr(os,'process_cpu_count',os.cpu_count)() or 1)
    w=min(64,cores) if a.workers=='auto' else int(a.workers)
    if not 1<=w<=64 or not 1<=a.seconds<=3600: p.error('workers 1..64, seconds 1..3600')
    sys.exit(run(a.seconds,w,a.resume))
