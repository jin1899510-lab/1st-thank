"""소상공인365(bigdata.sbiz.or.kr) 간단분석 — 동네 같은 업종의 추정 월평균 매출·업소 수·유동인구·배달·비슷한 상권 비교 (카드 매출 기반, 무료).

에고라이트에 소상공인365 로그인이 돼 있어야 한다(대표님 계정). 화면을 사람처럼 조작해 리포트 글을 읽는다.

  python tools/sbiz365.py --client 아미산 --path 음식,중식,중국집
  python tools/sbiz365.py --search "해운대해변로 154" --pick 아미산 --path 음식,중식,중국집 --slug amisan
  → proposals/<slug>/data/sbiz365.md (리포트 원문 요약)

--path : 업종 선택 단추 순서 (대분류,중분류,소분류). 예) 음식,한식,백반/한정식 · 음식,일식,일식 회/초밥 · 보건의료,의원,피부과의원
         잘 모르면 --path 음식,중식 처럼 중분류까지만 넣고 결과 화면의 '선택 업종'을 확인한다.
"""
import argparse, csv, json, re, subprocess, sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
AIC = Path(r"C:\Users\lee\claude-work\ai-citation")

# 업종 → 소상공인365 분류 (대,중,소) — 소분류까지 넣어야 분석이 된다
PATHS = {"중식": "음식,중식,중국집", "한식": "음식,한식,백반/한정식", "한정식": "음식,한식,백반/한정식", "국밥": "음식,한식,국/탕/찌개류",
         "돼지국밥": "음식,한식,국/탕/찌개류", "소고기": "음식,한식,소고기 구이/찜", "소고기구이": "음식,한식,소고기 구이/찜",
         "돼지고기": "음식,한식,돼지고기 구이/찜", "족발": "음식,한식,족발/보쌈", "족발·보쌈": "음식,한식,족발/보쌈", "냉면": "음식,한식,냉면/밀면",
         "횟집": "음식,한식,횟집", "일식": "음식,일식", "초밥": "음식,일식", "카페": "음식,비알코올",
         "피부과": "보건의료,의원,피부/비뇨기과 의원", "안과": "보건의료,의원,안과 의원", "치과": "보건의료,의원,치과의원",
         "성형외과": "보건의료,의원,성형외과 의원", "한의원": "보건의료,의원,한의원"}

JS = r'''
const task = await taskSpace("소상공인365 분석");
const page = await task.newPage();
const out = {};
try {
  await page.goto("https://bigdata.sbiz.or.kr/gis/?type=simple&lat=__LAT__&lng=__LNG__", { timeout: 60000 });
  await page.waitForTimeout(5000);
  const logged = await page.evaluate(() => !!document.querySelector("#searchAddress"));
  if (!logged) { out.error = "소상공인365 화면이 열리지 않음(로그인 필요?)"; }
  else {
    await page.fill("#searchAddress", __SEARCH__);
    await page.press("#searchAddress", "Enter");
    for (let i = 0; i < 16; i++) { const n = await page.evaluate((pick) => [...document.querySelectorAll("li")].filter(e => e.offsetParent && (e.textContent||"").includes(pick)).length, __PICK__); if (n) break; await page.waitForTimeout(500); }
    out.picked = await page.evaluate((pick) => { const li = [...document.querySelectorAll("li")].filter(e => e.offsetParent && (e.textContent||"").includes(pick)).sort((a, b) => (a.textContent||"").length - (b.textContent||"").length)[0] || [...document.querySelectorAll("li")].filter(e => e.offsetParent && (e.textContent||"").trim().length > 3)[0]; if (li) { (li.querySelector("button") || li).click(); return (li.textContent||"").trim().slice(0, 60); } return null; }, __PICK__);
    for (let i = 0; i < 16; i++) { const v = await page.evaluate(() => document.querySelector("#searchAddress").value); if (/동|읍|면/.test(v)) break; await page.waitForTimeout(500); }
    for (const label of __PATH__) {
      await page.evaluate((lab) => { const b = [...document.querySelectorAll("button")].filter(e => e.offsetParent).find(e => (e.textContent||"").trim() === lab || (e.textContent||"").trim().startsWith(lab)); b && b.click(); }, label);
      await page.waitForTimeout(1500);
    }
    out.upjong = await page.evaluate(() => document.querySelector("#selectedUpjong").value);
    out.loc = await page.evaluate(() => document.querySelector("#searchAddress").value);
    await page.evaluate(() => { const b = [...document.querySelectorAll("button,a")].find(e => (e.textContent||"").trim() === "분석하기"); b && b.click(); });
    await page.waitForTimeout(10000);
    const t = await page.evaluate(() => document.body.innerText.replace(/\n{2,}/g, "\n"));
    const i = t.indexOf("간단분석 리포트");
    out.report = i >= 0 ? t.slice(i, i + 6000) : "";
  }
} catch (e) { out.error = String(e).slice(0, 200); try { await page.acceptDialog(); } catch (_) {} }
finally { await task.finish({ keep: [] }).catch(() => {}); }
const fs = await import("node:fs/promises");
await fs.writeFile("__OUT__", JSON.stringify(out), "utf8");
'''


