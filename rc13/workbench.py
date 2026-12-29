"""Local-only RC13 research workbench. Standard library; requires native Rust."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import time
import webbrowser
from .dev02 import normalize,run_batch,verify_result,vertices,oracle
from .native import NATIVE

ROOT=Path(__file__).resolve().parents[1]
HTML=Path(__file__).with_name("static")/"workbench.html"

def evaluate(payload):
    job=normalize(payload)
    start=time.perf_counter()
    native=run_batch([job],workers=1)["results"][0]
    native_ms=(time.perf_counter()-start)*1000
    reference=oracle(job)
    verify_result(job,native,reference)
    return {"native":native,"verified":True,"native_ms":native_ms,
            "witness_vertices":vertices(native["witness"],job["n"]) if native["witness"] is not None else None,
            "scope":"Fresh RC13 synthetic graph only"}

def batch(payload):
    if not isinstance(payload,list) or not 1<=len(payload)<=32:
        raise ValueError("Use 1 to 32 jobs")
    jobs=[normalize(j) for j in payload]
    ans=run_batch(jobs, min(4,len(jobs)))
    for j,r in zip(jobs,ans["results"],strict=True):
        verify_result(j,r,oracle(j))
    return dict(batch=ans,checked=len(jobs))

class Handler(BaseHTTPRequestHandler):
    def send_json(self,code,data):
        self.respond(code,json.dumps(data).encode("utf-8"),"application/json; charset=utf-8")
    def respond(self,code,body,ctype):
        self.send_response(code)
        self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)
    def valid_host(self):
        return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}")
    def do_GET(self):
        if not self.valid_host():
            self.send_json(403,{"error":"Local host required"});return
        if self.path=="/":
            self.respond(200,HTML.read_bytes(),"text/html; charset=utf-8")
        else:
            self.send_json(404,{"error":"Not found"})
    def do_POST(self):
        if not self.valid_host():
            self.send_json(403,{"error":"Local host required"});return
        if self.path not in ("/api/run","/api/batch"):
            self.send_json(404,{"error":"Not found"});return
        origin=self.headers.get("Origin")
        if origin not in (None,f"http://127.0.0.1:{self.server.server_port}",f"http://localhost:{self.server.server_port}"):
            self.send_json(403,{"error":"Cross-origin requests rejected"});return
        try:
            if self.headers.get_content_type()!="application/json":
                raise ValueError("Expected JSON")
            size=int(self.headers.get("Content-Length","0"))
            if not 1<=size<=8192: raise ValueError("Input length outside limits")
            payload=json.loads(self.rfile.read(size))
            result=(batch if self.path=="/api/batch" else evaluate)(payload)
            from datetime import datetime,timezone
            folder=ROOT/"evidence"
            folder.mkdir(exist_ok=True)
            with (folder/"history.jsonl").open("a",encoding="utf8") as f:
                print(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),request=payload,result=result)),file=f)
            self.send_json(200,result)
        except (ValueError,TypeError,KeyError,json.JSONDecodeError) as e:
            self.send_json(400,{"error":str(e)})
        except Exception as e:
            self.send_json(503,{"error":str(e),"status":"NOT_VERIFIED"})

def serve(port=8765,open_browser=True):
    if not NATIVE.is_file():
        raise RuntimeError("Native kernel missing. Run python start.py first.")
    with HTTPServer(("127.0.0.1",port),Handler) as server:
        url=f"http://127.0.0.1:{server.server_port}/"
        print(f"RC13 workbench: {url} (Ctrl+C to stop)",flush=True)
        if open_browser:
            webbrowser.open(url)
        try: server.serve_forever()
        except KeyboardInterrupt: print("\nWorkbench stopped.")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--no-browser",action="store_true")
    a=p.parse_args()
    serve(a.port,not a.no_browser)
