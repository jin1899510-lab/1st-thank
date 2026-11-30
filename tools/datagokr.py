"""공공데이터포털(data.go.kr) — 상권분석용 3종 (무료). 키: ~/.datagokr.json {"service_key"} — 값은 출력하지 않는다.

  python tools/datagokr.py area --client 아미산 --industry 중식        # clients.csv 좌표·주소로
  python tools/datagokr.py area --x 129.1485 --y 35.1583 --slug amisan --industry 중식
  → proposals/<slug>/data/datagokr.json, datagokr.md

1) 소상공인시장진흥공단 상가(상권)정보 — 반경 300m·1km 안 가게 수, 업종(소분류)별, 같은 업종 가게 목록
2) 국토교통부 아파트 매매 실거래가 — 같은 법정동 최근 3개월 거래 건수·중간 가격·평당가 (배후 구매력)
3) 행정안전부 식품_일반음식점 인허가 — 같은 법정동 같은 업태 영업 중 수, 최근 12개월 개업·폐업 수와 이름 (외식업만)
"""
import argparse, csv, datetime as dt, json, statistics as st, sys, time
from pathlib import Path
try:
    import defusedxml.ElementTree as ET  # 안전한 XML 파서가 있으면 사용
except ImportError:
    import xml.etree.ElementTree as ET

import requests

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
AIC = Path(r"C:\Users\lee\claude-work\ai-citation")
STORE = "https://apis.data.go.kr/B553077/api/open/sdsc2/storeListInRadius"
APT = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade"
REST = "https://apis.data.go.kr/1741000/general_restaurants/info"

# 업종 이름 → (상가정보 소분류에 들어가는 말, 인허가 업태에 들어가는 말)
IND = {"중식": ("중국", "중국"), "한식": ("한식", "한식"), "일식": ("일식", "일식"), "양식": ("양식", "경양식"),
       "고기": ("고기", "한식"), "국밥": ("국밥", "한식"), "족발": ("족발", "한식"), "초밥": ("일식", "일식"),
       "카페": ("카페", "커피"), "치킨": ("치킨", "통닭"), "분식": ("분식", "분식"), "주점": ("주점", "호프"),
       "피부과": ("피부/비뇨", None), "안과": ("안과 의원", None), "치과": ("치과", None), "약국": ("약국", None), "메이크업": ("메이크업", None),
       "자동차정비": ("자동차", None)}


def key():
    p = Path.home() / ".datagokr.json"
    if not p.exists():
        sys.exit("공공데이터포털 키가 없습니다 (~/.datagokr.json).")
    return json.loads(p.read_text(encoding="utf-8"))["service_key"]


def _get(url, params, timeout=60, tries=3):
    params = {"serviceKey": key(), **params}
    for i in range(tries):
        try:
            r = requests.get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                return r
        except requests.RequestException:
            pass
        time.sleep(3 + i * 4)
    return None


# ---------------------------------------------------------------- 1) 상가정보
def stores(x, y, radius):
    out, page = [], 1
    while page <= 20:
        r = _get(STORE, {"pageNo": page, "numOfRows": 1000, "radius": radius, "cx": x, "cy": y, "type": "json"})
        if not r:
            break
        try:
            b = r.json()["body"]
        except Exception:
            break
        items = b.get("items") or []
        out += items
        if len(out) >= int(b.get("totalCount") or 0) or not items:
            break
        page += 1
    return out


def store_summary(items, word):
    from collections import Counter
    sub = Counter(i.get("indsSclsNm") for i in items)
    mid = Counter(i.get("indsMclsNm") for i in items)
    same = [i for i in items if word and word in (i.get("indsSclsNm") or "")] if word else []
    return {"total": len(items), "by_middle": mid.most_common(12), "by_small": sub.most_common(15),
            "same_count": len(same), "same": [f"{i.get('bizesNm')} {i.get('brchNm') or ''}".strip() for i in same][:40],
            "lawd_cd": (items[0].get("signguCd") if items else None), "ldong": (items[0].get("ldongNm") if items else None),
            "gu": (items[0].get("signguNm") if items else None), "adong": (items[0].get("adongNm") if items else None)}


