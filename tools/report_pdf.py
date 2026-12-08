#!/usr/bin/env python3
"""One-page A4 report (PDF + PNG) and a short Zalo message from the
"Tien do muc tieu tuyen sinh" data files.

Usage:
  python3 -I report_pdf.py --kpi data/kpi.json [--leads data/leads.json]
      --logo assets/engonow-colour.png --today YYYY-MM-DD
      --out-pdf report.pdf --out-png report.png --out-zalo zalo.txt

Reads only the two JSON files and the logo; writes only the three outputs.
Everything shown is a percentage or a day count; the only money figure is
the average per new student (trieu dong). Brand: Engonow internal data pages
(CEO 27/11/2026) - navy data, garnet only for identity and warnings,
Lora headings, Be Vietnam Pro body (fonts in report_fonts/ beside this file).

Exit 0 = written and QA clean. Exit 1 = QA flags (files kept, do not send).
Exit 2 = bad input.
"""
import argparse, base64, datetime, html, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "report_fonts")
PAGE_URL = "https://khang-engonow.github.io/tien-do-tuyen-sinh/"
PAGE_SHORT = "khang-engonow.github.io/tien-do-tuyen-sinh"
FOOT = "TÀI LIỆU NỘI BỘ — KHÔNG PHÁT CHO KHÁCH"

NAVY, N2, N3, TRACK = "#323C5F", "#5B6585", "#7B84A0", "#E9EBF1"
GAR, GAR_D, WARN_BG, GOLD = "#BA3638", "#8E2728", "#FBEDED", "#C9A24B"
INK, MUTED, LINE, WHITE = "#1F2937", "#6C757D", "#E6E8EE", "#FFFFFF"
PALETTE = {NAVY, N2, N3, TRACK, GAR, GAR_D, WARN_BG, GOLD, INK, MUTED, LINE, WHITE}

KPI_ORDER = ["reenroll", "newsales", "newstudents"]
E = html.escape


def die(msg):
    print("LOI: " + msg, file=sys.stderr)
    sys.exit(2)


def num(x, dec=0):
    """Vietnamese number: comma decimal, no thousands grouping (guarded below)."""
    if x is None:
        return "–"
    s = ("%." + str(dec) + "f") % x
    return s.replace(".", ",")


def pct(x):
    return "–" if x is None else "%d%%" % round(x)


# ───────────────────────────── data ─────────────────────────────

def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:  # noqa: BLE001
        die("khong doc duoc %s: %s" % (path, e))


def pick(kpi):
    months = kpi.get("months") or []
    if not months:
        die("kpi.json khong co months")
    run = next((m for m in months if m.get("running")), months[-1])
    closed = [m for m in months if not m.get("running")]
    prev = closed[-1] if closed else None
    rows = {r["kpi"]: r for r in kpi.get("kpi", []) if r.get("month") == run["month"]}
    prow = {r["kpi"]: r for r in kpi.get("kpi", []) if prev and r.get("month") == prev["month"]}
    targets = {}
    for r in kpi.get("kpi", []):
        targets[r["kpi"]] = r.get("target")
    labels = {r["kpi"]: r["label"] for r in kpi.get("kpi", [])}
    return months[-12:], run, prev, rows, prow, targets, labels


def lead_pick(leads):
    if not leads or not leads.get("months"):
        return None, None, None
    ms = leads["months"]
    cur = ms[-1] if ms[-1].get("running") else None
    ended = [m for m in ms if not m.get("running")]
    ref = ended[-1] if ended else None
    return ms[-12:], ref, cur


def over7(open_):
    if not open_ or not open_.get("age"):
        return None
    return sum(a["share"] for a in open_["age"] if a["k"] in ("d30", "old"))


def ytd_span(m):
    if not m or not m.get("ytd_from"):
        return "năm"
    a, b = m["ytd_from"], m.get("ytd_to") or m["ytd_from"]
    return a if a == b else "%s–%s" % (a, b)


