# 按指定元素提取 SVG 样式

对照案例确认参考图中哪些元素可代表常规文字、纸色、箭头或图标。先排除定量图例、热图、强调特例以及科学含义不同的颜色。只有在原计划可修改时使用本步骤。对锁定版本或增补任务用原来的 `--previous`。位图仍按原流程取均匀色样。

在工作区保存 `reference.json`，`file` 相对于此文件。角色和元素 ID 按实际原稿填写。例如

```json
{
  "file": "ref.svg",
  "roles": {
    "font": "caption",
    "px": ["caption", "caption2"],
    "weight": "caption",
    "colors.ink": "caption",
    "colors.paper": "bg",
    "colors.arrow": "edge@stroke",
    "stroke": "outline",
    "colors.accent": "badge"
  },
  "protected_colors": ["intensity"],
  "locked": ["icon"]
}
```

- 只列需迁移的角色。元素 ID 不带井号。颜色默认取填色，`@stroke` 取描边。线宽 `stroke` 默认取基础轮廓宽，从同一编译器的箭身反推时改用 `edge@shaft`，按原公式除以 1.45。多样本必须一致，冲突需核实后指定正确角色。可选 `sha256` 绑定已批准的原图文件。
- `locked` 使用 `font`、`px`、`weight`、`stroke`、`colors.ink` 等样式路径。把人工确认的量值色键全部列入 `protected_colors`。参考配置、布局顶层、布局 style 中的两份清单分别取并集。若同一色键兼有量值和装饰用途，先暂停，依据原稿独立确认语义。程序无法从颜色本身判断意义。
- 只读取静态 SVG 中明确声明的属性，支持父级继承和行内 style。文字要求单一字族，颜色用实色十六进制或整数 rgb()。字号和线宽用同一显示比例下的像素或用户单位，先人工核对根 viewBox 和物理尺寸。样式表、动态元素、透明色、渐变取样、带变换的宽度或相对字号需另行复核。

```sh
python -B "$S/stylematch.py" layout.json reference.json --out ready.json
python -B "$S/series.py" ready.json --case /input/case.json --brief source.json --prompts prompts.json
```

输出须为原计划同目录的新文件，保留相对路径。保存标准输出中的每个采样 ID、属性、前后值及文件摘要。仅替换明示的样式项和已有色键，原本写死在独立图标中的色值无法自动随色板改变。复核共享色键对其他对象的影响。检查目标环境字体、标签宽度、模型审图和渲染预览，再按原流程编译回读。案例若有更高优先级要求，预先锁定并从 roles 排除。
