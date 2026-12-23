"""交付字段的来源复核。按任务书先写 ship.json 顶层 result_bindings，例如 {"/main/n":"@json:run/population.json#/selected"}。结果指针与引用值均须一致。未绑定且使用筛选前计数的歧义字段会暂停交接，不推断均应使用哪种口径。"""
from handoff import need,bind,pointer,read,inside
from output_rules import schemas

def paths(value,path=''):
 if isinstance(value,dict):
  for key,x in value.items():yield from paths(x,path+'/'+key.replace('~','~0').replace('/','~1'))
 elif isinstance(value,list):
  for i,x in enumerate(value):yield from paths(x,path+'/'+str(i))
 elif isinstance(value,str) and value.startswith('@json:'):yield path,value

def declared(contract,plan):
 registry={}
 def add(k,v):
  need(isinstance(k,str) and k.startswith('/') and isinstance(v,str) and v.startswith('@json:') and '#' in v,'result_bindings requires result pointers and @json source pointers')
  need(registry.setdefault(k,v)==v,'conflicting contract binding '+k)
 def visit(obj,path):
  if not isinstance(obj,dict):return
  if 'x-source' in obj:add(path,obj['x-source'])
  for k,sub in obj.get('properties',{}).items():
   visit(sub,path+'/'+k.replace('~','~0').replace('/','~1'))
 for spec in schemas(contract):visit(spec,'')
 bindings=plan.get('result_bindings',{})
 need(isinstance(bindings,dict),'result_bindings must be a mapping')
 for k,v in bindings.items():add(k,v)
 return registry

def check(contract,plan,doc,src,files):
 refs=dict(paths(plan['result']))
 constraints=declared(contract,plan)
 from lineage import guard
 guard(plan,doc,src,constraints)
 for k,want in constraints.items():
  ancestors=[p for p in refs if p==k or k.startswith(p+'/')]
  need(ancestors,'missing source binding '+k)
  parent=max(ancestors,key=len)
  ref=refs[parent]
  if '#' not in ref:ref+='#'
  actual=ref+k[len(parent):]
  need(want==actual,'result binding mismatch '+k+' expected '+want+' received '+actual)
  a=pointer(doc,k);b=bind(want,src,files)
  need(type(a)==type(b) and a==b,'result value differs from verified source '+k)
 for k,ref in refs.items():
  if k in constraints:continue
  name,_,loc=ref[6:].partition('#')
  if not loc:continue
  obj=read(inside(src,name))
  if not isinstance(obj,dict):continue
  pop=obj.get('population') if isinstance(obj.get('population'),dict) else obj
  keys=('input','selected','analysis_rows')
  counts={key:pop[key] for key in keys if type(pop.get(key)) is int}
  if len(set(counts.values()))<2:continue
  value=pointer(doc,k)
  if type(value) is int and value in counts.values():
   # A pre-filter count under an unqualified result name can silently replace the analysed population.
   # Explicit input/source fields or a separately confirmed binding retain the original measure.
   if (loc in ('/input','/population/input') and 'selected' in counts and 'input' in counts
       and counts['input']!=counts['selected']):
    import re
    label=k.rsplit('/',1)[-1].lower()
    if not re.search(r'(?:^|[_-])(input|raw|source|initial|prefilter|screened)(?:$|[_-])|原始|筛选前|输入',label):
     raise ValueError('Ambiguous pre-filter denominator for '+k+' from '+ref+
                      '. Confirm task scope and add an independent result_bindings entry. Counts: '+str(counts))
   print('Manual review: denominator not explicitly bound',k,ref,counts,'confirm contract and set result_bindings')
