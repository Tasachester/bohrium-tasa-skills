"""Trace semantic labels to exported SVG elements and rebuild count claims from marks."""
import re
from collections import Counter
from handoff import need
from publication import normalized
from matplotlib.colors import to_hex

def annotate(ax):
    ax.xaxis.label.set_gid("unit-x")
    ax.yaxis.label.set_gid("unit-y")
    for j,t in enumerate(ax.get_xticklabels()):t.set_gid("label-x-"+str(j))
    legend=ax.get_legend()
    if legend is not None:
        handles=legend.legend_handles if hasattr(legend,"legend_handles") else legend.legendHandles
        need(len(handles)==len(legend.get_texts()),"legend incomplete")
        for j,(handle,label) in enumerate(zip(handles,legend.get_texts())):
            handle.set_gid("key-handle-"+str(j))
            label.set_gid("key-label-"+str(j))

def overlap(series,c):
    if c["kind"]!="scatter":return ""
    counts=Counter((float(x),y) for s in series for x,y in zip(s["x"],s["values"]))
    crowded=sum(v>1 for v in counts.values())
    if not crowded:return ""
    return f" {sum(counts.values())} observations occupy {len(counts)} distinct positions. {crowded} positions contain overlapping marks."

def validate_text(c,series,caption,omitted):
    total=sum(s["n"] for s in series)
    # Do not parse arbitrary research prose. Check only explicit plotted denominators.
    statements=[(r"(?:plotted|shown|displayed|analytic|analy[zs]ed|入图|绘图|图中|有效)\s*(?:sample\s*size|样本量|n)\s*[=＝:：]\s*(\d+)",total),
                (r"(?:^|[。.!?;；]\s*)\s*(?:n|total n|样本量)\s*[=＝:：]\s*(\d+)",total)]
    for s in series:
        if s["series"]:
            statements.append((r"(?<![\w-])"+re.escape(s["series"])+r"\s*[\(\（]\s*n\s*[=＝]\s*(\d+)\s*[\)）]",s["n"]))
    for pattern,n in statements:
        for count in re.findall(pattern,c["caption"],flags=re.I):
            need(int(count)==n,"caption sample count disagrees with plotted rows")
    if c["kind"] in ("mean","bar"):
        aliases={"sd":"sd","sem":"sem","se":"sem","95% ci":"ci95","ci95":"ci95","标准差":"sd","标准误":"sem","95%置信区间":"ci95"}
        for error in re.findall(r"(?:\berror bars?\s*(?:(?:show|indicate|represent)s?|:|=)|误差[线棒]\s*(?:为|表示|显示|代表|[：:]))\s*(sd\b|sem\b|se\b|95% ci\b|ci95\b|标准差|标准误|95%置信区间)",c["caption"],flags=re.I):
            need(aliases[error.lower()]==c["error"],"caption uncertainty disagrees with chart")
    details=", ".join((s["series"] or "All")+f" (n={s['n']})" for s in series)
    prefix=c["caption"]+" "+details+f". Omitted for required fields: {omitted}. "
    need(caption.startswith(prefix),"generated caption counts drift")
    need(caption.endswith(f" Axes: {c['xlabel']} × {c['ylabel']}."+overlap(series,c)),"caption axes or overlap drift")
    if c["kind"] in ("mean","bar"):
        method={"sd":"Mean ± one sample SD.","sem":"Mean ± one standard error.",
                "ci95":"Mean with two-sided 95% Student t CI, independent units.","none":"Mean, no uncertainty bars."}
        need(caption[len(prefix):].startswith(method[c["error"]]),"caption interval type drift")

def audit(index,info):
    cfg=info["config"];series=info["series"];kind=cfg["kind"]
    validate_text(cfg,series,info["caption"],len(info["omitted"]))
    def words(key):
        need(key in index,"missing semantic SVG element "+key)
        return normalized("".join("".join(e.itertext()) for e in index[key].findall(".//{*}text")))
    for axis in "xy":
        need(words("unit-"+axis)==normalized(cfg[axis+"label"]),"SVG axis label mismatch")
    evidence=[]
    for j,s in enumerate(series):
        item=dict(series=s["series"],n=s["n"],mark_id="mark-"+str(j))
        if kind in ("mean","bar","box"):
            key="label-x-"+str(j)
            need(words(key)==normalized((s["series"] or "All")+f" (n={s['n']})"),"axis group or n mismatch")
            item["label_id"]=key
        elif cfg.get("group"):
            key="key-label-"+str(j);handle="key-handle-"+str(j)
            need(words(key)==normalized(s["series"]),"legend label mismatch")
            need(handle in index,"missing legend swatch")
            target=to_hex(s["color"])
            swatch=index[handle];mark=index[item["mark_id"]]
            if kind=="hist":
                for part in (swatch,mark):
                    need(any(re.search(r"stroke:\s*"+target,r.get("style",""),re.I) for r in part.iter()),"histogram colour mismatch")
            else:
                items=swatch.findall(".//{*}use")
                uses=mark.findall(".//{*}use")
                ref="{http://www.w3.org/1999/xlink}href"
                need(items and uses and all(r.get(ref) and r.get(ref)==uses[0].get(ref) for r in items),"legend marker mismatch")
                need(all(re.search(r"fill:\s*"+target,r.get("style",""),re.I) for r in items),"legend swatch colour mismatch")
            item.update(label_id=key,handle_id=handle,color=target)
        evidence.append(item)
    return dict(axis_ids=["unit-x","unit-y"],bindings=evidence,plotted=sum(s["n"] for s in series),
                omitted=len(info["omitted"]),overlap=overlap(series,cfg).strip())
