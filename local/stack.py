#!/usr/bin/env python3
"""노트북 통합 실행 환경(local/stack.compose.yaml). Docker와 Python 3.9 이상만 필요하다.

  python local/stack.py up       비밀 값 채우기 → 최신 코드로 빌드 → 띄우기 → 연결 확인
  python local/stack.py check    떠 있는 묶음의 연결만 다시 확인
  python local/stack.py recommend  가상 자료로 구매요청 등록부터 업체 추천까지 한 번 돌리기(README.md "추천 연결 시험")
  python local/stack.py down     끄기(데이터는 남는다. 데이터까지 지우려면 down -v)
"""
import base64
import datetime
import functools
import html
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import types
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ENV = HERE / ".env"
sys.path.insert(0, str(ROOT / "scripts"))
import db_sql  # noqa: E402
import recommend_case as case  # noqa: E402

KEYCLOAK = "http://localhost:8180"
ADAPTER = "http://localhost:8090"
WEB = "http://localhost:8080"  # 화면과 /api. 배포의 ALB 자리
NEO4J = "http://localhost:7474"
SEARCH = "http://localhost:9200"
SECRETS = ("NEO4J_PASSWORD", "KC_ADMIN_PASSWORD", "VENFIT_BACKEND_CLIENT_SECRET", "SVC_ERP_VDF_READ_CLIENT_SECRET",
           "SVC_ERP_DODAM_READ_CLIENT_SECRET", "DEMO_USER_PASSWORD", "TOOLS_LOCAL_TOKEN")
USERS = ("vdf-requester", "vdf-buyer")  # sso 레포 README.md "시연 사용자"
BUYER = "P20101"  # vdf-buyer의 사번
ITEM = "MAT-100101"  # VDF 시연 데이터

# 포트는 127.0.0.1에만 열려 있다. Windows는 localhost를 ::1로 먼저 불러 요청마다 2초쯤 늦으므로 IPv4만 쓴다
_getaddrinfo = socket.getaddrinfo
socket.getaddrinfo = lambda host, port, family=0, *a, **k: _getaddrinfo(host, port, socket.AF_INET, *a, **k)


def read_env():
    pairs = re.findall(r"^([A-Za-z0-9_]+)=(.*?)\s*$", ENV.read_text(encoding="utf-8"), re.M)
    return {k: v for k, v in pairs if v}


def fill_env():
    """비어 있는 값만 채운다. 이미 있는 값은 바꾸지 않는다."""
    text = (ENV if ENV.exists() else HERE / ".env.example").read_text(encoding="utf-8")
    values = {"NEO4J_USER": "neo4j", "NEO4J_URI": "bolt://localhost:7687",
              "SESSION_ENCRYPTION_KEY": base64.b64encode(secrets.token_bytes(32)).decode(), **{k: secrets.token_hex(24) for k in SECRETS}}
    for key, value in values.items():
        if re.search(rf"^{key}=\S", text, re.M):
            continue
        text, n = re.subn(rf"^{key}=[ \t]*$", f"{key}={value}", text, flags=re.M)
        if not n:
            text = text.rstrip("\n") + f"\n{key}={value}\n"
    ENV.write_bytes(text.encode())


COMPOSE = ["docker", "compose", "--env-file", str(ROOT / "versions.env"), "--env-file", str(ENV),
           "-f", str(HERE / "stack.compose.yaml")]


def compose(*args, backend=True):
    return subprocess.call([*COMPOSE, *(["--profile", "backend"] if backend else []), *args])


def prepare_sql(folder):
    """DB 설계 SQL을 백엔드가 읽을 이름으로 local/.sql에 넣는다. 규칙은 EKS와 같다(scripts/db_sql.py)."""
    files = db_sql.migrations(folder)
    out = HERE / ".sql"
    out.mkdir(exist_ok=True)
    for old in out.glob("V*.sql"):
        old.unlink()
    for name, content in files.items():
        (out / name).write_bytes(content)


def request(url, form=None, body=None, headers=None, method=None):
    data, headers = None, dict(headers or {})
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers, method=method), timeout=30) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    except OSError as e:
        return 0, str(e)


def token_endpoint(form, realm="venfit-demo"):
    status, body = request(f"{KEYCLOAK}/realms/{realm}/protocol/openid-connect/token", form=form)
    if status != 200:
        raise RuntimeError(f"Keycloak {status} {body[:200]}")
    return json.loads(body)["access_token"]


