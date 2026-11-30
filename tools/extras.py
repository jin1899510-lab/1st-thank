"""이미 있는 자료로 더 보는 것 (에고라이트 사용, 무료).

  python tools/extras.py ratings --client 아미산          # 우리+경쟁사 카카오맵·구글 평점·리뷰 수·가격대·리뷰 주제
  python tools/extras.py map --client 아미산 [--month 2026-11]   # 우리+경쟁사 위치를 반경 원과 함께 지도 PNG로

ratings 는 monthly_collect.py 가 매달 같이 부른다(collect/YYYY-MM.json 의 platform_ratings).
map 은 collect/YYYY-MM.json 의 place_snapshots 좌표를 쓴다 → ai-citation/<업체>/competitor_map_YYYY-MM.png
인스타그램 해시태그 게시물 수는 인스타가 숫자를 더 이상 보여 주지 않아 넣지 않았다(2026-11-30 확인).
"""
import argparse, csv, datetime as dt, json, re, sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
AIC = Path(r"C:\Users\lee\claude-work\ai-citation")


def _client(name):
    with open(AIC / "clients.csv", encoding="utf-8-sig") as f:
        return next((r for r in csv.DictReader(f) if r["name"] == name), None)


def _core(name):
    return re.sub(r"\s+", "", re.split(r"[\s(]", name.strip())[0])


def parse_kakao(txt, name):
    core = _core(name)
    blocks = re.split(r"\n지도길찾기\n", txt)
    blocks = sorted(blocks, key=lambda b: "평점" not in b)  # 평점 있는 결과 먼저 (행사 부스 등 제외)
    for b in blocks:
        lines = [l.strip() for l in b.split("\n") if l.strip()]
        title = next((l for l in lines if core in l.replace(" ", "") and "행사" not in l), None)
        if not title:
            continue
        m = re.search(r"평점 :\s*([\d.]+)\s*\((\d[\d,]*)\)", b.replace("\n", " "))
        rv = re.search(r"리뷰\s*(\d[\d,]*)", b.replace("\n", " "))
        return {"title": title, "rating": float(m.group(1)) if m else None, "rating_cnt": int(m.group(2).replace(",", "")) if m else None,
                "reviews": int(rv.group(1).replace(",", "")) if rv else None}
    return None


def parse_google(txt):
    flat = txt.replace("\n", " ")
    m = re.search(r"(\d\.\d)\s*\((\d[\d,]*)\)\s*·?\s*(₩[\d,~]+)?", flat)
    if not m:
        return None
    topics = []
    t = re.search(r"정렬\s+전체\s+(.*?)(?:\+\d+|리뷰\s)", flat)
    if t:
        toks = t.group(1).split()
        topics = [f"{toks[i]} {toks[i+1]}" for i in range(0, len(toks) - 1, 2) if toks[i + 1].isdigit()][:8]
    return {"rating": float(m.group(1)), "reviews": int(m.group(2).replace(",", "")), "price": m.group(3), "topics": topics}


def ratings(targets, region):
    """targets: [(표시이름, 검색이름)] → 카카오맵·구글 평점."""
    from browser_collect import run_ego, ego_script
    qs = [{"label": lab, "kakao": (f"{q} {region}" if region and region not in q else q), "google": (f"{q} {region}" if region and region not in q else q)} for lab, q in targets]
    body = r'''
result = {};
for (const q of __QS__) {
  const r = {};
  try { await page.goto("https://m.map.kakao.com/actions/searchView?q=" + encodeURIComponent(q.kakao), { timeout: 45000 }); await page.waitForTimeout(2500 + Math.floor(Math.random()*1200));
        r.kakao = (await page.evaluate(() => document.body.innerText)).slice(0, 6000); } catch (e) { r.kakao = ""; }
  try { await page.goto("https://www.google.com/maps/search/" + encodeURIComponent(q.google) + "?hl=ko", { timeout: 45000 }); await page.waitForTimeout(4500 + Math.floor(Math.random()*1500));
        r.google = (await page.evaluate(() => document.body.innerText)).slice(0, 5000); } catch (e) { r.google = ""; }
  result[q.label] = r;
}
'''.replace("__QS__", json.dumps(qs, ensure_ascii=False))
    raw = run_ego(ego_script("평점 비교", body), timeout=120 + 40 * len(qs))
    out = []
    for lab, q in targets:
        r = raw.get(lab) or {}
        out.append({"label": lab, "kakao": parse_kakao(r.get("kakao", ""), q), "google": parse_google(r.get("google", ""))})
    return out


