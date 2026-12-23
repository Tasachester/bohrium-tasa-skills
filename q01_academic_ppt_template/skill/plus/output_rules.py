"""Offline checks for result fields and separate deliverable paths. No external requests."""
import math

_WRAPPERS=("result_schema","result_json_schema","result_json","result.json")
_FILES=("required_files","required_artifacts")
_NAMES=("required","required_keys","required_fields","fields")
_TYPES={"string":(str,), "number":(float,int), "integer":(int,), "boolean":(bool,),
        "array":(list,), "object":(dict,), "null":(type(None),)}

def _need(condition,reason):
    if not condition:raise ValueError(reason)

def _fields(spec):
    if isinstance(spec,dict):
        yield from spec.items()
    elif isinstance(spec,list):
        for row in spec:
            if isinstance(row,str):yield row,{}
            elif isinstance(row,dict):
                name=row.get("name") or row.get("key") or row.get("field")
                if name:yield name,row

def _schema(src):
    """Normalize field descriptions without treating required_files as a JSON property."""
    if isinstance(src,list):src={"fields":src}
    if not isinstance(src,dict):return {}
    spec={k:v for k,v in src.items() if k not in _WRAPPERS+_FILES}
    props=dict(spec.get("properties",{}))
    required=[]
    for key in _NAMES:
        for name,value in _fields(spec.get(key)):
            if not isinstance(value,dict) or value.get("required") is not False:
                required.append(name)
            if name not in props and (value or key=="fields"):
                props[name]=value
    if not any(k in spec for k in _NAMES+("properties","$schema","additionalProperties")) and spec.get("type")!="object":
        for name,value in spec.items():
            if name in ("description","title","version","notes","instructions","examples","$comment","$id"):
                if isinstance(value,str) and value not in _TYPES:continue
            if name in ("oneOf","anyOf","allOf","$ref","$defs","definitions","if","then","else"):continue
            if not isinstance(value,dict) or value.get("required") is not False:required.append(name)
            props[name]=value
        spec={}
    return {**spec,"properties":props,"required":list(dict.fromkeys(required))}

def schemas(contract):
    yield _schema(contract)
    if isinstance(contract,dict):
        for key in _WRAPPERS:
            if isinstance(contract.get(key),(list,dict)):yield _schema(contract[key])

def required(contract):
    return list(dict.fromkeys(k for s in schemas(contract) for k in s.get("required",[])))

def _check(v,s,path,manual):
    if isinstance(s,str):
        if s not in _TYPES:
            _need(v not in ("",None),path+" empty field")
            manual.add(path+" review free-text instructions")
            return
        s={"type":s}
    if not isinstance(s,dict):
        manual.add(path+" review field")
        return
    known={"type","const","enum","minLength","maxLength","minimum","maximum","minItems","maxItems",
           "items","properties","additionalProperties","title","description","name","field","key","$schema",*_NAMES}
    for k in set(s)-known:manual.add(path+" review "+k)
    types=s.get("type")
    choices=[types] if isinstance(types,str) else types
    if isinstance(choices,list) and choices:
        if all(isinstance(t,str) and t in _TYPES for t in choices):
            _need(any(type(v) in _TYPES[t] for t in choices),path+" must be "+" or ".join(choices))
        else:manual.add(path+" review declared type")
    if "const" in s:_need(v==s["const"],path+" const mismatch")
    if "enum" in s:_need(v in s["enum"],path+" enum mismatch")
    if type(v) in (int,float):
        _need(math.isfinite(v) and s.get("minimum",-math.inf)<=v<=s.get("maximum",math.inf),path+" outside bounds")
    if isinstance(v,str):_need(s.get("minLength",0)<=len(v)<=s.get("maxLength",math.inf),path+" string length")
    if isinstance(v,list):
        _need(s.get("minItems",0)<=len(v)<=s.get("maxItems",math.inf),path+" length")
        if "items" in s:
            for i,item in enumerate(v):_check(item,s["items"],path+f"[{i}]",manual)
    if isinstance(v,dict):
        fields=dict(s.get("properties",{}))
        for key in _NAMES:
            for k,sub in _fields(s.get(key)):
                if not isinstance(sub,dict) or sub.get("required") is not False:
                    _need(k in v,path+" missing "+k)
                if sub or key=="fields":fields.setdefault(k,sub)
        for k,val in v.items():
            if k in fields:_check(val,fields[k],path+"."+k,manual)
            elif s.get("additionalProperties") is False:raise ValueError("unrecognized field "+k)

def check_result(document,contract,files):
    _need(isinstance(document,dict),"result must be an object")
    manual=set()
    if not isinstance(contract,(dict,list)):manual.add("Review original free-form output contract")
    for spec in schemas(contract):_check(document,spec,"$",manual)
    if isinstance(contract,dict):
        for group in _FILES:
            required_paths=contract.get(group,[])
            if not isinstance(required_paths,list):
                manual.add("Review "+group)
                continue
            for item in required_paths:
                if isinstance(item,dict) and item.get("required") is False:continue
                name=item.get("path",item.get("filename")) if isinstance(item,dict) else item
                if not isinstance(name,str) or any(c in name for c in "*?{}<>") or (group=="required_artifacts" and "." not in name):
                    manual.add("Review "+group+" "+str(item))
                    continue
                name=name.removeprefix("/app/output/").removeprefix("./")
                _need(name=="result.json" or name in files,"missing required file "+name+" (missing file)")
    return sorted(manual)