def alerts(run, prev, rows, prow, labels, leads, lref):
    """List of (kind, long text for the PDF, short text for Zalo)."""
    out = []
    for k in KPI_ORDER:
        r = rows.get(k)
        if r and r.get("pct") is not None and r.get("tone") in ("bad", "warn") and run.get("elapsed_days", 0) > 0:
            out.append(("pace", "%s đang ở %s, nhịp cần có hôm nay là %s (%s)."
                        % (r["label"], pct(r["pct"]), pct(r["pace"]), r["status"].lower()),
                        "%s %s so với nhịp %s" % (r["label"], pct(r["pct"]), pct(r["pace"]))))
    if prev and run.get("elapsed_days", 0) <= 10:
        miss = [prow[k] for k in KPI_ORDER if k in prow and prow[k].get("pct") is not None
                and prow[k].get("target") is not None and prow[k]["pct"] < prow[k]["target"]]
        if miss:
            out.append(("prev", "Kỳ %s đã chốt dưới mục tiêu: %s." % (prev["label"], "; ".join(
                "%s %s so với mục tiêu %s" % (m["label"], pct(m["pct"]), pct(m["target"])) for m in miss)), None))
    if leads:
        o = leads.get("open") or {}
        x = over7(o)
        if x is not None and x >= 30:
            s = "%s lead đang chăm sóc đã quá 7 ngày chưa có kết quả" % pct(x)
            if o.get("oldest"):
                s += "; lead lâu nhất %d ngày" % o["oldest"]
            out.append(("open", s + ".", "%s lead đang chăm sóc quá 7 ngày" % pct(x)))
    if lref:
        if lref.get("cmp_conv") is not None and lref["cmp_conv"] <= -10:
            out.append(("conv", "Chuyển đổi lead tháng %s đạt %s, thấp hơn %d điểm %% so với bình quân %s (%s)."
                        % (lref["label"], pct(lref["conv"]), abs(lref["cmp_conv"]), ytd_span(lref),
                           pct(lref["ytd_conv"])), None))
        unk = next((s["share"] for s in lref.get("src", []) if s["k"] == "UNK"), 0)
        if unk >= 20:
            out.append(("unk", "%s lead tháng %s chưa ghi nguồn." % (pct(unk), lref["label"]),
                        "%s lead tháng %s chưa ghi nguồn" % (pct(unk), lref["label"])))
        if lref.get("why_none") is not None and lref["why_none"] >= 50 and lref.get("fail_pct"):
            out.append(("why", "%s lead không thành công tháng %s chưa ghi lý do." % (pct(lref["why_none"]), lref["label"]),
                        "%s lead không thành công chưa ghi lý do" % pct(lref["why_none"])))
    return out


# ──────────────────────────── drawing ────────────────────────────

def box(x, y, w, h, extra=""):
    return "position:absolute;left:%.2fmm;top:%.2fmm;width:%.2fmm;height:%.2fmm;%s" % (x, y, w, h, extra)


def colchart(x, y, w, h, vals, labs, cols, target=None, tlabel=None, smax=None, flag_below=True):
    """Column chart; all text is HTML. vals: list of numbers or None."""
    top, bot = 3.6, 4.4
    ph = h - top - bot
    vmax = max([v for v in vals if v is not None] + [target or 0, 1])
    S = smax or max(100.0, vmax)
    n = max(len(vals), 1)
    pitch = w / n
    cw = min(pitch * 0.58, 6.0)
    p = ['<div style="%s">' % box(x, y, w, h)]
    p.append('<div style="%s"></div>' % box(0, top + ph, w, 0.25, "background:%s" % MUTED))
    if target is not None:
        ty = top + ph * (1 - min(target, S) / S)
        p.append('<div style="%s"></div>' % box(0, ty, w, 0, "border-top:0.25mm dashed %s" % INK))
    for i, v in enumerate(vals):
        cx = i * pitch + (pitch - cw) / 2
        if v is not None:
            vh = ph * min(v, S) / S
            p.append('<div style="%s"></div>' % box(cx, top + ph - vh, cw, vh, "background:%s" % cols[i]))
            if v > S:  # clipped column: white break band
                p.append('<div style="%s"></div>' % box(cx - 0.3, top + 1.6, cw + 0.6, 0.55, "background:%s" % WHITE))
            lc = GAR if (flag_below and target is not None and v < target and cols[i] == NAVY) else INK
            p.append('<div class="vl" style="%s;color:%s"><span style="background:%s;padding:0 0.5mm">%s</span></div>'
                     % (box(i * pitch, top + ph - vh - 3.3, pitch, 3.0), lc, WHITE, round(v)))
        p.append('<div class="ml" style="%s">%s</div>' % (box(i * pitch, top + ph + 0.9, pitch, 3.2), E(labs[i])))
    if target is not None and tlabel:
        ty = top + ph * (1 - min(target, S) / S)
        p.append('<div class="tl" style="%s">%s</div>' % (box(w - 30, ty - 3.1, 30, 3.0), E(tlabel)))
    p.append("</div>")
    return "".join(p)


