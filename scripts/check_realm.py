#!/usr/bin/env python3
"""시연 Keycloak realm 파일 검사: 비밀 값이 없는지, 로그인 규칙(작업 지시 v11)이 그대로인지. 표준 라이브러리만 쓴다."""
import json
import re
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "demo/keycloak/realm-venfit-demo.json"
PLACEHOLDER = re.compile(r"^\$\{[A-Z0-9_]+\}$")
FLOWS = ("standardFlowEnabled", "implicitFlowEnabled", "directAccessGrantsEnabled", "serviceAccountsEnabled")
errors = []


def need(ok, msg):
    if not ok:
        errors.append(msg)


def walk(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            p = f"{path}.{k}"
            need(k not in ("credentials", "privateKey", "certificate"), f"{p}: 비밀 값을 넣지 않는다")
            if k.lower() in ("secret", "password", "clientsecret", "client.secret"):
                need(isinstance(v, str) and PLACEHOLDER.match(v), f"{p}: ${{환경 변수}} 자리로만 적는다")
            walk(v, p)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            walk(v, f"{path}[{i}]")


with open(PATH, encoding="utf-8") as f:
    r = json.load(f)
walk(r)
clients = {c["clientId"]: c for c in r["clients"]}
scopes = {s["name"]: s for s in r["clientScopes"]}
flows = {n: tuple(bool(c.get(k)) for k in FLOWS) for n, c in clients.items()}

need(r["realm"] == "venfit-demo" and r["registrationAllowed"] is False, "realm 이름과 회원가입 끔")
b = clients["venfit-backend"]
need(flows["venfit-backend"] == (True, False, False, False) and b["publicClient"] is False, "venfit-backend 로그인 흐름")
need(b["attributes"].get("pkce.code.challenge.method") == "S256", "venfit-backend PKCE")
need(b["attributes"].get("standard.token.exchange.enabled") == "true", "venfit-backend 토큰 교환")
need(set(b["optionalClientScopes"]) == {"erp-vdf-aud", "erp-dodam-aud", "erp.write"}, "venfit-backend Optional scope")
need(not {"erp-vdf-aud", "erp-dodam-aud", "erp.write"} & set(b["defaultClientScopes"]), "ERP scope를 Default로 두지 않는다")
need("erp.read" not in scopes, "erp.read는 만들지 않는다")
users = {u["username"]: u for u in r["users"]}
for name, emp, role in (("requester", "E1001", "REQUESTER"), ("buyer", "E2001", "BUYER"), ("venfit-admin", "E0001", "ADMIN"),
                        ("vdf-requester", "M20101", "REQUESTER"), ("vdf-buyer", "P20101", "BUYER")):
    u = users.get(name, {})
    need(u.get("attributes", {}).get("empNo") == [emp] and set(u.get("realmRoles", [])) == {"default-roles-venfit-demo", role}, f"{name}: 사번과 역할")
for erp, emp in (("erp-vdf", "VENFIT_COMM"), ("erp-dodam", "E0900")):
    need(not any(flows[erp]), f"{erp}: 흐름을 모두 끈다")
    m = scopes[f"{erp}-aud"]["protocolMappers"]
    need(len(m) == 1 and m[0]["config"].get("included.client.audience") == erp and m[0]["config"].get("id.token.claim") == "false", f"{erp}-aud: Audience 매퍼 하나, 액세스 토큰에만")
    need(erp not in r["roles"].get("client", {}), f"{erp}: 클라이언트 역할을 만들지 않는다(로그인 토큰 aud에 들어간다)")
    s = f"svc-{erp}-read"
    need(flows[s] == (False, False, False, True), f"{s}: client credentials만")
    need(clients[s]["defaultClientScopes"] == [f"{erp}-aud"] and not clients[s]["optionalClientScopes"], f"{s}: scope")
    need(users[f"service-account-{s}"]["attributes"]["empNo"] == [emp], f"{s}: empNo")
    need(not users[f"service-account-{s}"].get("realmRoles"), f"{s}: 역할을 주지 않는다")
write = [set(m["roles"]) for m in r["scopeMappings"] if m.get("clientScope") == "erp.write"]
need(write == [{"REQUESTER", "BUYER"}], "erp.write는 REQUESTER·BUYER만")
need(scopes["erp.write"]["attributes"].get("include.in.token.scope") == "true", "erp.write는 토큰 scope에 보여야 한다")
need(all(c.get("fullScopeAllowed") is False for c in clients.values()), "Full scope allowed는 끈다")
profile = json.loads(r["components"]["org.keycloak.userprofile.UserProfileProvider"][0]["config"]["kc.user.profile.config"][0])
emp_no = next(a for a in profile["attributes"] if a["name"] == "empNo")
need(emp_no["permissions"] == {"view": ["admin", "user"], "edit": ["admin"]}, "empNo는 관리자만 고친다")
need("unmanagedAttributePolicy" not in profile, "정하지 않은 속성은 받지 않는다")

for e in errors:
    print("realm 규칙 위반:", e)
print("ok " + PATH if not errors else f"{len(errors)}개 위반")
sys.exit(1 if errors else 0)
