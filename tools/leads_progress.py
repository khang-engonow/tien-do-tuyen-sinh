#!/usr/bin/env python3
# leads_progress.py v2 - Chuyen doi lead, nguon lead, ly do khong chot, tien do cham soc (08/12/2026).
# Dau vao: tab "LEAD - CONVERSION RATE" cua sheet Sales (SALES-FORM-LEAD), doc bang get_values:
#   K = Ngay nhan data, L = Status, M = Note, O = MA NGUON C1. Moi file {"range": "...!K2:M", "values": [...]}.
# Thang cua lead = khoi thang trong so lead (cac dong cach nhau boi dong tieu de "THANG x/yyyy").
# Chi xuat ty le %, khong xuat so lead, so hoc vien hay ten. So ngay (tuoi lead dang mo) duoc phep.
#
# v2: DOC PHAN MOI. File trang thai (--state / --state-out) giu con tro dong va cac lead da "dong bang"
#   (chi nam-thang, ngay, trang thai, ma nguon, nhom ly do; khong ten, khong ghi chu). Moi lan chi can doc
#   KEEP khoi thang cuoi cua so lead; cac khoi cu hon lay tu file trang thai. Ket qua bang dung lan doc du.
#   File trang thai co so dong => KHONG duoc nam trong repo cong khai (script tu chan).
#   --plan : in vung can doc lan nay. {"mode": "tail"|"full", "ranges": [...]}.
#   Dong "CHU Y": cac khoi thang doi vi tri so voi lan truoc (thuong do chep thieu hang rong).
#   Ma thoat 5 ("CAN DOC DU"): vung doc khong khop con tro => doc lai du (K2:M, O2:O) va chay khong kem --state.
import argparse, json, math, os, re, sys, unicodedata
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
VERSION = 2          # doi khi doi quy tac phan loai (WHY, NOREASON, SRC): trang thai cu se bi bo, doc du lai
KEEP = 3             # so khoi thang cuoi luon doc lai tu sheet
FULL_EVERY = 30      # so ngay toi da giua hai lan doc du (bat thay doi muon o cac thang cu)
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
    cells, first = {}, []
    for p in paths:
        d = json.load(open(p, encoding="utf-8"))
        m = re.search(r"!\$?([A-Z]+)\$?(\d+)", d["range"])
        if not m:
            raise SystemExit("Khong doc duoc range %r trong %s" % (d.get("range"), p))
        c0, r0_ = colnum(m.group(1)), int(m.group(2))
        first.append(r0_)
        for i, row in enumerate(d.get("values") or []):
            for j, v in enumerate(row or []):
                if str(v).strip():
                    cells.setdefault(r0_ + i, {})[c0 + j] = str(v)
    return cells, first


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
    """[(dong dau cua khoi, [cac dong lead])] theo thu tu trong so."""
    rows = sorted(cells)
    out, cur, at = [], [], None
    for r in range(rows[0], rows[-1] + 1) if rows else []:
        c = cells.get(r, {})
        if c.get(K) or c.get(L):
            if not cur:
                at = r
            cur.append(c)
        elif cur:
            out.append((at, cur)); cur = []
    if cur:
        out.append((at, cur))
    return out


def read_state(path):
    """File trang thai hop le, hoac None (thieu, hong, khac phien ban)."""
    if not path or not os.path.exists(path):
        return None
    try:
        s = json.load(open(path, encoding="utf-8"))
        ok = (s.get("v") == VERSION and int(s["start_row"]) >= 3 and re.match(r"^\d{4}-\d{2}$", s["start_month"])
              and isinstance(s["frozen"], list) and date.fromisoformat(s["full_at"]))
        return s if ok else None
    except Exception:
        return None


def in_git_repo(path):
    d = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            return True
        up = os.path.dirname(d)
        if up == d:
            return False
        d = up


