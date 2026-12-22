#!/usr/bin/env bash
# 초기화 1단계(AWS CLI 이미지): mirror 버킷 graph/ 에서 manifest와 그 안에 적힌 파일 가운데 디스크에 없는 것만 받는다.
#   받는 순서: manifest.json.sha256 → manifest.json → 대조 → 기준 덤프·변경분
#   graph-sync는 파일들을 먼저, manifest.json, manifest.json.sha256 순서로 올린다(올리는 중이면 대조가 어긋나 다시 시도한다).
# 받은 파일은 디스크에 남긴다. 그래서 평소에는 새 변경분만 받고, 처음부터 다시 채울 때도 덤프가 곁에 있다.
# 아직 첫 묶음이 없으면 실패하고, 파드는 묶음이 올 때까지 다시 시도한다.
set -euo pipefail
: "${GRAPH_BUCKET:?}" "${GRAPH_DIR:=/data/graph}"
SRC="s3://${GRAPH_BUCKET}/graph"
mkdir -p "$GRAPH_DIR"; cd "$GRAPH_DIR"
sha() { sha256sum "$1" | cut -c1-64; }
# 받다가 끊긴 파일이 제 이름으로 남지 않게 .part로 받아 이름을 바꾼다
get() { aws s3 cp "${SRC}/$1" "$1.part" --only-show-errors && mv -f "$1.part" "$1"; }
rm -f -- *.part

ok=0
for try in 1 2 3; do
  get manifest.json.sha256
  get manifest.json
  if [ "$(tr -d ' \r\n' < manifest.json.sha256 | cut -c1-64)" = "$(sha manifest.json)" ]; then ok=1; break; fi
  echo "manifest 해시가 다르다(${try}번째). 올리는 중일 수 있어 5초 뒤 다시 받는다"
  sleep 5
done
[ "$ok" -eq 1 ] || { echo "manifest 해시가 계속 다르다"; exit 1; }

# 이 이미지에는 jq가 없다. 파일 이름은 정해진 꼴만 받는다(다른 경로는 무시되고, 다음 단계가 빠진 파일로 멈춘다)
files=$(grep -oE '"graph/(base-v[0-9]+\.dump|delta-v[0-9]+\.cypher)"' manifest.json | tr -d '"' | sed 's#^graph/##' | sort -u)
[ -n "$files" ] || { echo "manifest에 그래프 파일이 없다"; exit 1; }
new=0; kept=0
for f in $files; do
  # 디스크에 있고 해시가 manifest에 적힌 값이면 받지 않는다(이름과 해시의 짝은 graph-init이 다시 본다)
  if [ -f "$f" ] && grep -qF "\"$(sha "$f")\"" manifest.json; then kept=$((kept + 1)); continue; fi
  get "$f"; new=$((new + 1))
done
# manifest에서 빠진 옛 파일은 지운다(새 기준 덤프가 나왔을 때)
for f in base-v*.dump delta-v*.cypher; do
  if [ -f "$f" ] && ! grep -qxF "$f" <<< "$files"; then rm -f "$f"; fi
done
echo "새로 받음 ${new}개, 디스크에 있던 것 ${kept}개, $(du -sh . | cut -f1)"
