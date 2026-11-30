"""매달 한 번 모으는 공용 자료 (모든 월간 작업이 같이 쓴다).

모으는 것 (업체마다, 무료 범위):
  - 네이버 입소문: 우리·경쟁사의 최근 30일 블로그·카페·뉴스 글 수 + 최근 글 제목 (naver_hub)
  - 업체명 검색 흐름: 우리 vs 경쟁사 6개월 (데이터랩 검색어 트렌드)
  - 핵심 키워드 월간 검색량 (검색광고 API)
  - 애드로그 종합분석: 키워드 순위·히든 키워드·리뷰 수 (에고라이트 애드로그 로그인 필요 — 없으면 status에 적고 건너뜀)
  - 플레이스 상태 (우리 + 경쟁사): 애드로그 30일 추세(키워드별 순위·방문자 리뷰·블로그·저장 수, 하루 단위) + 사진 수·방문자/블로그/사진 리뷰·쿠폰·메뉴·가격·소식 → 지난달과 비교(늘어난 수, 메뉴·가격 변경, 새 소식)
  - 카카오맵·구글 평점·리뷰 수·가격대 (우리 + 경쟁사, extras.py)
  - 애드로그 플레이스 순위 체크: 등록해 둔 키워드별 최근 10일 순위 (rank_check — 목록은 한 번만 읽어 업체별로 나눔)
저장: C:\\Users\\lee\\claude-work\\ai-citation\\<업체>\\collect\\YYYY-MM.json → metrics.py add 로 metrics.csv에 쌓는다.

사용:
  python tools/monthly_collect.py --client 아미산            # 한 곳
  python tools/monthly_collect.py --all                     # clients.csv의 active 전부
  python tools/monthly_collect.py --all --skip-adlog        # 애드로그 빼고
  옵션: --month 2026-11 (기본: 이번 달), --force (이미 있으면 덮어쓰기)

clients.csv 선택 칸: search_names (세미콜론) — 상호가 흔한 말·산 이름과 겹칠 때 검색용 이름(예: 아미산 베이징덕;아미산 마린시티).
"""
import argparse, collections, csv, datetime as dt, json, re, subprocess, sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
AIC = Path(r"C:\Users\lee\claude-work\ai-citation")
sys.path.insert(0, str(TOOLS))
import naver_hub as nh  # noqa: E402


def clients():
    with open(AIC / "clients.csv", encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if r.get("status", "active") == "active"]


def strip(s):
    return re.sub(r"<.*?>", "", s or "").replace("&quot;", '"').replace("&amp;", "&")


def search_names(c):
    v = (c.get("search_names") or "").strip()
    return [x.strip() for x in v.split(";") if x.strip()] or [c["name"]]


def competitors(c, n=4):
    """경쟁사 이름: competitors.json(경쟁사 세트)이 있으면 그것, 없으면 지난 기록(순위 top3)에서 자주 보인 이름."""
    try:
        import competitor_set
        got = competitor_set.names(c["name"], n=6)
        if got:
            return got
    except Exception:
        pass
    d = AIC / c["name"]
    cnt = collections.Counter()
    for f in sorted(d.glob("*.json")):
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        for lst in (j.get("top3") or {}).values():
            for name in lst:
                cnt[name] += 1
    me = c["name"].split()[0]
    return [k for k, _ in cnt.most_common(20) if me not in k][:n]


def buzz(query, days=30):
    cut = (dt.date.today() - dt.timedelta(days=days)).strftime("%Y%m%d")
    out = {"query": query}
    blog = nh.search("blog", query, n=300, sort="date")
    rec = [x for x in blog if x.get("postdate", "") >= cut]
    out["blog_30d"] = len(rec)
    out["blog_30d_capped"] = len(rec) == len(blog) and len(blog) >= 300
    out["blog_titles"] = [strip(x["title"]) for x in rec[:15]]
    cafe = nh.search("cafe", query, n=50, sort="date")
    out["cafe_recent_titles"] = [strip(x["title"]) for x in cafe[:10]]
    news = nh.search("news", query, n=30, sort="date")
    out["news_recent"] = [{"title": strip(x["title"]), "link": x.get("originallink") or x.get("link"), "date": x.get("pubDate")} for x in news[:8]]
    return out


def ad_volumes(keywords):
    try:
        import naver_ad
        rows, missing = naver_ad.volumes(keywords)
        return {"rows": rows, "missing": missing}
    except SystemExit as e:
        return {"error": str(e)}
    except Exception as e:  # 키 없음 등
        return {"error": type(e).__name__}


