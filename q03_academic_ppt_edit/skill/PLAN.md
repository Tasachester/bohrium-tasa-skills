# 页计划与证据约定

写一个 UTF-8 JSON 文件。先选出论文的核心判断和证据，再把每一页写成一个 slides 元素。短例仅展示一页的生成接口。完整四页可运行例子见 [GUIDE.md](GUIDE.md)。修改原稿请先看 [EDIT.md](EDIT.md)，其中 title、body、notes 和 layout 可以直接从实际保存稿派生。

```json
{
  "template":"talk.pptx","count":1,"seconds":45,"audience":"工程研究组",
  "result":{"presentation":"$deck","preview":"$pdf","page_map":"$story"},
  "uncertainty":["未在其他设备复测"],
  "slides":[{
    "layout":1,"role":"question+method+result+limit","seconds":45,
    "title":"同台设备切换模式后，处理模式的中位延迟较低",
    "body":["同一台设备交替测试两种模式","对照组 36 ms，处理组 24 ms","其他设备上的效果待检验"],
    "notes":"我们关心模式切换是否缩短延迟。把两种模式安排在同一台设备上，减少了硬件差异的影响。",
    "qa":"能据此判断吞吐量吗？这里仅比较延迟。",
    "uncertainty":"单设备试测，无法估计设备间变异。",
    "finding":"measurement",
    "evidence":[
      {"file":"pilot.txt","loc":"L2","quote":"A paired test alternated control and treatment modes on one bench device.","supports":"配对条件"},
      {"file":"pilot.txt","loc":"L3","quote":"Table 1. Median delay. Control: 36 ms. Treatment: 24 ms.","owner":"paper","kind":"measurement","supports":"两组中位数及方向"},
      {"file":"pilot.txt","loc":"L4","quote":"The experiment did not measure throughput or variation across devices.","supports":"适用范围与备答"}
    ],
    "bindings":[{"key":"对照组","source_key":"Control","value":"36 ms","ref":2},{"key":"处理组","source_key":"Treatment","value":"24 ms","ref":2}],
    "accept":"同一台设备。两组中位延迟与原表精确一致。未证明跨设备效果。"
  }]
}
```

### 必需的页面信息

- template 为相对输入根的路径。count 是计划精确页数，只有上限时用 max_count。seconds 是总时长上限，页内 seconds 取正数。每页 layout 对应模板扫描结果的全局数字 id。标题可直接充当 claim，题目式标题另写 claim。body 是短句数组，仅展示图时可为空。
- 整册至少涵盖 question、method、result、limit，允许 role 用 + 合并。另可用 cover、background、summary 等。前置结果可配一页 setup 或后续解释。仅在原题明确要求片段时用顶层 excerpt=true 放宽覆盖。比较负结果、无显著差异、适用范围时保留原措辞强度。
- 每页提供 notes 和 evidence，非末页加 transition 引出下一问，可加 qa 和 uncertainty。讲解节奏估计仅用于提示超时，提问备答不计入主讲时长。accept 写独立于最终版式的验收依据，包括应保留的事实、单位、允许变换或误差及不确定性。案例提供的金标准优先，不能把自行整理的验收表说成官方答案。
- evidence 每项用 file、loc、quote 或 visual、supports。p2 是 PDF 物理第 2 页，s2 为演示第 2 页，L2-L5 为文本行。词句跨页时拆成两条。把属于本文结果的证据标 owner=paper 和 kind=measurement、analysis、demonstration、theory 或 synthesis。原文引用他人的发现标 owner=prior，概念示意用 kind=schematic。实验结果页写 finding=measurement。作者归属与证据类型由你读原文判定，程序只检查记录是否相容。
- 每个关键数字尽量写为清晰的「组别 数值 单位」，用 bindings 绑定具名数值。ref 为本页 evidence 序号，从 1 起。source_key 默认同 key，可跨语言。工具按字面核对标题、正文、讲稿及原生表格等，要求来源和展示都出现对应组合。存在换算、负号歧义、同名多时间点、数据分列或只能读图时，在 supports 中保留原始值、条件、推导过程和误差，手工复核后记录在 observation，勿伪造直接引文。
- 引用图号时选取包含原图号的原文。图像内容可用 visual 精确描述图号、面板与读图依据。PDF 图在 figure 中写 file、page、crop 和 caption，证据与裁图用相同物理页。跨页图注、补图与非标准编号须加独立定位。脚本识别 Fig. 1、图 2a、Table 2、Eq. (3) 等常见标记，不能推断裁剪区域一定含目标图。版式、原生图表、脚注和代码见 [GUIDE.md](GUIDE.md)。

### 合约映射和交付

修订任务可在 result 中使用 $version、$edits、$diff、$data，分别表示版本标识、逐项操作列表、逐页差异报告和原生数据核对报告。重跑用 request.json 和相同输入，plan.json 包含已经解析的值。局部编辑时 slides 对应实际修订稿，另用 changes.json 查前后值与原因。顶层 uncertainty 可列材料缺口和本次未验证的内容。

result 由案例实际字段名构成。$story 逐页返回主张、引证、讲解区间、核对条件、绑定和风险。$slides 包含原始页计划，$evidence 为逐页引文定位，$changes 为生成记录，$layout 为回读结构，$render 为导出检查。$deck、$notes、$pdf、$previews 分别替换为相对路径或列表。可嵌在字典或数组内，只替换完整字符串。如需更详细的叙事、单位换算、答案或指定路径，请填写实际内容并按合约交付。不要用文件名代替要求内联的答案。

成功生成后看完每页再填写 review.json。保留页号、哈希和原记录，逐页填写 observation 说明看到了什么，修正或存疑处是什么。status 按案例要求填写，如 complete。外部导出用 export_record 写明工具版本、操作及文件对应依据。finish.py 对照原输入、页面和落盘文件哈希，检查常见 JSON Schema 必填、类型、嵌套、数组长度与枚举。附加字段被禁止时按 properties 筛选。检查独立运行，字段含义、路径、复杂 schema 和容差仍需按题面复核。若脚本和题意冲突，遵照题意，说明具体差异并另行验证。
