"""Test signed statements against located, same-page measurements without changing user text."""
import re
from collections import defaultdict
from decimal import Decimal
from source_checks import canon
from measured import MEASURE,source_rows,verify,valid

DIRECTION=re.compile(r"(?P<up>(?<![a-z])(?:higher|greater|larger|longer|more|heavier|stronger|wider|exceeds?|above|highest|largest|longest)(?![a-z])|高于|大于|超过|长于|更重|更强|更宽|更高|较高|更大|较大|更长|最长|最高|最大|上升|>)"
                     r"|(?P<down>(?<![a-z])(?:lower|smaller|shorter|lighter|weaker|narrower|less|below|lowest|smallest|shortest)(?![a-z])|低于|小于|短于|更轻|更弱|更窄|更低|较低|更小|较小|更短|最短|最低|最小|下降|<)"
                     r"|(?P<tie>\bequal to\b|相同|等于|持平)",re.I)
UNSAFE=re.compile(r"\b(not|no|never|neither|might|may|would|could|whether|if|similar|nearly|about|roughly|approximately|under|over|expected|hypothesis|instead|fewer|rather|difference|change|reduction|increase|decrease|noninferior|more than one)\b|[?？]|不|未|无法|可能|假设|并非|差值|减少|升高|降低|增幅|降幅|较上|至少|至多|约为",re.I)
def fold(s):
    return ' '.join(canon(str(s)).casefold().split())
def boundaries(name):
    return (r'(?<![a-z0-9_])' if name[:1].isascii() else '') + re.escape(name).replace(r'\ ',r'\s+') + (r'(?![a-z0-9_])' if name[-1:].isascii() else '')
def split(text):
    return [x.strip() for x in re.split(r'(?<!\d)\.|\.(?!\d)|[!。！;\n]',canon(text)) if x.strip()]
def lines(r):
    for k in ('title','claim','body','notes','transition','qa'):
        s=r.get(k,[])
        for item in [s] if isinstance(s,str) else s or []:
            if isinstance(item,str):
                for phrase in split(item): yield k,phrase
    for f in [r.get('figure') or {},*r.get('extra_figures',[])]:
        for phrase in split(f.get('caption','')):yield 'caption',phrase
def inventory(row,refs):
    # Require an explicit name, separator and a literal number with unit. Unit symbols remain case-sensitive.
    facts=defaultdict(lambda:defaultdict(dict))
    for ref,source in enumerate(row.get('evidence',[]),1):
        if source not in refs or not source.get('quote'):continue
        for s in split(source['quote']):
            for m in MEASURE.finditer(s):
                head=re.split(r'[,，|;\n]|\band\b|\bwhile\b',s[:m.start()],flags=re.I)[-1].strip()
                label=re.fullmatch(r'(.{1,54}?)\s*(?::|=|\bwas|\bis|\bhad|\bhas|\bmeasured|\breached|\breturned|\byielded|\bshowed|\brecorded|为|测得|是|达到)',head,re.I)
                if not label or s[m.end():].lstrip().startswith(('±','–','~','～')):continue
                key=fold(label[1])
                if not key or key.startswith(('table ','figure ','fig. ')):continue
                unit=re.sub(r'\s','',m['unit'])
                if not valid(unit):continue
                facts[unit][key].setdefault(Decimal(m['value'].replace(',', '')),[]).append(ref)
    for key,value,u,j in source_rows(row,refs):
        facts[u][key].setdefault(value,[]).append(j)
    return facts