def bullet(x, y, row, S):
    """One KPI as a bullet bar: achieved (navy), pace tick, target tick."""
    W, X0 = 100.0, 46.0
    tone = row.get("tone")
    st_col = {"bad": GAR, "warn": GAR, "ok": NAVY}.get(tone, MUTED)
    status = row.get("status") or ""
    if row.get("need_per_day") is not None and not row.get("final"):
        status += " · cần %s%%/ngày" % num(row["need_per_day"], 1)
    p = ['<div style="%s">' % box(x, y, 182, 11.5)]
    p.append('<div class="bn" style="%s">%s</div>' % (box(0, 0.6, X0 - 2, 5), E(row["label"])))
    p.append('<div class="bs" style="%s;color:%s">%s</div>' % (box(0, 5.6, X0 - 2, 5), st_col, E(status)))
    p.append('<div style="%s"></div>' % box(X0, 2.2, W, 5.2, "background:%s" % TRACK))
    v = row.get("pct")
    if v is not None and v > 0:
        p.append('<div style="%s"></div>' % box(X0, 2.2, W * min(v, S) / S, 5.2, "background:%s" % NAVY))
    if row.get("pace") and not row.get("final"):
        px = X0 + W * min(row["pace"], S) / S
        p.append('<div style="%s"></div>' % box(px - 0.2, 1.2, 0.4, 7.2, "background:%s" % N3))
    if row.get("target") is not None:
        tx = X0 + W * min(row["target"], S) / S
        p.append('<div style="%s"></div>' % box(tx - 0.3, 1.0, 0.6, 7.6, "background:%s" % INK))
    for t in (0, 50, 100):
        if t <= S:
            p.append('<div class="tk" style="%s">%d%%</div>' % (box(X0 + W * t / S - 5, 8.9, 10, 2.8), t))
    big = "–" if v is None else pct(v)
    p.append('<div class="bv" style="%s;color:%s">%s</div>'
             % (box(X0 + W + 4, -0.6, 32, 7), GAR if tone == "bad" else NAVY, big))
    sub = "mục tiêu %s" % pct(row.get("target")) if row.get("target") is not None else ""
    if row.get("pace") and not row.get("final"):
        sub += " · nhịp %s" % pct(row["pace"])
    p.append('<div class="bsub" style="%s">%s</div>' % (box(X0 + W + 4, 6.4, 34, 4), E(sub)))
    p.append("</div>")
    return "".join(p)


def hbars(x, y, w, items):
    """Source bars: name | track | share · conv."""
    p = ['<div style="%s">' % box(x, y, w, 6 * len(items))]
    nw, tw = 30.0, w - 30.0 - 24.0
    for i, s in enumerate(items):
        yy = i * 5.6
        muted = s["k"] == "UNK"
        p.append('<div class="hn" style="%s;color:%s">%s</div>' % (box(0, yy, nw, 4.6), MUTED if muted else INK, E(s["name"])))
        p.append('<div style="%s"></div>' % box(nw, yy + 0.9, tw, 3.0, "background:%s" % TRACK))
        if s["share"]:
            p.append('<div style="%s"></div>' % box(nw, yy + 0.9, tw * s["share"] / 100, 3.0,
                                                   "background:%s" % (N3 if muted else NAVY)))
        conv = "chốt %s" % pct(s["conv"]) if s.get("conv") is not None else ""
        p.append('<div class="hv" style="%s"><b>%s</b> %s</div>' % (box(nw + tw + 1.6, yy, 24, 4.6), pct(s["share"]), conv))
    p.append("</div>")
    return "".join(p)


def stack(x, y, w, age):
    cols = {"d3": N3, "d7": N2, "d30": GAR, "old": GAR_D}
    short = {"d3": "đến 3 ngày", "d7": "4–7 ngày", "d30": "8–30 ngày", "old": "trên 30 ngày"}
    p = ['<div style="%s">' % box(x, y, w, 15)]
    cx = 0.0
    shown = [a for a in age if a["share"]]
    tot = sum(a["share"] for a in shown) or 1
    for a in shown:
        aw = w * a["share"] / tot
        p.append('<div style="%s"></div>' % box(cx, 0, aw, 5.6, "background:%s" % cols[a["k"]]))
        cx += aw
    # legend in four fixed cells so labels never collide
    cell = w / 4
    for i, a in enumerate(age):
        lx = i * cell
        p.append('<div style="%s"></div>' % box(lx, 7.4, 2.4, 2.4, "background:%s" % cols[a["k"]]))
        warn = a["k"] in ("d30", "old")
        p.append('<div class="sl" style="%s;color:%s"><b>%s</b><br>%s</div>'
                 % (box(lx + 3.2, 6.6, cell - 3.4, 7.6), GAR_D if warn else INK, pct(a["share"]), short[a["k"]]))
    p.append("</div>")
    return "".join(p)


def kicker(y, text, right=""):
    return ('<div class="kick" style="%s">%s<span class="kr">%s</span></div>'
            % (box(14, y, 182, 5.2), E(text), E(right)))


# ───────────────────────────── page ─────────────────────────────

