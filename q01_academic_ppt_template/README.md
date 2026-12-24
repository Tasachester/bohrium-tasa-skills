# Q1 学术 PPT 模板与格式适配

## 版本

本目录发布 `adapt-research-slides` 的原始稳定版 Skill。它对应本题已确认的正式基线，保留原有 9 个文本文件和兼容入口。

## 功能

- 读取论文、图表、已有演示稿、模板和演讲约束。
- 扫描实际母版、版式、占位符、主题、页面内容和备注。
- 按页计划迁移内容，生成可编辑的 PPTX、讲稿、来源证据和修改记录。
- 使用本地 Office 导出件进行 PDF、文字、数字、字体和页面边界复核。
- 对来源定位、模板继承、输出字段和不确定性保留可追溯记录。

## 用法

进入 `skill/` 后，先阅读 `SKILL.md` 和 `GUIDE.md`。运行环境准备好后执行：

```sh
S=/skills/weekly-skill
python -B "$S/deck.py" scan --root /input --work /app/work
# 根据真实材料和 output_contract 编写 /app/work/plan.json
python -B "$S/deck.py" build --root /input --work /app/work --out /app/output --plan /app/work/plan.json
```

需要复核现有导出件时，用相同的输入、工作目录和计划执行 `check --pdf`。具体字段、证据定位、模板限制和示例见 `GUIDE.md`。

## 限制

Skill 只使用运行环境中的本地材料和工具，不分发论文、字体、模板样例或正式测试答案。自动生成的页面和讲稿必须回到原文、原始数据和实际导出件逐页核对。缺少 LibreOffice 时需要提供可信的 PowerPoint 或 WPS 导出 PDF。技术检查不能替代科研含义、图表解读、投影可读性或人工排练。
