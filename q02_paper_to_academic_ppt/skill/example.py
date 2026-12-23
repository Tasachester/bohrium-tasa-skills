"""Create ONLY an isolated teaching fixture. Run outside official cases."""
from pathlib import Path
import sys,json
from pptx import Presentation
from pptx.util import Pt

def sample(root):
    root=Path(root)
    root.mkdir(parents=True,exist_ok=False)
    src=root/"input"
    src.mkdir()
    def save(p,data):
        p.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    source=[
        "We asked whether response time varied with mode on the same device.",
        "A paired test alternated control and treatment modes on one bench device.",
        "Table 1. Median delay. Control: 36 ms. Treatment: 24 ms.",
        "The experiment did not measure throughput or variation across devices."
    ]
    (src/"pilot.txt").write_text("\n".join(source),encoding="utf8")
    save(src/"case.json",dict(case_id="synthetic-delay",slide_count=4,seconds=100,
         output_contract={"presentation":"path","preview":"path","pages":"records","limitations":"array"}))
    prs=Presentation()
    prs.slide_width=Pt(960)
    for i in (0,1,3):
        for s in prs.slide_layouts[i].placeholders:
            if s.placeholder_format.idx in (0,1,2):
                s.left,s.top,s.width,s.height=Pt(s.left.pt*4/3),s.top,Pt(s.width.pt*4/3),s.height
    prs.save(str(src/"talk.pptx"))
    def row(lid,role,title,body,notes,to,num,accept,kind):
        return dict(layout=lid,role=role,title=title,body=body,notes=notes,transition=to,seconds=25,
                    accept=accept,evidence=[dict(file="pilot.txt",loc="L"+str(num),quote=source[num-1],
                    kind=kind,owner="paper",supports=title)])
    rows=[
        row(0,"question","Can a mode change shorten delay?",["A single-device pilot"],
            "The decision is whether the mode deserves a broader trial.",
            "First, what stayed fixed?",1,"Name the tested outcome, without a causal claim.","context"),
        row(1,"method","Both modes ran on the same device",["Alternate control and treatment","Compare median response time"],
            "Pairing keeps the hardware fixed. It leaves order effects worth checking.",
            "Here is the magnitude of the observed difference.",2,"One paired device.","analysis"),
        row(3,"result","The treatment median was lower",["Table 1 compares delay across modes."],
            "Read down the delay column. A smaller value means the response arrived sooner.",
            "That comparison has a narrow scope.",3,"Control 36 ms and treatment 24 ms. No rounding.","measurement"),
        row(1,"limit","The pilot answers a latency question",["Throughput remains unknown","Repeat on other devices before rollout"],
            "This is a proposal for replication. The pilot cannot tell us how much devices vary.",
            "",4,"State what was not tested.","context")]
    rows[2].update(finding="measurement",
        figure=dict(table=[["Mode","Median delay"],["Control","36 ms"],["Treatment","24 ms"]],
                    caption="Table 1. Pilot medians",box=[505,159,393,230],pt=18),
        bindings=[dict(key="Control",value="36 ms",ref=1),dict(key="Treatment",value="24 ms",ref=1)],
        qa="Does this test cover throughput? Only latency was compared.")
    rows[2]["evidence"].append(dict(file="pilot.txt",loc="L4",quote=source[3],supports="Q&A"))
    rows[3]["uncertainty"]="No throughput or between-device estimates."
    save(root/"plan.json",dict(template="talk.pptx",audience="device engineers",count=4,seconds=100,
         footer="Pilot study     {n} / {N}",slides=rows,style={"title_color":"183957","body_color":"18465B"},
         result=dict(presentation="$deck",preview="$pdf",pages="$story",limitations=[source[3]])))

if __name__=="__main__":sample(sys.argv[1])
