"""Inspect actual input. Reconcile verified artifacts with the specific case contract."""
import argparse,hashlib,json,os,sys,shutil,csv,sqlite3,platform,importlib.metadata as md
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
def versions():
    v={"python":platform.python_version(),"sqlite":sqlite3.sqlite_version}
    for n in ["numpy","pandas","matplotlib","scipy","openpyxl","Pillow","PyMuPDF","CairoSVG"]:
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
def inspect(root):
    items=[]
    for p in sorted(root.rglob("*")):
        if not p.is_file() or not p.resolve().is_relative_to(root.resolve()):continue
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
    if isinstance(x,str) and x.startswith("@file:"):
        name=x[6:];need(name in files,"not selected "+name);return name
    return x
def validate(v,c,p="$"):
    if isinstance(c,list):
        for f in c:
            k=f if isinstance(f,str) else f.get("name",f.get("field")) if isinstance(f,dict) else None
            if k:need(k in v,p+" missing "+k)
        return
    if not isinstance(c,dict):return
    if "enum" in c:need(v in c["enum"],p+" enum mismatch")
    if "const" in c:need(v==c["const"],p+" const mismatch")
    types={"number":(float,int),"integer":(int,),"string":(str,),"boolean":(bool,),"object":(dict,),"array":(list,),"null":(type(None),)}
    typ=c.get("type")
    if isinstance(typ,str) and typ in types:need(type(v) in types[typ],p+" must be "+typ)
    if isinstance(v,list):
        need(c.get("minItems",0)<=len(v)<=c.get("maxItems",10**10),p+" length")
        for i,r in enumerate(v):validate(r,c.get("items",{}),p+f"[{i}]")
    if isinstance(v,dict):
        props=c.get("properties",{})
        req=c.get("required",c.get("required_fields",c.get("fields",[])))
        if isinstance(req,dict):req=list(req)
        if isinstance(req,list):validate(v,req,p)
        for k,a in v.items():
            if k in props:validate(a,props[k],p+"."+k)
            elif c.get("additionalProperties") is False:raise ValueError("unrecognized field "+k)
def finish(case,src,dest,plan):
    files=plan["files"];need(len(files)==len(set(files)) and "result.json" not in files,"duplicate or reserved path")
    doc=bind(plan["result"],src,files);doc["case_id"]=case["case_id"]
    c=case.get("output_contract",{})
    if isinstance(c,dict) and "case_id" in c:validate(doc,list(c))
    validate(doc,c)
    if isinstance(c,dict) and "result_schema" in c:validate(doc,c["result_schema"])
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
    else:finish(case,args.work,args.out,read(args.plan))
