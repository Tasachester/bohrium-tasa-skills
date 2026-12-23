"""Registration is measured before the shape descriptor normalizes away location."""
import math
from handoff import need

def position(arg,node,xy,sig,img,f):
    order=arg.get("anchors",{})
    need(isinstance(order,dict) and set(order)<=set(arg["boxes"]),"unmapped anchor")
    key=node["id"];left,top,right,bottom=xy
    x,y,u,v=sig["bbox"]
    here=[left+(x+u)/2,top+(y+v)/2]
    mode="relative_window"
    expected=[(left+right)/2,(top+bottom)/2]
    if key in order:
        expected=order[key];mode="explicit_pixel"
    elif "xy" in node and f.get("canvas"):
        w,h=f["canvas"]
        need(min(w,h)>0 and len(node["xy"])==2,"layout coordinates")
        expected=[img.width*node["xy"][0]/w,img.height*node["xy"][1]/h]
        mode="scaled_layout"
    need(isinstance(expected,list) and len(expected)==2 and all(type(q) in (int,float) and math.isfinite(q) for q in expected)
         and 0<=expected[0]<img.width and 0<=expected[1]<img.height,"anchor outside image or invalid")
    limits=[max(2,s*.12) for s in [right-left,bottom-top]]
    if "tolerance_px" in arg:
        tol=arg["tolerance_px"]
        need(type(tol) in (float,int) and math.isfinite(tol) and tol>=0,"invalid tolerance_px")
        limits=[tol,tol]
    drift=[a-b for a,b in zip(here,expected)]
    issue=any(abs(a)>b for a,b in zip(drift,limits))
    if mode=="relative_window" and arg.get("free_position") is True:issue=False
    return dict(center=here,expected=expected,source=mode,delta_px=drift,tolerance_px=limits,review=issue,
                ink_box=[x+left,y+top,u+left,v+top])

def orientation(f,result,alerts):
    direction=f.get("direction")
    if direction not in ("LR","RL","TB","BT"):return
    axis=int(direction in ("TB","BT"));sign=1 if direction in ("LR","TB") else -1
    objs=result["objects"]
    for before,after in zip(objs,objs[1:]):
        if (after["position"]["center"][axis]-before["position"]["center"][axis])*sign<=0:
            alerts.append(dict(panel=f["id"],node=after["node"],asset=after["asset"],box=after["box"],
                           check=["orientation"],instruction="核对原稿节点顺序，确认方向后再局部修订。"))
            after["review"].append("orientation")
