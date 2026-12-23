"""动态页码。footer 里的 {n} 写成 PowerPoint slidenum 原生域。保留原模板页脚文本和版心，复核字段实际存在，固定总页数 {N} 只对应本次导出。"""
from pptx.oxml.xmlchemy import OxmlElement
from uuid import uuid5,NAMESPACE_URL
def number(slide,ft,n,total,log):
 if '{n}' not in ft:return
 if ft.count('{n}')!=1 or '\n' in ft:raise ValueError('one single-line slide number required')
 key=next(x['shape'] for x in log['text'] if x['role']=='footer')
 target=next(s for s in slide.shapes if s.shape_id==key)
 p=target.text_frame.paragraphs[0];p.clear()
 a,b=ft.replace('{N}',str(total)).split('{n}')
 if a:p.add_run().text=a
 f=OxmlElement('a:fld');f.set('id','{'+str(uuid5(NAMESPACE_URL,str(slide.part.partname)+'#footer')).upper()+'}');f.set('type','slidenum')
 t=OxmlElement('a:t');t.text=str(n);f.append(t);p._p.insert_element_before(f,'a:endParaRPr')
 if b:p.add_run().text=b
 log['number_field']=key
