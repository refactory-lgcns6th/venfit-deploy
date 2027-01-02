#!/usr/bin/env python3
"""observability/elastic/setup-job.yaml의 스크립트를 가짜 curl로 돌려 성공과 실패를 알맞게 알리는지 본다. 클러스터에는 접속하지 않는다."""
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ENV = "export ES_PASSWORD=x BACKEND_USER=u BACKEND_PASSWORD=p SNAPSHOT_BUCKET=b FAIL_AT='{}'\n"
# 실제 curl --fail-with-body처럼 주소에 FAIL_AT이 들어 있으면 본문을 찍고 22로 끝난다
FAKE = 'curl() { echo "{}"; if [ -n "$FAIL_AT" ] && [[ "$*" == *"$FAIL_AT"* ]]; then return 22; fi; }\n'


def script():
    for doc in yaml.safe_load_all((ROOT / "observability/elastic/setup-job.yaml").read_text(encoding="utf-8")):
        if doc and doc["kind"] == "Job":
            return doc["spec"]["template"]["spec"]["containers"][0]["args"][0]
    raise SystemExit("실패 setup-job.yaml에 Job이 없다")


for what, fail_at, code, want, never in [
    ("모두 성공하면 SNAPSHOT_OK", "", 0, "SNAPSHOT_OK", "SNAPSHOT_FAIL"),
    ("저장소 등록이 실패하면 SNAPSHOT_FAIL", "/_snapshot/s3", 0, "SNAPSHOT_FAIL", "SNAPSHOT_OK"),
    ("스냅샷 일정 등록이 실패하면 SNAPSHOT_FAIL", "/_slm/policy", 0, "SNAPSHOT_FAIL", "SNAPSHOT_OK"),
    ("인덱스 템플릿이 실패하면 Job이 멈춤", "/_index_template", 22, "", "SNAPSHOT_"),
]:
    r = subprocess.run(["bash", "-s"], input=(ENV.format(fail_at) + FAKE + script()).encode(), capture_output=True)
    out = r.stdout.decode()
    if r.returncode != code or want not in out or never in out:
        raise SystemExit(f"실패 {what}: 종료 코드 {r.returncode}\n{out}{r.stderr.decode()}")
    print("ok ", what)
