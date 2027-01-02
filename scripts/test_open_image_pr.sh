#!/usr/bin/env bash
# open_image_pr.sh 시험. GitHub에 접속하지 않는다(임시 git 저장소와 가짜 curl).
set -euo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
T="$(cd "$(mktemp -d)" && pwd)"; trap 'rm -rf "$T"' EXIT
D1="sha256:$(printf '1%.0s' {1..64})"; D2="sha256:$(printf '2%.0s' {1..64})"
export GH_TOKEN=test-token GIT_CONFIG_GLOBAL="$T/gitconfig" GIT_CONFIG_NOSYSTEM=1

mkdir -p "$T/seed/scripts" "$T/bin"
cp -R "$src/apps" "$T/seed/"; cp "$src/scripts/open_image_pr.sh" "$T/seed/scripts/"
git init -q --bare -b main "$T/remote.git"
git -C "$T/seed" init -q -b main
git -C "$T/seed" add . 2>/dev/null
git -C "$T/seed" -c user.name=t -c user.email=t@example.com commit -qm seed
git -C "$T/seed" push -q "$T/remote.git" main

# 가짜 curl: 받은 인자를 남기고 CURL_CODE와 CURL_BODY로 답한다
cat > "$T/bin/curl" <<'C'
#!/usr/bin/env bash
printf '%s\n' "$@" > "$CURL_LOG"
while [ $# -gt 0 ]; do [ "$1" = -o ] && printf '%s' "$CURL_BODY" > "$2"; shift; done
printf '%s' "$CURL_CODE"
C
chmod +x "$T/bin/curl"
export PATH="$T/bin:$PATH" CURL_LOG="$T/curl.log"
[ "$(command -v curl)" = "$T/bin/curl" ] || { echo "가짜 curl이 쓰이지 않는다"; exit 1; }

run() { # 새로 받은 저장소에서 돌린다: run <앱> <다이제스트>
  rm -rf "$T/w"; git clone -q --depth 1 "file://$T/remote.git" "$T/w"; bash "$T/w/scripts/open_image_pr.sh" "$@"
}
show() { git -C "$T/remote.git" show "$1:apps/$2/kustomization.yaml"; }
die() { echo "실패: $1"; exit 1; }
has() { [[ "$1" == *"$2"* ]]; } # 파이프 + grep -q는 pipefail에서 가끔 실패한다

export CURL_CODE=201 CURL_BODY='{"html_url":"https://github.com/refactory-lgcns6th/venfit-deploy/pull/999"}'
has "$(run backend "$D1")" 'pull/999' || die "PR 주소"
has "$(show jenkins/backend-image backend)" "    digest: \"$D1\"" || die "다이제스트"
has "$(show main backend)" "$D1" && die "main이 바뀌었다"
[ "$(git -C "$T/remote.git" diff --name-only main jenkins/backend-image)" = apps/backend/kustomization.yaml ] || die "다른 파일이 바뀌었다"
grep -q "$GH_TOKEN" "$T/curl.log" && die "토큰이 명령줄에 있다"
PY="$(command -v python3 || command -v python)"
grep -A1 '^-d$' "$CURL_LOG" | tail -n +2 | "$PY" -c 'import json,sys; d=json.loads(sys.stdin.buffer.read()); assert d["base"]=="main" and d["head"]=="jenkins/backend-image"' || die "PR 요청 JSON"
echo "ok  새 PR"

export CURL_CODE=422 CURL_BODY='{"message":"Validation Failed","errors":[{"message":"A pull request already exists for refactory-lgcns6th:jenkins/backend-image."}]}'
has "$(run backend "$D2")" '열려 있는 PR' || die "열린 PR 갱신"
has "$(show jenkins/backend-image backend)" "$D2" || die "열린 PR의 다이제스트"
echo "ok  열린 PR 갱신"

export CURL_CODE=201 CURL_BODY='{}'
run mirror "$D1" >/dev/null
for a in mirror graph-sync; do has "$(show jenkins/mirror-image "$a")" "$D1" || die "$a"; done
echo "ok  같은 이미지를 쓰는 앱 둘"

git -C "$T/remote.git" update-ref refs/heads/main refs/heads/jenkins/backend-image
has "$(run backend "$D2")" '이미 같은' || die "같은 다이제스트"
echo "ok  바뀐 것이 없으면 PR 없음"

export CURL_CODE=403 CURL_BODY='{"message":"Resource not accessible by integration"}'
if run backend "$D1" >/dev/null; then die "권한 오류를 통과시켰다"; fi
if run nope "$D1" >/dev/null 2>&1; then die "없는 앱"; fi
if run backend sha256:abc >/dev/null 2>&1; then die "잘못된 다이제스트"; fi
echo "ok  오류면 멈춤"
