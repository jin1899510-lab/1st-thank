"""업종 흐름 — 수요(검색)·계절·뜨는 말·시장(매출·가게 수)·위험 신호를 한 장에.

  python tools/industry.py --client 아미산 [--month 2026-11] [--groups "중식,짬뽕,짜장면" "베이징덕,북경오리"]
  → ai-citation/<업체>/industry_YYYY-MM.md

쓰는 자료 (모두 무료)
  - 네이버 데이터랩 검색어 트렌드 24개월 (naver_hub) → 업종·대표 메뉴 수요 흐름, 성수기·비수기
  - 네이버 블로그 최신 글 제목 (naver_hub) → 요즘 같이 나오는 말(뜨는 메뉴·상황·표현)
  - 이미 모은 상권 자료가 있으면 같이: 소상공인365(sbiz365.json), 공공데이터(datagokr.json: 개업·폐업·부산 카드), SGIS(sgis.json)
"""
import argparse, collections, csv, datetime as dt, json, re, sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
AIC = Path(r"C:\Users\lee\claude-work\ai-citation")
STOP = set("맛집 추천 후기 리뷰 내돈내산 방문 솔직 최고 강추 정보 위치 메뉴 가격 주차 영업시간 오늘 우리 진짜 너무 그리고 있는 하는 에서 으로 까지 부터 했어요 했습니다 다녀왔어요 다녀온 데이트 점심 저녁 가성비 분위기 좋은 맛있는 the and".split())


def client(name):
    with open(AIC / "clients.csv", encoding="utf-8-sig") as f:
        return next((r for r in csv.DictReader(f) if r["name"] == name), None)


def strip_region(kw, addr):
    toks = kw.split()
    if len(toks) > 1 and (toks[0] in addr or re.search(r"(시|구|동|역|군)$", toks[0]) or toks[0] in ("부산", "서울", "대구", "울산", "창원", "천안", "마린시티", "광안리", "해운대", "강남")):
        return " ".join(toks[1:])
    return kw


def default_groups(c):
    from competitor_set import words_for
    addr = c.get("address") or ""
    kws = [strip_region(k.strip(), addr) for k in (c.get("core_keywords") or "").split(";") if k.strip()]
    kws = [k for k in dict.fromkeys(kws) if k and not re.search(r"맛집$", k)]
    base = words_for(c.get("category"))[:3]
    groups = [",".join(base)] if base else []
    for k in kws[:4]:
        if k not in base:
            groups.append(k)
    return groups[:5]


def demand(groups):
    import naver_hub as nh
    t = nh.trend(groups, months=24)
    out = []
    for r in t.get("results", []):
        pts = [(d["period"][:7], d["ratio"]) for d in r["data"]]
        if not pts:
            continue
        last12, prev12 = [v for _, v in pts[-12:]], [v for _, v in pts[-24:-12]]
        by_m = collections.defaultdict(list)
        for p, v in pts:
            by_m[int(p[5:7])].append(v)
        avg = {m: sum(v) / len(v) for m, v in by_m.items()}
        top = sorted(avg, key=lambda m: -avg[m])[:3]
        low = sorted(avg, key=lambda m: avg[m])[:2]
        yoy = (sum(last12) / len(last12) / (sum(prev12) / len(prev12)) - 1) * 100 if prev12 and sum(prev12) else None
        out.append({"group": r["title"], "keywords": r.get("keywords"), "yoy_pct": round(yoy, 1) if yoy is not None else None,
                    "peak_months": top, "low_months": low, "last": pts[-1], "series": pts})
    return out


def rising_words(query, n=100):
    import naver_hub as nh
    items = nh.search("blog", query, n=n, sort="date")
    cnt = collections.Counter()
    q = set(query.split())
    for it in items:
        t = re.sub(r"<.*?>|&\w+;", " ", it.get("title", ""))
        for w in re.findall(r"[가-힣A-Za-z]{2,}", t):
            if w not in STOP and w not in q and not any(w in x or x in w for x in q):
                cnt[w] += 1
    return cnt.most_common(15), len(items)


