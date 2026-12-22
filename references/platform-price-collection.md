# 闲鱼取价规则

## 执行面

只用 Browser Use：`computer_use_tool(plane="bu", code=...)`，代码内 `import aha_browser_use as bu`。不要用 Bash、requests、web_fetch 去抓 goofish——它是纯前端渲染，抓不到商品，也绕不过登录。

## 页面路径

```python
import aha_browser_use as bu, urllib.parse
q = urllib.parse.quote("米沃奇 8427")
bu.navigate(f"https://www.goofish.com/search?q={q}")
bu.wait_for_load(timeout=8)
print(bu.get_page_text(max_chars=1800))
```

- 直达搜索结果 URL，别在首页点搜索框：首页有全屏遮罩，`bu.click` 会报 `BU_TARGET_OBSCURED`。
- `wait_for_load` 常超时（`BU_NAV_WAIT_TIMEOUT`）但页面其实可读，超时后直接 `get_page_text`，不要立刻重试导航。
- 结果区结构："综合/新降价/新发布/价格"筛选条 → 商品卡（标题 + 价格 + "N人想要" + 地区 + 卖家标签）。

## 阻断判定

| 现象 | 性质 | 动作 |
|---|---|---|
| 出现"请输入手机号""立即登录"且商品区为空 | 未登录 | 立即 `interaction_request_action(type="browserControl")`，先确保登录框在前台 |
| 登录后仍只有"加载中…"，商品卡空 | 频率风控 | 等 10–20 分钟再试；不要换词狂刷 |
| 搜具体词只回"没有找到" | 无结果 | 换型号尾号或宽品类词再搜一次 |
| 用户跳过接管 | 拒绝 | 该站本次分支停止，不得绕过登录，明确告知未获取到实时价 |

登录成功后先验证：`get_page_text` 应能读到联想词和商品卡，不再有"请输入手机号"。

## 搜索词策略

1. 品牌词用**业内口语**：`米沃奇` 优于 `美沃奇`（后者结果极少）；锐奇用 `锐奇 KEN`。
2. 型号越具体越准：`美沃奇 8433`、`米沃奇 48-22-8427`。
3. 一次只搜一个关键词，采完立刻记录，再推进下一个。间隔尽量拉长，避免风控。
4. 泛词（`米沃奇 PACKOUT`、`米沃奇 收纳盒`）容易空结果，优先用型号数字段。

## 价格判读

- **剔除**：裸机、二手、配件、同款杂牌。
- **采用价**：同款全新正品多卖家挂牌价的**中位偏保守值**，不取最低价。
- **想要数**：作为需求热度信号记录；`N人想要 ≥ 50` 视为需求旺。
- **区间**：低于 5 条可比结果时给区间，备注写清"样本少"。
- 价格一律记正整数元，不带 ¥ 与逗号。

## 采集结果结构

```json
[
  {"model": "48-22-8427", "price_low": 1100, "price_high": 1150, "price_used": 1100,
   "wants": 56, "title": "美沃奇 PACKOUT 滚轮工具箱 全新国行",
   "note": "全新国行正品,56人想要", "date": "2026-12-17"}
]
```

`model` 必须与库存表型号一致；对不上时在 `note` 里写库存表原型号。