# ---------------------------------------------------------------- 2) 아파트 실거래가
def apt(lawd_cd, ldong, months=3):
    rows = []
    d = dt.date.today().replace(day=1)
    for _ in range(months):
        d = (d - dt.timedelta(days=1)).replace(day=1)
        r = _get(APT, {"LAWD_CD": lawd_cd, "DEAL_YMD": d.strftime("%Y%m"), "numOfRows": 1000, "pageNo": 1})
        if not r:
            continue
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError:
            continue
        for it in root.iter("item"):
            g = lambda t: (it.findtext(t) or "").strip()
            if ldong and g("umdNm") != ldong:
                continue
            try:
                amt = int(g("dealAmount").replace(",", ""))
                area = float(g("excluUseAr"))
            except ValueError:
                continue
            rows.append({"apt": g("aptNm"), "amount": amt, "area": area, "ym": f"{g('dealYear')}-{g('dealMonth')}", "floor": g("floor")})
    if not rows:
        return {"count": 0}
    per_py = [r["amount"] / (r["area"] / 3.3058) for r in rows if r["area"]]
    top = sorted(rows, key=lambda r: -r["amount"])[:5]
    from collections import Counter
    return {"count": len(rows), "median_amount_manwon": int(st.median(r["amount"] for r in rows)),
            "median_per_pyeong_manwon": int(st.median(per_py)), "months": months,
            "top_complexes": Counter(r["apt"] for r in rows).most_common(6),
            "highest": [f"{r['apt']} {r['area']:.0f}㎡ {r['amount']:,}만원 ({r['ym']})" for r in top]}


# ---------------------------------------------------------------- 3) 일반음식점 인허가
def _count(cond):
    r = _get(REST, {"pageNo": 1, "numOfRows": 50, "returnType": "json", **cond}, timeout=90)
    if not r:
        return None, []
    b = r.json()["response"]["body"]
    items = (b.get("items") or {}).get("item") or []
    return int(b.get("totalCount") or 0), items


def restaurants(gu, ldong, upte, months=12):
    since = (dt.date.today() - dt.timedelta(days=30 * months)).isoformat()
    base = {"cond[LOTNO_ADDR::LIKE]": f"{gu} {ldong}"}
    if upte:
        base["cond[BZSTAT_SE_NM::LIKE]"] = upte
    total, _ = _count(base)
    opened, oi = _count({**base, "cond[LCPMT_YMD::GTE]": since})
    closed, ci = _count({**base, "cond[CLSBIZ_YMD::GTE]": since})
    return {"area": f"{gu} {ldong}", "upte": upte or "전체", "since": since, "ever_registered": total,
            "opened_12m": opened, "closed_12m": closed,
            "opened": [f"{i.get('BPLC_NM')} ({i.get('LCPMT_YMD')}, {i.get('DTL_SALS_STTS_NM')})" for i in oi][:20],
            "closed": [f"{i.get('BPLC_NM')} (폐업 {i.get('CLSBIZ_YMD')})" for i in ci][:20]}


# ---------------------------------------------------------------- 4) 부산 카드 이용금액 (행정동·업종, 월별 일평균)
BUSAN_CARD = "https://apis.data.go.kr/6260000/DongSalesBizService/getDongSalesBiz"
CARD_CAT = {"음식점": "음식/주점", "중식": "음식/주점", "한식": "음식/주점", "일식": "음식/주점", "양식": "음식/주점", "고기": "음식/주점",
            "국밥": "음식/주점", "족발": "음식/주점", "초밥": "음식/주점", "카페": "음식/주점", "치킨": "음식/주점", "분식": "음식/주점", "주점": "음식/주점",
            "피부과": "의료", "안과": "의료", "약국": "의료", "메이크업": "미용", "미용": "미용", "자동차정비": "자동차", "배관": "생활", "철거": "생활"}