@functools.lru_cache(maxsize=None)
def keycloak_test():
    """로그인 순서(인가 코드 + PKCE)는 sso 레포의 realm 시험 코드를 그대로 쓴다. 떠 있는 Keycloak과 같은 커밋이다."""
    os.environ.setdefault("KC_URL", KEYCLOAK)
    r = subprocess.run([*COMPOSE, "exec", "-T", "keycloak", "cat", "/opt/venfit/token_test.py"], capture_output=True)
    if r.returncode:
        raise RuntimeError("Keycloak 컨테이너에서 로그인 시험 코드를 읽지 못했다: " + r.stderr.decode(errors="replace"))
    module = types.ModuleType("token_test")
    exec(compile(r.stdout, "token_test.py", "exec"), module.__dict__)
    return module


def set_passwords(env):
    """realm 시험(token_test.py)이나 Keycloak 재시작으로 바뀐 비밀번호를 local/.env 값으로 맞춘다."""
    admin = {"Authorization": "Bearer " + token_endpoint(
        {"grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": env["KC_ADMIN_PASSWORD"]}, "master")}
    base = f"{KEYCLOAK}/admin/realms/venfit-demo/users"
    for user in USERS:
        uid = json.loads(request(f"{base}?username={user}&exact=true", headers=admin)[1])[0]["id"]
        status, body = request(f"{base}/{uid}/reset-password", headers=admin, method="PUT",
                               body={"type": "password", "value": env["DEMO_USER_PASSWORD"], "temporary": False})
        if status != 204:
            raise RuntimeError(f"{user} 비밀번호 {status} {body[:200]}")


def erp_token(env, user):
    """백엔드가 하는 일: 사람은 로그인 뒤 토큰 교환, 자동 업무(user 없음)는 서비스 계정."""
    if not user:
        return token_endpoint({"grant_type": "client_credentials", "client_id": "svc-erp-vdf-read",
                               "client_secret": env["SVC_ERP_VDF_READ_CLIENT_SECRET"]})
    kc = keycloak_test()
    login = kc.login(user, env["DEMO_USER_PASSWORD"], secret=env["VENFIT_BACKEND_CLIENT_SECRET"])
    return token_endpoint({"grant_type": kc.GRANT, "subject_token": login, "subject_token_type": kc.ATYPE, "scope": "erp-vdf-aud",
                           "client_id": "venfit-backend", "client_secret": env["VENFIT_BACKEND_CLIENT_SECRET"]})


def backend_login(env, user):
    """브라우저처럼 벤핏에 로그인해 첫 화면으로 돌아오고, 세션 쿠키를 가진 클라이언트를 돌려준다."""
    kc = keycloak_test()
    browser = kc.client()
    # 화면 개발 서버 주소로 바꿔 두었어도 개발 서버 없이 확인한다
    public = env.get("PUBLIC_BASE_URL", WEB).rstrip("/")

    def follow(url, form=None):
        for _ in range(5):
            status, page, headers = kc.call(url, form=form, opener=browser)
            if status not in (302, 303):
                return page
            url, form = urllib.parse.urljoin(url, headers["location"]), None
            if url.startswith(public + "/"):
                url = WEB + url[len(public):]
        raise RuntimeError("로그인 이동이 끝나지 않는다")

    page = follow(WEB + "/api/v1/auth/login?returnTo=/")
    action = re.search(r'action="([^"]+)"', page)
    if not action:
        raise RuntimeError("로그인 화면이 없다: " + page[:200])
    page = follow(html.unescape(action.group(1)), {"username": user, "password": env["DEMO_USER_PASSWORD"]})
    if 'id="root"' not in page:
        raise RuntimeError("로그인 뒤 화면으로 돌아오지 못했다: " + page[:200])

    def send(path, body=None):
        """body를 주면 화면처럼 CSRF 값과 요청 키를 붙여 POST로 보낸다."""
        if body is None:
            return kc.call(WEB + path, opener=browser)[:2]
        jar = next(h.cookiejar for h in browser.handlers if isinstance(h, urllib.request.HTTPCookieProcessor))
        csrf = next((c.value for c in jar if c.name == "XSRF-TOKEN"), "")
        sent = urllib.request.Request(WEB + path, json.dumps(body).encode(), {
            "Content-Type": "application/json", "X-XSRF-TOKEN": csrf, "Idempotency-Key": str(uuid.uuid4())})
        try:
            with browser.open(sent, timeout=60) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    return send


# 에이전트 컨테이너 안에서 돈다. 없는 실행 번호로 불러, 맞는 토큰은 "없는 실행"(404)까지 가고 틀린 토큰은 그 전에 막히는지 본다
TOOL_CALL = '''
import os, urllib.error, urllib.request as u, uuid
run = str(uuid.uuid4())
def call(token):
    try:
        return u.urlopen(u.Request(os.environ["TOOL_API_URL"] + f"/runs/{run}/finish", b'{"status":"DONE"}', {"Authorization": "Bearer " + token,
            "Content-Type": "application/json", "X-Run-Id": run, "X-Pr-Line-Id": run, "X-Agent-Id": "orchestrator"}), timeout=10).status
    except urllib.error.HTTPError as e:
        return e.code
print(call(open(os.environ["TOOL_API_TOKEN_FILE"]).read().strip()), call("wrong"))
'''