CSS = """
@page { size:A4; margin:0; }
@font-face { font-family:"BVP"; font-weight:400; src:url("{F}/BeVietnamPro-Regular.ttf"); }
@font-face { font-family:"BVP"; font-weight:500; src:url("{F}/BeVietnamPro-Medium.ttf"); }
@font-face { font-family:"BVP"; font-weight:600; src:url("{F}/BeVietnamPro-SemiBold.ttf"); }
@font-face { font-family:"BVP"; font-weight:700; src:url("{F}/BeVietnamPro-Bold.ttf"); }
@font-face { font-family:"Lora"; font-weight:700; src:url("{F}/lora-latin-700-normal.woff2") format("woff2"); }
@font-face { font-family:"Lora"; font-weight:700; unicode-range:U+0102-0103,U+0110-0111,U+0128-0129,U+0168-0169,U+01A0-01A1,U+01AF-01B0,U+0300-0301,U+0303-0304,U+0308-0309,U+0323,U+0329,U+1EA0-1EF9,U+20AB; src:url("{F}/lora-vietnamese-700-normal.woff2") format("woff2"); }
html, body { margin:0; padding:0; }
body { font-family:"BVP"; font-size:8.2pt; line-height:1.4; color:{INK}; }
.page { width:210mm; height:297mm; position:relative; overflow:hidden; background:#fff; }
.lora { font-family:"Lora"; font-weight:700; }
.kick { font-weight:700; font-size:7pt; letter-spacing:1pt; color:{N2}; border-bottom:0.3mm solid {LINE}; }
.kick .kr { float:right; font-weight:500; letter-spacing:0; color:{MUTED}; font-size:7pt; }
.vl { text-align:center; font-size:5.4pt; line-height:3mm; font-weight:600; }
.ml { text-align:center; font-size:5.4pt; line-height:3mm; color:{MUTED}; }
.tl { text-align:right; font-size:5.4pt; line-height:3mm; color:{INK}; }
.bn { font-weight:600; font-size:9.2pt; line-height:5mm; }
.bs { font-size:6.9pt; line-height:4mm; font-weight:500; }
.tk { text-align:center; font-size:5.4pt; line-height:2.8mm; color:{MUTED}; }
.bv { font-family:"Lora"; font-weight:700; font-size:15pt; line-height:7mm; }
.bsub { font-size:6.6pt; line-height:3.6mm; color:{MUTED}; }
.hn { font-size:7.2pt; line-height:4.6mm; white-space:nowrap; }
.hv { font-size:7pt; line-height:4.6mm; color:{MUTED}; white-space:nowrap; }
.hv b { color:{INK}; font-weight:700; }
.sl { font-size:6.6pt; line-height:3.3mm; }
.ct { font-weight:600; font-size:8pt; line-height:4.4mm; }
.cs { font-size:6.6pt; line-height:3.6mm; color:{MUTED}; }
.note { font-size:7.4pt; line-height:3.9mm; color:{INK}; }
table.lt { border-collapse:collapse; width:72mm; font-size:7.2pt; }
table.lt th { font-weight:600; font-size:6.8pt; color:{N2}; text-align:right; padding:0 0 1mm 0; border-bottom:0.3mm solid {LINE}; }
table.lt th:first-child { text-align:left; }
table.lt td { padding:0.45mm 0; line-height:3.4mm; border-bottom:0.25mm solid {LINE}; text-align:right; }
table.lt td:first-child { text-align:left; color:{INK}; }
table.lt td.w { color:{GAR_D}; font-weight:700; }
.alert { background:{WARN_BG}; border-left:1.3mm solid {GAR}; }
.alert .h { font-weight:700; font-size:7pt; letter-spacing:1pt; color:{GAR_D}; }
.alert ul { margin:1mm 0 0 0; padding:0 0 0 4mm; }
.alert li { font-size:8pt; line-height:4.3mm; color:{INK}; }
.foot { font-size:6.8pt; line-height:3.6mm; }
"""


