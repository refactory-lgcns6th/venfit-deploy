#!/usr/bin/env bash
# 상태 확인. 인자 없음(readiness): bolt 응답 + 적용한 버전이 이 파드가 받은 manifest와 같은지. JVM을 띄우지 않아 가볍다.
#             startup           : 계정으로 접속해 조회가 되는지까지 본다(시작할 때만)
# 비교하는 manifest는 이 파드가 시작할 때 받은 것이다. S3의 최신 manifest와 비교하면
# 새 버전이 올라온 순간 세 파드가 한꺼번에 빠져 서비스가 끊긴다.
set -euo pipefail
[ "$(cat /data/graph-version)" = "$(jq -er '.datasets.graph | (.deltas[-1] // .full).version' /data/graph/manifest.json)" ]
exec 3<>/dev/tcp/127.0.0.1/7687
printf '\x60\x60\xb0\x17\x00\x00\x04\x05\x00\x00\x00\x04\x00\x00\x00\x00\x00\x00\x00\x00' >&3
[ "$(head -c 4 <&3 | od -An -tx1 | tr -d ' \n')" != "00000000" ]
if [ "${1:-}" = "startup" ]; then
  NEO4J_USERNAME="$GRAPH_DB_USER" NEO4J_PASSWORD="$GRAPH_DB_PASSWORD" HOME=/tmp \
    cypher-shell -a bolt://127.0.0.1:7687 --format plain "MATCH (n) RETURN count(n)" >/dev/null
fi
