#!/usr/bin/env bash
# 초기화 1단계(AWS CLI 이미지): mirror 버킷 graph/ 에서 manifest와 그 안에 적힌 파일을 받는다.
#   받는 순서: manifest.json.sha256 → manifest.json → 대조 → 기준 덤프·변경분
#   graph-sync는 파일들을 먼저, manifest.json, manifest.json.sha256 순서로 올린다(올리는 중이면 대조가 어긋나 다시 시도한다).
# 아직 첫 묶음이 없으면 실패하고, 파드는 graph-sync가 묶음을 둘 때까지 다시 시도한다.
set -euo pipefail
: "${GRAPH_BUCKET:?}" "${GRAPH_DIR:=/graph}"
SRC="s3://${GRAPH_BUCKET}/graph"
get() { aws s3 cp "${SRC}/$1" "${GRAPH_DIR}/$1" --only-show-errors; }

ok=0
for try in 1 2 3; do
  get manifest.json.sha256
  get manifest.json
  want=$(tr -d ' \r\n' < "${GRAPH_DIR}/manifest.json.sha256" | cut -c1-64)
  got=$(sha256sum "${GRAPH_DIR}/manifest.json" | cut -c1-64)
  if [ "$want" = "$got" ]; then ok=1; break; fi
  echo "manifest 해시가 다르다(${try}번째). 올리는 중일 수 있어 5초 뒤 다시 받는다"
  sleep 5
done
[ "$ok" -eq 1 ] || { echo "manifest 해시가 계속 다르다"; exit 1; }

# 이 이미지에는 jq가 없다. 파일 이름은 정해진 꼴만 받는다(다른 경로는 무시되고, 다음 단계가 빠진 파일로 멈춘다)
files=$(grep -oE '"graph/(base-v[0-9]+\.dump|delta-v[0-9]+\.cypher)"' "${GRAPH_DIR}/manifest.json" | tr -d '"' | sort -u)
[ -n "$files" ] || { echo "manifest에 그래프 파일이 없다"; exit 1; }
for f in $files; do get "${f#graph/}"; done
echo "받음: $(echo "$files" | wc -l)개, $(du -sh "$GRAPH_DIR" | cut -f1)"