def audit(row,refs,issues,warnings,edits=None):
    facts=inventory(row,refs)
    verify(row,refs,facts,issues,warnings,edits)
    reports=[]
    changed=None if edits is None else {fold(s) for before,after in edits for s in split(after) if s not in split(before)}
    for unit,by in facts.items():
        if len(by)>48:continue
        # The longest match consumes the full group name, e.g. "A" and "A-2".
        names=re.compile('|'.join(boundaries(k) for k in sorted(by,key=len,reverse=True)),re.I)
        seen=set()
        for field,s in lines(row):
            text=fold(s)
            if (field,text) in seen:continue
            seen.add((field,text))
            labels=list(names.finditer(text))
            if not labels:continue
            strong=(changed is None or text in changed or field=='claim')
            for label in labels:
                key=fold(label[0])
                if key not in by or len(by[key])!=1:continue
                # Read unit spelling from original, not lowercased, and permit only explicit joins.
                match=re.search(boundaries(key)+r'\s*(?:[=:]|\b(?:is|was|has|had|measured|recorded|shows|showed)\b|为|测得|达到)\s*',canon(s),re.I)
                if not match:continue
                m=MEASURE.match(canon(s),match.end())
                if not m or m['value'].startswith('±'):continue
                val=Decimal(m['value'])
                if re.sub(r'\s','',m['unit'])!=unit or val in by[key]:continue
                if not any(val in values for other,values in by.items() if other!=key):continue
                if any(d.get('reason') and d.get('ref') for d in row.get('quantity_review',[])):continue
                err=f'quantity owner mismatch in {field}: {key} {val} {unit}, expected {next(iter(by[key]))} {unit}'
                (issues if strong else warnings).append(err)
            relation=text
            if len(labels)==2 and '比' in text[labels[0].end():labels[1].start()]:
                relation=re.sub(r'(?<!更)(?<!较)(?<!最)(高|低|大|小|长|短|强|弱|重|轻)(?=$|[,，。\s])',r'更\1',text)
            indicators=list(DIRECTION.finditer(relation))
            if not indicators:continue
            keys=list(dict.fromkeys(fold(m[0]) for m in labels))
            if len(keys)==1 and len(by)==2:
                keys.extend(k for k in by if k!=keys[0])
            if len(keys)!=2 or any(k not in by for k in keys):continue
            a,b=keys;op=indicators[0]
            rec=dict(field=field,text=s,unit=unit,keys=keys,expression=op[0],status='review')
            reports.append(rec)
            if (len(indicators)!=1 or len(by[a])!=1 or len(by[b])!=1 or UNSAFE.search(text)
                  or op[0] in ('上升','下降') or re.search(r'[<>]\s*[+-]?\d',text)
                  or re.search(r'\b(?:more|less)\s+accurate|\b(?:higher|lower)\s+quality\b|更好|更差',text)):
                rec['reason']='negated, qualified, ambiguous or multi-endpoint comparison'
                warnings.append(f'check comparison context in {field}: {s[:96]}')
                continue
            if re.match(r'^(?:compared (?:with|to)|relative to|unlike|versus|vs\b|与.+相比|相比)',text,re.I) and len(labels)>=2:
                a,b=b,a
            elif op.start()<labels[0].start() and not re.search(r'\b(?:in|for|with|by|of)\s*$',text[:labels[0].start()]):
                rec['reason']='subject order unclear'
                continue
            elif (len(labels)>=2 and op.start()>labels[1].start() and
                  not re.search(r'比|相较|较|\bvs\b|\bversus\b',text[labels[0].end():labels[1].start()])):
                rec['reason']='multiple subjects'
                continue
            left=next(iter(by[a]));right=next(iter(by[b]))
            actual=(left>right)-(left<right)
            assertion=1 if op['up'] else -1 if op['down'] else 0
            rec.update(keys=[a,b],values=[str(left),str(right)],refs=[by[a][left],by[b][right]],
                       expected_order=actual,stated_order=assertion,status='consistent' if actual==assertion else 'conflict')
            if actual!=assertion:
                sign={-1:'<',0:'=',1:'>'}[actual]
                message=f'comparison direction conflict in {field}: {a} {left} {sign} {b} {right} {unit}, check "{s[:96]}"'
                if strong:issues.append(message)
                else:warnings.append('unchanged text, request authority before correction: '+message)
    return reports
