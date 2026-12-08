#!/usr/bin/env python3
# leads_progress.py v1 - Chuyen doi lead, nguon lead, ly do khong chot, tien do cham soc (08/12/2026).
# Dau vao: tab "LEAD - CONVERSION RATE" cua sheet Sales (SALES-FORM-LEAD), doc bang get_values:
#   K = Ngay nhan data, L = Status, M = Note, O = MA NGUON C1. Moi file {"range": "...!K2:M1500", "values": [...]}.
# Thang cua lead = khoi thang trong so lead (cac dong cach nhau boi dong tieu de "THANG x/yyyy").
# Chi xuat ty le %, khong xuat so lead, so hoc vien hay ten. So ngay (tuoi lead dang mo) duoc phep.
import argparse, json, math, re, unicodedata
from collections import Counter
from datetime import date

SRC = [("REF", "Giới thiệu"), ("MKT", "Marketing online"), ("WALKIN", "Vãng lai, gần nhà"),
       ("PARTNER", "Đối tác"), ("UNK", "Chưa ghi nguồn")]
# nhom ly do (theo thu tu kiem tra) - khop tren ghi chu da bo dau, chu thuong
WHY = [
    ("reply", "Không liên lạc được, không phản hồi", [r"phan hoi", r"nghe may", r"lien lac"]),
    ("fee", "Học phí, tài chính", [r"\btien\b", r"hoc phi", r"chi phi", r"tai chinh", r"gia ca", r"gia cao"]),
    ("other", "Chọn nơi học khác", [r"cho khac", r"noi khac", r"gia su", r"gv truong", r"giao vien truong",
                                   r"nuoc ngoai", r"sunwah", r"truc tiep", r"trung tam khac"]),
    ("far", "Đi lại, ở xa", [r"\bxa\b", r"xa nha", r"ve que", r"dua don"]),
    ("time", "Kẹt lịch, chưa xếp được lớp", [r"\blich\b", r"\bgio\b", r"\bket\b", r"sap xep", r"\bxep\b",
                                            r"quan su", r"du cho", r"doi lop"]),
    ("later", "Hẹn học sau, còn cân nhắc", [r"\bhe\b", r"nam hoc", r"dau t", r"giua thang", r"sau thi",
                                          r"bao lai", r"pending", r"qua thang", r"thuyet phuc", r"hoi con"]),
    ("fit", "Thấy chưa phù hợp", [r"phu hop", r"lop kho", r"lam bai"]),
]
# ghi chu chi la ten lop, lich hen, trang thai: khong phai ly do
NOREASON = [r"trial", r"\bbuil", r"\bfound", r"\bdev\b", r"expand", r"grade", r"\bteen", r"starter", r"mover",
            r"flyer", r"\blop \d", r"\bg\d", r"1-1", r"2-1", r"3-1", r"\btest\b", r"khong hoc", r"khong den",
            r"\bhuy\b", r"drop", r"\bonl", r"ielts"]
AGE = [("d3", "Đến 3 ngày", 0, 3), ("d7", "4–7 ngày", 4, 7), ("d30", "8–30 ngày", 8, 30), ("old", "Trên 30 ngày", 31, 10 ** 6)]


def r0(x):
    return None if x is None else int(math.floor(x + 0.5))


def fold(s):
    s = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    return re.sub(r"\s+", " ", "".join(c for c in s if unicodedata.category(c) != "Mn").lower()).strip()


def colnum(a):
    n = 0
    for ch in a:
        n = n * 26 + ord(ch) - 64
    return n


def load(paths):
    cells = {}
    for p in paths:
        d = json.load(open(p, encoding="utf-8"))
        m = re.search(r"!\$?([A-Z]+)\$?(\d+)", d["range"])
        if not m:
            raise SystemExit("Khong doc duoc range %r trong %s" % (d.get("range"), p))
        c0, r0_ = colnum(m.group(1)), int(m.group(2))
        for i, row in enumerate(d.get("values") or []):
            for j, v in enumerate(row or []):
                if str(v).strip():
                    cells.setdefault(r0_ + i, {})[c0 + j] = str(v)
    return cells


