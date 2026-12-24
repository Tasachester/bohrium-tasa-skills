# 导出、复核和排错

## 运行环境

脚本读本地材料，不调用外部服务。只执行可信的作图脚本。使用 Python 3.10+、Matplotlib、NumPy 和带 libtiff 的 Pillow。PDF 首选 PyMuPDF。备用路径用 pypdf 或 PyPDF2，加 pdftoppm 或 Ghostscript。EPS 解译需要 Ghostscript，寻找 gs、gswin64c 或 gswin32c。PDF 设备灰度、CMYK 转换也需要 Ghostscript。作图脚本自己的数据、字体和第三方库必须可用。

开发环境验证过 Python 3.12、Matplotlib 3.10.8、NumPy 2.3.5、Pillow 13.0.0、PyMuPDF 1.26.7、pypdf 6.21.4、Ghostscript 10.08.0。使用方可从 PyPI 和操作系统包管理器准备依赖。评测时先查看已有工具和资源清单，选有依赖的解释器。无需联网运行。

```sh
python -B -c "import matplotlib,numpy,PIL,shutil,importlib.util as u;print(matplotlib.__version__,numpy.__version__,PIL.__version__,u.find_spec('fitz'),u.find_spec('pypdf'),shutil.which('gs'),shutil.which('pdftoppm'))"
# 仅在允许安装的自有环境中
python -m pip install matplotlib numpy Pillow PyMuPDF pypdf
# Debian/Ubuntu 可以通过系统包 ghostscript 和 poppler-utils 补齐解释器
```

## 最小可复跑示例

教学用，目录 demo 必须尚不存在。S 为本 Skill 的路径。

```sh
python -B "$S/probe.py" demo
python -B "$S/export_artwork.py" demo/tiff.json demo/example_plot.py demo/second --review demo/second-view
python -B "$S/export_artwork.py" demo/tiff.json demo/example_plot.py demo/second --verify-only
```

probe.py 在本地生成合成曲线的作图脚本和三份配置。它对照实际 TIFF 像素和压缩标签，故意制作错误 DPI 副本，随后验证 PDF 和 EPS。中间的一次 all_pass=false 是故意设计的错误标签对照。每个正常输出目录有 panel 指定扩展名的图稿、preflight.json 和 result.json。以下为 TIFF 示例输入与报告节选。

```json
{"file_name":"panel.tiff","format":"TIFF","width_mm":105,"height_mm":75,"dpi":450,"color_mode":"RGB","compression":"lzw","min_line_width_pt":0.5,"allow_transparency":false,"max_file_size_mb":3}
```

```json
{"file_name":"panel.tiff","checks":{"width_px":{"required":1860,"measured":1860,"pass":true},"dpi":{"required":450,"measured":450,"pass":true}},"all_pass":true}
```

## 字段和判断规则

输入可以是平铺 JSON 或包含嵌套规则的对象。rules.py 中的别名表将常见拼写映射到内部字段。用报告 request 与每项 input_field 做双向核对。新格式先阅读示例和原文，不能仅凭键名推断单位。未知检查以未通过列出。重复或冲突要求应先核实。

