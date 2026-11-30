"""업체별 매달 숫자를 한 파일(metrics.csv)에 쌓고 그래프(PNG)로 그린다.

  python tools/metrics.py add --client 아미산 --month 2026-11     # collect/YYYY-MM.json + 순위 기록(YYYY-MM.json)에서 숫자 뽑아 쌓기
  python tools/metrics.py chart --client 아미산 [--out 파일.png]   # 순위·리뷰·블로그 입소문·검색량 흐름 그래프
  python tools/metrics.py set --client 아미산 --month 2026-11 --metric "순위|해운대 상견례" --value 5 --source 애드로그   # 손으로 넣기

metrics.csv 칸: month, metric, value, source  (같은 month+metric+source는 덮어씀)
metric 이름: "순위|<키워드>", "애드로그순위|<키워드>", "방문자리뷰", "블로그리뷰", "블로그30일|<이름>", "검색량|<키워드>", "업체명검색|<이름>"
"""
import argparse, csv, json, sys
from pathlib import Path

AIC = Path(r"C:\Users\lee\claude-work\ai-citation")
FIELDS = ["month", "metric", "value", "source"]


def path(client):
    return AIC / client / "metrics.csv"


def load(client):
    p = path(client)
    if not p.exists():
        return []
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def save(client, rows):
    p = path(client); p.parent.mkdir(parents=True, exist_ok=True)
    rows.sort(key=lambda r: (r["month"], r["metric"], r["source"]))
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, FIELDS); w.writeheader(); w.writerows(rows)


def upsert(rows, month, metric, value, source):
    if value is None or value == "":
        return
    if isinstance(value, str):
        value = value.replace(",", "").strip()
    for r in rows:
        if r["month"] == month and r["metric"] == metric and r["source"] == source:
            r["value"] = str(value); return
    rows.append({"month": month, "metric": metric, "value": str(value), "source": source})


def add(client, month):
    rows = load(client)
    d = AIC / client
    # 순위 기록 (ai-citation-check / 월간 분석)
    for f in sorted(d.glob(f"{month}*.json")):
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        ranks = j.get("ranks") or (j.get("place") or {}).get("ranks") or {}
        src = "모바일목록" + ("(시범)" if "trial" in f.name else "")
        for k, v in ranks.items():
            upsert(rows, month, f"순위|{k}", v if v is not None else "", src)
        am = (j.get("place") or {}).get(next((k for k in (j.get("place") or {}) if isinstance((j.get("place") or {}).get(k), dict) and "visitor_reviews" in j["place"][k]), ""), {}) if j.get("place") else {}
        if isinstance(am, dict):
            upsert(rows, month, "방문자리뷰", am.get("visitor_reviews"), "플레이스")
            upsert(rows, month, "블로그리뷰", am.get("blog_reviews"), "플레이스")
    c = d / "collect" / f"{month}.json"
    if c.exists():
        j = json.loads(c.read_text(encoding="utf-8"))
        b = j.get("buzz_us") or {}
        upsert(rows, month, f"블로그30일|{b.get('query')}", b.get("blog_30d"), "네이버검색")
        for x in j.get("buzz_competitors") or []:
            upsert(rows, month, f"블로그30일|{x.get('query')}", x.get("blog_30d"), "네이버검색")
        vr = (j.get("keyword_volumes") or {}).get("rows") or {}
        for kw, r in (vr.items() if isinstance(vr, dict) else []):
            tot = r.get("총 검색수")
            upsert(rows, month, f"검색량|{kw}", tot if isinstance(tot, int) else "", "검색광고API")
        for t in j.get("brand_trend") or []:
            vals = [v for _, v in t["data"]]
            if vals:
                upsert(rows, month, f"업체명검색|{t['name']}", round(vals[-1], 1), "데이터랩(상대값)")
        for sn in j.get("place_snapshots") or []:
            nm = sn.get("label") or sn.get("name")
            for key, lab in (("images", "사진"), ("visitor_reviews", "방문자리뷰"), ("blog_reviews", "블로그리뷰"), ("image_reviews", "사진리뷰")):
                upsert(rows, month, f"{lab}|{nm}", sn.get(key), "플레이스")
            a30 = sn.get("adlog_30d") or {}
            upsert(rows, month, f"리뷰증가30일|{nm}", a30.get("visit_change"), "애드로그")
            upsert(rows, month, f"블로그증가30일|{nm}", a30.get("blog_change"), "애드로그")
            if a30.get("save"):
                upsert(rows, month, f"저장수|{nm}", str(a30["save"][1] or "").replace("+", "").replace(",", ""), "애드로그")
        for pr in j.get("platform_ratings") or []:
            nm = pr.get("label")
            kk, gg = pr.get("kakao") or {}, pr.get("google") or {}
            upsert(rows, month, f"카카오평점|{nm}", kk.get("rating"), "카카오맵")
            upsert(rows, month, f"카카오리뷰|{nm}", kk.get("reviews"), "카카오맵")
            upsert(rows, month, f"구글평점|{nm}", gg.get("rating"), "구글")
            upsert(rows, month, f"구글리뷰|{nm}", gg.get("reviews"), "구글")
        a = j.get("adlog") or {}
        if a.get("status") == "ok":
            for r in a.get("keyword_ranks") or []:
                upsert(rows, month, f"애드로그순위|{r['keyword']}", r.get("rank"), "애드로그")
            upsert(rows, month, "방문자리뷰", a.get("visit_reviews"), "애드로그")
            upsert(rows, month, "블로그리뷰", a.get("blog_reviews"), "애드로그")
        rc = j.get("rank_check") or {}
        for r in rc.get("keywords") or []:
            upsert(rows, month, f"순위체크|{r['keyword']}", r.get("latest"), "애드로그 순위체크")
    save(client, rows)
    print(f"{client} {month}: metrics {len([r for r in rows if r['month']==month])}개")


