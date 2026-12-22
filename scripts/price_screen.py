#!/usr/bin/env python3
"""库存成本 × 平台价 → 毛利分级排序，输出可直接写入飞书表的 cells 数组。

用法:
  python3 price_screen.py --inventory inv.csv --prices prices.json [--out rows.json] [--top 30]

inv.csv      至少包含列: 型号,名称,库存,成本（首行为表头，允许列序不同）
prices.json  列表: [{"model":..., "price_low":..., "price_high":..., "price_used":...,
                    "wants":..., "note":...}]
输出:
  rows.json    [[{"value": v}, ...], ...] 可直接传给 `lark-cli sheets +cells-set --cells -`
  同时向 stdout 打印分级统计与利润 Top N
"""
import argparse
import csv
import json
import sys


def to_num(s):
    if s is None:
        return None
    s = str(s).replace(",", "").replace("¥", "").replace("元", "").strip()
    if not s or s in {"-", "—"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def grade(margin, cost):
    if cost is None or cost <= 0:
        return "成本缺失"
    rate = margin / cost
    if rate > 0.30:
        return "✅✅强利润"
    if rate >= 0.10:
        return "✅有利润"
    if rate > 0:
        return "薄利"
    if rate >= -0.03:
        return "持平"
    return "亏损"


def load_inventory(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        keys = {k.strip(): k for k in r if k}
        def pick(*names):
            for n in names:
                for k in ("型号", "名称", "库存", "成本"):
                    if n == k and k in keys:
                        return r[keys[k]]
            return ""
        out.append({
            "model": (pick("型号") or "").strip(),
            "name": (pick("名称") or "").strip(),
            "stock": to_num(pick("库存")),
            "cost": to_num(pick("成本")),
        })
    return out


def load_prices(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return {str(d.get("model", "")).strip(): d for d in data}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inventory", required=True)
    ap.add_argument("--prices", required=True)
    ap.add_argument("--out", default="rows.json")
    ap.add_argument("--top", type=int, default=10)
    args = ap.parse_args()

    inv = load_inventory(args.inventory)
    prices = load_prices(args.prices)

    records = []
    for item in inv:
        if not item["model"] and not item["name"]:
            continue
        p = prices.get(item["model"])
        cost, stock = item["cost"], item["stock"]
        used = to_num(p.get("price_used")) if p else None
        if p and used is None and p.get("price_low") and p.get("price_high"):
            used = (to_num(p["price_low"]) + to_num(p["price_high"])) / 2

        if isinstance(used, float) and used.is_integer():
            used = int(used)
        margin = rate = None
        if cost and used is not None:
            margin = round(used - cost, 2)
            rate = margin / cost

        if not p:
            label = "未采集"
        elif cost is None or not cost:
            label = "成本缺失"
        elif used is None:
            label = "价格待定"
        else:
            label = grade(margin, cost)

        rng = ""
        if p:
            lo, hi = p.get("price_low"), p.get("price_high")
            if lo is not None and hi is not None and lo != hi:
                rng = f"{lo}-{hi}"
            elif used is not None:
                rng = f"约{used}"

        notes = []
        if p:
            if p.get("wants"):
                notes.append(f"{p['wants']}人想要")
            if p.get("note"):
                notes.append(str(p["note"]))
            if p.get("date"):
                notes.append(str(p["date"]))
        if stock == 0:
            notes.append("无库存")

        records.append({
            "型号": item["model"],
            "名称": item["name"],
            "库存": int(stock) if stock is not None else "",
            "成本": cost if cost is not None else "",
            "区间": rng,
            "采用价": used if used is not None else "",
            "毛利": margin if margin is not None else "",
            "毛利率": f"{rate * 100:.1f}%" if rate is not None else "",
            "结论": label,
            "备注": "；".join(notes),
            "_rate": rate if rate is not None else -999,
        })

    records.sort(key=lambda r: -r["_rate"])
    for r in records:
        r.pop("_rate")

    order = ["型号", "名称", "库存", "成本", "区间", "采用价", "毛利", "毛利率", "结论", "备注"]
    cells = [[{"value": r[k]} for k in order] for r in records]
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(cells, f, ensure_ascii=False)

    total_value = sum((r["库存"] or 0) * (r["成本"] or 0) for r in records)
    priced = [r for r in records if r["毛利"] != ""]
    priced_value = sum((r["库存"] or 0) * (r["成本"] or 0) for r in priced)
    counts = {}
    for r in records:
        counts[r["结论"]] = counts.get(r["结论"], 0) + 1

    print(f"总行数 {len(records)} | 已算出毛利 {len(priced)} | 总货值 {total_value:,.0f}")
    if total_value:
        print(f"已比价货值覆盖 {priced_value / total_value * 100:.1f}%")
    for k, v in counts.items():
        print(f"  {k}: {v}")
    print(f"\n利润 Top {args.top}:")
    for r in priced[: args.top]:
        print(f"  {r['型号']:<14} 库存{r['库存']:>5} 成本{r['成本']:>9} 价{r['采用价']:>7} "
              f"毛利{r['毛利']:>9} {r['毛利率']:>7} {r['结论']}")
    print(f"\n已写出 {args.out}")


if __name__ == "__main__":
    main()
