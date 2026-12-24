"""Advisory rehearsal and native shape inspection on saved presentations."""
import re
from collections import defaultdict

def rehearsal(deck,plan,changes,report):
    if not changes:return
    clocks=[]; queue=[];t=0
    for page,slide,row,log in zip(report['pages'], deck.slides, plan['slides'], changes['pages']):
        i=page['page']; findings=[]
        raw=slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        notes=raw.text.strip() if raw is not None else ''
        # Exclude machine-added references and Q&A. Do not double count a transition already read from the starter.
        speech=notes.split('\n\nQ&A')[0]
        if 'edits' not in plan:
            speech='\n'.join((row.get('notes',''),row.get('transition','')))
        parts=re.findall(r'[\u3400-\u9fff]|[A-Za-z0-9]+(?:[.+-][A-Za-z0-9]+)*',speech)
        estimated=sum(.25 if '\u3400'<=x[0]<='\u9fff' else .48 for x in parts)
        allotted=row.get('seconds',0)
        t+=estimated
        if estimated>allotted*1.2+1:
            findings.append(f'notes take about {estimated:.1f}s vs {allotted}s allotted, rehearse or shorten')
        if i<len(plan['slides']) and not row.get('transition') and not speech.strip():
            findings.append('no spoken bridge, verify the handoff')
        if not slide.has_notes_slide or not notes:
            findings.append('no spoken notes on saved page')
        if re.search(r'[\u3400-\u9fff]',speech) and re.search('[A-Za-z]{2}',speech):
            language='mixed'
        else:language='CJK' if re.search(r'[\u3400-\u9fff]',speech) else 'other'
        clocks.append(dict(page=i,allotted_s=allotted,estimated_s=round(estimated,1),cumulative_s=round(t,1),
                           speech=language,review=findings))
        inspect_text(slide,i,changes,findings,clocks[-1])
        page['warnings'].extend(findings)
        report['warnings'].extend(f'p{i} {m}' for m in findings)
        if findings or page['issues']:queue.append(i)
    report['rehearsal']=dict(pages=clocks,review_first=queue,total_estimate_s=round(t,1),
         basis='4 CJK characters/s or 125 words/minute. Excludes appended references on new slides. Rehearse technical terms.')

def inspect_text(slide,n,changes,findings,clock):
    from layout import measure,bounds
    clock['text_fit']=[]
    ids={o.get('shape') for o in changes.get('edits',[]) if o['page']==n and o['op']=='text'}
    def all_shapes(shapes):
        for s in shapes:
            if hasattr(s,'shapes'):yield from all_shapes(s.shapes)
            else:yield s
    for obj in all_shapes(slide.shapes):
        if not obj.has_text_frame or not obj.text.strip():continue
        if changes.get('mode')=='edit' and obj.shape_id not in ids:continue
        b=bounds(obj)
        if not b:continue
        title=slide.shapes.title
        heading=title is not None and title.shape_id==obj.shape_id
        sizes=[]
        for para in obj.text_frame.paragraphs:
            for run in para.runs:
                if run.font.size:sizes.append(run.font.size.pt)
            if para.font.size:sizes.append(para.font.size.pt)
        pt=max(sizes) if sizes else (28 if heading else 17)
        estimate=measure(obj.text.splitlines(),b,pt,False)
        detail=dict(shape=obj.shape_id,title=heading,assumed_size=not bool(sizes),size_pt=pt,estimated_pt=estimate,available_pt=b[3])
        clock['text_fit'].append(detail)
        if estimate>b[3]+1:
            role='title' if heading else 'text'
            findings.append(f'{role} overflow risk on shape {obj.shape_id}: needs about {estimate:.1f} pt vs {b[3]:.1f} pt available. Shorten or review line breaks before exporting.')
