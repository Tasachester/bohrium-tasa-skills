"""Optional orthogonal connectors, with a reproducible geometry check."""
import math
from xml.etree import ElementTree as ET
from handoff import need
from integrity import layout_fields, shape_signature

def bbox(a,b,pad):
    return (min(a[0],b[0])-pad,min(a[1],b[1])-pad,
            max(a[0],b[0])+pad,max(a[1],b[1])+pad)

def overlap(a,b):
    return a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]

def paths(panel,style):
    stroke=style["stroke"]
    r=style["icon"]/2
    px=style["px"]
    w,h=panel["canvas"]
    pos={}
    blocked=[]
    for i,n in enumerate(panel["nodes"]):
        row=layout_fields(panel,i,style)
        p=pos[n["id"]]=tuple(row["xy"])
        blocked.append((n["id"],bbox(p,p,r)))
        for k,line in enumerate(n["label"].split("\n")):
            if not line:continue
            x,y=row["label_xy"]
            y+=k*px*1.28
            width=sum(1 if ord(ch)>255 else .65 for ch in line)*px
            left=x-width*{"start":0,"middle":.5,"end":1}[row["align"]]
            blocked.append((None,(left,y-px,left+width,y+px*.3)))
    gap=r+1.5*stroke
    def propose(a,b):
        axis=0 if a[1]==b[1] else 1
        other=1-axis
        need(a[other]==b[other] and a!=b,"orthogonal requires distinct aligned centres")
        def shift(p,j,s):
            q=list(p)
            q[j]+=s
            return tuple(q)
        sign=1 if a[axis]<b[axis] else -1
        if abs(a[axis]-b[axis])>2*gap+5*stroke:
            yield [shift(a,axis,sign*gap),shift(b,axis,-sign*gap)]
        if abs(a[axis]-b[axis])<=2*r: return
        step=max(4*stroke,6.)
        for k in range(1,129):
            dist=gap+6*stroke+k*step
            if dist>panel["canvas"][other]:break
            for d in [-1,1]:
                yield [shift(a,other,d*gap),shift(a,other,d*dist),
                       shift(b,other,d*dist),shift(b,other,d*gap)]
    for src,dst in panel["edges"]:
        for pts in propose(pos[src],pos[dst]):
            rects=[bbox(a,b,(2.8 if j==len(pts)-2 else 1.1)*stroke)
                   for j,(a,b) in enumerate(zip(pts,pts[1:]))]
            if not all(min(l,t,w-u,h-v)>1 for l,t,u,v in rects):continue
            if any(overlap(box,barrier) for j,box in enumerate(rects) for name,barrier in blocked
                   if not (j==0 and name==src or j==len(rects)-1 and name==dst)):continue
            blocked.extend((None,box) for box in rects)
            yield src,dst,pts
            break
        else:
            raise ValueError(f"no clear lane for {src} -> {dst}, inspect original")

def draw(panel,style,parent):
    color=style["colors"]["arrow"]
    s=style["stroke"]
    for i,(src,dst,pts) in enumerate(paths(panel,style)):
        g=ET.SubElement(parent,"g",{"id":f"edge-{i}","data-from":src,"data-to":dst})
        u,v=pts[-2]
        x,y=pts[-1]
        length=math.hypot(x-u,y-v)
        dx,dy=(x-u)/length,(y-v)/length
        height=4*s
        e,f=x-height*dx,y-height*dy
        pts[-1]=(e+min(1,s)*dx,f+min(1,s)*dy)
        for a,b in zip(pts,pts[1:]):
            ET.SubElement(g,"line",{"x1":str(a[0]),"y1":str(a[1]),"x2":str(b[0]),"y2":str(b[1]),
                "stroke":color,"stroke-width":str(1.45*s),"stroke-linecap":"round"})
        ET.SubElement(g,"polygon",{"points":f"{x},{y} {e-.65*height*dy},{f+.65*height*dx} {e+.65*height*dy},{f-.65*height*dx}"})

def verify(panel,style,connections):
    expected=ET.Element("g",{"id":"connections","fill":style["colors"]["arrow"]})
    draw(panel,style,expected)
    need(shape_signature(expected)==shape_signature(connections),"orthogonal routing geometry mismatch")
    return [[g.get("data-from"),g.get("data-to")] for g in connections]