def comp_map(client, month, radius_m=None):
    """collect 의 place_snapshots 좌표로 지도 PNG (OpenStreetMap, 에고라이트로 캡처)."""
    from browser_collect import run_ego, ego_script
    c = _client(client)
    f = AIC / client / "collect" / f"{month}.json"
    snaps = json.loads(f.read_text(encoding="utf-8")).get("place_snapshots", []) if f.exists() else []
    pts = [{"name": s.get("label") or s.get("name"), "x": s.get("x"), "y": s.get("y"), "us": i == 0,
            "rv": s.get("visitor_reviews")} for i, s in enumerate(snaps) if s.get("x") and s.get("y")]
    if pts:  # 너무 먼 곳(반경의 4배 밖)은 지도에서 빼고 이름만 남긴다
        import math
        ux, uy = float(pts[0]["x"]), float(pts[0]["y"])
        lim = 4 * int(radius_m or c.get("radius_m") or 1000)
        far = [p["name"] for p in pts[1:] if math.hypot((float(p["x"]) - ux) * 91000, (float(p["y"]) - uy) * 111000) > lim]
        pts = [p for p in pts if p["name"] not in far]
        if far:
            print("지도 밖(먼 곳): " + ", ".join(far))
    if not pts:
        sys.exit("좌표가 있는 place_snapshots 가 없습니다 (monthly_collect.py 를 먼저 실행).")
    r = int(radius_m or c.get("radius_m") or 1000)
    html = """<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"><script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>html,body,#m{margin:0;height:100%;font-family:'Malgun Gothic',sans-serif}.lb{background:#fff;border:1px solid #333;border-radius:4px;padding:2px 6px;font-size:13px;font-weight:700;white-space:nowrap}.us{background:#B3121F;color:#fff;border-color:#B3121F}</style></head>
<body><div id="m"></div><script>
const P=__PTS__, R=__R__; const us=P[0];
const m=L.map('m',{zoomControl:false}).setView([us.y,us.x],15);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'© OpenStreetMap',referrerPolicy:'origin'}).addTo(m);
L.circle([us.y,us.x],{radius:R,color:'#B3121F',weight:2,fillOpacity:0.05}).addTo(m);
const b=[];
for(const p of P){ b.push([p.y,p.x]); L.circleMarker([p.y,p.x],{radius:p.us?10:7,color:p.us?'#B3121F':'#333',fillColor:p.us?'#B3121F':'#666',fillOpacity:.9}).addTo(m)
 .bindTooltip('<span class="lb'+(p.us?' us':'')+'">'+p.name+(p.rv?' · 리뷰 '+p.rv:'')+'</span>',{permanent:true,direction:p.us?'left':'right',className:'',opacity:1}); }
b.push([us.y+R/111000, us.x]); b.push([us.y-R/111000, us.x]);
m.fitBounds(b,{padding:[40,40]}); setTimeout(()=>{window.__done=true},2500);
</script></body></html>""".replace("__PTS__", json.dumps(pts, ensure_ascii=False)).replace("__R__", str(r))
    hp = AIC / client / f"competitor_map_{month}.html"
    hp.write_text(html, encoding="utf-8")
    png = AIC / client / f"competitor_map_{month}.png"
    # 지도 타일은 file:// 에서 막히므로 잠깐 localhost 로 띄워서 캡처한다
    import http.server, socketserver, threading, functools
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(hp.parent))
    srv = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    body = r'''
await page.goto("http://127.0.0.1:__PORT__/__NAME__", { timeout: 60000 });
await page.waitForTimeout(5000);
const shot = await page.cdp("Page.captureScreenshot", { format: "png" });
const fs = await import("node:fs/promises");
await fs.writeFile("__PNG__", Buffer.from(shot.data, "base64"));
result = { ok: true };
'''.replace("__PORT__", str(port)).replace("__NAME__", __import__("urllib.parse").parse.quote(hp.name)).replace("__PNG__", str(png).replace("\\", "/"))
    try:
        run_ego(ego_script("경쟁 지도", body), timeout=120)
    finally:
        srv.shutdown()
    print(png)
    return str(png)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("ratings"); a.add_argument("--client", required=True)
    m = sp.add_parser("map"); m.add_argument("--client", required=True); m.add_argument("--month", default=dt.date.today().strftime("%Y-%m")); m.add_argument("--radius", type=int)
    x = ap.parse_args()
    if x.cmd == "ratings":
        import monthly_collect as mc
        c = _client(x.client)
        region = (c.get("address") or "").split()[1] if len((c.get("address") or "").split()) > 1 else ""
        targets = [(c["name"], c["name"])] + [(n, n) for n in mc.competitors(c)]
        print(json.dumps(ratings(targets, region), ensure_ascii=False, indent=1))
    else:
        comp_map(x.client, x.month, x.radius)


if __name__ == "__main__":
    main()
