"""Smoke test for a read-only mount: synthetic input, no login, no downloads."""
import json, os, sys, subprocess, tempfile
from pathlib import Path
from scipy import stats
import numpy as np


def check():
    here=Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        env={**os.environ,"MPLCONFIGDIR":str(root/"mpl"),"XDG_CACHE_HOME":str(root/"cache")}
        def execute(script,*args):
            subprocess.run([sys.executable,"-B",here/script,*args],check=True,env=env)
        execute("run.py",here/"example.json","--root",here,"--out",root/"demo")
        execute("verify.py",root/"demo","--example")
        result=json.loads((root/"demo/tests.json").read_text())[0]
        expected=stats.ttest_ind(np.arange(3,9),np.arange(1,7),equal_var=False)
        np.testing.assert_allclose([result["effect"],result["statistic"],result["p"]],
                                   [2,expected.statistic,expected.pvalue],rtol=1e-10)
        recipe=json.loads((here/"example.json").read_text())
        recipe["tests"][0]["unit"]="mV"
        cfg=root/"wrong.json";cfg.write_text(json.dumps(recipe))
        execute("run.py",cfg,"--root",here,"--out",root/"mismatch")
        bad=json.loads((root/"mismatch/report.json").read_text())
        if bad["status"]!="partial" or bad["tests"][0]["p"] is not None:
            raise ValueError("unit mismatch was not blocked")
        print("PASS: Welch reference, chart ledger and unit-mismatch abstention.")


if __name__=="__main__":
    check()
