"""SGIS 오픈API(통계지리정보서비스, 국가데이터처) — 상권분석용 인구·가구·사업체 통계.

키: ~/.sgis.json {"consumer_key","consumer_secret"} (2026-11-30 발급, 서비스명 gamsa-area). 값은 출력하지 않는다.

사용:
  python tools/sgis.py area --client 아미산 [--industry 중식]          # clients.csv 좌표로
  python tools/sgis.py area --x 129.1485 --y 35.1583 --slug amisan --industry 중식
  → proposals/<slug>/data/sgis.json, sgis.md

가져오는 것:
  - 매장이 있는 행정동 확인 (좌표 → 행정동, 주소 착오 방지)
  - 그 동의 총인구·가구·평균 가구원·평균 나이·인구밀도·노령화지수·사업체 수·종사자 수
  - 구 안의 모든 동 비교 (인구·평균 나이·가구원·사업체) → 우리 동의 위치
  - 집계구(동보다 좁은 구역) 단위 인구 — 가장 붐비는 구역
  - 같은 업종 사업체 수 (산업분류 코드) — 동 전체·집계구별, 구 안 동별 비교
"""
import argparse, csv, json, os, sys, time
from pathlib import Path

import requests

H = "https://sgisapi.mods.go.kr/OpenAPI3"
TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
AIC = Path(r"C:\Users\lee\claude-work\ai-citation")

# 한국표준산업분류(10차) — SGIS class_code
INDUSTRY = {
    "음식점": "I56", "한식": "I56111", "중식": "I56121", "일식": "I56122", "양식": "I56123", "기타외국식": "I56129",
    "제과": "I56191", "피자햄버거": "I56192", "치킨": "I56193", "분식": "I56194", "주점": "I5621", "카페": "I56221",
    "의원": "Q86201", "치과": "Q86202", "한의원": "Q86203", "약국": "G47811", "미용": "S96112", "피부관리": "S96113",
    "자동차정비": "S95211", "법무": "M7110", "세무회계": "M7120",
}


def keys():
    p = Path.home() / ".sgis.json"
    if not p.exists():
        sys.exit("SGIS 키가 없습니다 (~/.sgis.json).")
    return json.loads(p.read_text(encoding="utf-8"))


_TOK = {}


def token():
    if _TOK.get("t") and time.time() - _TOK["at"] < 3000:
        return _TOK["t"]
    j = requests.get(H + "/auth/authentication.json", params=keys(), timeout=20).json()
    if str(j.get("errCd")) != "0":
        sys.exit(f"SGIS 인증 실패: {j.get('errMsg')}")
    _TOK.update(t=j["result"]["accessToken"], at=time.time())
    return _TOK["t"]


def get(path, **q):
    q["accessToken"] = token()
    for i in range(3):
        try:
            j = requests.get(H + path, params=q, timeout=30).json()
            return j.get("result") if str(j.get("errCd")) == "0" else None
        except Exception:
            time.sleep(2 + i * 2)
    return None


def num(v):
    try:
        return float(str(v).replace(",", ""))
    except Exception:
        return None


def locate(lon, lat):
    t = get("/transformation/transcoord.json", src="4326", dst="5179", posX=lon, posY=lat)
    r = get("/addr/rgeocode.json", x_coor=t["posX"], y_coor=t["posY"], addr_type=20)[0]
    return {"adm_cd": r["sido_cd"] + r["sgg_cd"] + r["emdong_cd"], "sgg_cd": r["sido_cd"] + r["sgg_cd"],
            "name": r["full_addr"], "dong": r["emdong_nm"], "gu": r["sgg_nm"]}


def latest(path, years, **q):
    for y in years:
        r = get(path, year=y, **q)
        if r:
            return y, r
    return None, None


def company_total(adm_cd, code, years=("2023", "2022")):
    y, r = latest("/stats/company.json", years, adm_cd=adm_cd, class_code=code)
    if not r:
        return y, None, []
    total = r[0].get("all_corp_cnt")
    parts = sorted(((x["adm_cd"], int(num(x.get("corp_cnt")) or 0)) for x in r), key=lambda t: -t[1])
    return y, total, parts