def need_full(msg):
    print("CAN DOC DU: " + msg)
    sys.exit(5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lead", nargs="+")
    ap.add_argument("--today", required=True)
    ap.add_argument("--out")
    ap.add_argument("--state")
    ap.add_argument("--state-out")
    ap.add_argument("--plan", action="store_true")
    a = ap.parse_args()
    today = date.fromisoformat(a.today)
    state = read_state(a.state)
    if a.plan:
        if state and 0 <= (today - date.fromisoformat(state["full_at"])).days < FULL_EVERY:
            r = int(state["start_row"]) - 1
            plan = {"mode": "tail", "ranges": ["K%d:M" % r, "O%d:O" % r], "state": True}
        else:
            plan = {"mode": "full", "ranges": ["K2:M", "O2:O"], "state": False,
                    "why": "chua co trang thai hop le" if not state else "da %d ngay tu lan doc du" % FULL_EVERY}
        print(json.dumps(plan, ensure_ascii=False))
        return
    if not a.lead or not a.out:
        raise SystemExit("Thieu --lead hoac --out")
    if a.state_out and in_git_repo(a.state_out):
        raise SystemExit("Chan: --state-out nam trong mot repo git. File trang thai co so dong, phai dat ngoai repo.")
    cells, first = load(a.lead)
    tail = min(first) > 2
    raw = blocks_of(cells)
    if not raw:
        raise SystemExit("Khong thay dong lead nao trong tab LEAD - CONVERSION RATE")
    if tail:
        if not state:
            need_full("vung doc bat dau tu dong %d nhung khong co file trang thai hop le" % min(first))
        sr = int(state["start_row"])
        if set(first) != {sr - 1}:
            need_full("vung doc phai bat dau tu dong %d (truoc con tro mot dong)" % (sr - 1))
        if cells.get(sr - 1, {}).get(K) or cells.get(sr - 1, {}).get(L) or raw[0][0] != sr:
            need_full("dong %d khong con la dong dau cua khoi thang %s (so lead da them/bot dong phia tren)" % (sr, state["start_month"]))
        if str(cells[sr].get(K, "")).strip() != str(state.get("fp", "")).strip():
            need_full("dong %d da doi noi dung so voi lan truoc" % sr)
    rows_at = [r for r, _ in raw]
    bl = [b for _, b in raw]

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

    if tail and (mon[0] is None or "%04d-%02d" % (yrs[0], mon[0]) != state["start_month"]):
        need_full("khoi dau cua vung doc khong phai thang %s" % state["start_month"])

    leads, per_block = [], []
    if tail:
        for y, m, d, s_, src, why in state["frozen"]:
            leads.append({"key": (y, m), "date": date.fromisoformat(d) if d else None, "st": s_, "src": src, "why": why})
    for b, m, y in zip(bl, mon, yrs):
        per_block.append(len(leads))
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
    fb = state["first_block"] if tail else "%d/%d" % (mon[0], yrs[0])
    nb = (int(state.get("frozen_blocks") or 0) if tail else 0) + len(bl)

    if a.state_out:
        # con tro moi = dong dau cua khoi thu KEEP tinh tu cuoi; cac khoi truoc do duoc dong bang
        cut = max(0, len(bl) - KEEP)
        nfz = leads[:per_block[cut]]
        json.dump({"v": VERSION, "updated": today.isoformat(),
                   "full_at": state["full_at"] if tail else today.isoformat(),
                   "start_row": rows_at[cut], "start_month": "%04d-%02d" % (yrs[cut], mon[cut]),
                   "fp": str(bl[cut][0].get(K, "")).strip(), "first_block": fb, "frozen_blocks": nb - (len(bl) - cut),
                   "tail_rows": rows_at[cut:],
                   "frozen": [[x["key"][0], x["key"][1], x["date"].isoformat() if x["date"] else None, x["st"], x["src"], x["why"]]
                              for x in nfz]},
                  open(a.state_out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))

    last = months[-2:] if len(months) > 1 else months
    print(json.dumps({"months": [{k2: m[k2] for k2 in ("month", "state", "conv", "conv_closed", "open_pct", "ytd_conv", "oldest")} for m in last],
                      "open": out["open"], "blocks": nb, "first_block": fb, "mode": "tail" if tail else "full"}, ensure_ascii=False, indent=1))
    # cac khoi da thay lan truoc phai con bat dau o dung dong cu; lech thuong do chep thieu hang rong [] khi ghi file
    prev = (state.get("tail_rows") or []) if tail else []
    if rows_at[:len(prev)] != prev:
        print("CHU Y: vi tri cac khoi thang trong vung doc khac lan truoc. So lai lead_km.json va lead_o.json voi ket qua "
              "get_values (du tung hang rong []); neu file da dung thi so lead vua duoc them/bot dong o thang cu.")


if __name__ == "__main__":
    main()
