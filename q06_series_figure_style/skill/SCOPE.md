# 真实调用前后

1. 从工单与案例摘录独立 order.json，顶层为原 case_id、本轮 revision、panels。panels 按变更图号索引，每图给 operation（create、add、replace 或 region）、request（实际最终请求文本路径）、references（按实际引用的文件路径列 SHA-256）。只登记变化图。区域作业另列 source、edit_boxes 或 edit_mask、protected_regions，与 preserve.py 同格式，将原图、掩膜列入 references。所有路径相对于工作区计划文件。原始凭据保持只读，不能由待验计划生成。
2. 矢量阶段图把 order.json 内容放入独立 brief 的 authorization。先按 FORMAT.md 清点整组，给出每个节点的 id、asset、label、xy、label_xy 和有向 edges。若指定了箭身出发点和箭头尖端，在相应图的 anchor_pairs 数组中逐项登记 edge（有序 ID 对）与 start_tip（起点 x、y、尖端 x、y）。用原入口生成 prompts.json，按图号将对应提示原文附在真实请求末尾。在 plan.json 的 guard 中登记 prompts 为该文件名。区域作业只使用实际编辑原图与批准的参考图，guard 中改为给出 case 和 order 的本地路径。不得把整张旧系列当成待重绘目标。
3. 在操作前运行 `python -B "$S/scope.py" plan.json --case case.json --order order.json`。逐一核对请求原文中的对象、画布、图号、选区与未改区。仅将通过的请求原文和实际引用图依次发送给环境已提供的生图或编辑工具。工具缺失即停止，保留已完成步骤，报告受限。输出和调用记录独立归档，任何重试单独编号，不得给旧图换新请求。
4. 每图保存独立响应记录，含 case_id、revision、panel、references、prompt_sha256、sha256（模型文件）、tool、artifact（工具返回的文件标识或原始存档路径）。将图号到记录路径的映射写入 guard.receipts。审读原图后填写每图 model 的 file、tool、artifact、review、prompt_sha256 和 sha256，复跑步骤 3 加 --verify。脚本检查交叉一致性，无法证明记录来自第三方或理解请求文字。无可验证的工具记录时明确标记未知，勿自签。
5. 矢量按原入口 --previous、--verify、finish。编译前强制匹配本轮记录，回读时检查整组与独立端点。区域按 GUIDE3.md 运行 preserve.py 及 --verify，仍保留 guard，原件不动。只在明确许可且 PNG 同尺寸无损对齐时合成。图号、框外和保护区均须不变，框内轮廓、文字和科学语义必须另看。如果要求交付模型原始输出，不能用合成件冒充。
