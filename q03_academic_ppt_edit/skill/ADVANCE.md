# 在相同输入上核查数据、模板和证据

需要核对百分比差、模板占位符或讲稿前提时，读 [计划与数据格式](ENHANCED.md)，以 advance.py 代替其中的 enrich.py。原入口仍可独立运行。开始前记录案例要求、原始文件摘要和允许修改的对象。仅使用获准的本地材料。

```sh
python -B "$S/advance.py" lint --root /input --plan /app/work/plan.json --work /app/work/preview --out /app/preview
python -B "$S/advance.py" produce --root /input --plan /app/work/plan.json --work /app/work/verified --out /app/output
```

按步骤执行，前一步有错误时先处理问题，重跑用新目录。每条命令单独启动进程。检查工作目录的 enhanced.json、expanded.json 以及输出的原生数据。没有 LibreOffice 时按 [原版操作](GUIDE.md) 使用真实 Office 导出，再运行 advance.py check，保持与 produce 相同的工作目录、素材、计划和输出路径，并传入 --pdf 真实成稿导出件。局部修改同时传入 --before-pdf 同一引擎的原始导出件。检查 enhanced-check.json 和渲染画面，逐页填写 review.json 后再运行原 finish.py。不得把初次退出非零、未经审阅的文件或缺少来源的结论当成完成。

## 必查证据

- 手写表格操作也检查行名。若首列行名、列名能与本页完整引用的 CSV 或 TSV 一一对应，核对数值与原始单位。记录见 local_edits.bindings。合并区域、列名不匹配、局部引用和跨表换算需要手动核查。短文本指出历史资料存在例外时，新增讲稿或文字不可推广至所有历史资料。规则只覆盖有限的中英表述。

- 对同一终点的两组百分数，正文和讲稿可以写出相差多少个百分点。必须同时有明确的组名、方向、数值和同页实测证据。优先用 [差值指令](ENHANCED.md) 处理多终点资料。不同分母、转换单位、多个比较或来源含糊须另查。不能由差值推出显著性。
- source_review.linked 记录新增定位。仅在本页已引用的短篇 TXT 或 MD 中查找明确的时间或相同初始条件，限 160000 字节和短行。多处冲突、不同研究混用、复杂否定和图像材料须人工查证。同一时间未必对应同一实验。
- 新稿讲稿中单独可分离且没有引文支持的相同起始条件，会改为待核对的问题并在 source_review.revisions 保留前后原文。若任务要求逐字保留，先核对原稿和定位，使用原始入口保留原文，并在限制中记录争议。显式编辑不得擅自扩展权限。source_review.retained 记录传入原稿中需复核的可疑前提，原稿未批准修改部分不动。其他未决声明需依据原始材料修订后再生成。
- 自动布局只对角色唯一且缺失有效矩形的模板文本占位符尝试恢复。查看 recovered_slots 与 structure.json，核对标题、正文、实际页边界、换行、母版与主题。歧义、显式指定、隐藏、旋转等复杂场景应检查保留或回退情况。
- 可独立运行 probe10.py 核对原生生成、权限保护和恢复。它与历史 probe.py 的区别仅在越权报错断言，按实际页号和 plan.allowed_pages 验证。错误诊断保留原文，新增说明供定位。

没有告警也须查原始研究、图注与讲稿。工作簿写入依赖 XlsxWriter 的具体实现，升级后须用实际数据重新核验。
