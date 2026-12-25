#!/usr/bin/env python3
"""시연 Keycloak realm 시험: 로그인(인가 코드 + PKCE), 토큰 교환, erp.write 역할 제한, empNo 수정 거부, 자동 업무 계정.

표준 라이브러리만 쓴다. 시험 사용자의 비밀번호는 이 스크립트가 무작위로 정한다(지금 비밀번호가 바뀐다).
  KC_URL              예: http://localhost:8180, https://keycloak.demo.internal:8443
  KC_ADMIN_PASSWORD   master realm admin 비밀번호
  VENFIT_BACKEND_CLIENT_SECRET, SVC_ERP_VDF_READ_CLIENT_SECRET, SVC_ERP_DODAM_READ_CLIENT_SECRET
  KC_CA_FILE          (https일 때) venfit-demo-ca.crt
  KC_CONNECT          (선택) 실제로 접속할 주소 host:port. SSM 포트 포워딩이면 127.0.0.1:8443
출력: 항목마다 "<이름>_OK" 또는 "<이름>_FAIL". 토큰은 서명을 뺀 claim만 찍는다.
"""
import base64
import hashlib
import html
import http.cookiejar
import json
import os
import re
import secrets
import socket
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

URL = os.environ["KC_URL"].rstrip("/")
REALM = f"{URL}/realms/venfit-demo"
ADMIN = f"{URL}/admin/realms/venfit-demo"
REDIRECT = "https://localhost:8000/callback"
CTX = ssl.create_default_context(cafile=os.environ.get("KC_CA_FILE")) if URL.startswith("https") else None
GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"
ATYPE = "urn:ietf:params:oauth:token-type:access_token"
fails = 0

if os.environ.get("KC_CONNECT"):
    _host, _port = os.environ["KC_CONNECT"].rsplit(":", 1)
    _orig = socket.create_connection
    socket.create_connection = lambda addr, *a, **k: _orig((_host, int(_port)), *a, **k)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def client():
    # Keycloak 쿠키는 Secure다. 브라우저처럼 http://localhost에서도 보내게 한다
    local = urllib.parse.urlparse(URL).hostname in ("localhost", "127.0.0.1")
    policy = http.cookiejar.DefaultCookiePolicy(secure_protocols=("https", "wss", "http") if local else ("https", "wss"))
    h = [NoRedirect(), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar(policy))]
    if CTX:
        h.append(urllib.request.HTTPSHandler(context=CTX))
    return urllib.request.build_opener(*h)


