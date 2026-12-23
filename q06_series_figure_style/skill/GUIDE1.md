# 复用内含引用的矢量图标

确认原型是独立静态图标。使用 [原计划格式](FORMAT.md) 的 `assets` 区，每项保留含义与来源，例如 `{"source":"approved/coil.svg","meaning":"coil","svg_file":"approved/coil.svg"}`。原件与计划放在同一工作目录树下。若审批记录给出文件 SHA-256，把小写摘要写入该项 `sha256`。

```sh
python -B "$S/assets.py" layout.json --out ready.json
python -B "$S/series.py" ready.json --case /input/case.json --brief source.json --prompts prompts.json
```

检查标准输出中每个图标的原件摘要、展开的 use 实例数和图元数。对照原件核实形状、次数、位置、颜色与裁边。按 [主流程](SKILL.md) 附上原始图标与原稿，实际调用图像工具，审图后在新计划中补齐真实模型记录，再编译、回读并交付。保留 `layout.json` 与审定的原件。生成的计划将 `svg_file` 换成 `origin_svg`、原文件 `sha256` 和内联 `fragment`，可随样式传递。原件有更新时从初始计划重新核准。已批准的增补或替换直接走原版 `--previous`，勿重复展开。

仅用于 `viewBox` 明确、图形和描边均在视区内、无需裁剪的静态文件。支持本地 `#id` 引用、嵌套组、简易内联绘制属性与原编译器支持的基本图元。带 `viewBox` 的 `symbol` 在其 `use` 上须标明正的 `width` 和 `height`，仅支持居中等比适配。数值按 SVG 用户单位或 px 给出。例中若 `symbol` 内有隐含裁切、路径绘出视区、对字体或 CSS 有依赖，先回原稿单独处理。转换器不推断裁切，也不会核实科学含义、路径语法或最终渲染外观。外部引用、活动内容、渐变、样式表、文字、遮罩和布局百分比均不在此分支的适用范围。异常时核对原件，勿丢弃图层以通过检查。
