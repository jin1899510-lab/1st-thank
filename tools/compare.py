"""경쟁사 비교표 — '왜 이기는지'를 한 장에 (공용 자료 collect/YYYY-MM.json 으로 만든다).

  python tools/compare.py --client 아미산 [--month 2026-11]
  → ai-citation/<업체>/compare_YYYY-MM.md

표: 그룹(우리/직접/대체/키워드) · 방문자 리뷰(30일 증가) · 블로그(30일 증가) · 저장 수 · 사진 리뷰 · 카카오·구글 평점 · 가격대 · 쿠폰 · 최근 소식 · 리뷰 칭찬 상위
아래: 자동으로 짚는 차이(리뷰 속도, 평점, 가격 위치, 쿠폰·소식 활동, 우리에게 없는 칭찬) + 확인할 것(리뷰 급증 원인 등)
"""
import argparse, datetime as dt, json, re, statistics as st, sys
from pathlib import Path

AIC = Path(r"C:\Users\lee\claude-work\ai-citation")
GROUP = {"우리": "우리", "direct": "직접", "substitute": "대체", "keyword": "키워드", None: "-"}


def won(s):
    m = re.sub(r"[^\d]", "", str(s or ""))
    return int(m) if m and 1000 <= int(m) <= 2000000 else None


def price_band(menus):
    ps = sorted(p for p in (won(m.get("price")) for m in menus or []) if p)
    if not ps:
        return None, "-"
    return st.median(ps), f"{ps[0]:,}~{ps[-1]:,} (중간 {int(st.median(ps)):,})"