def build_html(kpi, leads, logo_b64, today):
    months, run, prev, rows, prow, targets, labels = pick(kpi)
    lmonths, lref, lcur = lead_pick(leads)
    al = alerts(run, prev, rows, prow, labels, leads, lref)
    css = CSS.replace("{F}", "file://" + FONTS)
    for k, v in (("{INK}", INK), ("{N2}", N2), ("{LINE}", LINE), ("{MUTED}", MUTED), ("{GAR}", GAR),
                 ("{GAR_D}", GAR_D), ("{WARN_BG}", WARN_BG)):
        css = css.replace(k, v)
    P = []
    # identity line + masthead
    P.append('<div style="%s"></div>' % box(0, 0, 210, 1.1, "background:%s" % GAR))
    P.append('<img src="data:image/png;base64,%s" style="%s">' % (logo_b64, box(14, 8, 34.6, 7.5)))
    P.append('<div style="%s;text-align:right">'
             '<div style="font-size:6.6pt;letter-spacing:1pt;color:%s;font-weight:600">BÁO CÁO NỘI BỘ · CẬP NHẬT 3 NGÀY MỘT LẦN</div>'
             '<div style="font-size:7.6pt;line-height:4mm">Lập ngày %s · số liệu kỳ đến %s</div></div>'
             % (box(96, 8.6, 100, 9), MUTED, today.strftime("%d/%m/%Y"), E(run.get("data_through_vi") or "–")))
    P.append('<div style="%s"></div>' % box(14, 19.2, 182, 0.3, "background:%s" % LINE))
    # title + cycle-time bar
    P.append('<div class="lora" style="%s;font-size:19pt;line-height:9mm;color:%s">Tiến độ mục tiêu tuyển sinh</div>'
             % (box(14, 22, 120, 9), NAVY))
    P.append('<div style="%s;font-size:8.4pt;line-height:4.4mm;color:%s">Kỳ %s · từ %s đến %s · %s</div>'
             % (box(14, 31.4, 120, 5), MUTED, E(run["label"]), E(run.get("start_vi") or ""), E(run.get("end_vi") or ""),
                E(run.get("state") or "")))
    ep = run.get("elapsed_pct") or 0
    P.append('<div style="%s"><div class="cs">Thời gian kỳ đã qua</div></div>' % box(140, 23.4, 56, 4))
    P.append('<div style="%s"></div>' % box(140, 28, 56, 2.6, "background:%s" % TRACK))
    if ep:
        P.append('<div style="%s"></div>' % box(140, 28, 56 * min(ep, 100) / 100, 2.6, "background:%s" % N2))
    P.append('<div class="cs" style="%s;color:%s"><b style="color:%s">%s</b> · %d/%d ngày, còn %d ngày</div>'
             % (box(140, 31.4, 56, 4), MUTED, INK, pct(ep), run.get("elapsed_days", 0), run.get("total_days", 0),
                run.get("left_days", 0)))

    # 1. running cycle
    P.append(kicker(40, "1 · KỲ ĐANG CHẠY SO VỚI MỤC TIÊU", "% mục tiêu của kỳ"))
    vals = [rows[k].get(f) for k in KPI_ORDER if k in rows for f in ("pct", "pace", "target")]
    S = max(120.0, min(200.0, max([v for v in vals if v is not None] + [0]) * 1.05))
    y = 47.5
    for k in KPI_ORDER:
        if k in rows:
            P.append(bullet(14, y, rows[k], S))
            y += 12.4
    # legend
    ly = y + 0.6
    P.append('<div style="%s"></div>' % box(60, ly + 0.9, 5, 2.4, "background:%s" % NAVY))
    P.append('<div class="cs" style="%s">đã đạt</div>' % box(66.4, ly, 20, 4))
    P.append('<div style="%s"></div>' % box(84, ly + 0.2, 0.4, 3.6, "background:%s" % N3))
    P.append('<div class="cs" style="%s">nhịp cần có hôm nay (theo số ngày đã qua)</div>' % box(85.8, ly, 56, 4))
    P.append('<div style="%s"></div>' % box(142, ly + 0.2, 0.6, 3.6, "background:%s" % INK))
    P.append('<div class="cs" style="%s">mục tiêu</div>' % box(144, ly, 20, 4))

    # 2. closed cycles, small multiples
    y2 = ly + 7.2
    yr = run.get("year") or today.year
    P.append(kicker(y2, "2 · KẾT QUẢ TỪNG KỲ, 12 KỲ GẦN NHẤT", "cột nhạt: kỳ đang chạy · số đỏ: dưới mục tiêu"))
    cw, gap = 56.0, 7.0
    for i, k in enumerate(KPI_ORDER):
        xx = 14 + i * (cw + gap)
        t = targets.get(k)
        P.append('<div class="ct" style="%s">%s</div>' % (box(xx, y2 + 7, cw, 4.6), E(labels.get(k, k))))
        P.append('<div class="cs" style="%s;text-align:right">mục tiêu %s</div>' % (box(xx + 26, y2 + 7.4, cw - 26, 4), pct(t)))
        vs = [m.get(k) for m in months]
        cols = [N3 if m.get("running") else NAVY for m in months]
        labs = [m.get("short", "").replace("T", "") for m in months]
        big = max([v for v in vs if v is not None] + [0])
        P.append(colchart(xx, y2 + 12, cw, 30, vs, labs, cols, target=t, smax=max(120.0, min(200.0, big))))
    y3 = y2 + 43.5
    if prev:
        bits = []
        for k in KPI_ORDER:
            r = prow.get(k)
            if r:
                bits.append("%s <b>%s</b> (%s)" % (E(r["label"]), pct(r["pct"]), E(r["status"].lower())))
        s = "Kỳ vừa chốt %s: %s." % (E(prev["label"]), " · ".join(bits))
        if prev.get("avg_m") is not None:
            s += " Doanh thu bình quân mỗi học viên mới <b>%s triệu đồng</b>" % num(prev["avg_m"], 2)
            if prev.get("avg_change_pct") is not None and prev.get("prev_label"):
                s += " (%s%s so với %s)" % ("+" if prev["avg_change_pct"] > 0 else "", pct(prev["avg_change_pct"]),
                                            E(prev["prev_label"]))
            s += "."
        P.append('<div class="note" style="%s">%s</div>' % (box(14, y3, 182, 8.2), s))
    y4 = y3 + 10.4

    # 3. leads
    P.append(kicker(y4, "3 · CHUYỂN ĐỔI LEAD VÀ TIẾN ĐỘ CHĂM SÓC",
                    ("lead đến ngày %s" % leads.get("asof_vi")) if leads and leads.get("asof_vi") else ""))
    if lmonths:
        P.append('<div class="ct" style="%s">Tỉ lệ chuyển đổi lead theo tháng</div>' % box(14, y4 + 7, 104, 4.6))
        lv = [m.get("conv") for m in lmonths]
        lc = [N3 if m.get("running") else NAVY for m in lmonths]
        ll = ["%s/%s" % (m["month"][5:].lstrip("0"), m["month"][2:4]) for m in lmonths]
        base = lref or lcur or {}
        ytd = base.get("ytd_conv")
        if ytd is not None:
            P.append('<div class="cs" style="%s;text-align:right">đường đứt: bình quân %s là %s</div>'
                     % (box(58, y4 + 7.4, 60, 4), E(ytd_span(base)), pct(ytd)))
        P.append(colchart(14, y4 + 12.5, 104, 32, lv, ll, lc, target=ytd, smax=100.0, flag_below=False))
        # two-month table, fixed column widths in mm (WeasyPrint ignores % widths)
        cols2 = [m for m in (lref, lcur) if m]
        vw = 14.0
        th = "".join("<th>T%s%s</th>" % (E(m["label"]), "*" if m.get("running") else "") for m in cols2)

        def row(name, key, warn_at=None, get=None):
            tds = []
            for m in cols2:
                v = get(m) if get else m.get(key)
                w = warn_at is not None and v is not None and v >= warn_at
                tds.append('<td class="%s">%s</td>' % ("w" if w else "", pct(v)))
            return "<tr><td>%s</td>%s</tr>" % (name, "".join(tds))
        unk = lambda m: next((s["share"] for s in m.get("src", []) if s["k"] == "UNK"), None)  # noqa: E731
        cg = '<colgroup><col style="width:%.1fmm">%s</colgroup>' % (72 - vw * len(cols2),
                                                                     '<col style="width:%.1fmm">' % vw * len(cols2))
        tbl = ('<table class="lt">%s<tr><th></th>%s</tr>%s%s%s%s%s%s</table>'
               % (cg, th, row("Chuyển đổi trên tổng lead", "conv"), row("Chuyển đổi trên lead có kết quả", "conv_closed"),
                  row("Còn đang chăm sóc", "open_pct"), row("Không thành công", "fail_pct"),
                  row("Không chốt, chưa ghi lý do", "why_none", 50),
                  row("Lead chưa ghi nguồn", None, 20, unk)))
        P.append('<div style="%s">%s</div>' % (box(124, y4 + 7.4, 72, 33), tbl))
        if lcur:
            P.append('<div class="cs" style="%s">* tháng đang nhận lead, số còn thay đổi. Số đỏ: cần bổ sung ghi chép.</div>'
                     % box(124, y4 + 39.4, 72, 8))
        y5 = y4 + 48.6
        if lref:
            items = [s for s in lref.get("src", []) if s.get("share")]
            P.append('<div class="ct" style="%s">Nguồn lead tháng %s</div>' % (box(14, y5, 104, 4.6), E(lref["label"])))
            P.append(hbars(14, y5 + 5.4, 104, items))
        o = leads.get("open") or {}
        if o.get("any"):
            P.append('<div class="ct" style="%s">Lead đang chăm sóc theo số ngày, mọi tháng</div>' % box(124, y5, 72, 4.6))
            P.append(stack(124, y5 + 6, 72, o["age"]))
            tail = []
            if o.get("oldest"):
                tail.append("lâu nhất %d ngày" % o["oldest"])
            if o.get("months"):
                tail.append("còn lead của các tháng %s" % ", ".join(o["months"]))
            P.append('<div class="cs" style="%s">%s</div>' % (box(124, y5 + 21, 72, 8), E("; ".join(tail).capitalize())))
        y6 = y5 + 31
    else:
        P.append('<div class="note" style="%s">Lần cập nhật này chưa có số liệu lead.</div>' % box(14, y4 + 7, 182, 5))
        y6 = y4 + 14

    # 4. what to look at
    if al:
        fit = max(1, min(5, int((276 - y6 - 11.0) / 4.3)))
        h = 8.6 + 4.3 * len(al[:fit]) + 2.4
        P.append('<div class="alert" style="%s;padding:2.4mm 4mm 0 4mm;box-sizing:border-box"><div class="h">CẦN XEM</div><ul>%s</ul></div>'
                 % (box(14, y6, 182, h), "".join("<li>%s</li>" % E(a[1]) for a in al[:fit])))

    # footer (all text 8.5pt or smaller inside the bottom 20mm)
    P.append('<div style="%s"></div>' % box(14, 280, 182, 0.3, "background:%s" % LINE))
    P.append('<div class="foot" style="%s;color:%s;font-weight:600;letter-spacing:0.4pt">%s</div>' % (box(14, 281.6, 100, 4), GAR, FOOT))
    P.append('<div class="foot" style="%s;text-align:right;color:%s">%s · 1/1</div>' % (box(110, 281.6, 86, 4), NAVY, PAGE_SHORT))
    P.append('<div class="foot" style="%s;color:%s;font-size:6pt">Chỉ ghi tỉ lệ %% và số ngày, không có tên hay số điện thoại; số tiền duy nhất là doanh thu bình quân mỗi học viên mới. Kỳ KPI từ ngày 6 đến hết ngày 5 tháng sau; lead tính theo tháng nhận lead.</div>'
             % (box(14, 286, 182, 7), MUTED))
    return ('<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><title>Tiến độ mục tiêu tuyển sinh</title>'
            '<style>%s</style></head><body><div class="page">%s</div></body></html>' % (css, "".join(P))), al, (run, prev, rows, prow, lref, lcur)


