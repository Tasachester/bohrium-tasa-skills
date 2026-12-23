from copy import deepcopy
def process(p,root,case):
 p=deepcopy(p)
 p.setdefault("responsive_layout",True)
 # Bind physical columns before selecting native chart/table placeholders.
 import data_link
 for fig,link in data_link._targets(p):
  link.update(issues=[],warnings=[])
  data_link._bind(fig,root,link)
 import q1A
 p=q1A.prepare(p,root,case)
 import q1B
 p=q1B.prepare(p,root,case)
 import q1C
 p=q1C.prepare(p,root,case)
 import r1D
 r1D.assign(p,root)
 import gridguard
 for row in p["slides"]:gridguard.check(row)
 return p
