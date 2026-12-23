"""Locate time points and review equal-baseline claims without changing protected pages."""
from pathlib import Path
from copy import deepcopy
import re
from pptx import Presentation
import media

TIME = re.compile(r"(?<![\d.,+\-−])(\d{1,5}(?:\.\d+)?)\s*[-‑ ]?\s*(minutes?|mins?|seconds?|secs?|hours?|hrs?|days?|weeks?|months?|分钟|秒钟?|小时|天|周|个月)(?![a-z])",re.I)
SAME = re.compile(r"\b(?:same|equal|identical|matched|common)\s+(?:initial|starting|baseline)\s+(?:fill(?:\s+volume)?|level|volume|mass|temperature|dose|conditions?|amount|concentration|pressure)s?\b|(?:相同|一致|等量)的?(?:初始|起始)(?:加液量|体积|剂量|质量|条件|浓度|温度|压力)|(?:初始|起始)(?:加液量|体积|剂量|质量|条件|浓度|温度|压力)(?:均)?(?:相同|一致)",re.I)
HEDGE = re.compile(r"\b(?:not|never|without|unknown|unclear|unverified|assume[d]?|assuming|whether|if|cannot|may|might|no|lack\w*|unconfirmed)\b|[?？]|未|不|无|假设|未知|可能|无法|是否",re.I)

def times(s):
    keys={}
    for m in TIME.finditer(s):
        unit=m[2].lower()
        unit=next((i for i,p in enumerate(('min','sec','h','day','week','month')) if unit.startswith(p)),unit)
        keys[(m[1],unit)]=m[0]
    return keys

def review(root, original):
    plan=deepcopy(original)
    info=dict(issues=[],warnings=[],linked=[],revisions=[],retained=[],unchecked=[],scope='Cited short TXT/MD only. Inspect all ambiguities and source ownership.')
    cache={}
    editing='edits' in plan
    prior=None
    if editing and plan.get("starter"):
        src=media.source(root,plan["starter"])
        if media.digest(src)!=plan.get('starter_sha256'):raise ValueError("wrong starter version")
        prior=Presentation(src)
    for page,row in enumerate(plan.get('slides',[]),1):
        evidence=row.get('evidence') or []
        if not isinstance(evidence,list):continue
        refs=[x for x in evidence if isinstance(x,dict) and x.get('file') and x.get('owner')!='prior' and x.get('kind')!='schematic']
        sources={}
        for ref in refs:
            name=ref['file']
            if Path(name).suffix.lower() not in ('.txt','.md'):continue
            if name not in cache:
                f=media.source(root,name)
                try:cache[name]=f.read_text(encoding='utf-8-sig').splitlines() if f.stat().st_size<=160000 else []
                except UnicodeError:cache[name]=[]
            for n,line in enumerate(cache[name],1):
                if line.strip() and len(line)<700:sources[name,'L'+str(n)]=line
        if not sources:info['unchecked'].append(page)
        fields={k:row.get(k) for k in ['title','notes','claim']}
        retained={}
        if editing:
            fields={f"edits[{i}].new":op.get('new') for i,op in enumerate(plan['edits']) if op.get('page')==page and op.get('op') in ('text','notes')}
            if prior is not None and page<=len(prior.slides):
                slide=prior.slides[page-1]
                if slide.shapes.title is not None:retained['title']=slide.shapes.title.text
                if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
                    retained['notes']=slide.notes_slide.notes_text_frame.text
        quoted=[x.get('quote','') for x in refs if isinstance(x.get('quote'),str)]
        def cite(candidates,why):
            if len(candidates)!=1:return False
            (name,loc),line=candidates[0]
            new=dict(file=name,loc=loc,quote=line,owner="paper",kind="context",supports=why)
            if new not in evidence and not any(line in q for q in quoted):
                info['linked'].append(dict(page=page,ref=new,sha256=media.digest(media.source(root,name))))
                evidence.append(new)
                quoted.append(line)
            return True
        for field,value in list(fields.items())+list(retained.items()):
            if not isinstance(value,str):continue
            for key,label in times(value).items():
                if any(key in times(q) for q in quoted):continue
                match=[(pos,s) for pos,s in sources.items() if key in times(s) and not HEDGE.search(s)]
                method=[(pos,s) for pos,s in match if re.search(r'\bsampl\w*|\bmeasur\w*|\brecord\w*|采样|测量|记录',s,re.I)]
                if not cite(match if len(match)==1 else method,'Verify the stated time point '+label):
                    info['warnings'].append(f'p{page} {field}: check time locator for {label}')
            for sentence in re.split(r'(?<=[。！？?!])|(?<=\.)\s+',value):
                premise=SAME.search(sentence)
                if not premise or HEDGE.search(sentence):continue
                phrase=premise.group(0)
                if any(phrase.casefold() in q.casefold() and not HEDGE.search(q) for q in quoted):continue
                matched=[(pos,s) for pos,s in sources.items() if phrase.casefold() in s.casefold() and not HEDGE.search(s)]
                if cite(matched,'Check stated initial conditions'):continue
                if matched:
                    info['warnings'].append(f'p{page} {field}: multiple possible sources for {phrase}, cite the relevant one.')
                    continue
                finding=dict(page=page,field=field,wording=phrase)
                if field in retained:
                    info['retained'].append(finding)
                    info['warnings'].append(f'p{page} original {field}: verify {phrase}. Retain under edit scope.')
                    continue
                # Only replace a separable trailing modifier of newly generated notes.
                tail=re.search(r'\s+(?:after|with|given|under)\s+(?:the\s+)?'+re.escape(phrase)+r'\s*\.?\s*$',sentence,re.I)
                if (not editing and field=='notes' and tail and tail.start()>12 and sources
                        and not re.search(r'\d|[%;:]',sentence) and len(SAME.findall(sentence))==1
                        and re.search(r'\b(?:compare[ds]?|comparison|measured|report(?:ed|s)?)\b',sentence[:tail.start()],re.I)):
                    suffix='Check whether the initial conditions were the same.' if phrase.lower().endswith('s') else 'Check whether the '+phrase.lower()+' was used.'
                    new=sentence[:tail.start()].rstrip()+'. '+suffix
                    row[field]=row[field].replace(sentence,new,1)
                    info['revisions'].append(dict(**finding,before=sentence,after=new))
                    info['warnings'].append(f'p{page} notes: unsupported condition changed to a question. Review the change.')
                else:
                    info['issues'].append(f'p{page} {field}: unverified baseline condition ({phrase}). Cite a direct source or qualify the statement.')
    return plan,info
