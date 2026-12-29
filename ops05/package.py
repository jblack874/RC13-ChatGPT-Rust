"""Build a deterministic, self-contained PR 4 distribution from Git objects."""
from pathlib import Path
import argparse
import hashlib
import io
import json
import subprocess
import zipfile

HEAD = "143886eb35cd6bae13387ac125a0bd67992f927a"
TREE = "0ec0aea951868d7d4a0460fbb40e9a5a1785a92d"
HERE = Path(__file__).resolve().parent
NAME = "RC13_DEV05_PR4_143886eb_1H.zip"

def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args]).decode().strip()

def build(repo, out):
    if git(repo, "rev-parse", HEAD+"^{tree}") != TREE:
        raise ValueError("wrong tree")
    data = subprocess.check_output(["git", "-C", str(repo), "-c", "core.autocrlf=false", "archive", "--format=zip", HEAD])
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        files = {p:z.read(p) for p in z.namelist() if not p.endswith("/")}
    return package(files, out)

def package(files, out):
    if len(files) != 57:
        raise ValueError("expected 57 tracked files")
    # Reconstruct the Git tree including directory order and all file modes.
    def obj(kind, value):
        return hashlib.sha1(kind + b' ' + str(len(value)).encode() + b'\0' + value).digest()
    def tree(d):
        items = []
        for key, value in d.items():
            directory = isinstance(value, dict)
            entry = (b'40000 ' if directory else b'100644 ') + key.encode() + b'\0'
            items.append((key + ('/' if directory else ''), entry + (tree(value) if directory else obj(b'blob', value))))
        return obj(b'tree', b''.join(entry for _,entry in sorted(items)))
    root = {}
    for path,data in files.items():
        parts = path.split('/')
        sub = root
        for name in parts[:-1]:
            sub = sub.setdefault(name,{})
        sub[parts[-1]] = data
    if tree(root).hex() != TREE:
        raise ValueError("source does not match the pinned Git tree")
    contents = {"PR4/"+k:v for k,v in files.items()}
    for p in ("run_hour.py", "review.py", "RUN.md"):
        contents[p] = (HERE/p).read_bytes().replace(b'\r\n',b'\n')
    manifest = dict(commit=HEAD, tree=TREE, repository="jblack874/RC13-ChatGPT-Rust", pr=4,
                    files={k:hashlib.sha256(v).hexdigest() for k,v in contents.items()})
    contents["PIN.json"] = json.dumps(manifest,sort_keys=True,indent=2).encode()
    path = out/NAME
    # Stored members give reproducible bytes even across different zlib versions.
    with zipfile.ZipFile(path,"w") as z:
        for k,v in sorted(contents.items()):
            i = zipfile.ZipInfo(k, (2026,12,29,0,0,0))
            i.create_system = 3
            i.external_attr = 0o100644 << 16
            z.writestr(i,v)
    with zipfile.ZipFile(path) as z:
        if z.testzip() or any(z.read(k)!=v for k,v in contents.items()):
            raise ValueError("ZIP readback")
    print(path.name, path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest())
    return path

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path.cwd())
    build(HERE.parent, parser.parse_args().out)