def area(lon, lat, industries):
    loc = locate(lon, lat)
    out = {"location": loc}
    py, pop = latest("/stats/population.json", ("2024", "2023"), adm_cd=loc["adm_cd"])
    out["population_year"] = py
    out["dong"] = pop[0] if pop else {}
    # 구 안 모든 동 비교
    _, dongs = latest("/stats/population.json", (py or "2024",), adm_cd=loc["sgg_cd"], low_search="1")
    rows = []
    for d in dongs or []:
        rows.append({"adm_cd": d["adm_cd"], "name": d["adm_nm"].split()[-1] if d.get("adm_nm") else d["adm_cd"],
                     "pop": num(d.get("tot_ppltn")), "avg_age": num(d.get("avg_age")), "fmember": num(d.get("avg_fmember_cnt")),
                     "corp": num(d.get("corp_cnt")), "worker": num(d.get("employee_cnt"))})
    out["gu_dongs"] = rows
    # 집계구 인구
    _, tracts = latest("/stats/population.json", (py or "2024",), adm_cd=loc["adm_cd"], low_search="1")
    out["tracts"] = sorted(({"adm_cd": t["adm_cd"], "pop": num(t.get("tot_ppltn")), "avg_age": num(t.get("avg_age")),
                             "fmember": num(t.get("avg_fmember_cnt")), "corp": num(t.get("corp_cnt"))} for t in tracts or []),
                           key=lambda t: -(t["pop"] or 0))
    # 업종 사업체 수 (우리 동 + 구 안 동별)
    out["industry"] = {}
    for name in industries:
        code = INDUSTRY.get(name, name)
        cy, total, parts = company_total(loc["adm_cd"], code)
        by_dong = []
        for d in rows:
            _, t2, _ = company_total(d["adm_cd"], code, (cy,) if cy else ("2023",))
            by_dong.append((d["name"], t2))
            time.sleep(0.2)
        out["industry"][name] = {"code": code, "year": cy, "dong_total": total, "top_tracts": parts[:5],
                                 "gu_by_dong": sorted(by_dong, key=lambda t: -(t[1] or 0))}
    return out


def to_md(d, title):
    L, dg = d["location"], d["dong"]
    md = [f"# SGIS 상권 통계 — {title} ({L['name']})", "",
          f"출처: SGIS 오픈API(국가데이터처), 인구·가구 {d.get('population_year')}년, 사업체 조사 연도는 업종별 표기. 매장 좌표로 행정동 확인.", "",
          "## 우리 동", "| 항목 | 값 |", "|---|---|"]
    for k, lab in [("tot_ppltn", "총인구"), ("tot_family", "가구 수"), ("avg_fmember_cnt", "평균 가구원"), ("avg_age", "평균 나이"),
                   ("ppltn_dnsty", "인구밀도(명/㎢)"), ("aged_child_idx", "노령화지수"), ("corp_cnt", "사업체 수"), ("employee_cnt", "종사자 수")]:
        md.append(f"| {lab} | {dg.get(k, '-')} |")
    rows = [r for r in d["gu_dongs"] if r["pop"]]
    if rows:
        md += ["", f"## {L['gu']} 동별 비교 (인구 많은 순)", "| 동 | 인구 | 평균 나이 | 평균 가구원 | 사업체 | 종사자 |", "|---|---|---|---|---|---|"]
        for r in sorted(rows, key=lambda r: -r["pop"]):
            mark = " **(우리)**" if r["adm_cd"] == L["adm_cd"] else ""
            md.append(f"| {r['name']}{mark} | {int(r['pop']):,} | {r['avg_age']} | {r['fmember']} | {int(r['corp'] or 0):,} | {int(r['worker'] or 0):,} |")
    if d["tracts"]:
        md += ["", "## 집계구(동보다 좁은 구역) — 인구 많은 곳 5", "| 집계구 코드 | 인구 | 평균 나이 | 평균 가구원 | 사업체 |", "|---|---|---|---|---|"]
        for t in d["tracts"][:5]:
            md.append(f"| {t['adm_cd']} | {int(t['pop'] or 0):,} | {t['avg_age']} | {t['fmember']} | {int(t['corp'] or 0)} |")
    for name, v in d["industry"].items():
        md += ["", f"## 같은 업종 사업체 수 — {name} ({v['code']}, {v['year']}년)",
               f"- 우리 동 전체: **{v['dong_total']}곳**",
               "- 구 안 동별: " + " · ".join(f"{n} {c}" for n, c in v["gu_by_dong"] if c is not None)]
    md += ["", "- 사업체 수는 조사 시점 기준이라 최근 개업·폐업은 플레이스 반경 조사로 보완한다."]
    return "\n".join(md)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("area"); a.add_argument("--client"); a.add_argument("--x", type=float); a.add_argument("--y", type=float)
    a.add_argument("--slug"); a.add_argument("--industry", default="음식점", help="쉼표로 여러 개: 중식,음식점")
    sp.add_parser("check")
    x = ap.parse_args()
    if x.cmd == "check":
        token(); print("SGIS 연결 정상"); return
    title, lon, lat, slug = x.client or x.slug, x.x, x.y, x.slug
    if x.client:
        with open(AIC / "clients.csv", encoding="utf-8-sig") as f:
            c = next((r for r in csv.DictReader(f) if r["name"] == x.client), None)
        if not c:
            sys.exit("clients.csv에 없는 업체")
        lon, lat = float(c["x"]), float(c["y"])
        slug = slug or f"_monthly/{c['id']}"
    if lon is None:
        sys.exit("--client 또는 --x --y")
    inds = [i.strip() for i in x.industry.split(",") if i.strip()]
    d = area(lon, lat, inds)
    out = ROOT / "proposals" / slug / "data"
    out.mkdir(parents=True, exist_ok=True)
    (out / "sgis.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "sgis.md").write_text(to_md(d, title), encoding="utf-8")
    print(f"저장: {out / 'sgis.md'} · {d['location']['name']} · 업종 {', '.join(inds)}")


if __name__ == "__main__":
    main()
