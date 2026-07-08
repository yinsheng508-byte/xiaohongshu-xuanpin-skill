# 选品研究报告 HTML 生成器

将 `/选品研究` 生成的 Markdown 报告转换为电脑端优先的静态 HTML 选品机会图鉴。

定位：高级、克制、信息丰富的选品机会图鉴。页面第一信息层级是「品」和「关键词」，赛道、人群、时间线用于帮助用户浏览和筛选品。

## 使用方式

```bash
python3 report-html/generate_report_html.py \
  output/2026-07-06/选品研究_7-9月虚拟资料_2026-07-06.md \
  output/2026-07-06/选品研究_医护赛道资料_2026-07-06.md \
  --out output/2026-07-06/html
```

输出：

- 单份报告 HTML：`output/<日期>/html/<报告名>.html`
- 合集入口：`output/<日期>/html/index.html`

## 图鉴风格

- 首屏展示重点品、关键词、人群、时间窗口和风险边界，不写 Markdown/HTML 生成说明。
- 产品卡优先展示品名、核心关键词、目标人群、需求节点、验证渠道和风险。
- 红色只用于 H1 重点、A 必搜、风险和关键统计，整体保持克制。
- 表格使用更大的单元格间距、清晰行高和浅色斑马纹，方便电脑阅读和手机拍照。
- 详细规范见 `references/report-html-style.md`。

## 验收建议

```bash
python3 -m py_compile report-html/generate_report_html.py
```

生成后至少检查：

- 产品卡数量、关键词 chip 数量、A/A- 重点品数量。
- 首屏和模块说明没有 `Markdown`、`HTML`、`可拍照`、`直接复制` 等实现说明。
- 1440 x 900 桌面端无横向溢出、卡片不拥挤、表格间距清楚。
