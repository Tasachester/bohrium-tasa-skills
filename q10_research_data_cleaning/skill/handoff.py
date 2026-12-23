"""Inspect actual input. Reconcile verified artifacts with the specific case contract."""
import argparse,hashlib,json,os,sys,shutil,csv,sqlite3
from pathlib import Path
def need(x,msg):
    if not x: raise ValueError(msg)
def sha(p):
    h=hashlib.sha256()
    with Path(p).open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return h.hexdigest()
def read(p):
    def pairs(items):
        obj=dict(items);need(len(obj)==len(items),"duplicate JSON keys");return obj
    return json.loads(Path(p).read_text(encoding="utf-8-sig"),object_pairs_hook=pairs)
def dump(p,obj):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_name(p.name+".tmp");t.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")
    t.replace(p)
def inside(root,name,exists=True):
    root=Path(root).resolve();p=(root/name).resolve()
    need(p.is_relative_to(root) and p!=root and (not exists or p.is_file()),f"invalid or missing path {name}")
    return p
def _wheel_versions(names):
    """Fast path for simple wheel installs only. Read actual METADATA, not filenames."""
    from importlib.machinery import PathFinder
    if any(hasattr(f,"find_distributions") and f is not PathFinder for f in sys.meta_path):
        return None
    wanted={n.lower():n for n in names}
    found={}
    for entry in sys.path:
        if not isinstance(entry,str):return None
        base=Path(entry or ".")
        try:children=os.listdir(base)
        except FileNotFoundError:continue
        for item in children:
            filename=item.lower()
            if filename.endswith(".egg-info"):return None
            if not filename.endswith(".dist-info"):continue
            key=filename[:-10].split("-",1)[0]
            if key not in wanted:continue
            if key in found:return None
            with (base/item/"METADATA").open(encoding="utf8") as f:
                headers={}
                for line in f:
                    if line=="\n":break
                    field,sep,value=line.partition(": ")
                    if not sep or field in headers:return None
                    if field in ("Name","Version"):headers[field]=value.strip()
                    if len(headers)==2:break
            value=headers.get("Version","")
            if headers.get("Name","").lower()!=key or not value or not value.isascii() or len(value.split())!=1:
                return None
            found[key]=value
    return {n:found[n.lower()] for n in names if n.lower() in found}

def versions():
    import platform
    v={"python":platform.python_version(),"sqlite":sqlite3.sqlite_version}
    names=["numpy","pandas","matplotlib","scipy","openpyxl","Pillow","PyMuPDF","CairoSVG"]
    try:installed=_wheel_versions(names)
    except (OSError,ValueError):installed=None
    if installed is not None:return {**v,**installed}
    # Keep the standard loader for archives, legacy or ambiguous metadata, and custom finders.
    import importlib.metadata as md
    for n in names:
        try:v[n]=md.version(n)
        except md.PackageNotFoundError:pass
    return v
def dbopen(p):
    conn=sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True)
    conn.execute("PRAGMA query_only=ON");conn.execute("PRAGMA trusted_schema=OFF")
    return conn