| 要求 | 执行与证据 |
|---|---|
| file_name、format | 单文件名，扩展名与格式相符。用文件签名和真实解码检查。单页输出。 |
| width_mm、height_mm | 可用 cm、in、inch、pt 后缀，或明确的像素数。只给一边时沿用原比例。TIFF 以最接近的整数像素重绘。尺寸按 25.4 × 像素 / 每英寸分辨率反算。默认容差约半像素，PDF 和高精度 EPS 为 0.02 mm，仅整数 EPS 框时为 0.36 mm。题面规定 tolerance_mm 优先。 |
| dpi、min_dpi、min_image_dpi | TIFF 查两个方向和分辨率单位。PDF/EPS 检查内嵌图像的像素和变换后宽高。矢量页没有统一 DPI，纯路径页标明位图项不适用。原始 AxesImage 数组另按物理范围估算细节上限。科学数据矩阵是否应按照片分辨率验收需结合任务判断。 |
| color_mode、bits_per_sample | TIFF 支持 RGB、CMYK、GRAY、RGBA、1 位。色彩转换是设备值转换。PDF/EPS 检查实际颜色操作符，允许彩色图中黑白文字用灰度。若要求 ICC、专色、分色或线性光混合，需专用处理，不能据颜色通道宣称满足。 |
| compression、max_file_size_bytes | TIFF 用标签 259 检查 raw、LZW、Deflate、PackBits 等。仅在题目明确指定时用有损压缩。未给编码且有体积上限时比较 LZW 和 Deflate。KB、MB 为十进制，MiB 为 1048576 字节。依据实际文件大小判断。 |
| min_line_width_pt、min_font_size_pt | 调整可见线、标记边缘、集合、图框和文本，保留无描边状态。PDF 从绘制路径和文本读取。EPS 由 Ghostscript 解释为临时 PDF 并量测。位图线宽在已知线段法线方向采样半高全宽，使用一像素绘制余量。结果只覆盖可辨认的横截面，采样误差约一像素。TIFF 不含可回读的字体程序，字号标明来自源排版及渲染区域复核。 |
| embed_fonts、forbid_type3、font_type、font_family | PDF 查字体流和类型，EPS 检查字体资源、Type 42 的 sfnts 与实际字体调用。多字体和特殊数学字母需检查所有资源。缺字先查字体覆盖，未指定字体时尝试本地候选。 |
| allow_transparency、flatten_transparency、transparency | 允许透明不等于必须透明。禁用时 EPS 和 PDF 先在背景上预混，EPS 必须不透明。PDF 检查软蒙版、绘制透明度和图形状态。TIFF 看实际 alpha 通道。多层相交的半透明对象可能失真，必须看原图。 |
| require_vector、vector_only、allow_raster、text_searchable | 记录实际路径数、位图放置与文本。全页贴图不能通过路径要求。原图包含照片时区分允许部分栅格和全矢量。纯路径也不能单凭文件扩展名推断。 |
| required_text、min_margin_mm | 对照源文字、导出文字或区域边缘，以及解码后墨迹包围框。不能把像素相似度当作可靠 OCR 或全文校对。 |

## 自查与修复次序

1. 验证输入、输出目录、原文件哈希和实际导出名。使用新目录，修订后留存前一版。脚本运行作图函数时将当前目录切换到其所在目录，数据文件相对该目录解析。若依赖项目根路径，在工作副本复原实际目录结构。
2. 若标签挤出边界，保留目标画布大小，在副本调整子图、图例和外部标注位置。避免 bbox_inches='tight' 改变物理尺寸。不删除轴、样本点或单位。查看源图、解码图与差异图，轮廓召回率和精确率对局部遮盖可能不敏感。
3. PDF 原生透明度可按需保留。透明度被禁止时，重点核查多层重叠区。若语义依赖透明叠加，且任务允许混合图，可仅合成该层，保留文本与数据线为矢量，再查实际图像分辨率、输出路径和颜色。仅有低分辨率位图时保留限制。
4. 体积超限先去除无关元数据、压缩真正的位图流、检查字体子集和无损编码选项，不降低硬性精度，不把矢量页整体转成图片。目标格式和体积冲突时给出字节差额。
5. 无法解码时查看 run.errors。EPS 解释器不可用时仅有 DSC 证据，不能判为渲染通过。备用 PDF 检查着重顶层内容流，对嵌套 Form、图案和复杂变换覆盖有限。自定义作图脚本、TeX、字体与不同版本的渲染器也会影响版式。
6. 若要单独查已有文件，先将它放在输出目录并保留配置指定的文件名。--verify-only 重新运行可信图稿函数以获取参考画面，记录目标字节哈希，刷新两个 JSON。随机绘图需使用材料本身的确定性输入。脚本无法解决时指出材料缺失、无法判断或执行失败，报告对应检查的影响。

preflight.json 保存原要求、逐项比较、文件实测量、作图来源、运行环境、警告与限制。result.json 以案例为准，自动处理常见字段和严格顶层键。复杂嵌套、指定状态枚举和附加说明由执行 Agent 复核补齐。修改报告后要同步更新 result.json 中的报告哈希。