def _busan(**p):
    rows, page = [], 1
    while page <= 10:
        r = _get(BUSAN_CARD, {"pageNo": page, "numOfRows": 1000, "resultType": "json", **p})
        if not r:
            break
        b = r.json()["response"]["body"]
        items = (b.get("items") or {}).get("item") or []
        rows += items
        if len(rows) >= int(b.get("totalCount") or 0) or not items:
            break
        page += 1
    return rows


def busan_card(gu, adong, industry):
    """우리 행정동의 업종 카드 이용금액(월별 일평균) 추이 + 같은 구 안 동별 순위 (가장 최근 달)."""
    cat = CARD_CAT.get(industry, "음식/주점")
    name = f"{gu} {adong}"
    mine = [r for r in _busan(hname=name) if r.get("ryLNm") == cat]
    if not mine:
        return {"status": f"자료 없음 ({name})"}
    mine.sort(key=lambda r: r["stdYm"])
    latest = mine[-1]["stdYm"]
    allm = [r for r in _busan(stdYm=latest) if r.get("ryLNm") == cat and (r.get("hname") or "").startswith(gu)]
    allm.sort(key=lambda r: -int(r["avgAmt"]))
    rank = next((i + 1 for i, r in enumerate(allm) if r["hname"] == name), None)
    yoy = next((r for r in mine if r["stdYm"] == f"{int(latest[:4]) - 1}{latest[4:]}"), None)
    return {"category": cat, "dong": name, "latest": latest,
            "latest_daily_amount": int(mine[-1]["avgAmt"]), "latest_daily_count": int(mine[-1]["avgCnt"]),
            "yoy_change_pct": round((int(mine[-1]["avgAmt"]) / int(yoy["avgAmt"]) - 1) * 100, 1) if yoy and int(yoy["avgAmt"]) else None,
            "rank_in_gu": rank, "dongs_in_gu": len(allm),
            "top_in_gu": [(r["hname"].replace(gu + " ", ""), int(r["avgAmt"])) for r in allm[:5]],
            "monthly": [(r["stdYm"], int(r["avgAmt"]), int(r["avgCnt"])) for r in mine[-24:]]}


# ---------------------------------------------------------------- 묶음
def area(x, y, industry):
    word, upte = IND.get(industry, (industry, None))
    out = {"collected": dt.date.today().isoformat(), "industry": industry}
    near = stores(x, y, 300)
    wide = stores(x, y, 1000)
    out["stores_300m"] = store_summary(near, word)
    out["stores_1km"] = store_summary(wide, word)
    s = out["stores_1km"]
    if s.get("lawd_cd"):
        out["apt"] = apt(s["lawd_cd"], s["ldong"])
        if upte is not None or industry in ("음식점",):
            out["restaurants_same"] = restaurants(s["gu"], s["ldong"], upte)
            out["restaurants_all"] = restaurants(s["gu"], s["ldong"], None)
        if str(s["lawd_cd"]).startswith("26") and s.get("adong"):
            out["busan_card"] = busan_card(s["gu"], s["adong"], industry)
    return out


