## 分组样本量核对

在引文中保留组名和口径，在标题、正文、讲稿与答疑中使用与原文一致的组名。例如原文为 `Oak (n=23), Ash (n=17)`，写成 `Oak (n=17)` 会在生成前报告所在页、字段、原分母及证据位置。也支持“甲组样本量为23、乙组样本量为17”。沿用原版 scan、lint 和 produce，不需要新增参数。

检查生成计划中每页的 `sample_attribution`。consistent 只说明该名称在引用的原句中有唯一且一致的人数。跨语言别名、同组多随访时间、合并组、假设或疑问句可能需要人工复核。遇到 review 时对照原始分组和终点，再在逐页复核表写清分母与时点。保留整句引文以免截去限定条件。


## 核对 PDF 裁图和图注

原图的外框、图例或嵌入图接近裁剪线时，可在对应的 figure 内填 `"protect_edges":true`。对非旋转 PDF，程序会找出至少九成在框内且仅被切去几个磅的矢量描边和嵌入图。允许扩大时保留原边界和新边界，若会带进新文字则要求手工处理。查 panel_checks 中的 edges，并逐边核对原图。像素图内部、裁掉大块内容、紧贴邻图等情况仍需人工确认。

沿用 scan、lint 和 produce。先看原页图注及其几何位置。引用页下的 `figure` 保持原来的 file、page、crop、caption 字段。当相邻图同号、正文交叉引用干扰或展示图注已翻译时，增加 `"source_caption":"Figure 3. Original panel title."` 并把同一行原文完整放进同文件、同物理页的 evidence.quote。原文示例仅说明格式。source_caption 要逐字抄录，展示用 caption 可以翻译。

检查输出 plan.json 各页的 panel_checks。程序用 PyMuPDF 逐行读图号、图注和裁图几何位置，判别框内其他图注及明显距离错配。located 仍需核实坐标、图例与条件。双栏跨行、图片式图注、旋转、重复标签及缺少 PyMuPDF 时，按 review 回看原图。已在原页核实的特殊排列可写 crop_review，程序保留理由和风险。


## 图表自动回到模板空位

只有一个共享内容区且允许重新分栏时，auto_fit 也能处理单图表与正文。保留原正文占位符，在右侧生成可编辑表格或独立图形，fit_report 中 figure_slot 为 null。若题目要求图表也必须绑定专用槽位，先指定 slots.figure，此时绝不自动改用分栏。

有左右两个内容占位符、左栏为正文、右栏为单图或单表时，可在计划顶层设置 `"auto_fit":true`。按原入口运行。若 figure.box 或 boxes.figure 越界、压住正文、标题、页脚或固定装饰，程序在合法的另一占位符内查找空间，保留原生对象、字号、内容和模板。明确指定 slots.body 与 slots.figure 可以锁定对应关系。逐页 `"auto_fit":false` 可保留有意的叠放。

每页输出计划中的 fit_report 保存原位置、目标位置、占位符和避让区，单位为磅。缺少可用空位时更换真实版式或缩短图注。多图、分组、背景装饰和文字实际宽度仍需看渲染。不要用自动移动处理指定对象不能改变的起始稿。


## 时长不足时把次要解释移入备答

需要保留原稿且允许分层讲解时，在计划顶层填 `"pace_notes":true,"speaking_rate":{"words":125,"han":220,"pause":2}`。逐页填完整 notes，将可省的独立句同时列入 optional_notes。把结论成立的条件、主要结果等核心短语列入 keep_spoken。停顿单位是秒，语速按实际讲者调整。

示例片段为 `{"seconds":7,"notes":"Only one site contributed data. The appendix describes the building and its location in more detail.","keep_spoken":["Only one site"],"optional_notes":[{"text":"The appendix describes the building and its location in more detail.","priority":1}]}`。实际使用前须核对原文。priority 为 0 至 100 的整数。优先移动较小值，同级优先移动能节约更多时间的句子。

先处理各个固定页，再处理共用时长的自动页。移动后原句进入 qa，保留原有备答和过渡。剩余时间沿用原始算法分配，必讲内容仍超时会退回。检查 plan.json 的 pace_report，确认原文、转场和逐页时间，再实际试讲。可选句由作者判定，程序不推断可删事实，估时不代替录音。


## 在原稿内只改指定文字与备注

案例已有起始 PPTX，且要求保留指定页或对象时，先 scan，读取工作目录中的 F*-starter.json。按原本页序写全 slides，每页保留证据、版式、讲稿及最终要出现的标题和正文。顶层 template 写指定模板，starter 写实际起始稿。只在需要原位改稿时添加 edits，再按原命令 lint、produce、check、finish。没有 edits 时沿用完整重建流程。

例如 `"starter":"talk.pptx","edits":[{"op":"text","page":2,"shape":3,"before":"Pilot results","after":"One site contributed data"},{"op":"notes","page":2,"before":"We sampled all sites.","after":"Only the first site contributed data."}]`。内容仅示意。页码从 1 起，shape 为原稿对象 ID。每次替换一个唯一且完整的文本 run，保留样式与关系。after 要与改后页计划中对应标题、正文项或讲稿字段一致。需精确定位文本片段时读取原稿中对应页的 XML。原图表继续按 PLAN.md 标注，同页多图加 starter_shape 指明图形 ID。

检查 changes.json 中 scoped_verification 的变化清单、其余部件数和还原核对。原稿页数、布局或占位符不符，分组内文字、合并跨 run 替换、插入新备注页、数字签名、图表及公式改写等情况应报告限制。原有图片的来源与可见裁切、编辑后字体和文字是否放得下都要人工对照。仅在允许整体重做时使用原有迁移模式。
