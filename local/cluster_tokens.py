"""노트북에서 쿠버네티스 서비스 계정 토큰을 대신한다(local/stack.compose.yaml의 cluster-tokens).

백엔드가 에이전트를 부를 때 붙이는 토큰을 10분짜리로 만들어 5분마다 바꾸고, 확인할 공개 키를 {발급자}/keys로 준다.
에이전트가 백엔드 도구 API를 부를 때 붙이는 토큰은 local/.env의 TOOLS_LOCAL_TOKEN을 그대로 파일에 넣는다.
발급자만 다르고 형식은 apps/agent/README.md "백엔드가 부를 때"와 같다. 키는 띄울 때마다 새로 만들고 저장하지 않는다.
"""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from joserfc import jwt
from joserfc.jwk import RSAKey

TOKENS = Path("/tokens")
KEY = RSAKey.generate_key(2048, {"kid": f"local-{int(time.time())}", "use": "sig", "alg": "RS256"})
KEYS = json.dumps({"keys": [KEY.as_dict(private=False)]}).encode()


def write(folder, token):
    # 읽는 쪽이 쓰다 만 파일을 보지 않게 이름을 바꿔 넣는다
    new = TOKENS / folder / "token.new"
    new.write_text(token, encoding="ascii")
    new.chmod(0o644)
    new.replace(TOKENS / folder / "token")


def write_token():
    now = int(time.time())
    claims = {"iss": os.environ["ISSUER"], "aud": [os.environ["AUDIENCE"]], "sub": os.environ["SUBJECT"],
              "iat": now, "nbf": now, "exp": now + 600}
    write("agent-api", jwt.encode({"alg": "RS256", "kid": KEY.kid}, claims, KEY))


def renew():
    while True:
        time.sleep(300)
        write_token()


class Keys(BaseHTTPRequestHandler):
    def do_GET(self):
        found = self.path == "/keys"
        self.send_response(200 if found else 404)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(KEYS if found else b"{}")

    def log_message(self, *args):
        pass


write("tool-api", os.environ["TOOLS_LOCAL_TOKEN"])
write_token()
threading.Thread(target=renew, daemon=True).start()
ThreadingHTTPServer(("0.0.0.0", 8000), Keys).serve_forever()
