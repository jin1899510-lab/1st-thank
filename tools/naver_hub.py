"""NAVER API HUB (네이버 클라우드) — 검색(블로그·카페·뉴스·지역·웹문서·이미지·지식iN)과 데이터랩(검색어 트렌드).

키는 환경 변수 NAVER_HUB_KEY_ID / NAVER_HUB_KEY 또는 ~/.naver_hub.json {"id":..., "secret":...}.
키 값은 절대 출력하지 않는다.

사용:
  python tools/naver_hub.py save-key              # 키 입력(화면에 안 보임) → ~/.naver_hub.json
  python tools/naver_hub.py check                 # 연결 확인
  python tools/naver_hub.py search blog "해운대 베이징덕" [--n 30] [--sort date]
  python tools/naver_hub.py trend "베이징덕,북경오리" "상견례 식당" [--months 12]
"""
import argparse, datetime as dt, getpass, json, os, sys, time
from pathlib import Path
import urllib.parse, urllib.request, urllib.error

BASE = "https://naverapihub.apigw.ntruss.com"
KEYFILE = Path.home() / ".naver_hub.json"
KINDS = {"blog", "cafearticle", "news", "local", "webkr", "image", "kin", "cafe"}


def keys():
    i, s = os.environ.get("NAVER_HUB_KEY_ID"), os.environ.get("NAVER_HUB_KEY")
    if i and s:
        return i, s
    if KEYFILE.exists():
        d = json.loads(KEYFILE.read_text(encoding="utf-8"))
        return d["id"], d["secret"]
    sys.exit("NAVER API HUB 키가 없습니다. `python tools/naver_hub.py save-key`로 저장하세요.")


def _req(path, body=None):
    i, s = keys()
    h = {"X-NCP-APIGW-API-KEY-ID": i, "X-NCP-APIGW-API-KEY": s}
    data = None
    if body is not None:
        h["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    r = urllib.request.Request(BASE + path, data=data, headers=h, method="POST" if data else "GET")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(r, timeout=20) as f:
                return json.loads(f.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "replace")[:300]
            if e.code == 429 and attempt < 2:
                time.sleep(5 * (attempt + 1)); continue
            raise SystemExit(f"API 오류 {e.code}: {msg}")


def search(kind, query, n=10, sort="sim"):
    kind = "cafearticle" if kind == "cafe" else kind
    out, start = [], 1
    while len(out) < n and start <= 1000:
        disp = min(100, n - len(out))
        if kind == "local":
            disp = min(disp, 5)
        q = urllib.parse.urlencode({"query": query, "display": disp, "start": start, "sort": sort, "format": "json"})
        d = _req(f"/search/v1/{kind}?{q}")
        items = d.get("items", [])
        out += items
        if len(items) < disp or kind == "local":
            break
        start += disp
    return out


def trend(groups, months=12, unit="month"):
    end = dt.date.today()
    start = (end.replace(day=1) - dt.timedelta(days=30 * months)).replace(day=1)
    body = {"startDate": start.isoformat(), "endDate": end.isoformat(), "timeUnit": unit,
            "keywordGroups": [{"groupName": g.split(",")[0].strip(), "keywords": [k.strip() for k in g.split(",") if k.strip()]} for g in groups[:5]]}
    return _req("/search-trend/v1/search", body)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("save-key")
    sp.add_parser("check")
    s = sp.add_parser("search"); s.add_argument("kind"); s.add_argument("query"); s.add_argument("--n", type=int, default=10); s.add_argument("--sort", default="sim")
    t = sp.add_parser("trend"); t.add_argument("groups", nargs="+"); t.add_argument("--months", type=int, default=12); t.add_argument("--unit", default="month")
    a = ap.parse_args()
    if a.cmd == "save-key":
        i = getpass.getpass("Client ID (화면에 안 보여요): ").strip()
        s_ = getpass.getpass("Client Secret (화면에 안 보여요): ").strip()
        if not i or not s_:
            sys.exit("빈 값입니다. 다시 실행해 주세요.")
        KEYFILE.write_text(json.dumps({"id": i, "secret": s_}), encoding="utf-8")
        print(f"저장했습니다: {KEYFILE} (값은 표시하지 않음)")
    elif a.cmd == "check":
        b = search("blog", "해운대 맛집", n=1)
        tr = trend(["맛집"], months=2)
        print(f"검색 API 정상 (블로그 {len(b)}건) · 검색어 트렌드 정상 ({len(tr.get('results', []))}개 그룹)")
    elif a.cmd == "search":
        print(json.dumps(search(a.kind, a.query, a.n, a.sort), ensure_ascii=False, indent=1))
    elif a.cmd == "trend":
        print(json.dumps(trend(a.groups, a.months, a.unit), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