def build(client, month):
    f = AIC / client / "collect" / f"{month}.json"
    if not f.exists():
        sys.exit(f"공용 자료가 없습니다: {f} (monthly_collect.py 먼저)")
    d = json.loads(f.read_text(encoding="utf-8"))
    snaps = d.get("place_snapshots") or []
    rat = {r["label"]: r for r in d.get("platform_ratings") or []}
    buzz = {b.get("query"): b for b in [d.get("buzz_us") or {}] + (d.get("buzz_competitors") or [])}
    rows = []
    for s in snaps:
        lab = s.get("label") or s.get("name")
        a = s.get("adlog_30d") or {}
        r = rat.get(lab) or {}
        k, g = r.get("kakao") or {}, r.get("google") or {}
        med, band = price_band(s.get("menus"))
        rows.append({"name": lab, "group": GROUP.get(s.get("group"), s.get("group") or "-"),
                     "visit": s.get("visitor_reviews"), "visit30": a.get("visit_change"),
                     "blog": s.get("blog_reviews"), "blog30": a.get("blog_change"),
                     "save": (a.get("save") or [None, None])[1], "photo": s.get("image_reviews"),
                     "kakao": f"{k.get('rating')} ({k.get('reviews')})" if k.get("rating") else "-",
                     "google": f"{g.get('rating')} ({g.get('reviews')})" if g.get("rating") else "-",
                     "k_rating": k.get("rating"), "g_rating": g.get("rating"),
                     "price_med": med, "price": band, "coupon": s.get("coupon_count") or 0,
                     "feed_n": len(s.get("feed") or []), "feed_last": ((s.get("feed") or [{}])[0].get("title") or "")[:24],
                     "liked": [x.rsplit(" ", 1)[0] for x in (s.get("liked") or [])][:3],
                     "feed_titles": " ".join(x.get("title") or "" for x in s.get("feed") or []),
                     "buzz_titles": " ".join((buzz.get(lab) or {}).get("blog_titles") or [])})
    if not rows:
        sys.exit("place_snapshots 가 비어 있습니다.")
    us = rows[0]
    md = [f"# {client} 경쟁사 비교표 ({month})", "",
          "출처: 네이버 플레이스(리뷰·사진·메뉴·쿠폰·소식), 애드로그 30일 추세(리뷰·블로그 증가, 저장 수), 카카오맵·구글 평점 — 공용 수집 " + d.get("collected_at", ""), "",
          "| 업체 | 구분 | 방문자 리뷰 (30일) | 블로그 (30일) | 저장 | 사진 리뷰 | 카카오 | 구글 | 가격대(원) | 쿠폰 | 소식 | 리뷰 칭찬 상위 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    sign = lambda v: f" ({v:+})" if isinstance(v, int) else ""
    for r in rows:
        nm = f"**{r['name']}**" if r is us else r["name"]
        md.append(f"| {nm} | {r['group']} | {r['visit'] or '-'}{sign(r['visit30'])} | {r['blog'] or '-'}{sign(r['blog30'])} | {r['save'] or '-'} | {r['photo'] or '-'} | "
                  f"{r['kakao']} | {r['google']} | {r['price']} | {r['coupon']} | {r['feed_n']} | {', '.join(r['liked']) or '-'} |")
    # 자동으로 짚는 차이
    notes, checks = [], []
    others = rows[1:]
    fast = [r for r in others if isinstance(r["visit30"], int) and isinstance(us["visit30"], int) and r["visit30"] >= max(10, 2 * max(us["visit30"], 1))]
    for r in fast:
        notes.append(f"**리뷰 속도**: {r['name']} 30일 +{r['visit30']} vs 우리 +{us['visit30']} — 리뷰를 모으는 장치가 있는지 확인")
        hint = [w for w in ("리뷰 이벤트", "리뷰이벤트", "영수증", "리뷰 작성", "서비스 증정", "체험단") if w in r["feed_titles"] + r["buzz_titles"]]
        checks.append(f"{r['name']}: 리뷰 급증 원인 — " + (f"소식·블로그에 '{', '.join(hint)}' 보임" if hint else "소식·블로그에 리뷰 이벤트 흔적 없음 → 최근 리뷰 본문·매장 안내문(QR·영수증 리뷰) 직접 확인"))
    for key, lab in (("k_rating", "카카오"), ("g_rating", "구글")):
        if us[key]:
            low = [r for r in others if r[key] and r[key] <= us[key] - 0.5]
            high = [r for r in others if r[key] and r[key] >= us[key] + 0.3]
            if low:
                notes.append(f"**{lab} 평점 우위**: 우리 {us[key]} > " + ", ".join(f"{r['name']} {r[key]}" for r in low) + " → '평점 고른 집'을 소식·카드뉴스에")
            if high:
                notes.append(f"**{lab} 평점 열세**: " + ", ".join(f"{r['name']} {r[key]}" for r in high) + f" > 우리 {us[key]} → {lab} 리뷰 답글·리뷰 요청")
    meds = [r["price_med"] for r in others if r["price_med"]]
    if us["price_med"] and meds:
        pos = sum(1 for m in meds if m < us["price_med"])
        notes.append(f"**가격 위치**: 우리 메뉴 중간값 {int(us['price_med']):,}원 — 비교 {len(meds)}곳 중 {pos}곳보다 높음 "
                     + ("(고급 쪽: 가격 대신 경험·전통·룸으로 설득)" if pos >= len(meds) / 2 else "(가성비 쪽: 가격 장점을 앞세우기)"))
    cp = [r["name"] for r in others if r["coupon"]]
    if cp and not us["coupon"]:
        notes.append(f"**쿠폰**: {', '.join(cp)}는 쿠폰 운영 중, 우리 0개 → 쿠폰 1개 (원가 부담 표시)")
    act = [r for r in others if r["feed_n"] > us["feed_n"]]
    if act:
        notes.append("**소식 활동**: " + ", ".join(f"{r['name']} {r['feed_n']}개" for r in act) + f" vs 우리 {us['feed_n']}개")
    mine = set(us["liked"])
    for r in others:
        miss = [w for w in r["liked"] if w not in mine]
        if miss:
            notes.append(f"**{r['name']}의 칭찬 중 우리 상위에 없는 것**: {', '.join(miss)}")
    md += ["", "## 자동으로 짚은 차이 → 할 일 후보"] + [f"- {n}" for n in notes] + ["", "## 확인할 것"] + ([f"- {c}" for c in checks] or ["- 없음"])
    md += ["", "- 30일 증가·저장 수는 애드로그 로그인 때만 나온다. 첫 달은 기준값."]
    out = AIC / client / f"compare_{month}.md"
    out.write_text("\n".join(md), encoding="utf-8")
    print(out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client", required=True); ap.add_argument("--month", default=dt.date.today().strftime("%Y-%m"))
    a = ap.parse_args()
    build(a.client, a.month)


if __name__ == "__main__":
    main()
