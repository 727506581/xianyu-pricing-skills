#!/usr/bin/env python3
"""闲鱼运营健康检查引擎：只做确定性计算与阈值判定，不做解释。

用法:
  python3 health_check.py --input data.csv --format md
  python3 health_check.py --input data.csv --format json

CSV 字段（列名支持常见别名）:
  日期, 商品, 闲鱼ID, 品类, 在售价, 曝光, 浏览, 想要新增, 咨询, 成交单数, 成交金额
"""
import argparse
import csv
import json
import os
import re
import sys
from collections import defaultdict

ALIASES = {
    "date": ["日期", "date", "快照日期", "统计日期"],
    "item": ["商品", "商品名称", "标题", "商品标题", "item", "title"],
    "item_id": ["闲鱼id", "闲鱼ID", "商品id", "商品ID", "item_id", "iid"],
    "cat": ["品类", "类目", "category"],
    "price": ["在售价", "价格", "price"],
    "exposure": ["曝光", "曝光次数", "exposure"],
    "views": ["浏览", "浏览次数", "views"],
    "wants_new": ["想要新增", "新增想要", "wants_new"],
    "wants_total": ["想要", "累计想要", "wants"],
    "chats": ["咨询", "咨询人数", "chats"],
    "orders": ["成交单数", "支付单数", "orders"],
    "gmv": ["成交金额", "gmv", "revenue"],
}

NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


def norm_key(s):
    return str(s).strip().lower().replace(" ", "").replace("_", "")


def num(v):
    if v is None:
        return None
    s = str(v).strip().replace(",", "").replace("¥", "").replace("￥", "")
    if s in ("", "-", "—", "NaN", "null", "None"):
        return None
    m = NUM_RE.search(s)
    return float(m.group()) if m else None


def build_header_map(fields):
    mapping = {}
    normed = {norm_key(f): f for f in fields}
    for key, alist in ALIASES.items():
        for alias in alist:
            if norm_key(alias) in normed:
                mapping[key] = normed[norm_key(alias)]
                break
    return mapping