def adlog(c):
    pid = c["id"]
    if not pid.isdigit():
        return {"status": "플레이스 없음"}
    slug = f"_monthly/{pid}"
    try:
        p = subprocess.run([sys.executable, "-X", "utf8", str(TOOLS / "browser_collect.py"), "place-analysis", "--slug", slug, "--place-id", pid],
                           capture_output=True, text=True, encoding="utf-8", timeout=900)
    except subprocess.TimeoutExpired:
        return {"status": "시간 초과"}
    if "로그인이 안 돼" in (p.stdout + p.stderr):
        return {"status": "애드로그 로그인 필요"}
    f = ROOT / "proposals" / slug / "data" / "place_analysis.json"
    if not f.exists():
        return {"status": "실패", "log": (p.stdout + p.stderr)[-300:]}
    j = json.loads(f.read_text(encoding="utf-8"))
    pl = j.get("places", {}).get(pid) or next(iter(j.get("places", {}).values()), {})
    return {"status": "ok", "keyword_ranks": pl.get("keyword_ranks"), "hidden_keywords": pl.get("hidden_keywords"),
            "visit_reviews": pl.get("visit_reviews"), "blog_reviews": pl.get("blog_reviews"), "liked": pl.get("liked"),
            "rep_keywords": pl.get("rep_keywords")}


RANK_JS = r"""
result = { logged: false, rows: [] };
await page.goto("https://www.adlog.kr/adlog/naver_place_rank_check.php?page_rows=100", { timeout: 60000 });
await page.waitForTimeout(2500);
result.logged = (await page.evaluate(() => document.body.innerText)).includes("로그아웃");
const seen = new Set();
for (let p = 1; result.logged && p <= 10; p++) {
  if (p > 1) { await page.goto("https://www.adlog.kr/adlog/naver_place_rank_check.php?page_rows=100&page=" + p, { timeout: 60000 }); await page.waitForTimeout(2000 + Math.floor(Math.random() * 1000)); }
  const rows = await page.evaluate(() => [...document.querySelectorAll("input.class_check_box[data-place]")].map(cb => {
    const no = cb.value, tr = cb.closest("tr");
    const b = tr.querySelector(".btn_keyword_rank_list_all");
    const hist = [...document.querySelectorAll(".stat_list_lg_" + no + " .stat_div")].map(d => [d.getAttribute("stat_date"), d.getAttribute("stat_total_rank") || null]);
    return { api_no: no, place_id: cb.dataset.place, keyword: b ? b.getAttribute("keyword") || "" : "", volume: b && b.getAttribute("search_cnt") ? "월 " + b.getAttribute("search_cnt") + "건" : "", history: hist };
  }));
  const fresh = rows.filter(r => !seen.has(r.api_no));
  fresh.forEach(r => seen.add(r.api_no));
  result.rows.push(...fresh);
  if (!fresh.length || rows.length < 100) break;
}
"""
_RANK_CACHE = None


def rank_check_all():
    """애드로그 '플레이스 순위 체크'에 등록된 키워드 전부의 최근 10일 순위 (한 번만 읽고 업체별로 나눠 씀)."""
    global _RANK_CACHE
    if _RANK_CACHE is None:
        from browser_collect import run_ego, ego_script
        try:
            r = run_ego(ego_script("월간 수집 애드로그 순위", RANK_JS), timeout=600)
            _RANK_CACHE = r if r.get("logged") else {"error": "애드로그 로그인 필요"}
        except Exception as e:
            _RANK_CACHE = {"error": f"실패 {type(e).__name__}"}
    return _RANK_CACHE


def rank_check(c):
    pid = c["id"]
    if not pid.isdigit():
        return {"status": "플레이스 없음"}
    r = rank_check_all()
    if r.get("error"):
        return {"status": r["error"]}
    out = []
    for x in r["rows"]:
        if x["place_id"] != pid:
            continue
        hist = [(d, int(v)) for d, v in x["history"] if v and v.isdigit()]
        out.append({"keyword": x["keyword"], "volume": x["volume"], "latest": hist[0][1] if hist else None,
                    "latest_date": hist[0][0] if hist else None, "history": hist})
    return {"status": "ok" if out else "등록 키워드 없음", "keywords": out}


def _prev_month(month):
    y, m = map(int, month.split("-"))
    return f"{y-1}-12" if m == 1 else f"{y}-{m-1:02d}"


