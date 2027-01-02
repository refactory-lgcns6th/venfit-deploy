#!/usr/bin/env bash
# 새 이미지 다이제스트로 바꾸는 PR을 올린다. 앱 레포 Jenkinsfile의 '배포 기록' 단계가 부른다
# (venfit-infra-customer docs/ci-build.md). 병합은 사람이 한다.
#   사용: GH_TOKEN=<GitHub 앱 토큰> scripts/open_image_pr.sh <ECR 저장소 이름> <sha256:...>
# - 그 저장소를 쓰는 apps/*/kustomization.yaml을 모두 바꾼다(mirror 이미지는 mirror와 graph-sync가 같이 쓴다).
# - 앱마다 브랜치 jenkins/<앱>-image 하나를 쓰고 덮어쓴다. 열린 PR이 있으면 그 PR이 새 다이제스트로 바뀐다.
set -euo pipefail
cd "$(dirname "$0")/.."

app="${1:?앱 이름이 없다}"
digest="${2:?다이제스트가 없다}"
: "${GH_TOKEN:?GH_TOKEN이 없다}"
repo="refactory-lgcns6th/venfit-deploy"
api="https://api.github.com/repos/$repo"
branch="jenkins/$app-image"

[[ "$app" =~ ^[a-z0-9-]+$ ]] || { echo "앱 이름이 잘못됐다: $app"; exit 1; }
[[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "다이제스트가 잘못됐다: $digest"; exit 1; }

files=$(grep -lE "^    newName: .*/venfit-customer-a/$app([[:space:]]|\$)" apps/[!_]*/kustomization.yaml || true)
[ -n "$files" ] || { echo "$app 이미지를 쓰는 배포 설정이 없다"; exit 1; }

for f in $files; do
  # 이미지가 둘 이상이면 어느 줄인지 알 수 없으므로 멈춘다
  [ "$(grep -cE '^    digest: ' "$f")" = 1 ] || { echo "$f: digest 줄이 1개가 아니다"; exit 1; }
  sed -i -E "s/^    digest: .*/    digest: \"$digest\"/" "$f"
done
if git diff --quiet; then echo "이미 같은 다이제스트다. PR을 올리지 않는다"; exit 0; fi

git checkout -q -B "$branch"
git -c user.name="venfit-jenkins" -c user.email="venfit-jenkins@venfit.invalid" \
  commit -qam "chore : $app 이미지 변경"
# 토큰이 명령줄과 .git/config에 남지 않게 환경 변수에서 바로 읽는다
# shellcheck disable=SC2016
git -c credential.helper= -c credential.helper='!f() { echo username=x-access-token; echo "password=$GH_TOKEN"; }; f' \
  push -q --force origin "HEAD:refs/heads/$branch"

body="## 변경 내용\\n- $app 이미지를 Jenkins가 새로 만든 것으로 바꿈. 다이제스트는 변경 파일에서 확인\\n\\n## 다른 영역(서비스) 영향\\n- 병합하면 Argo CD가 배포함(등록된 앱만)\\n\\n## 확인 방법\\n- Jenkins 빌드의 검사와 취약점 게이트 통과\\n- 이 브랜치는 Jenkins가 덮어씀. 직접 커밋하지 않음"
out=$(mktemp)
trap 'rm -f "$out"' EXIT
code=$(curl -sS -o "$out" -w '%{http_code}' -X POST "$api/pulls" \
  -K <(printf 'header = "Authorization: Bearer %s"\n' "$GH_TOKEN") \
  -H 'Accept: application/vnd.github+json' \
  -d "{\"title\":\"chore : [$app] 이미지 변경\",\"head\":\"$branch\",\"base\":\"main\",\"body\":\"$body\"}")

if [ "$code" = 201 ]; then
  echo "PR을 올렸다: $(grep -oE "https://github.com/$repo/pull/[0-9]+" "$out" | head -1)"
elif [ "$code" = 422 ] && grep -q 'already exists' "$out"; then
  echo "열려 있는 PR을 새 다이제스트로 바꿨다(브랜치 $branch)"
else
  echo "PR을 올리지 못했다(HTTP $code)"; cat "$out"; exit 1
fi