def load(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        hm = build_header_map(reader.fieldnames or [])
        rows = []
        for raw in reader:
            rec = {}
            for key, col in hm.items():
                val = raw.get(col)
                rec[key] = val if key in ("date", "item", "item_id", "cat") else num(val)
            rec["date"] = (rec.get("date") or "").strip()[:10]
            rec["item"] = (rec.get("item") or "").strip()
            if rec["date"] and rec["item"]:
                rows.append(rec)
    return rows, set(hm.keys())


def pct(x, base):
    return (x / base) if base else None


def fmt_pct(x, digits=1):
    return "—" if x is None else f"{x * 100:.{digits}f}%"


def analyze(rows, available):
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["date"]].append(r)
    dates = sorted(by_date)
    if not dates:
        return {"error": "无有效数据行"}
    latest, prev = dates[-1], (dates[-2] if len(dates) > 1 else None)

    def agg(rs):
        e = sum(x["exposure"] for x in rs if x.get("exposure") is not None)
        v = sum(x["views"] for x in rs if x.get("views") is not None)
        o = sum(x["orders"] for x in rs if x.get("orders") is not None)
        g = sum(x["gmv"] for x in rs if x.get("gmv") is not None)
        c = sum(x["chats"] for x in rs if x.get("chats") is not None)
        return {"exposure": e, "views": v, "orders": o, "gmv": g, "chats": c,
                "ctr": pct(v, e), "items": len(rs)}

    cur, before = agg(by_date[latest]), (agg(by_date[prev]) if prev else None)
    items = {r["item"]: r for r in by_date[latest]}
    first_seen = {}
    for r in rows:
        first_seen.setdefault(r["item"], r["date"])
    hist_count = defaultdict(int)
    for r in rows:
        hist_count[r["item"]] += 1

    findings = []
    table = []

    def add(rule, sev, item, evidence, action, window, detail=None):
        findings.append({"rule": rule, "severity": sev, "item": item,
                         "evidence": evidence, "action": action, "window": window,
                         "detail": detail or {}})

    for name, r in items.items():
        e, v = r.get("exposure"), r.get("views")
        ctr = pct(v, e) if (e is not None and v is not None) else None
        prev_e = None
        if prev:
            prev_by_item = {x["item"]: x for x in by_date[prev]}
            if name in prev_by_item:
                prev_e = prev_by_item[name].get("exposure")
        delta = ((e - prev_e) / prev_e) if (e is not None and prev_e) else None
        wn, ch, od = r.get("wants_new"), r.get("chats"), r.get("orders")
        table.append({
            "item": name, "item_id": r.get("item_id"), "category": r.get("cat"),
            "price": r.get("price"), "exposure": e, "views": v, "ctr": ctr,
            "prev_exposure": prev_e, "exposure_delta": delta,
            "wants_new": wn, "chats": ch, "orders": od, "gmv": r.get("gmv"),
            "want_rate": pct(wn, v) if (wn is not None and v) else None,
        })

        if e is not None and v is not None and e >= 15 and v == 0:
            add("R01", "P0", name, f"曝光 {e:.0f} 次、浏览 0：曝光被完全浪费",
                "换 1:1 首图；仍为 0 再改标题关键词", "48h")
        if e and v is not None and e >= 30 and (v / e) < 0.01:
            add("R02", "P1", name, f"曝光 {e:.0f}、浏览 {v:.0f}，CTR {fmt_pct(v / e)} < 1%",
                "对标同款价格带；改价或换首图，只改一处", "48h")
        if prev_e and e is not None and e <= prev_e * 0.5:
            add("R03", "P0", name, f"曝光 {prev_e:.0f} → {e:.0f}（{delta * 100:+.0f}%）",
                "立即停手不做任何编辑；等 7 天恢复", "3d / 7d")
        if e == 0 and hist_count[name] >= 3:
            add("R04", "P1", name, f"连续 {hist_count[name]} 天记录中今日曝光为 0",
                "查审核状态与类目；勿频繁删发", "72h")
        if v and wn is not None and v >= 10 and (wn / v) < 0.02:
            add("R05", "P2", name, f"浏览 {v:.0f}、想要新增 {wn:.0f}，想要率 {fmt_pct(wn / v)}",
                "补成色/瑕疵/附件说明；价格降 5–10% 试探", "72h")
        if wn is not None and ch is not None and wn >= 2 and ch == 0:
            add("R06", "P2", name, f"想要新增 {wn:.0f} 但咨询 0",
                "描述里写清议价政策、发货时效、是否包邮", "72h")
        if ch and od is not None and ch >= 1 and od == 0:
            add("R07", "P2", name, f"咨询 {ch:.0f} 人次、成交 0",
                "按三档议价应对；首响压到 3 分钟内", "7d")

    cat_exp = defaultdict(float)
    for r in by_date[latest]:
        if r.get("cat") and r.get("exposure"):
            cat_exp[r["cat"]] += r["exposure"]
    total_exp = sum(cat_exp.values())
    if total_exp:
        top_cat, top_exp = max(cat_exp.items(), key=lambda kv: kv[1])
        if top_exp / total_exp > 0.6:
            add("R08", "P2", "全店", f"品类「{top_cat}」占曝光 {fmt_pct(top_exp / total_exp)}",
                "补 1–2 个相邻品类测款", "7d")

    gmv_total = sum(x.get("gmv") or 0 for x in by_date[latest])
    if gmv_total:
        top = max(by_date[latest], key=lambda x: x.get("gmv") or 0)
        share = (top.get("gmv") or 0) / gmv_total
        if share > 0.5 and (top.get("gmv") or 0) > 0:
            add("R09", "P2", top["item"], f"单品成交额占 {fmt_pct(share)}（¥{top['gmv']:.2f}）",
                "给头部品加挂第二链接分流", "7d")

    if before and before["ctr"] and cur["ctr"] is not None:
        rel = (cur["ctr"] - before["ctr"]) / before["ctr"]
        if rel < -0.3:
            add("R10", "P1", "全店", f"全店 CTR {fmt_pct(before['ctr'])} → {fmt_pct(cur['ctr'])}（{rel * 100:+.0f}%）",
                "先查账号层（闲气值/违规记录），暂停全部编辑", "3d")

    sev_order = {"P0": 0, "P1": 1, "P2": 2}
    findings.sort(key=lambda f: (sev_order[f["severity"]], f["rule"]))
    table.sort(key=lambda t: (t["exposure"] or 0), reverse=True)

    store = {
        "date": latest, "prev_date": prev,
        "exposure": cur["exposure"], "views": cur["views"], "ctr": cur["ctr"],
        "orders": cur["orders"], "gmv": round(cur["gmv"], 2), "chats": cur["chats"],
        "exposure_delta": (cur["exposure"] - before["exposure"]) / before["exposure"]
        if before and before["exposure"] else None,
        "views_delta": (cur["views"] - before["views"]) / before["views"]
        if before and before["views"] else None,
        "items": cur["items"],
        "zero_click_items": sum(1 for t in table if (t["exposure"] or 0) >= 15 and t["views"] == 0),
        "wasted_exposure": sum(t["exposure"] or 0 for t in table
                               if (t["exposure"] or 0) >= 15 and t["views"] == 0),
    }
    return {"store": store, "items": table, "findings": findings,
            "available_columns": sorted(available)}