def place_snapshot(pid, name=None):
    """플레이스 한 곳의 이번 달 상태: 사진·리뷰·블로그·사진 리뷰·쿠폰·메뉴/가격·소식."""
    import time
    from appeal import page_data_retry
    d = page_data_retry(pid)
    if not d:
        return {"id": pid, "name": name, "error": "플레이스 읽기 실패"}
    time.sleep(1.5)
    return {"id": pid, "name": d.get("name") or name, "x": d.get("x"), "y": d.get("y"), "road": d.get("road") or d.get("address"), "images": d.get("images"), "visitor_reviews": d.get("visitor_reviews"),
            "blog_reviews": d.get("blog_reviews"), "image_reviews": (d.get("review_stats") or {}).get("total") and (d.get("review_stats") or {}).get("image"),
            "coupon_count": d.get("coupon_count"), "booking": d.get("booking"),
            "menus": [{"name": m.get("name"), "price": m.get("price")} for m in d.get("menus") or []],
            "feed": [{"date": f.get("date"), "title": f.get("title")} for f in (d.get("feed") or [])[:6]],
            "liked": (d.get("review_stats") or {}).get("liked", [])[:6]}


def find_place_id(name, x, y):
    try:
        import naver_place as np_
        items = np_.place_list(name, x, y).get("items", [])
    except Exception:
        return None
    key = name.replace(" ", "")
    for i in items:
        if key in i["name"].replace(" ", "") or i["name"].replace(" ", "") in key:
            return i["id"]
    return None


def snapshot_diff(now, prev):
    """지난달 대비 늘어난 사진·리뷰·블로그, 메뉴 추가/삭제/가격 변경, 새 소식."""
    if not prev or prev.get("error") or now.get("error"):
        return {"note": "지난달 기록 없음" if not prev else "비교 불가"}
    num = lambda v: int(str(v).replace(",", "")) if str(v or "").replace(",", "").isdigit() else None
    d = {}
    for k in ("images", "visitor_reviews", "blog_reviews", "image_reviews", "coupon_count"):
        a, b = num(now.get(k)), num(prev.get(k))
        if a is not None and b is not None:
            d[k] = a - b
    pm = {m["name"]: m.get("price") for m in prev.get("menus") or []}
    nm = {m["name"]: m.get("price") for m in now.get("menus") or []}
    d["menu_added"] = [f"{k} {v or ''}".strip() for k, v in nm.items() if k not in pm]
    d["menu_removed"] = [k for k in pm if k not in nm]
    d["price_changed"] = [f"{k}: {pm[k]} → {nm[k]}" for k in nm if k in pm and pm[k] != nm[k]]
    pt = {f.get("title") for f in prev.get("feed") or []}
    d["new_feed"] = [f"{f.get('date')} {f.get('title')}" for f in now.get("feed") or [] if f.get("title") not in pt]
    return d


def adlog_history(pids):
    """애드로그 누적 데이터: 플레이스마다 키워드별 최근 30일 순위·방문자 리뷰·블로그·저장 수 (로그인 필요)."""
    from browser_collect import run_ego, ego_script
    body = r'''
await page.goto("https://www.adlog.kr/adlog/naver_place.php", { timeout: 60000 });
const logged = (await page.evaluate(() => document.body.innerText)).includes("로그아웃");
const post = async (path, body) => String((await page.fetch("/adlog/" + path, { method: "POST", headers: { "content-type": "application/json", "x-requested-with": "XMLHttpRequest" }, body: JSON.stringify(body), timeout: 90000 })).body);
result = { logged, places: {} };
if (logged) for (const id of __IDS__) { try { result.places[id] = await post("ajax_place_compare.php", { place_id: id, mode: "history", days: 30 }); } catch (e) { result.places[id] = ""; } await page.waitForTimeout(1200 + Math.floor(Math.random() * 800)); }
'''.replace("__IDS__", json.dumps(list(pids)))
    r = run_ego(ego_script("애드로그 30일 추세", body), timeout=600)
    if not r.get("logged"):
        return None
    out = {}
    num = lambda v: int(str(v).replace(",", "").replace("+", "").replace("~", "")) if str(v or "").replace(",", "").replace("+", "").replace("~", "").isdigit() else None
    for pid, txt in (r.get("places") or {}).items():
        try:
            d = json.loads(txt).get(pid) or {}
        except Exception:
            continue
        kws, first, last = [], None, None
        for kw, v in d.items():
            h = v.get("history") or []
            if h:
                f = h[0]
                if not first or f["place_date"] < first["place_date"]:
                    first = f
            if not last or v.get("place_date", "") > last.get("place_date", ""):
                last = v
            kws.append({"keyword": kw, "rank": v.get("place_rank"), "rank_30d_ago": (h[0]["place_rank"] if h else None)})
        if not last:
            continue
        o = {"from": first and first["place_date"], "to": last.get("place_date"),
             "visit": [first and first.get("place_visit_cnt"), last.get("place_visit_cnt")],
             "blog": [first and first.get("place_blog_cnt"), last.get("place_blog_cnt")],
             "save": [first and first.get("place_save_cnt"), last.get("place_save_cnt")],
             "keywords": sorted(kws, key=lambda k: (k["rank"] or 999))[:15]}
        for k in ("visit", "blog"):
            a, b = num(o[k][0]), num(o[k][1])
            o[k + "_change"] = (b - a) if a is not None and b is not None else None
        out[pid] = o
    return out