def load(slug, name):
    p = ROOT / "proposals" / slug / "data" / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def build(name, month, groups=None, slug=None):
    c = client(name)
    if not c:
        sys.exit("clients.csv에 없는 업체")
    groups = groups or default_groups(c)
    region = next((w for w in (c.get("address") or "").split()[1:3] if re.search(r"(구|시)$", w)), "")
    word = groups[0].split(",")[0]
    md = [f"# {name} 업종 흐름 ({month})", "", f"업종: {c.get('category')} · 지역: {region}", ""]
    try:
        dm = demand(groups)
    except SystemExit as e:
        dm = []
        md.append(f"- 검색 트렌드 실패: {e}")
    if dm:
        md += ["## 1. 수요 흐름 (네이버 검색, 최근 24개월 · 값은 기간 최대=100 상대값)", "| 검색어 묶음 | 최근 1년 vs 그 전 1년 | 성수기 | 비수기 | 가장 최근 |", "|---|---|---|---|---|"]
        for g in dm:
            md.append(f"| {g['group']} ({', '.join(g['keywords'] or [])}) | {g['yoy_pct']:+}% | {', '.join(f'{m}월' for m in g['peak_months'])} | "
                      f"{', '.join(f'{m}월' for m in g['low_months'])} | {g['last'][0]} {g['last'][1]:.0f} |" if g["yoy_pct"] is not None else
                      f"| {g['group']} | - | {', '.join(f'{m}월' for m in g['peak_months'])} | {', '.join(f'{m}월' for m in g['low_months'])} | {g['last'][0]} |")
        nxt = [(dt.date.today().month % 12) + 1, ((dt.date.today().month + 1) % 12) + 1]
        hot = [g["group"] for g in dm if any(m in g["peak_months"] for m in nxt)]
        md += ["", f"- 다음 두 달({nxt[0]}·{nxt[1]}월)이 성수기인 묶음: " + (", ".join(hot) or "없음 — 비수기 대비 이벤트 필요")]
    words, n = rising_words(f"{region} {word}".strip())
    md += ["", f"## 2. 요즘 같이 나오는 말 (네이버 블로그 최신 {n}개 제목 · '{region} {word}')",
           "- " + " · ".join(f"{w} {k}" for w, k in words), "- 메뉴·상황·표현 아이디어로 쓴다(남의 글 문장은 옮기지 않음)."]
    slug = slug or f"_monthly/{c['id']}"
    sb, dg, sg = load(slug, "sbiz365.json"), load(slug, "datagokr.json"), load(slug, "sgis.json")
    md += ["", "## 3. 시장 흐름 (상권 자료가 있으면)"]
    if sb:
        s = sb.get("summary") or {}
        md.append(f"- 소상공인365 ({sb.get('upjong')}): 동네 같은 업종 월평균 매출 {s.get('월평균매출(만원)')}만원, 전년 동월 대비 {s.get('매출 전년동월')}, 업소 {s.get('업소수')}곳 — {s.get('해설') or ''}")
    if dg:
        bc = dg.get("busan_card") or {}
        if bc.get("monthly"):
            md.append(f"- 부산 카드({bc['category']}, {bc['dong']}): 하루 평균 {bc['latest_daily_amount']:,}원, 1년 전 대비 {bc.get('yoy_change_pct')}%, 구 안 {bc.get('rank_in_gu')}위")
        rs = dg.get("restaurants_same")
        if rs:
            ratio = (rs["closed_12m"] / rs["opened_12m"]) if rs.get("opened_12m") else None
            md.append(f"- 같은 업태 개업 {rs['opened_12m']} · 폐업 {rs['closed_12m']} (최근 12개월, {rs['area']})")
            risk = [f"- 폐업/개업 비율 {ratio:.1f}" + (" — 문 닫는 곳이 더 많음: 오래 버틴 집·검증된 맛이 강한 소구점" if ratio and ratio > 1 else " — 새 가게가 더 많이 들어옴: 신규 경쟁 대비(차별화·리뷰 선점)") if ratio else "- 개업 자료 없음"]
        else:
            risk = []
    else:
        risk = []
    if sg:
        for k, v in (sg.get("industry") or {}).items():
            md.append(f"- SGIS 사업체({k}, {v.get('year')}): 우리 동 {v.get('dong_total')}곳")
    if risk:
        md += ["", "## 4. 위험 신호"] + risk
    if not (sb or dg or sg):
        md.append("- 상권 자료 없음 → sbiz365.py / datagokr.py / sgis.py 를 먼저 돌리면 같이 들어간다.")
    md += ["", "## 5. 그래서 (업종 흐름 → 할 일 후보)",
           "- 성수기 1달 전에 소식·쿠폰·광고 예산을 올리고, 비수기에는 단골·재방문 혜택으로 버틴다.",
           "- '요즘 같이 나오는 말' 중 우리에게 맞는 것을 이번 달 소식·릴스 제목에 하나 넣는다.",
           "- 위 숫자와 함께 보고서 '업종 흐름' 장에서 구체적인 할 일(무엇·언제·왜)로 바꾼다."]
    out = AIC / name / f"industry_{month}.md"
    out.write_text("\n".join(md), encoding="utf-8")
    print(out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client", required=True); ap.add_argument("--month", default=dt.date.today().strftime("%Y-%m"))
    ap.add_argument("--groups", nargs="*"); ap.add_argument("--slug")
    a = ap.parse_args()
    build(a.client, a.month, a.groups, a.slug)


if __name__ == "__main__":
    main()