# ───────────────────────────── zalo ─────────────────────────────

def zalo(kpi, leads, al, today):
    months, run, prev, rows, prow, targets, labels = pick(kpi)
    lmonths, lref, lcur = lead_pick(leads)
    L = ["Engonow · Tiến độ tuyển sinh, %s" % today.strftime("%d/%m/%Y")]
    L.append("Kỳ %s (%s–%s), ngày %d/%d:" % (run["label"], run.get("start_vi"), run.get("end_vi"),
                                             run.get("elapsed_days", 0), run.get("total_days", 0)))
    for k in KPI_ORDER:
        r = rows.get(k)
        if not r:
            continue
        if r.get("pct") is None:
            L.append("- %s: chưa có số liệu" % r["label"])
        elif r.get("pace"):
            L.append("- %s %s, nhịp cần có %s" % (r["label"], pct(r["pct"]), pct(r["pace"])))
        else:
            L.append("- %s %s" % (r["label"], pct(r["pct"])))
    if prev and run.get("elapsed_days", 0) <= 10 and prow:
        def one(r):
            s = "%s %s" % (r["label"], pct(r["pct"]))
            if r.get("pct") is not None and r.get("target") is not None and r["pct"] < r["target"]:
                s += " (mục tiêu %s)" % pct(r["target"])
            return s
        L.append("Kỳ %s đã chốt: %s." % (prev["label"], ", ".join(one(prow[k]) for k in KPI_ORDER if k in prow)))
    if lref:
        s = "Lead tháng %s chuyển đổi %s" % (lref["label"], pct(lref["conv"]))
        if lref.get("ytd_conv") is not None:
            s += " (bình quân %s: %s)" % (ytd_span(lref), pct(lref["ytd_conv"]))
        L.append(s + ".")
    short = [a[2] for a in al if a[2]][:3]
    if short:
        L.append("Cần xem: %s." % "; ".join(short))
    L.append("Chi tiết: " + PAGE_URL)
    return "\n".join(L) + "\n"