def place_snapshots(c, comps, month):
    """우리 + 경쟁사 플레이스 상태를 찍고 지난달 collect와 비교."""
    prev_f = AIC / c["name"] / "collect" / f"{_prev_month(month)}.json"
    prev = {}
    if prev_f.exists():
        try:
            prev = {s.get("name"): s for s in json.loads(prev_f.read_text(encoding="utf-8")).get("place_snapshots", [])}
        except Exception:
            prev = {}
    out = []
    targets = [(c["id"], c["name"])] if c["id"].isdigit() else []
    ids = {}
    f = AIC / c["name"] / "competitors.json"
    if f.exists():
        try:
            cs = json.loads(f.read_text(encoding="utf-8"))
            for k in ("direct", "keyword", "substitute"):
                for r in cs.get(k, []):
                    ids.setdefault(r["name"], (r["id"], k))
        except Exception:
            pass
    for n in comps:
        pid = ids.get(n, (None,))[0] or (find_place_id(n, c.get("x"), c.get("y")) if c.get("x") else None)
        if pid:
            targets.append((pid, n))
    try:
        hist = adlog_history([p for p, _ in targets]) or {}
    except Exception:
        hist = {}
    for pid, n in targets:
        snap = place_snapshot(pid, n)
        snap["adlog_30d"] = hist.get(pid) or {"status": "애드로그 로그인 필요 또는 기록 없음"}
        snap["label"] = n
        snap["group"] = ids.get(n, (None, "우리" if pid == c["id"] else None))[1] if n != c["name"] else "우리"
        p = prev.get(snap.get("name")) or next((v for v in prev.values() if v.get("id") == pid), None)
        snap["vs_last_month"] = snapshot_diff(snap, p)
        out.append(snap)
    return out


def collect(c, month, skip_adlog=False):
    names = search_names(c)
    comps = competitors(c)
    kws = [k.strip() for k in (c.get("core_keywords") or "").split(";") if k.strip()]
    out = {"client": c["name"], "month": month, "collected_at": dt.datetime.now().isoformat(timespec="minutes"),
           "search_names": names, "competitors": comps, "status": {}}
    out["buzz_us"] = buzz(names[0])
    out["buzz_competitors"] = [buzz(n) for n in comps]
    groups = [",".join(names)] + comps[:4]
    try:
        t = nh.trend(groups, months=6)
        out["brand_trend"] = [{"name": r["title"], "data": [(d["period"], d["ratio"]) for d in r["data"]]} for r in t["results"]]
    except SystemExit as e:
        out["status"]["trend"] = str(e)
    try:
        out["place_snapshots"] = place_snapshots(c, comps, month)
    except Exception as e:
        out["status"]["place_snapshots"] = type(e).__name__
    try:
        import extras
        tg = []
        for sn in out.get("place_snapshots") or []:
            gu = next((w for w in (sn.get("road") or "").split() if w.endswith(("구", "군")) and len(w) > 1), "")
            tg.append((sn.get("label") or sn.get("name"), f"{sn.get('name') or sn.get('label')} {gu}".strip()))
        out["platform_ratings"] = extras.ratings(tg, "") if tg else []
    except Exception as e:
        out["status"]["platform_ratings"] = type(e).__name__
    out["keyword_volumes"] = ad_volumes(kws) if kws else {}
    out["adlog"] = {"status": "건너뜀"} if skip_adlog else adlog(c)
    out["rank_check"] = {"status": "건너뜀"} if skip_adlog else rank_check(c)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client"); ap.add_argument("--all", action="store_true")
    ap.add_argument("--month", default=dt.date.today().strftime("%Y-%m"))
    ap.add_argument("--skip-adlog", action="store_true"); ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    cs = clients()
    if a.client:
        cs = [c for c in cs if c["name"] == a.client or c["id"] == a.client]
    elif not a.all:
        sys.exit("--client 또는 --all")
    for c in cs:
        f = AIC / c["name"] / "collect" / f"{a.month}.json"
        if f.exists() and not a.force:
            print(f"{c['name']}: 이미 있음 ({f.name}) — 건너뜀"); continue
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            d = collect(c, a.month, a.skip_adlog)
        except SystemExit as e:
            print(f"{c['name']}: 실패 {e}"); continue
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        subprocess.run([sys.executable, "-X", "utf8", str(TOOLS / "metrics.py"), "add", "--client", c["name"], "--month", a.month])
        print(f"{c['name']}: 저장 {f} · 블로그30일 {d['buzz_us']['blog_30d']} · 애드로그 {d['adlog'].get('status')}")


if __name__ == "__main__":
    main()