def check(env):
    failed = []

    def mark(name, ok, detail=""):
        print(f"{'통과' if ok else '실패'}  {name}" + (f"  {detail[:200]}" if detail and not ok else ""), flush=True)
        if not ok:
            failed.append(name)

    for name, url in (("에이전트", "http://localhost:8000/readyz"), ("ERP 어댑터", f"{ADAPTER}/readyz"),
                      ("VDF 직원 화면", "http://localhost:8100/health"), ("메일", "http://localhost:8025/readyz"),
                      ("Neo4j", NEO4J),
                      *([("Elasticsearch", f"{SEARCH}/_cluster/health")] if env.get("DB_SQL_DIR") else [])):
        status, body = request(url)
        mark(name, status == 200, f"{status} {body}")
    for user in ("vdf-buyer", None):
        who = user or "자동 업무 계정"
        try:
            token = erp_token(env, user)
        except (RuntimeError, OSError) as e:
            mark(f"로그인과 ERP용 토큰({who})", False, str(e))
            continue
        mark(f"로그인과 ERP용 토큰({who})", True)
        status, body = request(f"{ADAPTER}/erp/v1/items?code={ITEM}", headers={"X-ERP-Access-Token": token})
        mark(f"어댑터 → VDF 품목 조회({who})", status == 200 and ITEM in body, f"{status} {body}")
    if env.get("DB_SQL_DIR"):
        try:
            get = backend_login(env, "vdf-buyer")
            mark("화면 → 로그인 → 화면(vdf-buyer)", True)
            status, body = get("/api/v1/me")
            mark("백엔드 내 정보(vdf-buyer)", status == 200 and json.loads(body)["data"]["empNo"] == BUYER, f"{status} {body}")
            status, body = get("/api/v1/data/mirror/status")
            mark("백엔드 → DB 조회", status == 200, f"{status} {body}")
            tool = subprocess.run([*COMPOSE, "exec", "-T", "agent", "python", "-c", TOOL_CALL], capture_output=True, text=True, encoding="utf-8")
            mark("에이전트 → 백엔드 도구 API", tool.stdout.split() == ["404", "403"], tool.stdout + tool.stderr[-150:])
        except (RuntimeError, OSError) as e:
            mark("화면과 백엔드(vdf-buyer)", False, str(e))
    else:
        print("건너뜀  화면과 백엔드(local/.env의 DB_SQL_DIR이 비어 있다)")
    print(f"\n{'모두 통과' if not failed else f'실패 {len(failed)}개'}")
    return 1 if failed else 0


def ok(what, answer, *allowed):
    status, body = answer
    if status not in (allowed or (200,)):
        raise RuntimeError(f"{what} {status} {body[:300]}")
    return json.loads(body)


def run_sql(text):
    r = subprocess.run([*COMPOSE, "exec", "-T", "postgres", "psql", "-U", "venfit", "-d", "venfit", "-qX1", "-v", "ON_ERROR_STOP=1"],
                       input=text.encode(), capture_output=True)
    if r.returncode:
        raise RuntimeError("DB에 넣지 못했다: " + r.stderr.decode(errors="replace")[:500])


def load_case(env):
    """추천 연결 시험 자료를 DB, 그래프, 색인에 넣는다. 여러 번 돌려도 결과가 같다."""
    run_sql(case.mirror_sql())
    basic = base64.b64encode(f"{env['NEO4J_USER']}:{env['NEO4J_PASSWORD']}".encode()).decode()
    statements = [{"statement": text, "parameters": values} for text, values in case.graph()]
    done = ok("Neo4j", request(f"{NEO4J}/db/neo4j/tx/commit", body={"statements": statements}, headers={"Authorization": "Basic " + basic}))
    if done["errors"]:
        raise RuntimeError(f"Neo4j {done['errors']}")
    if request(f"{SEARCH}/{case.INDEX}")[0] == 404:
        ok("Elasticsearch 색인", request(f"{SEARCH}/{case.INDEX}", body=case.MAPPING, method="PUT"))
    for number, document in case.documents():
        ok("Elasticsearch 문서", request(f"{SEARCH}/{case.INDEX}/_doc/{number}?refresh=true", body=document, method="PUT"), 200, 201)


