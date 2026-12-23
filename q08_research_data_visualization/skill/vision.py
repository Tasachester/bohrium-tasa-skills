"""Render small full-page color-vision previews and assess palette degeneracy."""
from pathlib import Path
import numpy as np
from PIL import Image,ImageChops
from handoff import need,sha

# Machado, Oliveira & Fernandes (2009), severity 1.0 matrices for linear RGB.
# https://doi.org/10.1109/TVCG.2009.113
MATRICES={
 "protan":[[.152286,1.052583,-.204868],[.114503,.786281,.099216],[-.003882,-.048116,1.051998]],
 "deutan":[[.367322,.860646,-.227968],[.280085,.672501,.047413],[-.011820,.042940,.968881]]}

def simulate(rgb,mode):
    values=np.asarray(rgb,dtype=np.float64)/255
    linear=np.where(values<=.04045,values/12.92,((values+.055)/1.055)**2.4)
    altered=np.einsum("...j,ij->...i",linear,np.asarray(MATRICES[mode])).clip(0,1)
    s=np.where(altered<=.0031308,12.92*altered,1.055*altered**(1/2.4)-.055)
    return np.rint(s*255).clip(0,255).astype("uint8")

def check(stem,verify=False):
    from handoff import read
    from matplotlib.colors import to_rgb
    data=read(stem.with_suffix(".marks.json"))
    palette=[to_rgb(v["color"]) for v in data.get("series",[])]
    with Image.open(stem.with_suffix(".png")) as img:
        preview=img.convert("RGB")
        preview.thumbnail((1050,780),Image.Resampling.LANCZOS)
    result={}
    for name in MATRICES:
        path=stem.with_suffix("."+name+".png")
        reference=Image.fromarray(simulate(preview,name))
        if not verify:reference.save(path)
        with Image.open(path) as image:
            need(image.format=="PNG" and image.mode=="RGB" and image.size==preview.size
                 and ImageChops.difference(image,reference).getbbox() is None,"simulated preview inconsistent with final PNG")
        swatches=simulate(np.asarray(palette)*255,name).tolist() if palette else []
        near=[]
        for i,v in enumerate(swatches):
            for j,w in enumerate(swatches[:i]):
                delta=sum((a-b)**2 for a,b in zip(v,w))**.5
                if delta<45:
                    near.append(dict(series=[data['series'][n]['series'] for n in [i,j]],rgb_distance=round(delta,2)))
        result[name]=dict(path=path.name,sha256=sha(path),pixels=list(reference.size),swatches=swatches,
                        review_pairs=near)
    return result
