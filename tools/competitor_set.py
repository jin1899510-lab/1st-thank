"""업체마다 경쟁사 세트를 세 종류로 정해 두고 매달 같은 곳을 비교한다.

  python tools/competitor_set.py draft --client 아미산        # 초안 → ai-citation/<업체>/competitors.json (confirmed=false)
  python tools/competitor_set.py show  --client 아미산
  python tools/competitor_set.py confirm --client 아미산       # 대표님 확인 후 확정 (confirmed=true)

세 종류
  direct     직접 경쟁 — 같은(비슷한) 업종이면서 반경 안 (가까운 순 최대 5). clients.csv comp_scope=gu 면 구 전체(찾아오는 업체, 여러 검색에 자주 나온 순 최대 6)
  substitute 대체 경쟁 — 업종은 다르지만 손님이 같은 상황(핵심 키워드)에서 고르는 곳, 반경 2배 안 (최대 3)
  keyword    키워드 경쟁 — 핵심 키워드 검색 순위에서 우리보다 위 (최대 5)
monthly_collect.py 는 이 파일이 있으면 여기 이름을 쓴다(direct → keyword → substitute 순, 중복 제거, 최대 6곳).
대표님이 고치려면 competitors.json 에서 이름을 지우거나 추가하면 된다.
"""
import argparse, collections, csv, json, re, sys, time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
AIC = Path(r"C:\Users\lee\claude-work\ai-citation")

SIMILAR = {"중식당": ["중식", "중국", "짬뽕", "딤섬", "마라"], "소고기구이": ["소고기", "한우", "고기", "육류", "갈비", "정육"],
           "돼지국밥": ["국밥", "돼지", "곰탕", "순대"], "한정식": ["한정식", "한식"], "일식당": ["일식", "초밥", "스시", "이자카야", "돈가스"],
           "족발·보쌈": ["족발", "보쌈"], "피부과": ["피부과"], "안과": ["안과"], "약국": ["약국"], "메이크업": ["메이크업", "헤어"],
           "자동차정비": ["정비", "카센터", "수입차", "공업사", "자동차"], "하수구": ["하수구", "배관", "설비", "누수"], "철거": ["철거", "폐기물", "원상복구"]}


def client(name):
    with open(AIC / "clients.csv", encoding="utf-8-sig") as f:
        return next((r for r in csv.DictReader(f) if r["name"] == name), None)


def words_for(category):
    for k, v in SIMILAR.items():
        if k in (category or "") or any(w in (category or "") for w in v):
            return v
    return [w for w in re.split(r"[\s,·/]+", category or "") if w]


def dist_m(s):
    m = re.match(r"([\d.]+)\s*(k?m)", s or "")
    return float(m.group(1)) * (1000 if m.group(2) == "km" else 1) if m else None