def wait(what, seconds, read):
    """read가 값을 줄 때까지 2초마다 다시 본다."""
    until = time.monotonic() + seconds
    while True:
        if found := read():
            return found
        if time.monotonic() > until:
            raise RuntimeError(f"{what}: {seconds}초 안에 끝나지 않았다")
        time.sleep(2)


def recommend(env):
    """구매요청 초안을 만들어 화면과 같은 API로 제출하고 추천 결과를 기대한 값과 견준다."""
    load_case(env)
    print("통과  시험 자료(DB, 그래프, 색인)", flush=True)
    requester, buyer = backend_login(env, "vdf-requester"), backend_login(env, "vdf-buyer")
    emp_no = ok("내 정보", requester("/api/v1/me"))["data"]["empNo"]
    number, path = str(uuid.uuid4()), "/api/v1/purchase-requests/"
    run_sql(case.draft_sql(number, emp_no, datetime.date.today() + datetime.timedelta(days=30)))
    version = ok("초안", requester(f"{path}{number}/draft"))["data"]["versionNo"]
    ok("제출", requester(f"{path}{number}/submit", {"confirmedVersionNo": version}), 202)

    def registered():
        found = ok("제출 결과", requester(f"{path}{number}/submission"))["data"]
        if found["status"] in ("CORRECTION_WAIT", "CANCELLED"):
            raise RuntimeError(f"ERP가 등록하지 않았다: {found}")
        return found["status"] == "REGISTERED" and found

    found = wait("ERP 등록", 60, registered)
    print(f"통과  구매요청 등록({found['erpPrNo']})", flush=True)
    line = found["lines"][0]["purchaseRequestLineId"]

    def latest():
        runs = ok("추천 결과", buyer(f"/api/v1/purchase-request-lines/{line}/recommendation"))["data"]["runs"]
        return runs and runs[0]

    wait("등록 이벤트 → 추천 작업", 60, latest)
    print("통과  등록 이벤트 → 추천 작업", flush=True)
    if env.get("AGENT_RUNS_ENABLED") != "true" or "VENDOR_RECOMMEND" not in env.get("AGENT_RUN_TASKS", "") or not env.get("ANTHROPIC_API_KEY"):
        print("건너뜀  추천(local/.env의 AGENT_RUNS_ENABLED, AGENT_RUN_TASKS, ANTHROPIC_API_KEY를 채우고 up을 다시 한다. README.md \"추천 연결 시험\")")
        return 0
    hint = "이유는 docker logs venfit-stack-agent-1의 '작업 실패'에 있다. 없으면 local/.env를 고친 뒤 up을 다시 했는지 본다"
    run = wait(f"추천({hint})", 600, lambda: (r := latest())["status"] in ("DONE", "FAILED", "STOPPED") and r)
    for vendor in run["vendors"]:
        print(f"      {vendor['rank']}위 {vendor['vendorName']}: {vendor['reason']}")
    names, reasons = sorted(v["vendorName"] for v in run["vendors"]), {x["reason"]: x["count"] for x in run["exclusions"]}
    print(f"      제외 {reasons}")
    if (run["status"], names, reasons) == ("DONE", case.RECOMMENDED, case.EXCLUDED):
        print("통과  추천 결과")
        return 0
    print(f"실패  추천 결과({run['status']}). 기대한 값은 추천 {case.RECOMMENDED}, 제외 {case.EXCLUDED}")
    if run["status"] != "DONE":
        print(f"      {hint}")
    return 1


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    command, extra = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if command == "up":
        fill_env()
        folder = read_env().get("DB_SQL_DIR")
        try:
            if folder:
                prepare_sql(folder)
        except (OSError, ValueError) as e:
            print(e, file=sys.stderr)
            return 2
        if code := compose("up", "-d", "--build", "--wait", *extra, backend=bool(folder)):
            return code
    elif command not in ("check", "recommend", "down"):
        print(__doc__)
        return 2
    if not ENV.exists():
        print("local/.env가 없다. 먼저 python local/stack.py up을 실행한다", file=sys.stderr)
        return 2
    if command == "down":
        return compose("down", *extra)
    try:
        set_passwords(read_env())
    except (RuntimeError, LookupError, ValueError) as e:
        print(f"Keycloak에 시연 사용자 비밀번호를 정하지 못했다. 묶음이 떠 있는지 본다: {e}", file=sys.stderr)
        return 1
    if command == "recommend":
        if not read_env().get("DB_SQL_DIR"):
            print("화면과 백엔드가 있어야 한다. local/.env의 DB_SQL_DIR을 채우고 up을 다시 한다", file=sys.stderr)
            return 2
        try:
            return recommend(read_env())
        except (RuntimeError, OSError, LookupError, ValueError) as e:
            print(f"실패  {e}")
            return 1
    return check(read_env())


if __name__ == "__main__":
    sys.exit(main())
