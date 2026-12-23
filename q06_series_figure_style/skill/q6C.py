"""科学标签按节点身份核查。指定 node_register 为独立 UTF-8 CSV 文件路径，列为 panel,id,asset,label。逐图比对节点与文字和素材，拦截等数量互换、缺号和重号。"""
def check(p,root):
 from handoff import inside
 import csv,unicodedata
 if not p.get('node_register'):return
 def norm(x):return unicodedata.normalize('NFC',x).strip()
 with inside(root,p['node_register']).open(encoding='utf-8-sig',newline='') as f:
  records=list(csv.DictReader(f,strict=True))
 original={(x['panel'],x['id']):(x['asset'],norm(x['label'])) for x in records}
 actual={(f['id'],n['id']):(n['asset'],norm(n['label'])) for f in p['figures'] for n in f['nodes']}
 if len(original)!=len(records) or original!=actual:raise ValueError('source node register mismatch '+str([k for k in set(actual)|set(original) if actual.get(k)!=original.get(k)]))
