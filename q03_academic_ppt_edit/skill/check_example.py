"""Isolated teaching example for literal directions. Does not certify a real source."""
import csv,json
from pathlib import Path
from contrasts import audit
if __name__=='__main__':
    d=Path(__file__).resolve().parent
    with (d/'example.csv').open('r',encoding='utf8',newline='') as f:
        refs=[{'quote':r['excerpt']} for r in csv.DictReader(f)]
    for item in json.loads((d/'example.json').read_text('utf8')):
        bad=[]
        results=audit(dict(evidence=refs,title=item['title']),refs,bad,[])
        status=results[0]['status'] if results else 'unresolved'
        assert status==item['expected'] and bool(bad)==(status=='conflict')
        print(item['title'],status)
