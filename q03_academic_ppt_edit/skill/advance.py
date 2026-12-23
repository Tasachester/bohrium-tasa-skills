"""Isolated CLI extending the previous entry without editing its source."""
from contextlib import contextmanager
import sys
import enrich
import evidence10, units10, slots10, edits10

def explain(text):
    """Retain the original diagnostic and explain the corrective action."""
    s=str(text)
    if "declared signed difference contradicts source" in s:
        return "delta: check expected sign and the subtraction order. "+s
    if "blank or nonfinite source value" in s:
        return "data: use a finite decimal for each measurement. "+s
    if "[scope/metric]" in s or "[scope/scope]" in s:
        return "unsupported claim: check the measured endpoint and population. "+s
    return s

@contextmanager
def extension():
    previous=enrich.prepare,enrich.run
    def prepare(root,plan,report):
        expanded=previous[0](root,plan,report)
        if report['issues']:return expanded
        updated,trace=evidence10.review(root,expanded)
        enrich.record(report,'source_review',trace)
        enrich.record(report,'local_edits',edits10.review(root,updated))
        return updated
    def run(args,report):
        report['features']=list(report['features'])+['evidence10','slots10','units10']
        try:
            with units10.install(report),slots10.install(report):
                return previous[1](args,report)
        except ValueError as exc:
            if explain(exc)==str(exc):raise
            raise ValueError(explain(exc)) from exc
        finally:
            report['issues']=[explain(x) for x in report['issues']]
    enrich.prepare,enrich.run=prepare,run
    try:yield
    finally:enrich.prepare,enrich.run=previous

if __name__=='__main__':
    with extension():sys.exit(enrich.main())