def draft(name):
    from appeal import plist
    c = client(name)
    if not c:
        sys.exit("clients.csv에 없는 업체")
    if not c["id"].isdigit():
        sys.exit("플레이스가 없는 업체(온라인)는 경쟁 브랜드를 직접 적어 주세요.")
    x, y, radius = c["x"], c["y"], int(c.get("radius_m") or 1000)
    scope = (c.get("comp_scope") or "radius").strip()
    gu = next((w for w in (c.get("address") or "").split()[1:3] if re.search(r"(구|군)$", w)), "")
    sim = words_for(c.get("category"))
    kws = [k.strip() for k in (c.get("core_keywords") or "").split(";") if k.strip()]
    queries = kws + [w for w in sim[:2] if w not in " ".join(kws)]
    if scope == "gu" and gu:  # 구 전체가 상권(찾아오는 업체): 구 이름 + 업종 말로 더 찾는다
        base = gu[:-1] if len(gu) > 2 else gu
        queries += [f"{base} {w}" for w in sim[:3]] + [f"{gu} {w}" for w in sim[:2]]
        queries = list(dict.fromkeys(queries))
    full_addr = {}

    def addr_of(pid):  # 목록 주소에는 구 이름이 없어 매장 상세에서 확인 (한 번만)
        if pid not in full_addr:
            try:
                import naver_place as np_
                full_addr[pid] = np_.place_detail(pid).get("road_address") or ""
            except Exception:
                full_addr[pid] = ""
            time.sleep(1.0)
        return full_addr[pid]

    def inside(it, d, mult=1):
        if scope == "gu" and gu:
            return d is not None and d <= 15000 and gu in addr_of(it["id"])
        return d is not None and d <= radius * mult
    seen, direct, subst, keyword = {}, {}, {}, collections.OrderedDict()
    for q in queries:
        try:
            r = plist(q, x, y)
        except Exception:
            continue
        items = r.get("items", [])
        our_rank = next((i + 1 for i, it in enumerate(items) if it["id"] == c["id"]), None)
        for rank, it in enumerate(items, 1):
            if it["id"] == c["id"]:
                continue
            d = dist_m(it.get("distance"))
            same = any(w in (it.get("category") or "") or w in it["name"] for w in sim)
            rec = {"id": it["id"], "name": it["name"], "category": it.get("category"), "distance_m": int(d) if d is not None else None, "address": it.get("road_address"),
                   "visitor_reviews": it.get("visitor_reviews")}
            seen[it["id"]] = rec
            if same and inside(it, d):
                direct.setdefault(it["id"], {**rec, "why": []})["why"].append(f"'{q}' {rank}위")
            elif not same and q in kws and inside(it, d, 2):
                subst.setdefault(it["id"], {**rec, "why": []})["why"].append(f"'{q}' {rank}위")
            if q in kws and (our_rank is None or rank < our_rank) and rank <= 5:
                keyword.setdefault(it["id"], {**rec, "why": []})["why"].append(f"'{q}' {rank}위 (우리 {our_rank or '10위 밖'})")
        time.sleep(1.5)
    pick = lambda d, n, key: sorted(d.values(), key=key)[:n]
    out = {"client": name, "category": c.get("category"), "radius_m": radius, "scope": f"{gu} 전체" if scope == "gu" and gu else f"반경 {radius}m", "confirmed": False,
           "direct": pick(direct, 6, (lambda r: (-len(r["why"]), r["distance_m"] or 99999)) if scope == "gu" else (lambda r: r["distance_m"] or 99999)),
           "substitute": pick(subst, 3, lambda r: (-len(r["why"]), r["distance_m"] or 99999)),
           "keyword": pick(keyword, 5, lambda r: -len(r["why"])),
           "note": "초안 — 대표님 확인 후 confirm. 빼고 싶은 곳은 지우고, 더할 곳은 같은 형식으로 추가."}
    f = AIC / name / "competitors.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def names(name, n=6):
    """monthly_collect 용: 확정·초안 세트에서 이름 목록 (없으면 None)."""
    f = AIC / name / "competitors.json"
    if not f.exists():
        return None
    d = json.loads(f.read_text(encoding="utf-8"))
    out = []
    for k in ("direct", "keyword", "substitute"):
        for r in d.get(k, []):
            if r["name"] not in out:
                out.append(r["name"])
    return out[:n]


def show(d):
    lab = {"direct": "직접 경쟁 (같은 업종·반경 안)", "substitute": "대체 경쟁 (다른 업종·같은 상황)", "keyword": "키워드 경쟁 (검색 순위 우리 위)"}
    print(f"# {d['client']} 경쟁사 세트 ({'확정' if d.get('confirmed') else '초안'}) · {d.get('category')} · 범위 {d.get('scope') or ('반경 ' + str(d.get('radius_m')) + 'm')}")
    for k in ("direct", "substitute", "keyword"):
        print(f"\n## {lab[k]}")
        for r in d.get(k, []):
            print(f"- {r['name']} ({r.get('category')}, {r.get('distance_m')}m, 리뷰 {r.get('visitor_reviews')}) — {', '.join(r.get('why', []))}")


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    for k in ("draft", "show", "confirm"):
        p = sp.add_parser(k); p.add_argument("--client", required=True)
    a = ap.parse_args()
    f = AIC / a.client / "competitors.json"
    if a.cmd == "draft":
        show(draft(a.client))
    else:
        if not f.exists():
            sys.exit("초안이 없습니다. draft 먼저.")
        d = json.loads(f.read_text(encoding="utf-8"))
        if a.cmd == "confirm":
            d["confirmed"] = True
            f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        show(d)


if __name__ == "__main__":
    main()
