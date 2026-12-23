# 阶段图编译器

使用 Python 3.9+，预览用 Pillow 及 CairoSVG 或 PyMuPDF。实际可用版本见 inventory.json。资源路径相对于计划文件，把使用的素材和真实模型输出复制到工作区，保留输入来源。下面是接口示例，只有拿到真实生图结果并读图后才能填写 model。不能把示例文字当作审图证据。

```json
{"revision":1,"authority":"reference p1","style":{"font":"Helvetica","px":22,"icon":116,"stroke":3,"colors":{"paper":"#FFFFFF","ink":"#122841","arrow":"#008478","a":"#EFBB42"}},
"assets":{"a":{"source":"ref.svg object A","meaning":"indicator","fragment":"<circle cx='50' cy='50' r='44' fill='{a}'/>"}},
"figures":[{"id":"panel1","title":"Two stages","source":"input.svg","count":2,"direction":"LR","canvas":[740,320],"order":["a","a"],"nodes":[{"id":"pre","asset":"a","label":"Before"},{"id":"post","asset":"a","label":"After"}],"expected_edges":[["pre","post"]],"edges":[["pre","post"]],"model":{"file":"edited.png","tool":"实际工具","review":"实际观察"}}]}
```

```sh
python -B "$S/series.py" layout.json --case /input/case.json --brief source.json --out figures
python -B "$S/series.py" --verify --case /input/case.json --brief source.json --out figures
```

示例生成 figures/panel1.svg、panel1.png，以及 mapping.json、style.json、series.json 和 audit.json。前两份 JSON 分别可映射为 `@json:figures/mapping.json` 与 `@json:figures/style.json`。系列清单保留模型来源，交付可移植配置时一并提供获准的依赖，或保留内联 fragment 与可解析素材来源，按案例约定命名。

- 顺序和 count 独立从原图核对。orientation 由 direction 指定 LR、RL、TB、BT，任意拓扑用 custom 配每节点 xy 与 label_xy。坐标为原尺寸像素，标签给基线，可显式换行和设置 align 为 start、middle 或 end。expected_edges 从原稿独立抄录，实际 edges 用有序 ID 对，只有明确为单链时可用 linear_chain 布尔真替代 expected_edges，双向、抑制、虚线及折线路径须按原例在工作副本改绘，不能简化语义。
- fragment 是 100 × 100 局部坐标内的静态 SVG 基本图元，颜色占位按 colors 键替换。file 可读同格式的本地矢量片段。保留绘制比例。复杂素材不要强制转为基本图元。estimate 仅用于预警，中文务必确认环境字体和预览。盒子相交或越界先核对定位和文本宽度，再重新安排空白，禁止删节点。
- 仅锁样式并整套重绘时，将上一轮 style.json 相对路径填在顶层 lock，沿用原 style、assets、revision、authority。只增补或替换 figures 中获准条目，换新输出目录，模型结果逐张核实。样式偏移会停止。此工具验证定义、顺序与渲染，不会识别未经人工或模型复核的科学图像语义。

## 独立依据和出图顺序

1. 读案例、工单和原稿。若案例未以结构化字段描述每图，先把原图位置与科学约束写入工作区 `source.json`。字段按证据填，不猜未给的信息。下例对应上方两节点语法，仅说明格式。
```json
{"source":"input.svg: original labeled stages","figure_count":1,"allowed_assets":["a"],"figures":[{"id":"panel1","direction":"LR","node_count":2,"asset_mapping":{"pre":"a","post":"a"},"asset_counts":{"a":2},"labels":["Before","After"],"edges":[["pre","post"]]}]}
```
2. 再写布局，不填虚构的 model。按 SKILL 第 3 步生成提示草稿，检查每图共用的样式段、对象次数与有向边。可在图内附 preserve、legend、protected_regions、notes 帮助约束模型。原稿中 LR/RL/TB/BT 表示读图顺序，不等价于箭头方向。边必须显式按起点→终点给出；区分“左侧节点指向右侧”和“横排但反向反馈”。把同一素材的真实源文件与固定样式段一并附给图像工具。先核对代表图，之后锁定母版。只有核验实际模型结果后才填 model.file、tool、review，另留输入引用和调用记录。
3. 运行上面的编译、回读命令。默认会读取存在的 /input/case.json。脚本检查顶层及 requirements、input、inputs、constraints 中能识别的 figures、figure_count、allowed_assets、asset_counts 及同名样式字段；figures 可为对象列表或按图 ID 索引的对象。节点可列 id、asset、label、meaning。若案例已完整表达依据，可省去 --brief；生成和回读参数要一致。冲突先回原稿查明原因，不准放松约束来通过校验。
4. audit.json 记录实际读出的图形中心、顺序、标签、每阶段的素材标识与定义摘要、实例计数、有向边及文件摘要。检查 case_checks、brief_checks 的 verified_fields，逐条核对未覆盖要求；unparsed_figure_or_style_fields 只是提示，不是完整缺项表。程序能检查本编译器产生的图元、箭头轴线和尖端，不能证明图像模型已运行，也不能读懂自由文本、核验科学结论或保证系统字体不回退。必须目视复核 PNG、来源和模型原图。长标签、复杂连接和保护区按原图另行处理，不得简化成单链。