K, L, M, O = colnum("K"), colnum("L"), colnum("M"), colnum("O")


def parse_dm(s):
    found = re.findall(r"(\d{1,2})\s*/\s*(\d{1,2})", str(s or ""))
    if not found:
        return None
    d, m = int(found[-1][0]), int(found[-1][1])
    return (d, m) if 1 <= d <= 31 and 1 <= m <= 12 else None


def status_of(s):
    u = str(s or "").upper()
    if "WON" in u:
        return "won"
    if "FAIL" in u:
        return "failed"
    return "open"


def reason_of(note):
    t = fold(note)
    if not t:
        return None
    for k, _, pats in WHY:
        if any(re.search(p, t) for p in pats):
            return k
    if any(re.search(p, t) for p in NOREASON):
        return None
    return "misc"


def blocks_of(cells):
    rows = sorted(cells)
    out, cur = [], []
    for r in range(rows[0], rows[-1] + 1) if rows else []:
        c = cells.get(r, {})
        if c.get(K) or c.get(L):
            cur.append(c)
        elif cur:
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lead", nargs="+", required=True)
    ap.add_argument("--today", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    today = date.fromisoformat(a.today)
    bl = blocks_of(load(a.lead))
    if not bl:
        raise SystemExit("Khong thay dong lead nao trong tab LEAD - CONVERSION RATE")

    # thang cua moi khoi: thang xuat hien nhieu nhat trong cot ngay; nam suy nguoc tu khoi cuoi (thang nay hoac truoc)
    mon = []
    for b in bl:
        ms = [x[1] for x in (parse_dm(c.get(K)) for c in b) if x]
        mon.append(Counter(ms).most_common(1)[0][0] if ms else None)
    for i in range(len(mon)):
        if mon[i] is None:
            mon[i] = mon[i - 1] if i else None
    if mon[-1] is None:
        raise SystemExit("Khong thay dong lead nao co ngay nhan data")
    yrs = [0] * len(bl)
    yrs[-1] = today.year if mon[-1] <= today.month else today.year - 1
    for i in range(len(bl) - 2, -1, -1):
        yrs[i] = yrs[i + 1] - 1 if mon[i] > mon[i + 1] else yrs[i + 1]

    leads = []
    for b, m, y in zip(bl, mon, yrs):
        for c in b:
            dm, dt = parse_dm(c.get(K)), None
            if dm:
                yy = y - 1 if dm[1] > m + 6 else y + 1 if dm[1] < m - 6 else y
                try:
                    dt = date(yy, dm[1], dm[0])
                except ValueError:
                    dt = None
            src = str(c.get(O, "")).strip().upper()
            st = status_of(c.get(L))
            leads.append({"key": (y, m), "date": dt, "st": st, "src": src if src in dict(SRC) else "UNK",
                          "why": reason_of(c.get(M)) if st == "failed" else None})

    def ages(rows):
        n = len(rows)
        out, old = [], None
        for k, name, lo, hi in AGE:
            c = sum(1 for x in rows if x["date"] and lo <= (today - x["date"]).days <= hi)
            out.append({"k": k, "name": name, "share": r0(c / n * 100) if n else None})
        ds = [(today - x["date"]).days for x in rows if x["date"]]
        if ds:
            old = max(ds)
        return out, old

    keys = sorted({x["key"] for x in leads})
    months = []
    for k in keys:
        rows = [x for x in leads if x["key"] == k]
        n = len(rows)
        won = sum(x["st"] == "won" for x in rows)
        fail = [x for x in rows if x["st"] == "failed"]
        opn = [x for x in rows if x["st"] == "open"]
        ended = date(k[0] + (k[1] == 12), k[1] % 12 + 1, 1) <= today
        src = []
        for code, name in SRC:
            s = [x for x in rows if x["src"] == code]
            src.append({"k": code, "name": name, "share": r0(len(s) / n * 100),
                        "conv": r0(sum(x["st"] == "won" for x in s) / len(s) * 100) if s else None})
        why = []
        if fail:
            cnt = Counter(x["why"] for x in fail)
            for code, name, _ in WHY + [("misc", "Lý do khác", None)]:
                if cnt.get(code):
                    why.append({"k": code, "name": name, "share": r0(cnt[code] / len(fail) * 100)})
            why.sort(key=lambda w: -w["share"])
            if cnt.get(None):
                why.append({"k": "none", "name": "Không ghi lý do", "share": r0(cnt[None] / len(fail) * 100)})
        age, oldest = ages(opn)
        # trung binh cac thang truoc trong nam da khep lai (tinh tren tong lead cua cac thang do)
        prior = [j for j in keys if j[0] == k[0] and j < k and date(j[0] + (j[1] == 12), j[1] % 12 + 1, 1) <= today]
        pr = [x for x in leads if x["key"] in prior]
        ytd = r0(sum(x["st"] == "won" for x in pr) / len(pr) * 100) if pr else None
        conv = r0(won / n * 100)
        months.append({
            "month": "%04d-%02d" % k, "label": "%d/%d" % (k[1], k[0]), "short": "T%d" % k[1], "year": k[0],
            "running": not ended, "final": ended and not opn,
            "state": "Đang nhận lead" if not ended else ("Còn lead đang chăm sóc" if opn else "Đã có kết quả"),
            "conv": conv, "conv_closed": r0(won / (won + len(fail)) * 100) if won + len(fail) else None,
            "won_pct": conv, "fail_pct": r0(len(fail) / n * 100), "open_pct": r0(len(opn) / n * 100),
            "ytd_conv": ytd, "ytd_n": len(prior), "ytd_from": "%d/%d" % (prior[0][1], prior[0][0]) if prior else None,
            "ytd_to": "%d/%d" % (prior[-1][1], prior[-1][0]) if prior else None,
            "cmp_conv": conv - ytd if ytd is not None and ended else None,
            "why_none": r0(sum(1 for x in fail if x["why"] is None) / len(fail) * 100) if fail else None,
            "src": src, "why": why, "age": age, "oldest": oldest,
        })

    allopen = [x for x in leads if x["st"] == "open"]
    age, oldest = ages(allopen)
    cur = (today.year, today.month)
    out = {
        "updated": today.isoformat(), "asof_vi": today.strftime("%d/%m/%Y"), "months": months,
        "open": {"age": age, "oldest": oldest, "any": bool(allopen),
                 "earlier": r0(sum(1 for x in allopen if x["key"] < cur) / len(allopen) * 100) if allopen else None,
                 "months": ["%d/%d" % (k[1], k[0]) for k in sorted({x["key"] for x in allopen})]},
    }

    # Chan lo so: moi so phai nho (ty le %, so ngay); nam duoc phep.
    def walk(o, path):
        if isinstance(o, dict):
            for k2, v in o.items():
                walk(v, k2)
        elif isinstance(o, list):
            for v in o:
                walk(v, path)
        elif isinstance(o, (int, float)) and not isinstance(o, bool) and path != "year" and abs(o) >= 1000:
            raise SystemExit("Chan: %s = %s qua lon, co the lo so tuyet doi" % (path, o))
    walk(out, "")
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    last = months[-2:] if len(months) > 1 else months
    print(json.dumps({"months": [{k2: m[k2] for k2 in ("month", "state", "conv", "conv_closed", "open_pct", "ytd_conv", "oldest")} for m in last],
                      "open": out["open"], "blocks": len(bl), "first_block": "%d/%d" % (mon[0], yrs[0])}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
