"""Speaker rehearsal and edit hints. Never alter the deck, quotations or time policy."""
import math
import re
from itertools import accumulate, combinations
from difflib import SequenceMatcher


def clean(s):
    return re.sub(r"[\W_]+", "", str(s)).casefold()


def seconds(s):
    return len(re.findall(r"[\u3400-\u9fff]",s))/4 + len(re.findall(r"[A-Za-z0-9]+",s))/2.1


def retime(wanted, floors, cap):
    """Preserve valid slots if possible. Redistribute only time above rehearsal floors."""
    if any(x<=0 for x in wanted) or sum(floors)>cap:
        return None
    spare=[max(0,w-f) for w,f in zip(wanted,floors)]
    left=cap-sum(floors)
    total=sum(spare)
    if not total:
        return floors
    extra=[x*left/total for x in spare]
    result=[f+int(x) for f,x in zip(floors,extra)]
    for j in sorted(range(len(extra)),key=lambda i:-(extra[i]%1))[:cap-sum(result)]:
        result[j]+=1
    return result


def geometry(page,size,add):
    items=page.get("text",[])+page.get("figures",[])
    boxes=[]
    for x in items:
        box=x.get("box")
        if not box:continue
        role=x.get("role","figure")
        label=f"{role}#{x['shape']}"
        a,b,w,h=box
        need=x.get("estimated_height",0)
        if need>h+1:
            advice={"title":"Shorten to one finding. Move setup into notes.",
                    "body":"Move a subordinate explanation to notes. Keep conditions and units visible.",
                    "caption":"Increase caption_h, preserving the panel label, axes and source."}
            add("overflow",role,f"{label} needs about {need:g} pt in {h:g} pt at {x['pt']} pt. "
                +advice.get(role,"Reserve a taller footer slot.")+" Check the rendered page before reducing type.")
        if size and (min(a,b)<-1 or a+w>size[0]+1 or b+h>size[1]+1):
            add("outside",role,f"Return {label} to the template bounds {size} pt. Check boxes and visual.box.")
        if min(w,h)>0:boxes.append((label,box))
    for (name,(x,y,w,h)),(other,(u,v,p,q)) in combinations(boxes,2):
        area=max(0,min(x+w,u+p)-max(x,u))*max(0,min(y+h,v+q)-max(y,v))
        overlap=area/min(w*h,p*q)
        if overlap>.12:
            add("overlap","boxes",f"{name} and {other} overlap {overlap:.0%} of the smaller box. "
                "Try distinct template slots first. Inspect the preview for actual occlusion.")


