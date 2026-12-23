from copy import deepcopy
def process(p,root,case):
 p=deepcopy(p)
 import q2A
 p=q2A.prepare(p,root,case)
 if "edits" in p and p.get("pace_notes") is True:raise ValueError("scoped edit cannot rewrite unlisted speaker notes automatically")
 import paced_notes
 p=paced_notes.process(p,root,case)
 import q2B
 p=q2B.prepare(p,root,case)
 import q2C
 p=q2C.prepare(p,root,case)
 import scoped
 p=scoped.process(p,root,case)
 import attribution,panel_check,slot_fit
 p=attribution.process(p,root,case)
 p=panel_check.process(p,root,case)
 p=slot_fit.process(p,root,case)
 return p