def to_md(d, title):
    a, b = d["stores_300m"], d["stores_1km"]
    md = [f"# 공공데이터 상권 자료 — {title} ({b.get('gu')} {b.get('ldong')})", "",
          f"출처: 공공데이터포털 — 소상공인시장진흥공단 상가(상권)정보, 국토교통부 아파트 매매 실거래가, 행정안전부 일반음식점 인허가 ({d['collected']} 조회)", "",
          "## 반경 안 가게 (상가정보)", "| 반경 | 전체 가게 | 같은 업종(" + d["industry"] + ") |", "|---|---|---|",
          f"| 300m | {a['total']} | {a['same_count']} |", f"| 1km | {b['total']} | {b['same_count']} |", "",
          "- 1km 업종(중분류) 상위: " + " · ".join(f"{k} {v}" for k, v in b["by_middle"][:8]),
          "- 1km 업종(소분류) 상위: " + " · ".join(f"{k} {v}" for k, v in b["by_small"][:10]),
          "- 300m 같은 업종 가게: " + (", ".join(a["same"]) or "없음")]
    ap = d.get("apt") or {}
    if ap.get("count"):
        md += ["", f"## 배후 아파트 시세 ({b.get('ldong')}, 최근 {ap['months']}개월 매매 {ap['count']}건)",
               f"- 중간 거래가 **{ap['median_amount_manwon']:,}만원**, 전용 평당 중간 **{ap['median_per_pyeong_manwon']:,}만원**",
               "- 거래 많은 단지: " + " · ".join(f"{k} {v}건" for k, v in ap["top_complexes"]),
               "- 높은 거래: " + " / ".join(ap["highest"][:3])]
    for k, lab in (("restaurants_same", "같은 업태"), ("restaurants_all", "음식점 전체")):
        r = d.get(k)
        if r:
            md += ["", f"## 일반음식점 개업·폐업 — {lab} ({r['area']}, {r['upte']}, {r['since']} 이후)",
                   f"- 지금까지 등록 {r['ever_registered']}곳 · 최근 12개월 **개업 {r['opened_12m']} / 폐업 {r['closed_12m']}**"]
            if k == "restaurants_same":
                md += ["- 개업: " + (", ".join(r["opened"]) or "없음"), "- 폐업: " + (", ".join(r["closed"]) or "없음")]
    bc = d.get("busan_card") or {}
    if bc.get("monthly"):
        md += ["", f"## 카드 이용금액 — {bc['dong']} '{bc['category']}' (부산시, 월별 하루 평균)",
               f"- 가장 최근 {bc['latest'][:4]}-{bc['latest'][4:]}: 하루 평균 **{bc['latest_daily_amount']:,}원**, {bc['latest_daily_count']:,}건"
               + (f" · 1년 전보다 **{bc['yoy_change_pct']:+}%**" if bc.get("yoy_change_pct") is not None else ""),
               f"- 같은 구 {bc['dongs_in_gu']}개 동 중 **{bc['rank_in_gu']}위** · 상위: " + " · ".join(f"{n} {a:,}" for n, a in bc["top_in_gu"]),
               "- 최근 12개월(하루 평균 금액): " + " · ".join(f"{m[2:4]}.{m[4:]} {a // 10000:,}만" for m, a, _ in bc["monthly"][-12:])]
    md += ["", "- 법정동 기준(예: 우동 = 우1·2·3동 전체). 상가정보는 분기 갱신, 인허가는 매일 갱신. 부산 카드 자료는 발표까지 시차가 있다."]
    return "\n".join(md)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("area"); a.add_argument("--client"); a.add_argument("--x", type=float); a.add_argument("--y", type=float)
    a.add_argument("--slug"); a.add_argument("--industry", default="음식점")
    sp.add_parser("check")
    x = ap.parse_args()
    if x.cmd == "check":
        print("공공데이터포털 연결 정상" if _get(STORE, {"pageNo": 1, "numOfRows": 1, "radius": 100, "cx": 127.0, "cy": 37.5, "type": "json"}) else "공공데이터포털 응답 없음")
        return
    title, lon, lat, slug = x.client or x.slug, x.x, x.y, x.slug
    if x.client:
        with open(AIC / "clients.csv", encoding="utf-8-sig") as f:
            c = next((r for r in csv.DictReader(f) if r["name"] == x.client), None)
        if not c:
            sys.exit("clients.csv에 없는 업체")
        lon, lat = float(c["x"]), float(c["y"])
        slug = slug or f"_monthly/{c['id']}"
    d = area(lon, lat, x.industry)
    out = ROOT / "proposals" / slug / "data"
    out.mkdir(parents=True, exist_ok=True)
    (out / "datagokr.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "datagokr.md").write_text(to_md(d, title), encoding="utf-8")
    print(f"저장: {out / 'datagokr.md'}")


if __name__ == "__main__":
    main()
