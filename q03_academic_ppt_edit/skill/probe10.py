"""Reproducible negative controls. Uses only synthetic inputs and temporary files."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import deck,evidence,example,versions,media

def run():
    report=[]
    with TemporaryDirectory() as t:
        base=Path(t).resolve()/"sample"
        example.sample(base)
        root=base/"input"
        work=base/"work"
        work.mkdir()
        out=base/"out"
        out.mkdir()
        clean=deck.load(base/"plan.json")
        def check(name,p,accept,expected=None):
            raw=evidence.audit(p,root,work)["issues"]
            try: problems=deck.preflight(p,root,work)["issues"]
            except (ValueError,KeyError) as exc: problems=[str(exc)]
            if bool(problems)==accept or (expected and expected not in str(problems)):
                raise AssertionError((name,problems))
            report.append(dict(test=name,locator_issues=raw,preflight_issues=problems))
        check("clean generation",clean,True)
        for test,expected in [("reversed groups","pair"),("wrong units","pair"),("wrong panel","unlocated"),
                              ("excess time","case.seconds"),("source line","quote not found"),
                              ("clipped axis","clipped"),("prior work","paper-owned"),("unsupported data","missing input")]:
            p=deepcopy(clean)
            row=p["slides"][2]
            f=row["figure"]
            if test=="reversed groups":f["table"][1][1],f["table"][2][1]=f["table"][2][1],f["table"][1][1]
            if test=="wrong units":f["table"][1][1]="36 s"
            if test=="wrong panel":f["caption"]="Table 1b. Pilot medians"
            if test=="excess time":row["seconds"]+=10
            if test=="source line":row["evidence"][0]["loc"]="L1"
            if test=="clipped axis":row["figure"]=dict(kind="column",categories=["Control","Treatment"],
                series={"Delay":[36,24]},unit="ms",min=25)
            if test=="prior work":row["evidence"][0]["owner"]="prior"
            if test=="unsupported data":row["figure"]=dict(kind="column",data={"file":"missing.csv"})
            check(test,p,False,expected)
        log={}; problems=[]
        deck.construct(clean,root,work,out,log,problems,[])
        if problems: raise AssertionError(problems)
        example.revision(base)
        plan=deck.load(base/"edit.json")
        check("clean revision",plan,True)
        for test,expected in [("locked page","p3 violates plan.allowed_pages"),("wrong original","wrong starter"),
                              ("stale text","match exactly once")]:
            p=deepcopy(plan)
            if test=="locked page":p["allowed_pages"]=[1]
            if test=="wrong original":p["starter_sha256"]="0"*64
            if test=="stale text":p["edits"][0]["old"]="Not the original"
            check(test,p,False,expected)
        original=root/"v1.pptx"
        versions.restore(original,plan["starter_sha256"],base/"recovered.pptx")
        if media.digest(base/"recovered.pptx")!=media.digest(original):raise AssertionError("rollback")
    print(json.dumps({"tests":report,"rollback":"matched SHA-256"},ensure_ascii=False,indent=1))
if __name__=="__main__":run()