def run(lat, lng, search, pick, path):
    import tempfile, uuid
    rp = str(Path(tempfile.gettempdir()) / f"sbiz_{uuid.uuid4().hex}.json").replace("\\", "/")
    js = (JS.replace("__LAT__", str(lat)).replace("__LNG__", str(lng)).replace("__SEARCH__", json.dumps(search, ensure_ascii=False))
          .replace("__PICK__", json.dumps(pick, ensure_ascii=False)).replace("__PATH__", json.dumps(path, ensure_ascii=False)).replace("__OUT__", rp))
    subprocess.run(["ego-browser", "nodejs"], input=js.encode("utf-8"), capture_output=True, timeout=240)
    p = Path(rp)
    if not p.exists():
        return {"error": "에고라이트 실행 실패"}
    d = json.loads(p.read_text(encoding="utf-8")); p.unlink()
    return d


def summarize(rep):
    """리포트 글에서 핵심 숫자만 뽑는다."""
    g = lambda pat: (re.sub(r"\s+", " ", re.search(pat, rep, re.S).group(1)).strip() if re.search(pat, rep, re.S) else None)
    return {"월평균매출(만원)": g(r"정보요약\s*월 평균 매출\s*([\d,]+)\s*만원"), "업소수": g(r"선택업종 업소수\s*(\d+)개"),
            "일평균유동인구": g(r"일 평균 유동인구\s*([\d,]+)명"), "유동 많은 요일": g(r"유동인구 많은 요일\s*(\S+)"),
            "유동 많은 시간": g(r"유동인구 많은 시간대\s*(\S+)"), "해설": g(r"분석결과 해설\s*(.+?)\n"),
            "매출 비교(동·구·시)": g(r"만원\s*([\d,]+\s*\S+동\s*[\d,]+\s*\S+구\s*[\d,]+\s*\S+시)"),
            "매출 전년동월": g(r"([\d.\-]+%)\s*전년동월대비"), "배달 월 주문": g(r"월평균 배달주문건수\s*([\d,]+건)")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client"); ap.add_argument("--search"); ap.add_argument("--pick"); ap.add_argument("--path"); ap.add_argument("--industry")
    ap.add_argument("--slug"); ap.add_argument("--lat", type=float); ap.add_argument("--lng", type=float)
    a = ap.parse_args()
    lat, lng, search, pick, slug, c = a.lat, a.lng, a.search, a.pick, a.slug, {}
    if a.client:
        with open(AIC / "clients.csv", encoding="utf-8-sig") as f:
            c = next((r for r in csv.DictReader(f) if r["name"] == a.client), None)
        if not c:
            sys.exit("clients.csv에 없는 업체")
        lat, lng = float(c["y"]), float(c["x"])
        addr = c.get("address") or ""
        m = re.search(r"(\S+(?:로|길)\s*\d+(?:-\d+)?)", addr)
        search = search or (m.group(1) if m else addr)
        pick = pick or c["name"].split()[0]
        slug = slug or f"_monthly/{c['id']}"
    ind = a.industry or (c.get("category") if a.client else "")
    path = (a.path or PATHS.get(ind or "", "")).split(",")
    if not a.path and not PATHS.get(ind or ""):
        sys.exit(f"업종 '{ind}'의 소상공인365 분류를 모릅니다 → --path 대,중,소분류 로 넣어 주세요 (예: 음식,한식,소고기 구이/찜)")
    if len([p for p in path if p.strip()]) < 3 and not path[0].startswith("음식,일식"):
        print("주의: 소분류까지 넣어야 분석이 됩니다 (예: 음식,한식,소고기 구이/찜)")
    if lat is None or not search:
        sys.exit("--client 또는 --lat --lng --search 필요")
    d = run(lat, lng, search, pick or "", [p.strip() for p in path])
    if d.get("error") or not d.get("report"):
        sys.exit(f"실패: {d.get('error') or '리포트 없음'} (선택 업종: {d.get('upjong')}, 위치: {d.get('loc')})")
    s = summarize(d["report"])
    out = ROOT / "proposals" / slug / "data"
    out.mkdir(parents=True, exist_ok=True)
    (out / "sbiz365.json").write_text(json.dumps({"loc": d.get("loc"), "upjong": d.get("upjong"), "summary": s, "report": d["report"]}, ensure_ascii=False, indent=1), encoding="utf-8")
    md = [f"# 소상공인365 간단분석 — {d.get('loc')} · {d.get('upjong')}", "", "출처: 소상공인시장진흥공단 소상공인365(카드 매출 기반 추정, 동네 같은 업종 평균)", "",
          "| 항목 | 값 |", "|---|---|"] + [f"| {k} | {v} |" for k, v in s.items() if v] + ["", "## 리포트 원문", "```", d["report"][:4000], "```"]
    (out / "sbiz365.md").write_text("\n".join(md), encoding="utf-8")
    print(f"저장: {out / 'sbiz365.md'} · {d.get('upjong')} · 월평균 매출 {s.get('월평균매출(만원)')}만원")


if __name__ == "__main__":
    main()
