"""Local demo and repeatable negative control. Never use in place of the supplied plot."""
from pathlib import Path
import sys,subprocess,json,hashlib
from PIL import Image
def demo(root):
    root=Path(root).resolve()
    root.mkdir(parents=True,exist_ok=False)
    plot=root/"example_plot.py"
    plot.write_text('''def make_figure():
    import matplotlib.pyplot as plt
    import numpy as np
    fig,ax=plt.subplots()
    x=np.linspace(-1,1,50)
    y=np.exp(-3*x*x)
    ax.fill_between(x,y*.88,y*1.12,alpha=.25,color="#326e90")
    ax.plot(x,y,color="#14486b",lw=.18)
    ax.set(title="Synthetic response",xlabel="Distance (µm)",ylabel="Intensity")
    return fig
''',encoding="utf8")
    for extension in ("tiff","pdf","eps"):
        req=dict(case_id="demo-"+extension,file_name="panel."+extension,format=extension.upper(),width_mm=105,
                 height_mm=75,color_mode="RGB",min_line_width_pt=.5,allow_transparency=False,max_file_size_mb=3)
        if extension=="tiff":req.update(dpi=450,compression="lzw")
        else:req.update(embed_fonts=True,forbid_type3=True,require_vector=True)
        spec=root/(extension+".json");spec.write_text(json.dumps(req,indent=2),encoding="utf8")
        out=root/extension
        cmd=[sys.executable,"-B",str(Path(__file__).with_name("export_artwork.py")),str(spec),str(plot),str(out)]
        subprocess.run(cmd+["--review",str(root/("view-"+extension))],check=True)
        artifact=out/req["file_name"]
        read=lambda p:json.loads(p.read_text(encoding="utf8"))
        rep=read(out/"preflight.json")
        if not rep["all_pass"] or hashlib.sha256(artifact.read_bytes()).hexdigest()!=rep["measurements"]["sha256"]:
            raise ValueError("expected a passing report bound to the saved bytes")
        if extension=="tiff":
            wrong=root/"wrong-tag";wrong.mkdir()
            with Image.open(artifact) as im:
                if im.size!=(1860,1329) or im.tag_v2[259]!=5:raise ValueError("wrong pixel dimensions or codec")
                im.save(wrong/artifact.name,dpi=(90,90),compression="tiff_lzw")
            rc=subprocess.run(cmd[:-1]+[str(wrong),"--verify-only"]).returncode
            check=read(wrong/"preflight.json")
            if rc!=1 or check["checks"]["dpi"]["pass"] or check["all_pass"]:raise ValueError("bad tag not detected")
    print("Three round trips and the intentional TIFF rejection completed.")
if __name__=="__main__":demo(sys.argv[1])
