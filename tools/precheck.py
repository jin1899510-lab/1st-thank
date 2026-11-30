"""월간 자동 작업 전 사전 점검 — 로그인·API 연결이 살아 있는지 확인한다.

  python tools/precheck.py            # 결과를 한국어로 출력 (문제 있으면 마지막 줄에 '조치 필요')
  python tools/precheck.py --open     # 로그인 필요한 사이트를 에고라이트에 띄워 대표님께 넘김

점검: 에고라이트 실행 · 애드로그 로그인 · 인스타그램 로그인 · NAVER API HUB · 네이버 검색광고 API
키·비밀번호 값은 출력하지 않는다. 비밀번호를 대신 입력하지 않는다.
"""
import argparse, json, subprocess, sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

SITES = {
    "애드로그": ("https://www.adlog.kr/adlog/naver_keyword_bid.php", "document.body.innerText.includes('로그아웃')"),
    "소상공인365": ("https://bigdata.sbiz.or.kr/", "document.body.innerText.includes('로그아웃')"),
    "인스타그램": ("https://www.instagram.com/", "!location.pathname.startsWith('/accounts/login') && !document.querySelector('input[name=password]')"),
}


def ego_check():
    from browser_collect import run_ego, ego_script
    body = "result = {};\n"
    for name, (url, cond) in SITES.items():
        body += f"""
try {{ await page.goto({json.dumps(url)}, {{ timeout: 45000 }}); await page.waitForTimeout(2500);
  result[{json.dumps(name)}] = await page.evaluate(() => {cond}); }} catch (e) {{ result[{json.dumps(name)}] = null; }}
"""
    return run_ego(ego_script("사전 점검", body), timeout=200)


def open_logins(names):
    urls = [SITES[n][0] for n in names if n in SITES]
    js = f"""
const task = await taskSpace("로그인 부탁 (월간 작업 전)");
for (const u of {json.dumps(urls)}) {{ const p = await task.newPage(); await p.goto(u); }}
await task.handOff({{message: "표시된 사이트에 로그인해 주세요. 끝나면 채팅에 '로그인했어'라고 알려 주세요."}});
console.log("handed");
"""
    subprocess.run(["ego-browser", "nodejs"], input=js.encode("utf-8"), capture_output=True, timeout=120)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--open", action="store_true"); a = ap.parse_args()
    lines, need = [], []
    try:
        r = ego_check()
        for n, ok in r.items():
            lines.append(f"{'✅' if ok else '❌'} {n} 로그인" + ("" if ok else " — 로그인 필요"))
            if not ok:
                need.append(n)
    except Exception as e:
        lines.append(f"❌ 에고라이트 연결 실패 ({type(e).__name__}) — 에고라이트를 켜 주세요"); need.append("에고라이트")
    try:
        import naver_hub as nh
        nh.search("blog", "맛집", n=1); lines.append("✅ 네이버 검색 API (NAVER API HUB)")
    except SystemExit as e:
        lines.append(f"❌ 네이버 검색 API — {str(e)[:80]}"); need.append("네이버 검색 API")
    try:
        import naver_ad
        rows, _ = naver_ad.volumes(["맛집"]); lines.append("✅ 네이버 검색광고 API")
    except BaseException as e:
        lines.append(f"❌ 네이버 검색광고 API — {type(e).__name__}"); need.append("검색광고 API")
    try:
        import sgis
        sgis.token(); lines.append("✅ SGIS 통계지리정보 API")
    except BaseException as e:
        lines.append(f"❌ SGIS API — {str(e)[:60]}"); need.append("SGIS API")
    try:
        import datagokr
        datagokr.key(); lines.append("✅ 공공데이터포털 키")
    except BaseException:
        lines.append("❌ 공공데이터포털 키 없음"); need.append("공공데이터포털")
    print("\n".join(lines))
    print(("조치 필요: " + ", ".join(need)) if need else "모두 정상")
    if a.open and any(n in SITES for n in need):
        open_logins([n for n in need if n in SITES])
        print("에고라이트에 로그인 창을 띄웠습니다.")


if __name__ == "__main__":
    main()
