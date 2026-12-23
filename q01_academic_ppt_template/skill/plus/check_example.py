"""Isolated teaching example for literal directions. Does not certify a real source."""
import csv,json
from pathlib import Path
from contrasts import audit
if __name__=='__main__':
    import io
    sample_csv='excerpt\n"Quartz: 8.4 mg. Basalt: 11.7 mg."\n'
    examples='[\n  {\n    "title": "Quartz has a lower mass",\n    "expected": "consistent"\n  },\n  {\n    "title": "Quartz has a higher mass",\n    "expected": "conflict"\n  },\n  {\n    "title": "Basalt 比 Quartz 更重",\n    "expected": "consistent"\n  },\n  {\n    "title": "Quartz 的质量高于 Basalt",\n    "expected": "conflict"\n  }\n]\n'
    refs=[{'quote':r['excerpt']} for r in csv.DictReader(io.StringIO(sample_csv))]
    for item in json.loads(examples):
        bad=[]
        results=audit(dict(evidence=refs,title=item['title']),refs,bad,[])
        status=results[0]['status'] if results else 'unresolved'
        assert status==item['expected'] and bool(bad)==(status=='conflict')
        print(item['title'],status)
