"""Compare colour placement in normalized icon space. Optional straight-stroke checks."""
import math
from handoff import need
from PIL import Image

def compare_local(a,b):
    # Evaluate only shared foreground, avoiding colour changes due to antialiased boundaries.
    pairs=[(x,y) for x,y,l,r in zip(a["rgb"],b["rgb"],a["grid"],b["grid"]) if min(l,r)>210]
    if len(pairs)<16:return None
    dist=[max(abs(u-v) for u,v in zip(x,y)) for x,y in pairs]
    return round(sum(v>=60 for v in dist)/len(dist),5)

def links(img,f,arg,paper,result,alerts):
    """Inspect interior of user-designated straight segments. Does not determine semantic direction."""
    checks=arg.get("links",[])
    if not checks:return
    need(isinstance(checks,list),"links must be an array")
    need(f.get("edges") is not None,"source edges needed")
    expected=f.get("expected_edges",f["edges"])
    need(sorted(f["edges"])==sorted(expected),"edge list disagrees with source")
    bg=Image.new("RGB",img.size,paper)
    bg.paste(img,mask=img.getchannel("A"))
    result["links"]=[];seen=set()
    for line in checks:
        s,t=line["from"],line["to"]
        need([s,t] in expected and (s,t) not in seen,"unexpected or duplicate directed link")
        seen.add((s,t))
        points=[line["start"],line["end"]]
        for point in points:
            need(isinstance(point,list) and len(point)==2 and all(type(v)==int for v in point)
                 and 0<=point[0]<img.width and 0<=point[1]<img.height,"invalid link coordinate")
        def center(key):
            l,t,r,b=arg["boxes"][key];return (l+r)/2,(t+b)/2
        start,end=points
        need(math.dist(start,center(s))<math.dist(start,center(t)) and
             math.dist(end,center(t))<math.dist(end,center(s)),"link endpoint orientation")
        dx,dy=end[0]-start[0],end[1]-start[1]
        length=math.hypot(dx,dy)
        need(length>=8,"undersampled connector")
        def ink(u,v):
            return 0<=u<img.width and 0<=v<img.height and max(abs(k-b) for k,b in zip(bg.getpixel((u,v)),paper))>32
        hits=[];empty=longest=0
        count=round(length)
        for j in range(count+1):
            x=start[0]+dx*j/count;y=start[1]+dy*j/count
            hit=any(ink(round(x-dy*a/length),round(y+dx*a/length)) for a in range(-2,3))
            hits.append(hit)
            empty=0 if hit else empty+1
            longest=max(longest,empty)
        rate=sum(hits)/len(hits)
        check=rate<.88 or longest>max(4,count*.1)
        result["links"].append(dict(edge=[s,t],start=start,end=end,coverage=round(rate,4),largest_gap_px=longest,review=check))
        if check:
            alerts.append(dict(panel=f["id"],node=t,edge=[s,t],check=["connector"],
                instruction="指定的直线段可能断开或移位。回看原稿连线类型及箭头朝向，保留节点与文字。"))
