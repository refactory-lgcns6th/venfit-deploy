#!/usr/bin/env bash
# 배포 설정 검사. 로컬에서도 돌릴 수 있다(kustomize, kubeconform 필요).
#   1) 비밀 값 파일(.env, *.tfvars, *.tfstate)이 없는지
#   2) platform/overlays/*, apps/*, observability/* (kustomization.yaml이 있는 폴더)를 렌더
#   3) 렌더 결과와 argocd/ 를 쿠버네티스 형식(kubeconform)으로 검사
#   4) 평문 Secret이 없는지 (비밀 값은 ExternalSecret으로만)
#   5) 업무 파드 규칙(scripts/check_rules.py, PyYAML 필요): 우선순위, 업무 라벨, 자원 요청, 영역 분산, 중단 예산, API 키 금지, 다이제스트 이미지, 네트워크 정책의 격리 라벨
#   6) Neo4j 이미지가 versions.env와 같은지  7) 그래프 변경분 검사기 시험(apps/neo4j/tests)
#   8) 이미지 변경 PR 스크립트 시험(scripts/test_open_image_pr.sh)  9) 업무 표 SQL 스크립트 시험(scripts/test_db_sql.py)
#  10) Elasticsearch 처음 설정 Job 시험(scripts/test_setup_job.py)
set -euo pipefail
cd "$(dirname "$0")/.."

K8S="${KUBERNETES_VERSION:-1.35.0}"
CRDS_REF="${CRDS_CATALOG_REF:-main}"
OUT="$(mktemp -d)"
WORK="$(mktemp -d)" # OUT은 통째로 형식 검사를 받으므로 다른 임시 파일은 여기에 둔다
trap 'rm -rf "$OUT" "$WORK"' EXIT
LOG="$WORK/kubeconform.log"
SCHEMAS="${SCHEMA_CACHE_DIR:-$WORK/schemas}" # CI는 실행 사이에 남는 폴더를 준다(check.yml)
mkdir -p "$SCHEMAS"
fail=0

echo "== 1. 비밀 값 파일"
bad=$(git ls-files | grep -E '(^|/)\.env($|\.)|\.tfvars$|\.tfstate' | grep -vE '(^|/)\.env\.example$' || true)
# .env.example은 자리만 둔다. 값이 적혀 있으면 막는다
for f in $(git ls-files | grep -E '(^|/)\.env\.example$' || true); do
  if grep -nE '^[A-Za-z0-9_]+=[^[:space:]]' "$f"; then bad="$bad $f(값이 있다)"; fi
done
if [ -n "$bad" ]; then echo "커밋하면 안 되는 파일: $bad"; fail=1; else echo "없음"; fi

echo "== 2. 렌더"
dirs=$(find platform/overlays apps observability -name kustomization.yaml -exec dirname {} \; 2>/dev/null | sort)
for d in $dirs; do
  name=$(echo "$d" | tr '/' '_')
  if kustomize build "$d" > "$OUT/$name.yaml"; then
    echo "ok  $d ($(grep -c '^kind:' "$OUT/$name.yaml") 개)"
  else
    echo "실패 $d"; fail=1
  fi
done

echo "== 3. 쿠버네티스 $K8S 형식"
# 받은 형식 파일은 SCHEMAS에 남겨 다시 쓴다. 내려받기 오류일 때만 3번까지 다시 해 본다(형식이 틀리면 바로 실패)
for try in 1 2 3; do
  rc=0
  kubeconform -strict -summary -kubernetes-version "$K8S" -cache "$SCHEMAS" \
    -schema-location default \
    -schema-location "https://raw.githubusercontent.com/datreeio/CRDs-catalog/${CRDS_REF}/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json" \
    "$OUT" argocd > "$LOG" 2>&1 || rc=$?
  cat "$LOG"
  if [ "$rc" = 0 ] || [ "$try" = 3 ] || ! grep -q 'downloading schema' "$LOG"; then break; fi
  echo "형식 파일을 내려받지 못했다. $((try * 10))초 뒤 다시 해 본다($try/3)"
  sleep $((try * 10))
done
[ "$rc" = 0 ] || fail=1

echo "== 4. 평문 Secret"
if grep -l -E '^kind:[[:space:]]*Secret[[:space:]]*$' "$OUT"/*.yaml argocd -r 2>/dev/null; then
  echo "평문 Secret이 있다. 비밀 값은 ExternalSecret으로 가져온다"; fail=1
else
  echo "없음"
fi

echo "== 5. 업무 파드 규칙"
PY="$(command -v python3 || command -v python)"
"$PY" scripts/check_rules.py "$OUT" argocd || fail=1

echo "== 6. Neo4j 이미지 버전(versions.env와 같은지)"
. ./versions.env
want="neo4j:${NEO4J_VERSION}@${NEO4J_DIGEST}"
got=$(grep -hoE 'neo4j:[0-9][^ "]*' "$OUT/apps_neo4j.yaml" | sort -u)
if [ "$got" = "$want" ]; then echo "ok  $want"; else echo "다르다: $got (versions.env: $want)"; fail=1; fi

echo "== 7. 그래프 변경분 검사기(check-delta.pl)"
if command -v perl >/dev/null; then bash apps/neo4j/tests/check-delta.sh || fail=1; else echo "perl이 없어 건너뜀"; fi

echo "== 8. 이미지 변경 PR 스크립트(open_image_pr.sh)"
bash scripts/test_open_image_pr.sh || fail=1

echo "== 9. 업무 표 SQL 스크립트(db_sql.py)"
"$PY" scripts/test_db_sql.py || fail=1

echo "== 10. Elasticsearch 처음 설정 Job(setup-job.yaml)"
"$PY" scripts/test_setup_job.py || fail=1

exit $fail
