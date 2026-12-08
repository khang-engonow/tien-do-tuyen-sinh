import json, sys
out, daily, today, repo = sys.argv[1:5]
k = json.load(open(out, encoding="utf-8"))
json.dump({"updated": today, "months": k["months"], "kpi": k["kpi"]},
          open(repo + "/data/kpi.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
p = repo + "/data/daily.json"
try:
    old = json.load(open(p, encoding="utf-8"))
except FileNotFoundError:
    old = []
new = {d["month"]: d for d in json.load(open(daily, encoding="utf-8"))}
rows = [new.pop(d["month"], d) for d in old] + list(new.values())
rows.sort(key=lambda d: d["month"])
json.dump(rows, open(p, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(len(rows), "ky co duong theo ngay:", ", ".join(d["month"] for d in rows))