def to_md(res):
    if "error" in res:
        return res["error"]
    s = res["store"]
    def d(x):
        return "—" if x is None else f"{x * 100:+.0f}%"
    lines = []
    lines.append(f"# 闲鱼健康检查 · {s['date']}（对比 {s['prev_date'] or '无'}）")
    lines.append("")
    lines.append(f"- 曝光 {s['exposure']:.0f}（环比 {d(s['exposure_delta'])}）｜浏览 {s['views']:.0f}"
                 f"（{d(s['views_delta'])}）｜CTR {fmt_pct(s['ctr'])}")
    lines.append(f"- 咨询 {s['chats']:.0f}｜成交 {s['orders']:.0f} 单｜GMV ¥{s['gmv']:.2f}"
                 f"｜在售/记录商品 {s['items']} 个")
    lines.append(f"- 零点击浪费：{s['zero_click_items']} 个品，共 {s['wasted_exposure']:.0f} 次曝光")
    lines.append("")
    if res["findings"]:
        lines.append("## 命中规则")
        lines.append("")
        lines.append("| 级别 | 规则 | 对象 | 证据 | 动作 | 观察 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for f in res["findings"]:
            lines.append(f"| {f['severity']} | {f['rule']} | {f['item']} | {f['evidence']} "
                         f"| {f['action']} | {f['window']} |")
    else:
        lines.append("## 命中规则\n\n无规则命中。")
    lines.append("")
    lines.append("## 单品明细")
    lines.append("")
    lines.append("| 商品 | 曝光 | 浏览 | CTR | 曝光环比 | 想要新增 | 咨询 | 成交 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for t in res["items"]:
        lines.append(
            f"| {t['item']} | {t['exposure'] or 0:.0f} | {t['views'] or 0:.0f} | {fmt_pct(t['ctr'])} "
            f"| {d(t['exposure_delta'])} | {t['wants_new'] or 0:.0f} | {t['chats'] or 0:.0f} "
            f"| {t['orders'] or 0:.0f} |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--format", choices=["json", "md"], default="md")
    ap.add_argument("--output")
    args = ap.parse_args()
    if not os.path.exists(args.input):
        sys.exit(f"文件不存在: {args.input}")
    rows, available = load(args.input)
    res = analyze(rows, available)
    out = json.dumps(res, ensure_ascii=False, indent=2) if args.format == "json" else to_md(res)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(out)
        print(f"已写入 {args.output}")
    else:
        print(out)


if __name__ == "__main__":
    main()