def qi(s):return '"'+s.replace('"','""')+'"'
def schema(c):
    return {t:[list(r) for r in c.execute('PRAGMA table_info('+qi(t)+')')] for t, in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%'")}
def input_files(root):
    base=root.resolve()
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.resolve().is_relative_to(base):yield p
def input_hashes(root):
    return {p.relative_to(root).as_posix():sha(p) for p in input_files(root)}
def inspect(root):
    items=[]
    for p in input_files(root):
        rec=dict(path=p.relative_to(root).as_posix(),bytes=p.stat().st_size,sha256=sha(p))
        ext=p.suffix.lower()
        try:
            if ext in (".csv",".tsv",".txt"):
                with p.open(encoding="utf-8-sig") as f:rec["first_line"]=f.readline()[:600].strip()
            if ext in (".db",".sqlite",".sqlite3"):
                c=dbopen(p);rec["tables"]=schema(c);c.close()
            if ext==".json":
                obj=read(p);rec["keys"]=list(obj)[:40] if isinstance(obj,dict) else type(obj).__name__
            if ext in (".jpg",".jpeg",".png",".tif",".webp"):
                from PIL import Image
                with Image.open(p) as im:rec["size"]=im.size
        except Exception as exc:rec["inspection_error"]=str(exc)
        items.append(rec)
    return items
def pointer(value,path):
    if path=="":return value
    need(path.startswith("/"),"expected a JSON Pointer")
    for k in path[1:].split("/"):
        k=k.replace("~1","/").replace("~0","~")
        value=value[int(k)] if isinstance(value,list) else value[k]
    return value
def bind(x,root,files):
    if isinstance(x,list):return [bind(v,root,files) for v in x]
    if isinstance(x,dict):return {k:bind(v,root,files) for k,v in x.items()}
    if isinstance(x,str) and x.startswith("@json:"):
        name,_,path=x[6:].partition("#")
        return pointer(read(inside(root,name)),path)
    if isinstance(x,str) and x.startswith("@csv:"):
        name=x[5:];need(name in files,"not selected "+name)
        with inside(root,name).open(encoding="utf-8-sig",newline="") as f:
            r=csv.DictReader(f,strict=True)
            need(r.fieldnames and len(set(r.fieldnames))==len(r.fieldnames),"invalid CSV header")
            rows=list(r)
            need(all(None not in row and None not in row.values() for row in rows),"ragged CSV")
            return rows
    if isinstance(x,str) and x.startswith("@file:"):
        name=x[6:];need(name in files,"not selected "+name);return name
    return x
from output_rules import check_result

def finish(case,src,dest,plan,root=None,*,required_runs=()):
    files=list(plan["files"])
    import r10C
    import context10
    # Each manifest triggers a full replay, including runs with no bound output field.
    # Group all references in one reconciliation so repeated paths share that replay.
    refs=[*files,*context10.pointers(plan["result"])]
    runs=plan.get("runs",[])
    for subtree in dict.fromkeys([*required_runs,*runs]):
        run=inside(src,subtree,False)
        need(run.is_dir() and run!=src.resolve() and not Path(subtree).is_absolute(),"invalid run directory")
        marker=(Path(subtree)/"hashes.json").as_posix()
        need(inside(src,marker)==run/"hashes.json","invalid run manifest")
        refs.append(marker)
    r10C.reconcile(src,dict.fromkeys(refs),root)
    for subtree in runs:
        files.extend((Path(subtree)/x).as_posix() for x in [*read(src/subtree/"hashes.json"),"hashes.json"])
    need(all(Path(k).as_posix()==k and ".." not in Path(k).parts for k in files),"canonical relative paths only")
    need(len(files)==len(set(files)) and "result.json" not in files,"duplicate or reserved path")
    need(all(not Path(k).is_absolute() and Path(k).as_posix()==k and ".." not in Path(k).parts for k in files),"use normalized relative paths")
    doc=bind(plan["result"],src,files)
    need(isinstance(doc,dict),"result must be an object")
    need(doc.get("case_id",case["case_id"])==case["case_id"],"stale case_id")
    doc["case_id"]=case["case_id"]
    review=check_result(doc,case.get("output_contract",{}),files)
    for item in review:print("Manual review:",item)
    need(not dest.exists() or not list(dest.iterdir()),"choose empty destination to avoid mixing revisions")
    hashes={}
    for name in files:
        srcfile=inside(src,name);inside(dest,name,False)
        need(not Path(name).is_absolute() and srcfile.stat().st_size>0,"empty or absolute artifact "+name)
        if srcfile.suffix.lower()==".json":read(srcfile)
        hashes[name]=sha(srcfile)
    dest.mkdir(parents=True,exist_ok=True)
    for k,h in hashes.items():
        t=inside(dest,k,False);t.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src/k,t);need(sha(t)==h,"changed during copy")
    dump(dest/"result.json",doc)
    need(read(dest/"result.json")==doc,"failed round trip")
    print("Delivered",case["case_id"],list(doc),len(hashes),"artifacts")
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("mode",choices=["scan","finish"]);a.add_argument("plan",nargs="?")
    a.add_argument("--root",type=Path,default=Path("/input"));a.add_argument("--work",type=Path,default=Path("/app/work"))
    a.add_argument("--out",type=Path,default=Path("/app/output"));args=a.parse_args()
    case=read(args.root/"case.json")
    if args.mode=="scan":
        ls=inspect(args.root);dump(args.work/"inventory.json",dict(files=ls,versions=versions()))
        print(case["case_id"],case.get("output_contract"),[x["path"] for x in ls][:60])
    else:finish(case,args.work,args.out,read(args.plan),args.root)
