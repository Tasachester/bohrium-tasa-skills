"""Synthetic smoke test and an example of the Python API. Never uses real case files."""
import json, tempfile, shutil
from pathlib import Path
from desk import dump, read, execute, open_table, ANALYSIS
here=Path(__file__).resolve().parent

def demo(work):
    root=work/'input'
    root.mkdir()
    shutil.copyfile(here/'example.csv',root/'example.csv')
    dump(root/'case.json',dict(case_id='synthetic',output_contract={
        'result_schema':{'required':['case_id','main','status','source','uncertainty']},
        'required_files':['checked.csv','notes.md']}))
    (root/'task.md').write_text('Demonstration of the published example recipe.',encoding='utf8')
    rows,trace,fields=open_table('example.csv',root)
    assert fields['reading']['decimal_tokens']==13 and rows[-1]['reading']=='ND'
    recipe=read(here/'example.json')
    order=dict(recipe=recipe,files={'checked.csv':'clean.csv','notes.md':'@report'},
               result=dict(main='$value',status='example',source='example.csv',uncertainty=recipe['limits']),
               report='Example only. {{ $value }}. Rows kept {{ @json:run/quality.json#/output }}.')
    if ANALYSIS:
        recipe.pop('describe')
        order['summaries']=[dict(by=['arm'],units={'reading':'V'})]
        selector={'in':'descriptive.json','where':{'/field':'reading','/group/arm':'Test'},'get':'/mean'}
        expected=5.5
    else:
        selector={'in':'eligibility.json#/by_metric','where':{'/field':'reading'},'get':'/eligible'}
        expected=12
    order['select']={'value':selector}
    order['bulk']=[dict(fields=['sample'],rule=recipe['rules'].pop('sample'))]
    dump(work/'order.json',order)
    rev=execute(order,root,work/'w',work/'out')
    assert read(work/'out/result.json')['main']==expected
    assert str(expected) in (work/'out/notes.md').read_text(encoding='utf8')
    assert read(rev/'run/quality.json')['output']==13
    print('Example only. Selected value',expected,'retained 13')
    # A bad join must fail even when the desired field happens to exist elsewhere.
    from desk import index
    for unwanted in (['missing','ambiguous'] if ANALYSIS else ['missing']):
        selector['where']={'/field':'reading' if unwanted=='ambiguous' else 'missing'}
        try:index(rev/'run',order['select'])
        except ValueError as exc:
            if 'matches' not in str(exc):raise
            print('Correctly refused',unwanted,'selector')
        else:raise AssertionError(unwanted)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as t:demo(Path(t))