# ───────────────────────────── QA ─────────────────────────────

YEAR = re.compile(r"^20[2-3]\d$")


def guard_numbers(text, where):
    bad = [t for t in re.findall(r"\d[\d.]*\d|\d", text) if len(t.replace(".", "")) >= 4 and not YEAR.match(t)]
    bad += re.findall(r"\b\d{1,3}\.\d{3}\b", text)
    bad += re.findall(r"\d\s*(?:đ|đồng|vnd|VND)\b", text)
    return ["%s: con số bị chặn %r" % (where, b) for b in bad]


def overlaps(chars):
    """Text from different lines drawn on top of each other (layout collision)."""
    grid, hits = {}, []
    for c in chars:
        if not c["text"].strip():
            continue
        for gx in range(int(c["x0"] // 20), int(c["x1"] // 20) + 1):
            for gy in range(int(c["top"] // 20), int(c["bottom"] // 20) + 1):
                grid.setdefault((gx, gy), []).append(c)
    seen = set()
    for cell in grid.values():
        for i, a in enumerate(cell):
            for b in cell[i + 1:]:
                if abs(a["top"] - b["top"]) < 1.0:
                    continue
                ix = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
                iy = min(a["bottom"], b["bottom"]) - max(a["top"], b["top"])
                if ix <= 0 or iy <= 0:
                    continue
                small = min((a["x1"] - a["x0"]) * (a["bottom"] - a["top"]), (b["x1"] - b["x0"]) * (b["bottom"] - b["top"]))
                key = (round(a["x0"]), round(a["top"]), round(b["x0"]), round(b["top"]))
                if small and ix * iy > 0.25 * small and key not in seen:
                    seen.add(key)
                    hits.append(a["text"] + "/" + b["text"])
    return ["chữ chồng lên nhau ở %d chỗ, ví dụ %s" % (len(hits), " ".join(hits[:6]))] if hits else []


def to_hex(c):
    if c is None:
        return None
    if isinstance(c, (int, float)):
        c = (c, c, c)
    c = tuple(c)
    if len(c) == 1:
        c = (c[0],) * 3
    if len(c) == 4:
        cy, m, yy, k = c
        c = ((1 - cy) * (1 - k), (1 - m) * (1 - k), (1 - yy) * (1 - k))
    return "#%02X%02X%02X" % tuple(round(255 * x) for x in c[:3])


def qa_pdf(path):
    import pdfplumber, warnings, io, contextlib
    flags, MM = [], 72 / 25.4
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with contextlib.redirect_stderr(io.StringIO()):
            with pdfplumber.open(path) as pdf:
                if len(pdf.pages) != 1:
                    flags.append("PDF có %d trang, cần đúng 1" % len(pdf.pages))
                pg = pdf.pages[0]
                text = pg.extract_text() or ""
                fonts = sorted({c["fontname"].split("+")[-1] for c in pg.chars})
                for f in fonts:
                    if not f.startswith(("BVP", "BeVietnamPro", "Lora")):
                        flags.append("font ngoài chuẩn: %s" % f)
                limit = pg.height - 20 * MM
                big = [c for c in pg.chars if c["bottom"] > limit and c["size"] > 8.5]
                if big:
                    flags.append("chữ lớn hơn 8,5pt trong vùng chân trang 20mm (%d ký tự)" % len(big))
                out = [c for c in pg.chars if c["x1"] > pg.width + 0.5 or c["bottom"] > pg.height + 0.5]
                if out:
                    flags.append("chữ tràn ra ngoài trang (%d ký tự)" % len(out))
                off = {}
                for o in pg.rects + pg.lines + pg.curves:
                    for key in ("non_stroking_color", "stroking_color"):
                        h = to_hex(o.get(key))
                        if h and h not in PALETTE and h != "#000000":
                            off[h] = off.get(h, 0) + 1
                for c in pg.chars:
                    h = to_hex(c.get("non_stroking_color"))
                    if h and h not in PALETTE:
                        off[h] = off.get(h, 0) + 1
                for h, n in sorted(off.items()):
                    flags.append("màu ngoài bảng màu %s ×%d" % (h, n))
                flags += overlaps(pg.chars)
                flat = re.sub(r"\s+", " ", text)
                if FOOT.split(" —")[0] not in flat:
                    flags.append("không thấy dòng chân trang bảo mật (có thể bị cắt)")
                flags += guard_numbers(flat, "PDF")
    return flags, fonts


def rasterize(pdf, png):
    if shutil.which("pdftoppm"):
        stem = png[:-4] if png.endswith(".png") else png
        subprocess.run(["pdftoppm", "-png", "-r", "200", "-singlefile", pdf, stem], check=True)
        return
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf)
    doc[0].render(scale=200 / 72).to_pil().save(png)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kpi", required=True)
    ap.add_argument("--leads")
    ap.add_argument("--logo", required=True)
    ap.add_argument("--today", required=True)
    ap.add_argument("--out-pdf", required=True)
    ap.add_argument("--out-png", required=True)
    ap.add_argument("--out-zalo", required=True)
    ap.add_argument("--keep-html")
    a = ap.parse_args()
    try:
        today = datetime.date.fromisoformat(a.today)
    except ValueError:
        die("--today phai la YYYY-MM-DD")
    for f in ("BeVietnamPro-Regular.ttf", "BeVietnamPro-SemiBold.ttf", "BeVietnamPro-Bold.ttf",
              "BeVietnamPro-Medium.ttf", "lora-latin-700-normal.woff2", "lora-vietnamese-700-normal.woff2"):
        if not os.path.isfile(os.path.join(FONTS, f)):
            die("thieu font %s trong %s" % (f, FONTS))
    kpi = load(a.kpi)
    leads = None
    if a.leads and os.path.isfile(a.leads):
        leads = load(a.leads)
    with open(a.logo, "rb") as f:
        logo = base64.b64encode(f.read()).decode()
    doc, al, _ = build_html(kpi, leads, logo, today)
    if a.keep_html:
        with open(a.keep_html, "w", encoding="utf-8") as f:
            f.write(doc)
    from weasyprint import HTML
    HTML(string=doc, base_url=HERE).write_pdf(a.out_pdf)
    rasterize(a.out_pdf, a.out_png)
    z = zalo(kpi, leads, al, today)
    with open(a.out_zalo, "w", encoding="utf-8") as f:
        f.write(z)
    flags, fonts = qa_pdf(a.out_pdf)
    flags += guard_numbers(z.replace(PAGE_URL, ""), "Zalo")
    print(json.dumps({"pdf": a.out_pdf, "png": a.out_png, "zalo": a.out_zalo, "fonts": fonts,
                      "alerts": len(al), "zalo_words": len(z.split()), "qa": flags or "sach"}, ensure_ascii=False))
    sys.exit(1 if flags else 0)


if __name__ == "__main__":
    main()