def call(url, form=None, body=None, token=None, method=None, opener=None):
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    headers = {"accept": "application/json"} if opener is None else {}
    if body is not None:
        data, headers["content-type"] = json.dumps(body).encode(), "application/json"
    if token:
        headers["authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with (opener or client()).open(req, timeout=20) as r:
            return r.status, r.read().decode(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), e.headers


def claims(tok):
    p = tok.split(".")[1]
    c = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
    return {k: c.get(k) for k in ("iss", "aud", "azp", "scope", "empNo", "realm_access", "resource_access", "email", "name") if k in c}


def aud(c):
    a = c.get("aud") or []
    return {a} if isinstance(a, str) else set(a)


def mark(name, ok, detail=""):
    global fails
    fails += not ok
    print(f"{name}_{'OK' if ok else 'FAIL'} {detail}".rstrip(), flush=True)


def login(user, pw, client_id="venfit-backend", secret=None, redirect=REDIRECT, scope="openid"):
    op, ver = client(), secrets.token_urlsafe(48)
    chal = base64.urlsafe_b64encode(hashlib.sha256(ver.encode()).digest()).rstrip(b"=").decode()
    q = {"client_id": client_id, "response_type": "code", "scope": scope, "redirect_uri": redirect,
         "code_challenge": chal, "code_challenge_method": "S256", "state": "x"}
    _, page, _ = call(f"{REALM}/protocol/openid-connect/auth?{urllib.parse.urlencode(q)}", opener=op)
    m = re.search(r'action="([^"]+)"', page)
    if not m:
        raise RuntimeError("로그인 화면이 없다: " + re.sub(r"<[^>]+>|\s+", " ", page)[:200])
    _, page, h = call(html.unescape(m.group(1)), form={"username": user, "password": pw}, opener=op)
    code = urllib.parse.parse_qs(urllib.parse.urlparse(h.get("location") or "").query).get("code")
    if not code:
        text = re.sub(r"<(script|style).*?</\1>|<[^>]+>|\s+", " ", page, flags=re.S)
        raise RuntimeError(f"로그인 뒤 코드가 없다({user}): {h.get('location')} {' '.join(text.split())[:300]}")
    f = {"grant_type": "authorization_code", "code": code[0], "redirect_uri": redirect, "client_id": client_id, "code_verifier": ver}
    if secret:
        f["client_secret"] = secret
    st, body, _ = call(f"{REALM}/protocol/openid-connect/token", form=f)
    if st != 200:
        raise RuntimeError(f"토큰 {st} {body}")
    return json.loads(body)["access_token"]


def main():
    bs = os.environ["VENFIT_BACKEND_CLIENT_SECRET"]
    st, body, _ = call(f"{REALM}/.well-known/openid-configuration")
    mark("DISCOVERY", st == 200, json.loads(body).get("issuer", "") if st == 200 else str(st))

    def admin():  # 관리자 토큰은 1분이면 끝나므로 쓸 때마다 받는다
        f = {"grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": os.environ["KC_ADMIN_PASSWORD"]}
        return json.loads(call(f"{URL}/realms/master/protocol/openid-connect/token", form=f)[1])["access_token"]

    adm = admin()
    pw = {}
    # 운영 담당자는 시연 사용자에 없어 시험하는 동안만 만든다
    op = "precheck-operator"
    call(f"{ADMIN}/users", body={"username": op, "enabled": True, "firstName": "시험", "lastName": "운영", "attributes": {"empNo": ["E9999"]}}, token=adm)
    op_id = json.loads(call(f"{ADMIN}/users?username={op}&exact=true", token=adm)[1])[0]["id"]
    role = json.loads(call(f"{ADMIN}/roles/OPERATOR", token=adm)[1])
    call(f"{ADMIN}/users/{op_id}/role-mappings/realm", body=[role], token=adm)
    for u in ("requester", "buyer", "venfit-admin", "vdf-requester", "vdf-buyer", op):
        uid = json.loads(call(f"{ADMIN}/users?username={u}&exact=true", token=adm)[1])[0]["id"]
        pw[u] = secrets.token_urlsafe(18)
        call(f"{ADMIN}/users/{uid}/reset-password", body={"type": "password", "value": pw[u], "temporary": False}, token=adm, method="PUT")

    def exchange(tok, scope, audience=None):
        f = {"grant_type": GRANT, "subject_token": tok, "subject_token_type": ATYPE, "requested_token_type": ATYPE,
             "scope": scope, "client_id": "venfit-backend", "client_secret": bs}
        if audience:
            f["audience"] = audience
        st, body, _ = call(f"{REALM}/protocol/openid-connect/token", form=f)
        if st != 200:
            return st, body
        r = json.loads(body)
        return st, {**claims(r["access_token"]), "response_scope": r.get("scope", "")}

    tok = {u: login(u, pw[u], secret=bs) for u in pw}
    c = claims(tok["requester"])
    mark("LOGIN", c.get("empNo") == "E1001" and not {"erp-vdf", "erp-dodam"} & aud(c) and "erp" not in c["scope"], json.dumps(c, ensure_ascii=False))
    for erp in ("erp-vdf", "erp-dodam"):
        st, c = exchange(tok["requester"], f"{erp}-aud")
        mark(f"EXCHANGE_{erp}", st == 200 and aud(c) == {erp} and c.get("empNo") == "E1001" and "erp.write" not in c["scope"], json.dumps(c, ensure_ascii=False))
    for u, want in (("requester", True), ("buyer", True), ("venfit-admin", False), (op, False)):
        st, c = exchange(tok[u], "erp-vdf-aud erp.write")
        got = [st == 200 and "erp.write" in c[k].split() for k in ("scope", "response_scope")]
        mark(f"ERP_WRITE_{u}", st == 200 and got == [want, want], f"{st} 토큰 scope '{c['scope']}', 응답 scope '{c['response_scope']}'" if st == 200 else c)
    for u, emp in (("vdf-requester", "M20101"), ("vdf-buyer", "P20101")):
        st, c = exchange(tok[u], "erp-vdf-aud erp.write")
        mark(f"VDF_USER_{u}", st == 200 and aud(c) == {"erp-vdf"} and c.get("empNo") == emp and "erp.write" in c["scope"].split(), json.dumps(c, ensure_ascii=False))
    call(f"{ADMIN}/users/{op_id}", token=admin(), method="DELETE")

    # Account Console에서 본인이 empNo를 바꾸려 하면 거부된다
    acc = login("requester", pw["requester"], "account-console", redirect=f"{REALM}/account/")
    st, body, _ = call(f"{REALM}/account", token=acc)
    me = json.loads(body) if st == 200 else {}
    seen = me.get("attributes", {}).get("empNo")
    me.setdefault("attributes", {})["empNo"] = ["E0001"]
    st2, body2, _ = call(f"{REALM}/account", body=me, token=acc, method="POST")
    now = json.loads(call(f"{ADMIN}/users?username=requester&exact=true", token=admin())[1])[0]["attributes"]["empNo"]
    mark("EMPNO_READONLY", st == 200 and st2 == 400 and now == ["E1001"], f"조회 {st} {seen}, 변경 {st2} {body2[:120]}, 지금 값 {now}")

    for cid, env, erp, emp in (("svc-erp-vdf-read", "SVC_ERP_VDF_READ_CLIENT_SECRET", "erp-vdf", "VENFIT_COMM"),
                               ("svc-erp-dodam-read", "SVC_ERP_DODAM_READ_CLIENT_SECRET", "erp-dodam", "E0900")):
        f = {"grant_type": "client_credentials", "client_id": cid, "client_secret": os.environ[env]}
        st, body, _ = call(f"{REALM}/protocol/openid-connect/token", form=f)
        c = claims(json.loads(body)["access_token"]) if st == 200 else {}
        st2, body2, _ = call(f"{REALM}/protocol/openid-connect/token", form={**f, "scope": "erp.write"})
        refused = st2 != 200 or "erp.write" not in claims(json.loads(body2)["access_token"]).get("scope", "").split()
        mark(f"SERVICE_{cid}", aud(c) == {erp} and c.get("empNo") == emp and refused and not c.get("realm_access"), f"{json.dumps(c, ensure_ascii=False)} erp.write 요청 {st2}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
