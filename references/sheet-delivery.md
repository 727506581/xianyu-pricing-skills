# 比价表结构与写入交付

## 表结构

每个品牌一个独立分页，字段固定 A–J 十列：

| 列 | 字段 | 说明 |
|---|---|---|
| A | 型号 | 与库存表一致 |
| B | 名称 | 中文品名 |
| C | 库存 | 整数 |
| D | 成本(元) | 缺失即留空 |
| E | 闲鱼正品价(区间) | 如 `1100-1150` |
| F | 采用价(元) | 中位偏保守 |
| G | 毛利(元) | =F−D，必须是数值 |
| H | 毛利率 | =G÷D |
| I | 结论 | ✅✅强利润 / ✅有利润 / 薄利 / 持平 / 亏损 / 成本缺失 / 无法测算 |
| J | 备注 | 采集日期、卖家标签、想要数 |

另设"说明"分页，写清口径定义、覆盖范围、分级阈值、采集日期、已知缺口。

## 写入

```bash
lark-cli sheets +csv-get --spreadsheet-token <TOKEN> --sheet-name "美沃奇"
lark-cli sheets +cells-set --spreadsheet-token <TOKEN> --sheet-name "美沃奇" --range "A33:J35" --cells - < rows.json
lark-cli sheets +table-put --spreadsheet-token <TOKEN> --sheet-name "美沃奇" --mode append ...
```

## 排序

**先把毛利列转成真数值再排**，否则文本型会按字典序排错：

```bash
lark-cli sheets +cells-set --spreadsheet-token <TOKEN> --sheet-name "美沃奇" --range "G2:G35" --cells - < g_values.json
lark-cli sheets +range-sort --spreadsheet-token <TOKEN> --sheet-name "美沃奇" --range "A1:J35" --has-header --sort-keys '[{"column":"G","ascending":false}]'
```

- 排序范围必须覆盖整条记录宽度。
- 阴性结论（成本缺失、无库存）让 G 为 0 或空，降序后自动沉底；写入时 F/G 用 `+cells-clear --scope content` 清空。
- 排完抽读前 8 行与末 5 行验证方向正确。

## 分页与命名

- 一个品牌一个分页，页名就是品牌名。
- 品牌合并到同一本表时同步改表名。

## 交付

```python
present_files([{"source": "https://my.feishu.cn/sheets/<TOKEN>", "name": "闲鱼比价有利润筛选表_<品牌>"}])
```

- 每轮改动后重新 `present_files`，正文不贴裸 URL。
- 正文给结论：利润头部 5–10 行 + 口径与缺口。
