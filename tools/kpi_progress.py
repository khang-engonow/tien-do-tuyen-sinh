#!/usr/bin/env python3
# kpi_progress.py v2 - Tien do KPI tuyen sinh (HEO) cho trang chia se nhieu phong ban.
# Ky KPI: tu ngay 06 den het ngay 05 thang sau.
# Chi xuat ty le %, khong xuat so tien, so hoc vien hay muc tieu tuyet doi.
# Con so tien duy nhat duoc xuat: binh quan thu moi hoc vien moi (trieu dong).
# Dau ra 1 (--out): file cho trang: months (moi ky + trung binh den ky do), kpi (3 chi so moi ky), meta.
# Dau ra 2 (--daily-out): duong doanh thu moi cong don theo ngay cua cac ky co --sales, de ghi vao kho data/kpi/daily.
import argparse, json, math, re
from datetime import date, datetime, timedelta

REENROLL_TARGET = 95.0   # sheet KPI: "Tuition >= 95%" (tai tuc)
SALES_TARGET = 100.0
STUDENTS_TARGET = 100.0
# T2/2026: so theo doi doanh so chi ghi tu 01/03 (bat dau ghi muon), khong dung lam duong theo ngay.
DAILY_SKIP = {"2026-02"}
KEYS = ["reenroll", "newsales", "newstudents"]
LABELS = {"reenroll": "Tái tục", "newsales": "Doanh thu mới", "newstudents": "Học viên mới"}
TARGETS = {"reenroll": REENROLL_TARGET, "newsales": SALES_TARGET, "newstudents": STUDENTS_TARGET}


def r0(x):
    return None if x is None else int(math.floor(x + 0.5))


def r1(x):
    return None if x is None else math.floor(x * 10 + 0.5) / 10


def r2(x):
    return None if x is None else math.floor(x * 100 + 0.5) / 100


def num(s):
    s = str(s if s is not None else "").strip()
    d = re.sub(r"[^0-9]", "", s)
    if not d:
        return None
    return -int(d) if s.startswith("-") else int(d)


def pct(s):
    m = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*%\s*$", str(s if s is not None else ""))
    return float(m.group(1)) if m else None


def month_of(label):
    for f in ("%b %Y", "%B %Y"):
        try:
            d = datetime.strptime(str(label).strip(), f)
            return (d.year, d.month)
        except ValueError:
            pass
    return None


def parse_day(s):
    s = str(s if s is not None else "").strip()
    for f in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


def load_kpi(paths):
    rows = {}
    for p in paths:
        vals = json.load(open(p, encoding="utf-8"))["values"]
        head = [str(h).strip().lower() for h in vals[0]]

        def col(name, exact=True):
            for i, h in enumerate(head):
                if (h == name) if exact else h.startswith(name):
                    return i
            raise SystemExit("Khong thay cot '%s' trong %s" % (name, p))

        ci = dict(ns=col("number of new student"), tgt=col("target"),
                  coll=col("actual collection", False), tcoll=col("target collection"),
                  re=col("re-enroll rate"))
        for r in vals[1:]:
            ym = month_of(r[0]) if r else None
            if not ym:
                continue
            g = lambda k: r[ci[k]] if ci[k] < len(r) else ""
            new = dict(ns=num(g("ns")), tgt=num(g("tgt")), coll=num(g("coll")),
                       tcoll=num(g("tcoll")), re=pct(g("re")))
            # Cung mot thang co o hai tab nam: giu dong da co so lieu.
            if ym not in rows or new["ns"] is not None or new["coll"] is not None:
                rows[ym] = new
    return rows


def cycle_of(ym):
    y, m = ym
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    return date(y, m, 6), date(ny, nm, 5)


def cycle_for(today):
    y, m = today.year, today.month
    if today.day <= 5:
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return (y, m)


def prev_of(ym):
    return (ym[0] - 1, 12) if ym[1] == 1 else (ym[0], ym[1] - 1)


def ratio(a, b):
    return (a or 0) / b * 100 if b else None


def has_data(row):
    return row["ns"] is not None or row["coll"] is not None


def values_of(row):
    return {
        "reenroll": row["re"] if has_data(row) else None,
        "newsales": ratio(row["coll"], row["tcoll"]),
        "newstudents": ratio(row["ns"], row["tgt"]),
    }


