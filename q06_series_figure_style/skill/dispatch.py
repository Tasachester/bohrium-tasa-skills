"""Bind a verified series to explicit contract locations; replay against delivered bytes."""
import argparse
import copy
import json
import re
import tempfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from handoff import need, read, dump, inside, sha, finish
from series import verify

def locate(doc, pointer):
    need(isinstance(pointer,str) and pointer.startswith("/") and not re.search("~(?![01])",pointer),
         "invalid JSON pointer")
    keys=[k.replace("~1","/").replace("~0","~") for k in pointer[1:].split("/")]
    for k in keys[:-1]:
        if isinstance(doc,list):
            need(re.fullmatch("0|[1-9][0-9]*",k),"invalid index")
            doc=doc[int(k)]
        else:
            need(isinstance(doc,dict) and k in doc,"missing container "+k)
            doc=doc[k]
    return doc,keys[-1]

def bind_output(plan,case,folder):
    doc=copy.deepcopy(plan["result"])
    need(isinstance(doc,dict),"result should be an object")
    filled=set()
    def put(container,k,v):
        need(isinstance(container,dict) and isinstance(k,str) and k and (id(container),k) not in filled,
             "ambiguous binding")
        filled.add((id(container),k))
        need(container.get(k) in (None,"",v),"conflicting field "+k)
        container[k]=v
    put(doc,"case_id",case["case_id"])
    mapped=read(folder/"mapping.json")
    need(set(plan["panels"])=={m["id"] for m in mapped},"missing or extra panel")
    src={}
    seen={"result.json"}
    def name(path,ext):
        q=PurePosixPath(path)
        need(q.as_posix()==path and not q.is_absolute() and not PureWindowsPath(path).drive and
             ".." not in q.parts and not any(z.endswith((" ", ".")) or PureWindowsPath(z).is_reserved()
             for z in q.parts) and not re.search(r'[\\:*?"<>|\x00-\x1f]',path) and q.suffix.lower()=="."+ext,
             "invalid destination "+path)
        need(path.casefold() not in seen,"duplicate destination "+path)
        seen.add(path.casefold())
        return path
    for row in mapped:
        key=row["id"]
        spec=plan["panels"][key]
        container,last=locate(doc,spec["at"]+"/_")
        put(container,spec.get("id_key","id"),key)
        for ext in ("svg","png"):
            path=name(spec[ext],ext)
            src[path]=inside(folder,row[ext])
            row[ext]=path
            put(container,spec.get(ext+"_key",ext),path)
    for key in ("style","mapping"):
        spec=plan[key]
        path=name(spec["path"],"json")
        put(*locate(doc,spec["at"]),path)
        if key=="style":src[path]=inside(folder,"style.json")
        else:src[path]=mapped
    return doc,src

def bundle(args):
    import shutil
    case=read(args.case)
    cfg=read(args.plan)
    work=args.plan.resolve().parent
    folder=inside(work,cfg["series_dir"],False)
    brief=read(inside(work,cfg["brief"])) if cfg.get("brief") else None
    dest=args.out.resolve()
    need(not (args.out.is_symlink() or dest.is_relative_to(folder) or folder.is_relative_to(dest)),
         "keep the reviewed series separate")
    verified=verify(folder,case,brief)
    need(verified.get("case_id")==case["case_id"],"case mismatch")
    doc,files=bind_output(cfg,case,folder)
    with tempfile.TemporaryDirectory(dir=work) as temp:
        stage=Path(temp)/"in"
        check=Path(temp)/"out"
        for target,orig in files.items():
            dst=inside(stage,target,False)
            dst.parent.mkdir(parents=True,exist_ok=True)
            if isinstance(orig,Path):
                shutil.copyfile(orig,dst)
                need(sha(dst)==sha(orig),"copy mismatch")
            else:dump(dst,orig)
        finish(case,stage,check,{"files":list(files),"result":doc})
        need(read(check/"result.json")==doc,"unexpected result substitution")
        hashes={p.relative_to(check).as_posix():sha(p) for p in check.rglob("*") if p.is_file()}
        if not args.verify:
            need(not dest.exists(),"choose a new destination")
            # A missing destination cannot have an existing nested file.
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copytree(check,dest)
        need(dest.is_dir(),"delivery missing")
        actual={}
        for p in dest.rglob("*"):
            need(not p.is_symlink() and p.resolve().is_relative_to(dest),"nonlocal artifact")
            if p.is_file():actual[p.relative_to(dest).as_posix()]=sha(p)
        need(actual==hashes,"delivered files or pair bindings differ from reviewed originals")
        print(json.dumps({"plan_sha256":sha(args.plan),"files":hashes},ensure_ascii=False))

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("plan",type=Path)
    cli.add_argument("--case",type=Path,required=True)
    cli.add_argument("--out",type=Path,required=True)
    cli.add_argument("--verify",action="store_true")
    bundle(cli.parse_args())
