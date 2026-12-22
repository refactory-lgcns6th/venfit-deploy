#!/usr/bin/env bash
# 초기화 2단계(Neo4j 이미지): 기준 덤프 적재 → 변경분 적용 → 인덱스 대기 → 검증.
# 하나라도 어긋나면 실패하고 본 컨테이너는 뜨지 않는다(다른 두 파드가 옛 버전으로 계속 답한다).
#
# manifest.json (형식 1)
#   {"format": 1, "previous_version": 2, "version": 3, "base_version": 1,
#    "base":   {"key": "graph/base-v1.dump", "sha256": "..."},
#    "deltas": [{"version": 2, "key": "graph/delta-v2.cypher", "sha256": "..."}, {"version": 3, ...}],
#    "labels": ["Part", ...], "relationship_types": ["HAS_SPEC", ...],
#    "node_count": 10, "relationship_count": 9}
set -euo pipefail
: "${GRAPH_DIR:=/graph}" "${DATA_DIR:=/data}" "${WORK_DIR:=/work}" "${CONF_OUT:=/conf-out}"
HERE="$(cd "$(dirname "$0")" && pwd)"
HOME_DIR=/var/lib/neo4j
M="${GRAPH_DIR}/manifest.json"
T0=$(date +%s)
log() { printf '[%3ds] %s\n' "$(( $(date +%s) - T0 ))" "$*"; }
die() { log "실패: $*"; exit 1; }
m() { jq -er "$1" "$M"; }

# ---------- 1. manifest와 파일 해시, 버전 순서 ----------
[ "$(m .format)" = "1" ] || die "모르는 manifest 형식"
VERSION=$(m .version); BASE_VERSION=$(m .base_version)
check_file() { # $1 key, $2 sha256
  [[ "$1" =~ ^graph/(base-v[0-9]+\.dump|delta-v[0-9]+\.cypher)$ ]] || die "파일 이름이 정해진 꼴이 아니다: $1"
  local f="${GRAPH_DIR}/${1#graph/}"
  [ -f "$f" ] || die "파일이 없다: $1"
  [ "$(sha256sum "$f" | cut -c1-64)" = "$2" ] || die "sha256이 다르다: $1"
}
[ "$(m .base.key)" = "graph/base-v${BASE_VERSION}.dump" ] || die "기준 덤프 이름과 base_version이 다르다"
check_file "$(m .base.key)" "$(m .base.sha256)"
v=$BASE_VERSION
DELTAS=()
while IFS=$'\t' read -r dv key sha; do
  [ -n "$dv" ] || continue
  [ "$dv" -eq $((v + 1)) ] || die "변경분 버전이 이어지지 않는다: ${v} 다음에 ${dv}"
  [ "$key" = "graph/delta-v${dv}.cypher" ] || die "변경분 이름과 버전이 다르다: ${key}"
  check_file "$key" "$sha"
  DELTAS+=("${GRAPH_DIR}/${key#graph/}")
  v=$dv
done < <(jq -r '.deltas[]? | [.version, .key, .sha256] | @tsv' "$M")
[ "$v" -eq "$VERSION" ] || die "마지막 변경분(${v})이 manifest 버전(${VERSION})과 다르다"
log "manifest 확인: 기준 v${BASE_VERSION} + 변경분 ${#DELTAS[@]}개 = v${VERSION}"

# ---------- 2. 변경분 검사: 허용한 연산과 라벨만 ----------
LABELS=$(m '.labels | join(",")'); TYPES=$(m '.relationship_types | join(",")')
for d in "${DELTAS[@]}"; do
  perl "${HERE}/check-delta.pl" "$LABELS" "$TYPES" "$d" || die "허용하지 않는 Cypher: $(basename "$d")"
done