def chart(client, out=None, core=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    for fn in ["Malgun Gothic", "NanumGothic", "Noto Sans KR"]:
        if any(fn in f.name for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = fn; break
    plt.rcParams["axes.unicode_minus"] = False
    rows = load(client)
    if not rows:
        sys.exit("metrics.csv가 비어 있음")
    months = sorted({r["month"] for r in rows})

    def series(prefix, src=None):
        s = {}
        for r in rows:
            if r["metric"].startswith(prefix) and (src is None or r["source"].startswith(src)) and r["value"] not in ("", "None"):
                s.setdefault(r["metric"].split("|", 1)[-1].replace(" ", "") if prefix.startswith("애드로그") else r["metric"].split("|", 1)[-1], {})[r["month"]] = float(str(r["value"]).replace(",", ""))
        return s

    panels = [("키워드 순위 (애드로그, 낮을수록 좋음)", series("애드로그순위|"), True),
              ("방문자·블로그 리뷰 수", {**{"방문자리뷰": series("방문자리뷰").get("방문자리뷰", {})}, **{"블로그리뷰": series("블로그리뷰").get("블로그리뷰", {})}}, False),
              ("최근 30일 블로그 글 (우리 vs 경쟁사)", series("블로그30일|"), False),
              ("핵심 키워드 월간 검색량", series("검색량|"), False)]
    if core:
        panels[0] = (panels[0][0], {k: v for k, v in panels[0][1].items() if k.replace(" ", "") in [c.replace(" ", "") for c in core]} or panels[0][1], True)
    fig, axes = plt.subplots(2, 2, figsize=(12, 7.5))
    for ax, (title, s, inv) in zip(axes.flat, panels):
        ax.set_title(title, fontsize=11)
        items = sorted(s.items(), key=lambda kv: -len(kv[1]))[:6]
        for name, pts in items:
            xs = [m for m in months if m in pts]
            ax.plot(xs, [pts[m] for m in xs], marker="o", label=name[:14])
        if inv:
            ax.invert_yaxis()
        if items:
            ax.legend(fontsize=7, loc="best")
        else:
            ax.text(0.5, 0.5, "아직 기록 없음", ha="center", va="center", transform=ax.transAxes, color="#999")
        ax.grid(alpha=.3)
    fig.suptitle(f"{client} — 월별 흐름 ({months[0]} ~ {months[-1]})", fontsize=13)
    fig.tight_layout()
    out = out or str(AIC / client / f"metrics_{months[-1]}.png")
    fig.savefig(out, dpi=130)
    print(out)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("add"); a.add_argument("--client", required=True); a.add_argument("--month", required=True)
    c = sp.add_parser("chart"); c.add_argument("--client", required=True); c.add_argument("--out")
    s = sp.add_parser("set"); s.add_argument("--client", required=True); s.add_argument("--month", required=True)
    s.add_argument("--metric", required=True); s.add_argument("--value", required=True); s.add_argument("--source", default="수동")
    x = ap.parse_args()
    if x.cmd == "add":
        add(x.client, x.month)
    elif x.cmd == "chart":
        core = None
        with open(AIC / "clients.csv", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["name"] == x.client:
                    core = [k.strip() for k in r.get("core_keywords", "").split(";") if k.strip()]
        chart(x.client, x.out, core)
    else:
        rows = load(x.client); upsert(rows, x.month, x.metric, x.value, x.source); save(x.client, rows); print("ok")


if __name__ == "__main__":
    main()
