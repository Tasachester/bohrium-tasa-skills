# 只修正字典允许的数字字符

给需要修正的数值列指定字符集及来源。全角编号、类别、单位和其他字段不受影响。优先窄范围转换，避免把 ① 误读为 1。下例按字典使用点作小数点、空格作三位分组符，统一两种不换行空格。

~~~json
{"rules":{"reading":{"type":"number","trim":true,"thousands":" ","glyphs":["width","signs","exponent","group_spaces"],"basis":"表注二允许数字全半角、符号、指数和印刷空格差异"}}}
~~~

width 处理全角数字与小数点，signs 处理全角加减和数学负号，exponent 处理全角 E 和 e。comma 仅用于已指明逗号含义的字段，inequality 处理全角大小于和等号。脚注先拆分，字符转换后才解释数值。不得与 nfkc、casefold 同时启用。map 和 missing 使用规范化后的键。原文、各字符位置、转写结果和有效性见 glyphs.json，offset 从零起按去脚注后的字符串计数。受损拼写、圈号、上标与 OCR 疑似字母不会凭外观替换为数字，必须依照额外的明文规则核对。

仅允许普通十进制写法时加 "plain_decimal":true 和字段 basis，禁止科学计数，勿同时使用 scientific_print。未启用时保留原来的科学计数能力。
