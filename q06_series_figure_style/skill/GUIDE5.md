# 异名图稿与嵌套结果

适用于原 series.py 编译、完整交付一套 SVG 和对应 PNG、独立样式文件及映射文件的情形。依据实际 output_contract 在工作区填写独立的 send.json。每个图号给出约定的目标路径和指向结果行的 JSON Pointer，并指定该行的 id、矢量和预览字段名。结果行中的三个占位值可以留空或填入准确值。样式和映射同样按指针写入。路径统一相对于交付目录，目录结构保留。示例仅示范一图。

```json
{
  "series_dir":"figures", "brief":"source.json",
  "result":{"deliverables":{"plates":[{"code":"A"}]},"config":{}},
  "panels":{"A":{"at":"/deliverables/plates/0","id_key":"code","svg_key":"art","png_key":"view","svg":"plates/a-source.svg","png":"preview/a-small.png"}},
  "style":{"at":"/config/style","path":"kit/style.json"},
  "mapping":{"at":"/config/map","path":"kit/instances.json"}
}
```

```sh
python -B "$S/dispatch.py" send.json --case /input/case.json --out trial
python -B "$S/dispatch.py" send.json --case /input/case.json --out trial --verify
```

从计划所在目录解析 series_dir 和可选 brief，保持与原 [编译流程](FORMAT.md) 一致。先复验已批准的原系列，再复制原图和样式字节。交付映射沿用已验记录，仅将每行的 svg、png 改为交付根目录相对路径。保留工作区原系列供 --previous 继续使用。试交后逐项查看真实结果，确认 JSON 路径、案例编号、图号、命名、单位和合同完整性，确认后改用 /app/output 并再次 --verify。复查依赖原系列、同一份计划和原案。已有输出目录只允许复验，另存新版本。

仅适用指针明确、结果行是对象且字段可写成字符串的合同。自动检查覆盖指针指定的位置与全部交付文件，无法解释其他字段的科学含义或自由文本。若合同有额外附件、不同版本预览、只交增量、要求其他结构或禁用相对路径，对照原 [交付流程](DELIVERY.md) 分别处理。
