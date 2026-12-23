"""Narrow, evidence-bound numeric glyph transformations. Never normalize identifiers."""
from handoff import need,dump,read
from publish import load

SETS={
    "width":dict(zip("０１２３４５６７８９．","0123456789.")),
    "signs":dict(zip("−－＋","--+")),
    "exponent":dict(zip("Ｅｅ","Ee")),
    "comma":{"，":","},
    "inequality":{"＜":"<","＞":">","＝":"="},
    "group_spaces":{"\u00a0":" ","\u202f":" "},
}

def validate(rule):
    keys=rule["glyphs"]
    need(isinstance(keys,list) and keys and all(isinstance(k,str) and k in SETS for k in keys)
         and len(keys)==len(set(keys)),"glyphs requires distinct supported sets")
    need(isinstance(rule.get("basis"),str) and rule["basis"].strip(),"cite glyph conversion basis")
    need(not rule.get("nfkc") and not rule.get("casefold"),"glyphs cannot use broad normalization")
    if "group_spaces" in keys:need(rule.get("thousands")==" ","glyphs group_spaces requires space thousands")
    if "comma" in keys:need(rule.get("decimal_comma") or rule.get("thousands")==",","declare comma semantics")
    aliases={**{t:None for t in rule.get("missing",{})},**rule.get("map",{})}
    seen={}
    for t,v in aliases.items():
        norm=translate(t,rule)
        if rule.get("trim"):norm=norm.strip()
        need(norm==t,"glyphs: write aliases and missing codes as normalized tokens")
        need(norm not in seen or seen[norm]==v,"conflicting normalized alias")
        seen[norm]=v

def translate(text,rule):
    for group in rule["glyphs"]:
        text=text.translate(str.maketrans(SETS[group]))
    return text

def produce(out,cfg,root,verify=False):
    from records import compiled_rules
    from transcription import split
    names=list(load(out/"snapshot.csv")[0])
    by=compiled_rules(cfg,names)
    events=[]
    for cell in load(out/"cells.csv"):
        if cell["reason"]=="unknown_metric":continue
        rule=by.get(cell["metric"],cfg.get("rules",{})).get(cell["field"],{})
        if "glyphs" not in rule:continue
        raw=cell["before"]
        base,_=split(raw,rule)
        revised=translate(base,rule)
        if base==revised:continue
        edits=[dict(offset=i,original=v,replacement=revised[i]) for i,v in enumerate(base) if v!=revised[i]]
        events.append(dict(row=cell["row"],field=cell["field"],source=raw,base=base,normalized=revised,
                           edits=edits,basis=rule["basis"],outcome=cell["category"],reason=cell["reason"]))
    path=out/"glyphs.json"
    if verify:need(path.name in read(out/"hashes.json") and read(path)==events,"glyph ledger mismatch")
    else:dump(path,events)
