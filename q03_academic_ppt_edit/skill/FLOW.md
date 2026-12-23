# R11 的局部编辑入口

本版支持 联合定位、表图同源同步、多轮编辑与回退。原有 [R10a 说明](ADVANCE.md)和所有旧入口继续可用。先读取任务要求和真实文件，再用 deck.py scan 清点原稿、页序、组合、对象 ID 和摘要。没有原件、授权或足够证据时列出缺口，不要自行猜测。使用独立进程，根目录与输入、工作区和输出区分开。

```sh
python -B "$S/flow.py" lint --root /input --plan /app/work/plan.json --work /app/work/test --out /app/work/preview
python -B "$S/flow.py" produce --root /input --plan /app/work/plan.json --work /app/work/run --out /app/output
```

沿用原计划的 case_id、输出合同、时间、页序、证据、允许列表及 starter_sha256。若缺少 LibreOffice，按 [原流程](GUIDE.md) 实际导出，再以 flow.py check 传入相同参数及 --pdf 成稿导出件。局部修订另传 --before-pdf 相同引擎同版本的原件导出。检查 enhanced.json、expanded.json、enhanced-check.json 和输出中的逐页记录。命令非零只作部分交付。人工查看页面、源材料和讲稿后，填写原 review.json 并运行 finish.py。确认 result.json 保留原 case_id、全部要求和实际路径。下面均为语法示意，不附任何案例结果。

## 联合定位

在 edits 中使用 {"op":"locate","title":"原页标题","page":3,"shape":8,"group":[11,9],"edit":{"op":"cell","row":2,"col":2,"old":"12","new":"15","reason":"按原表更正"}}。标题按原稿精确匹配，group 为从外至内的组合 ID 链，空数组限定顶层。未指定 page 且仍有多个匹配时返回候选页，须人工指定页码或唯一 ID。明确页码、标题、对象或路径冲突时阻止编辑。protected_objects 和 locked_objects 可保护整个祖先或单个单元格，原有页面、对象和备注约束同时生效。

## 表图同源同步

在 edits 中使用 {"op":"sync_region","page":3,"table":8,"chart":12,"unit":"%","data":{"file":"readings.csv","sha256":"源文件摘要","category":"类别","columns":["结果 (%)"]},"reason":"同步修订后的实测数据"}。CSV 或 TSV 的首列键须与原表第一列一一对应。手写同页完整原始引文，值列使用数字且列名含单位，图表系列名须匹配。源表顺序可以不同。更新选中列的全部数据行，按原表次序同步同页图表。查 bindings 的来源行、旧值、新值、公式及嵌入工作簿摘要。不会删除目标之外相同的合法数字。无原生表头、合并单元格、缺失行或多工作表请先人工消歧。

## 多轮编辑与回退

顶层选定唯一 transaction_id，edits 中使用 {"op":"linked","page":3,"links":[{"old":"Figure 1","new":"Figure 2","shapes":[12],"notes":true},{"old":"旧来源","new":"新来源","shapes":[13],"notes":true}],"reason":"按更正材料同步编号与出处"}。每项只改列出的文本框和明确允许修改的备注，每个旧串应唯一。手写各页的新增证据和被影响的对象，其他引用页也应各列一条。范围不清、同义改写、图像内编号或多处重复时，先人工确认。

每轮独立工作区。查看工作区 before.pptx、transaction.json 中的 before、after、events、changed_parts 和退出状态。相同命令在相同目录重放会校验哈希并返回既有阶段退出码，不改文件。工作区和原件必须保留。用 versions.py restore 加副本路径、before 的 SHA-256 及新的目标路径恢复，绝不覆盖原件。第二轮显式复制第一轮确认稿到新输入，并在新计划指定新摘要、轮次及允许范围。上次未能生成收据或授权变更时先查原因，换工作区重新执行。

## 局限

使用原有 Python 依赖。需 Python 3.10 以上、python-pptx、Pillow、lxml、XlsxWriter。成对比对使用 PyMuPDF。图表必须是软件支持的单图层原生图表，复杂公式、转置键、图像、不同分母、重复行、特殊单位换算需先确认。模板和学术主张仍需核对。不能凭不同引擎间像素变化推断编辑越界。原包的文件和依赖说明见 [GUIDE.md](GUIDE.md)。