def avg_m(row):
    if row and row["ns"] and row["coll"]:
        return row["coll"] / row["ns"] / 1e6
    return None


def label(ym):
    return "T%d/%d" % (ym[1], ym[0])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kpi", nargs="+", required=True)
    ap.add_argument("--sales", nargs=3, action="append", default=[], metavar=("YYYY-MM", "DATES", "AMOUNTS"))
    ap.add_argument("--today", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--daily-out", required=True)
    a = ap.parse_args()

    today = date.fromisoformat(a.today)
    ym = cycle_for(today)
    kpi = load_kpi(a.kpi)
    if ym not in kpi:
        raise SystemExit("Khong thay dong %s trong sheet KPI" % cycle_of(ym)[0].strftime("%b %Y"))

    months = [k for k in sorted(kpi) if k <= ym and (has_data(kpi[k]) or k == ym)][-12:]
    vals = {k: values_of(kpi[k]) for k in months}

    def frac_of(k):
        start, end = cycle_of(k)
        total = (end - start).days + 1
        el = total if k < ym else max(0, min((today - start).days, total))
        return start, end, total, el

    month_rows, kpi_rows = [], []
    for k in months:
        start, end, total, el = frac_of(k)
        running, frac, left = k == ym, el / total, total - el
        v = vals[k]
        proj = {}
        for order, key in enumerate(KEYS, 1):
            x, t = v[key], TARGETS[key]
            pace = t * frac
            row = {"month": "%04d-%02d" % k, "kpi": key, "order": order, "label": LABELS[key], "final": not running,
                   "pct": r0(x), "target": r0(t), "pace": r0(pace)}
            if x is None:
                row.update(gap=None, surplus=None, need_per_day=None, projected=None, status="Chưa có số liệu", tone="neutral")
            else:
                if x >= t:
                    st = ("Đã đạt mục tiêu", "ok")
                elif not running:
                    st = ("Gần đạt", "warn") if x >= 0.9 * t else ("Chưa đạt", "bad")
                elif el == 0:
                    st = ("Mới vào kỳ", "neutral")
                elif x >= 1.1 * pace:
                    st = ("Vượt nhịp", "ok")
                elif x >= pace:
                    st = ("Theo kịp nhịp", "ok")
                elif x >= 0.9 * pace:
                    st = ("Sát nhịp", "warn")
                else:
                    st = ("Chậm nhịp", "bad")
                gap = max(t - x, 0.0)
                p = (x / frac if el >= 3 else None) if running else x
                proj[key] = p
                row.update(gap=r0(gap), surplus=r0(max(x - t, 0.0)),
                           need_per_day=(r1(gap / left) if left > 0 and gap > 0 else 0) if running else None,
                           projected=r0(p) if running else None, status=st[0], tone=st[1])
            kpi_rows.append(row)

        # trung binh cac ky da chot trong nam, den ky nay (ky dang chay thi tinh den ky truoc)
        base = [j for j in months if j[0] == k[0] and j < ym and (j <= k)]
        mr = {
            "month": "%04d-%02d" % k, "label": label(k), "short": "T%d" % k[1], "year": k[0],
            "running": running, "state": "Đang chạy" if running else "Đã chốt",
            "start_vi": start.strftime("%d/%m"), "end_vi": end.strftime("%d/%m/%Y"),
            "data_through_vi": (min(today - timedelta(days=1), end) if running else end).strftime("%d/%m/%Y"),
            "asof_vi": today.strftime("%d/%m/%Y"),
            "total_days": total, "elapsed_days": el, "left_days": left, "elapsed_pct": r0(frac * 100),
            "reenroll": r0(v["reenroll"]), "newsales": r0(v["newsales"]), "newstudents": r0(v["newstudents"]),
            "avg_m": r2(avg_m(kpi[k])), "prev_label": label(prev_of(k)), "avg_prev_m": r2(avg_m(kpi.get(prev_of(k)))),
            "ytd_n": len(base), "ytd_from": label(base[0]) if base else None, "ytd_to": label(base[-1]) if base else None,
        }
        mr["avg_change_pct"] = r0((avg_m(kpi[k]) / avg_m(kpi[prev_of(k)]) - 1) * 100) if mr["avg_m"] and mr["avg_prev_m"] else None
        # so sanh: ky nay (ket qua chot, hoac muc cuoi ky neu giu toc do) voi trung binh cac ky TRUOC no trong nam
        prior = [j for j in base if j < k]
        mr["prior_n"] = len(prior)
        for key in KEYS:
            xs = [vals[j][key] for j in base if vals[j][key] is not None]
            av = sum(xs) / len(xs) if xs else None
            mr["ytd_" + key] = r0(av)
            ps = [vals[j][key] for j in prior if vals[j][key] is not None]
            pav = sum(ps) / len(ps) if ps else None
            here = proj.get(key)
            mr["cmp_" + key] = r0(here - pav) if here is not None and pav is not None else None
        cs = sum(kpi[j]["coll"] or 0 for j in base)
        ns = sum(kpi[j]["ns"] or 0 for j in base)
        mr["ytd_avg_m"] = r2(cs / ns / 1e6) if ns else None
        mr["cmp_basis"] = "mức cuối kỳ nếu giữ tốc độ" if running else "kết quả chốt"
        month_rows.append(mr)

    # duong doanh thu moi cong don theo ngay, quy ve dung % cua bang KPI o ngay cuoi
    daily = []
    for mstr, fd, fa in a.sales:
        k = (int(mstr[:4]), int(mstr[5:7]))
        if mstr in DAILY_SKIP or k not in vals or k > ym:
            continue
        start, end, total, el = frac_of(k)
        asof = end if k < ym else min(today - timedelta(days=1), end)
        dates = [(r[0] if r else "") for r in json.load(open(fd, encoding="utf-8")).get("values", [])]
        amts = [(r[0] if r else "") for r in json.load(open(fa, encoding="utf-8")).get("values", [])]
        entries = []
        for i in range(min(len(dates), len(amts))):
            d, v = parse_day(dates[i]), num(amts[i])
            if d is None or v is None:
                continue  # dong khong co ngay (dieu chinh, dong cua thang sau) khong vao duong theo ngay
            entries.append((min(max(d, start), asof), v))
        tot = sum(v for _, v in entries)
        final_pct = vals[k]["newsales"] or 0
        pts, d = [], start
        while d <= asof:
            cum = sum(v for dd, v in entries if dd <= d)
            pts.append(r0(final_pct * cum / tot) if tot else 0)
            d += timedelta(days=1)
        daily.append({"month": mstr, "label": label(k), "total_days": total, "days": len(pts),
                      "final": k < ym, "through": asof.isoformat(), "sales": pts})

    out = {
        "months": month_rows, "kpi": kpi_rows,
        "meta": [
            {"label": "kpi_progress.py", "value": open(__file__, encoding="utf-8").read(), "type": "code", "lang": "python"},
            {"label": "Đầu vào", "value": "Sheet nội bộ của Vận hành (HEO): tab KPI TRACKING (tháng, học viên mới, mục tiêu, thực thu, mục tiêu thu, tỷ lệ tái tục) và tab NEW SALES TRACKING từng tháng (ngày, số thu)."},
            {"label": "Che số", "value": "File chỉ chứa tỷ lệ %. Không có số tiền, số học viên hay mục tiêu tuyệt đối; con số tiền duy nhất là bình quân thu mỗi học viên mới."},
            {"label": "Ngày tính", "value": today.isoformat()},
        ],
    }

    # Chan lo so: moi so ngoai cac truong binh quan phai nho (ty le %, so ngay).
    allowed = {"avg_m", "avg_prev_m", "ytd_avg_m", "year"}
    for part in (out["months"], out["kpi"], daily):
        for row in part:
            for k2, v in row.items():
                xs = v if isinstance(v, list) else [v]
                for x in xs:
                    if isinstance(x, (int, float)) and not isinstance(x, bool) and k2 not in allowed and abs(x) >= 1000:
                        raise SystemExit("Chan: %s = %s qua lon, co the lo so tuyet doi" % (k2, x))
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(daily, open(a.daily_out, "w", encoding="utf-8"), ensure_ascii=False)
    cur = [r for r in month_rows if r["running"]]
    print(json.dumps({"current": cur, "kpi": [r for r in kpi_rows if r["month"] == "%04d-%02d" % ym],
                      "daily": [(d["month"], d["days"], d["sales"][-1] if d["sales"] else None) for d in daily]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