def assess(plan,case,changes):
    rows=plan.get("slides",[])
    if not rows:
        return {"warnings":["rehearsal: supply nonempty slides"],"pages":[]}
    budgets=[]
    audience=plan.get("audience","")
    for source in [case,case.get("constraints",{})]:
        if not isinstance(source,dict):continue
        audience=source.get("audience") or audience
        for key in ("seconds","duration_seconds","max_seconds","duration_minutes","max_minutes"):
            value=source.get(key)
            if type(value) in (int,float) and value>0:
                budgets.append(value*(60 if "minutes" in key else 1))
    if type(plan.get("seconds")) in (int,float):budgets.append(plan["seconds"])
    general=re.search(r"non[- ]?(?:specialist|technical|expert)|general (?:audience|public)|lay(?:person| audience)|beginner|undergrad|非专业|本科|大众|公众|入门|跨专业",str(audience),re.I)
    seen_terms=set()
    pages=[]; alerts=[]; prior={}; planned=[]; floors=[]
    placed={p["page"]:p for p in changes.get("pages",[])}
    for i,row in enumerate(rows,1):
        actions=[]
        def add(code,field,action):
            actions.append(dict(code=code,field=field,action=action))
            alerts.append(f"p{i} {code} ({field}): {action}")
        title=row.get("title","")
        claim=row.get("claim") or title
        body=row.get("body",[])
        if isinstance(body,str):body=[body]
        notes=row.get("notes") or ""
        bridge=row.get("transition") or ""
        spoken=notes+" "+bridge
        visible=" ".join([title,*body])
        role=row.get("role","")
        t=row.get("seconds")
        if type(t) not in (int,float) or t<=0:
            add("missing_time","seconds","Assign positive speaking seconds before allocating the total.")
            t=0
        planned.append(t)
        visual=bool(row.get("figure") or row.get("extra_figures"))
        pause=4 if visual else 1
        estimate=seconds(spoken)+pause
        floors.append(math.ceil(estimate))
        if t and estimate>t+0.5:
            add("pace","notes",f"Allow about {estimate:.1f}s including {pause}s to orient listeners, "
                f"currently {t:g}s. Shift secondary details to qa or reallocate seconds.")
        if not clean(notes):
            add("missing_notes","notes","Explain how the cited material supports this claim and what remains uncertain.")
        elif clean(notes) in prior:
            add("duplicate_notes","notes",f"Also spoken on p{prior[clean(notes)]}. Replace with the reasoning particular to this page.")
        else:
            prior[clean(notes)]=i
            comparison=[title,*body," ".join(body),visible]
            if any(clean(notes)==clean(a) or (len(clean(a))>=28 and len(clean(notes))>=28 and
                SequenceMatcher(None,clean(a)[:1000],clean(notes)[:1000]).ratio()>=.86) for a in comparison):
                add("verbatim","notes","Replace the readout with an interpretation, caveat or explanation of the comparison.")
        if clean(claim):
            key=("claim",clean(claim))
            if key in prior:
                add("duplicate_claim","claim",f"Same claim as p{prior[key]}. Distinguish the new evidence or label a deliberate recap.")
            else:prior[key]=i
        if i<len(rows) and not clean(bridge):
            target=rows[i].get("claim") or rows[i].get("title","")
            add("missing_transition","transition",f"State the question linking this page to p{i+1} ({target[:80]}).")
        elif i<len(rows) and re.fullmatch(r"(?:tbd|todo|fixme|tba|placeholder|inserthere|to(?:be)?(?:added|written|completed|filled)|待补(?:充)?|待定|待撰写|未完成|占位|稍后补充|略|待填)(?:过渡|转场|transition)?", clean(bridge)):
            add("unfinished_transition","transition","Replace the placeholder before rehearsal. Use the next question and its evidence, without revealing the answer prematurely.")
        elif i<len(rows) and clean(bridge) in {
            "next","nextslide","nextpage","letsmoveon","movingon","now","continue",
            "thenextslide","letsgotothenextslide","onward","nextplease","andnext",
            "下一张","接下来","下一页","然后","请看下一页","我们继续","继续","翻页","下一个","下面"
        }:
            nxt=rows[i]
            goal=nxt.get("claim") or nxt.get("title","")
            add("generic_transition","transition",
                f"Explain what is unresolved after p{i} and why the next {nxt.get('role','slide')} "
                f"addresses it ({goal[:88]}). Keep the link in the notes and preserve uncertainty.")
        if len(body)>5 or sum(len(clean(x)) for x in body)>265:
            add("density","body",f"{len(body)} items. Keep the comparison and its conditions, move supporting detail into notes.")
        if not clean(" ".join(body)) and not visual and set(role.split("+")) & {"result","method"}:
            add("thin_page","body","Show the essential comparison, method schematic or a cited result on screen.")
        if general:
            terms=set(re.findall(r"(?<![A-Za-z])[A-Z]{3,8}(?![A-Za-z])",visible))
            unexplained=terms-seen_terms-{"PPT","PDF","URL","DOI","RGB","CSV","USA"}
            for term in sorted(unexplained)[:2]:
                if not re.search(r"[(（]\s*"+term+r"\s*[）)]|"+term+r"\s*[(（]",visible+" "+spoken):
                    add("audience","notes",f"At first use, check that {term} is familiar or explain it in the audience's language.")
            seen_terms.update(terms)
        geometry(placed.get(i,{}),changes.get("size_pt"),add)
        pages.append(dict(page=i,claim=claim,role=role,seconds=t,estimated_s=round(estimate,1),
                          orientation_s=pause,layout_checked=i in placed,actions=actions))
    total=sum(planned)
    cap=min(budgets) if budgets else None
    limit=math.floor(min(total,cap) if cap is not None else total)
    proposal=None
    if all(planned) and ((cap is not None and total>cap) or any(p<e-.5 for p,e in zip(planned,floors))):
        proposal=retime(planned,floors,limit)
        if proposal is None:
            alerts.append(f"rehearsal: trim about {sum(floors)-limit} s across the talk before retiming. Preserve limitations.")
        else:
            alerts.append(f"rehearsal: optional seconds by slide {proposal} if page times are flexible. Total {sum(proposal)} s.")
    for p,stop in zip(pages,accumulate(proposal or planned)):
        p["cue_end_s"]=stop
    return dict(audience=audience,planned_s=total,cap_s=cap,estimated_s=round(sum(p["estimated_s"] for p in pages),1),
                suggested_seconds=proposal,pages=pages,warnings=alerts,
                assumptions="Advisory only. Includes notes and transitions, excludes backup Q&A and references. "
                            "If the case fixes page times, edit notes instead of retiming. Verify by speaking aloud.")