## 增补或替换：旧图不重绘

上一版目录必须含 series.json、style.json、mapping.json 和各图 SVG/PNG。在新计划 delta.json 中只放变化的完整图对象，如 `{"update":{"add":["C"],"replace":["B"]},"figures":[…]}`（省略号须换成 C、B 对象）。省略 style、assets、authority、revision 则从上一版继承；新图或替换图都要有本轮真实模型证据。准备提示时也传 --previous。若实际任务要求新增素材或改变样式版本，先建立新的完整规则和审批依据，不得混进本次锁定增量。

```sh
python -B "$S/series.py" delta.json --previous figures --out figures_v2 --case /input/case.json --brief source_v2.json
python -B "$S/series.py" --verify --out figures_v2 --case /input/case.json --brief source_v2.json
```

未列入变更的图按上次清单核对 SHA-256 后原样复制；不需要再次读取旧图的模型输出。审核 audit.json 的 unchanged 是否与准许范围吻合。若旧版只有一般来源图，没有本工具生成的系列清单，则按原稿单独建账、保留原件与哈希，不能把“重新画得像”记作“未改变”。


## 复用指定图标与预览检查

若案例给出独立的静态 SVG 图标，可直接用下列资产项代替对应的 fragment。不要把一整幅科研图交给图标入口。

```json
{"a":{"source":"approved/icons/indicator.svg","svg_file":"icons/indicator.svg","meaning":"indicator"}}
```

- svg_file 和 file 二选一。file 仍是局部 100×100 的片段。svg_file 读取独立 SVG 的正尺寸 viewBox，在局部 100×100 框内按原宽高比等比缩放并居中，保留源图元的用色、描边和变换；默认不附加新轮廓。仅支持自含 g、circle、path、line、ellipse、rect、polygon、polyline，无外链、动画、渐变、裁剪、CSS 依赖、文字或位图；仅支持默认的 xMidYMid meet 适配。复杂原型需按原稿单独编辑，不能丢弃不支持的元素。需要调色时先按批准的角色色处理工作副本，记录到 source，保留原件。
- 编译后 style.json 内含可复用的 fragment 和原文件 SHA-256；如另有独立存档摘要，可先把小写十六进制值填入资产 sha256，编译时强制比对。--previous 的增量使用已锁定的内联原型，不再从移动或已更新的源路径获取不同版本。
- --prompts 会对整套计划（增量合并旧账后）核对可识别的 case/brief 约束与替换清单，再只为变化图准备提示。结果中的 preflight 说明结构化校验范围，不是历史模型调用证据。事前与成品均识别整型像素对 canvas；自然语言指定的比例、视角和纹理须另核。
- audit.json 的 figures[].visible 为每个图标、非空文本行、箭身中点附近的非纸色像素边界，坐标为左、上、右、下，右/下不含端点。区域完全不可见即停止，先查字体/前景色/覆盖关系，不得篡改原文绕过。其他对象占位、颜色接近、局部缺笔、替代字形和科学含义须对照实际预览复核；它不是 OCR 或自动图像识别。

## 从准备提示到成品核对

- 先将源图标放到布局文件相对路径，再运行 --prompts。此时已读取原图元并核对资产 sha256 与 lock。模型输出保存在工作区后，将可取得的原文件摘要填入 model.sha256。若文件替换或错配，先回查实际模型记录。
- 对已审批风格可在独立 brief 里填写 style_sha256，即整份 style.json 的规范 JSON 摘要。asset_sha256 是按资产键索引的完整资产定义摘要，包含来源、含义和片段。均用 UTF-8、递归按键排序、不转义中文、无缩进和额外空格的 JSON 求 SHA-256。不要用当前待验计划自签。只有原文件摘要与定义摘要的用途分别明确时才使用这些可选字段。
- 例：`{"source":"approved layout, panel A","figures":[{"id":"A","nodes":[{"id":"sample","asset":"a","label":"Dose","xy":[140,100],"label_xy":[140,170],"align":"middle"}]}]}`。给出 nodes 即列出完整顺序，xy 为中心，label_xy 为首行基线锚点，单位为 SVG 坐标。核对文本实际位置、对齐方式、原型、箭头形状及对象数量。未解析字段须回查。
- 每次审核会把最终 SVG 临时重渲染，并将各 RGBA 通道逐像素与交付 PNG 比较。原件只读。同一环境固定字体和渲染后端，跨引擎出现差异时先查依赖与字形，再在目标环境重建并复核。图像相符只证明预览与 SVG 一致，仍须判断模型输出与源图语义。
- --previous 复用时若提供了 audit.json，会核对样式、图件映射和重放计划的历史摘要。旧版审计字段不同，跨版本请保留完整旧目录，在新目录按原件复核后再批准。