# ---------- 3. 기준 덤프 적재 ----------
rm -rf "${DATA_DIR:?}"/* "${WORK_DIR:?}"/*
mkdir -p "${WORK_DIR}/conf" "${WORK_DIR}/load" "${WORK_DIR}/logs" "${WORK_DIR}/run"
cp "${HOME_DIR}"/conf/* "${CONF_OUT}/"          # 본 컨테이너의 conf(루트 파일 시스템이 읽기 전용이라 볼륨에 둔다)
cp "${HOME_DIR}"/conf/* "${WORK_DIR}/conf/"
# 쓰기 모드는 이 컨테이너 안에서만: 127.0.0.1만 듣고 HTTP는 끈다. 파드의 포트로는 열리지 않는다
cat > "${WORK_DIR}/init.conf" <<CONF
server.directories.data=${DATA_DIR}
server.directories.logs=${WORK_DIR}/logs
server.directories.run=${WORK_DIR}/run
server.default_listen_address=127.0.0.1
server.http.enabled=false
dbms.security.auth_enabled=false
dbms.usage_report.enabled=false
server.memory.heap.initial_size=${INIT_HEAP:-1g}
server.memory.heap.max_size=${INIT_HEAP:-1g}
server.memory.pagecache.size=${INIT_PAGECACHE:-512m}
CONF
# 같은 설정이 두 번 있으면 시작하지 않으므로, 이미지 기본값에서 같은 이름을 지우고 붙인다
while IFS='=' read -r key _; do sed -i "/^${key//./\\.}=/d" "${WORK_DIR}/conf/neo4j.conf"; done < "${WORK_DIR}/init.conf"
cat "${WORK_DIR}/init.conf" >> "${WORK_DIR}/conf/neo4j.conf"
export NEO4J_CONF="${WORK_DIR}/conf" HOME="${WORK_DIR}"
ln -s "${GRAPH_DIR}/base-v${BASE_VERSION}.dump" "${WORK_DIR}/load/neo4j.dump"
HEAP_SIZE="${INIT_HEAP:-1g}" neo4j-admin database load neo4j --from-path="${WORK_DIR}/load" --overwrite-destination=true >"${WORK_DIR}/load.log" 2>&1 \
  || { tail -20 "${WORK_DIR}/load.log"; die "덤프 적재"; }
log "기준 덤프 적재 끝"

# ---------- 4·5. 쓰기 모드로 잠깐 띄워 변경분 적용 ----------
neo4j console >"${WORK_DIR}/console.log" 2>&1 &
NEO_PID=$!
trap 'kill "$NEO_PID" 2>/dev/null || true' EXIT
q() { cypher-shell -a bolt://127.0.0.1:7687 --format plain "$@"; }
up=0
for _ in $(seq 1 90); do
  kill -0 "$NEO_PID" 2>/dev/null || { tail -20 "${WORK_DIR}/console.log"; die "Neo4j가 꺼졌다"; }
  if (exec 3<>/dev/tcp/127.0.0.1/7687) 2>/dev/null && q "RETURN 1" >/dev/null 2>&1; then up=1; break; fi
  sleep 1
done
[ "$up" -eq 1 ] || { tail -20 "${WORK_DIR}/console.log"; die "Neo4j가 뜨지 않는다"; }
log "쓰기 모드 시작(127.0.0.1만)"
# cypher-shell은 뜰 때마다 몇 초가 걸려 한 번에 넣는다. 문장마다 따로 커밋되고, 하나라도 틀리면 거기서 멈춘다(파드도 뜨지 않는다)
if [ "${#DELTAS[@]}" -gt 0 ]; then
  for d in "${DELTAS[@]}"; do cat "$d"; echo; done > "${WORK_DIR}/deltas.cypher"
  q --fail-fast --file "${WORK_DIR}/deltas.cypher" >/dev/null || die "변경분 적용"
  log "변경분 ${#DELTAS[@]}개 적용(문장 $(grep -cE ';[[:space:]]*$' "${WORK_DIR}/deltas.cypher")개)"
fi

# ---------- 6·7. 인덱스(덤프와 변경분의 CREATE INDEX)가 모두 준비되기를 기다린 뒤 검증 ----------
cat > "${WORK_DIR}/verify.cypher" <<'CYPHER'
CALL db.awaitIndexes(600);
SHOW INDEXES YIELD state WHERE state <> 'ONLINE' RETURN 'index=' + toString(count(*)) AS x;
MATCH (n) RETURN 'nodes=' + toString(count(n)) AS x;
MATCH ()-[r]->() RETURN 'rels=' + toString(count(r)) AS x;
MATCH (n) UNWIND labels(n) AS l RETURN DISTINCT 'label=' + l AS x;
MATCH ()-[r]->() RETURN DISTINCT 'type=' + type(r) AS x;
CYPHER
q --fail-fast --file "${WORK_DIR}/verify.cypher" | tr -d '"\r' > "${WORK_DIR}/verify.out" || die "인덱스 준비 또는 검증 조회"
got() { sed -n "s/^$1=//p" "${WORK_DIR}/verify.out"; }
nodes=$(got nodes); rels=$(got rels)
[ "$(got index)" = "0" ] || die "준비되지 않은 인덱스 $(got index)개"
[ "$nodes" = "$(jq -r .node_count "$M")" ] || die "노드 수 ${nodes}, manifest $(jq -r .node_count "$M")"
[ "$rels" = "$(jq -r .relationship_count "$M")" ] || die "관계 수 ${rels}, manifest $(jq -r .relationship_count "$M")"
while read -r x; do [ -z "$x" ] || [[ ",${LABELS}," == *",${x},"* ]] || die "스키마에 없는 라벨: ${x}"; done < <(got label)
while read -r x; do [ -z "$x" ] || [[ ",${TYPES}," == *",${x},"* ]] || die "스키마에 없는 관계: ${x}"; done < <(got type)
kill "$NEO_PID"; wait "$NEO_PID" || true
trap - EXIT
echo "$VERSION" > "${DATA_DIR}/graph-version"
rm -rf "${GRAPH_DIR:?}"/*.dump "${GRAPH_DIR:?}"/*.cypher   # 노드 디스크를 비운다. manifest는 상태 확인이 쓴다
log "끝: v${VERSION}, 노드 ${nodes}, 관계 ${rels}"
