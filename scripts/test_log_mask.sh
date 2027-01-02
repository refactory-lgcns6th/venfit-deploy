#!/usr/bin/env bash
# argocd/apps/fluent-bit.yaml의 mask.lua를 실제 Fluent Bit으로 돌려 토큰과 비밀 값이 가려지는지 본다(Docker 필요, 1분 안쪽).
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE="fluent/fluent-bit:5.2.1"
DIR=$(mktemp -d)
trap 'rm -rf "$DIR"' EXIT
# YAML 블록에서 스크립트만 꺼낸다(들여쓰기 12칸)
awk '/^          mask.lua: \|/{on=1;next} on&&/^ {0,11}[^ ]/{exit} on{sub(/^ {12}/,"");print}' argocd/apps/fluent-bit.yaml > "$DIR/mask.lua"
[ -s "$DIR/mask.lua" ] || { echo "FAIL mask.lua를 찾지 못했다"; exit 1; }
# LEAK이 들어간 값은 모두 사라져야 하고 KEEP은 모두 남아야 한다
cat > "$DIR/in.log" <<'EOF'
{"log":"GET /tools Authorization: Bearer LEAK01.aa-bb_cc KEEP-NOT-REQUIRED"}
{"log":"{\"headers\":{\"Authorization\":\"Bearer LEAK02.x.y\",\"X-Run-Id\":\"KEEP1\"}}"}
{"log":"headers=[authorization:\"Bearer LEAK03\", cookie:\"SESSION=LEAK04; other=LEAK05\", x-run-id:\"KEEP2\"]"}
{"log":"Cookie: SESSION=LEAK06; a=LEAK07"}
{"log":"grant_type=x&client_secret=LEAK08&subject_token=LEAK09&scope=KEEP3"}
{"log":"{\"access_token\":\"LEAK10.b.c\",\"expires_in\":300,\"refresh_token\":\"LEAK11\",\"scope\":\"KEEP4\"}"}
{"Authorization":"Bearer LEAK12","access_token":"LEAK13","msg":"KEEP5"}
{"http":{"request":{"headers":{"authorization":["Bearer LEAK14"],"Set-Cookie":"s=LEAK15"}}},"client_secret":"LEAK16","msg":"KEEP6"}
{"log":"accessToken=LEAK17, refreshToken: LEAK18 user=KEEP7"}
{"log":"Authorization: Basic LEAK19=="}
{"log":"ACCESS_TOKEN=LEAK20 CLIENT_SECRET=LEAK21 Access_Token: LEAK22 KEEP9"}
{"log":"login password=LEAK23 DB_PASSWORD: LEAK24 passwd=LEAK25 KEEP10"}
{"log":"{\"password\":\"LEAK26,LEAK27&LEAK28\",\"user\":\"KEEP11\"}"}
{"password":"LEAK29","new_password":"LEAK30","Passwd":"LEAK31","msg":"KEEP12"}
{"log":"ACCESS_TOKEN=Bearer LEAK32.a.b password: Bearer LEAK33 KEEP14 Bearer access_token: LEAK34"}
{"log":"{\"password\":\"LEAK35'LEAK36\\\"LEAK37\\\\LEAK38\\u0026LEAK39\",\"user\":\"KEEP15\"}"}
{"log":"DB_PASSWORD='LEAK40\"LEAK41' KEEP16"}
{"log":"body={\\\"password\\\":\\\"LEAK42\\\\\\\"LEAK43\\\",\\\"user\\\":\\\"KEEP17\\\"}"}
{"log":"{\"password\":\"\",\"user\":\"KEEP18\",\"access_token\":\"LEAK44\\\\\",\"id\":\"KEEP19\"}"}
{"log":"KEEP20 password=\"LEAK45 LEAK46"}
{"log":"{Access-Token=[Bearer LEAK47.a.b], X-Run-Id=[KEEP21]} ID_TOKEN=<Bearer LEAK48>"}
{"log":"client_secret=\\LEAK49 access_token=Bearer client_secret: LEAK50 KEEP22"}
{"log":"Bearer access_token=\"LEAK51\" x Bearer client_secret=[LEAK52] password: Bearer Bearer LEAK53 KEEP23"}
{"log":"KEEP13 password reset requested"}
{"log":"KEEP8 order token_count=12 total 300 cookies accepted"}
EOF
cat > "$DIR/t.conf" <<'EOF'
[SERVICE]
    Flush 1
    Log_Level error
    Parsers_File /fluent-bit/etc/parsers.conf
[INPUT]
    Name tail
    Path /t/in.log
    Read_from_Head On
    Exit_On_Eof On
    Parser json
    Tag kube.t
[FILTER]
    Name lua
    Match kube.*
    script /t/mask.lua
    call mask_secrets
[OUTPUT]
    Name stdout
    Match *
    Format json_lines
EOF
MNT=$DIR; command -v cygpath >/dev/null && MNT=$(cygpath -m "$DIR")
OUT=$(MSYS_NO_PATHCONV=1 docker run --rm -v "$MNT:/t:ro" "$IMAGE" /fluent-bit/bin/fluent-bit -c /t/t.conf)
rc=0
[ "$(grep -c '"date"' <<< "$OUT")" = 25 ] || { echo "FAIL 로그 줄 수가 다르다"; rc=1; }
if grep -o 'LEAK[0-9]*' <<< "$OUT"; then echo "FAIL 위 값이 남았다"; rc=1; fi
for i in $(seq 23); do grep -qw "KEEP$i" <<< "$OUT" || { echo "FAIL KEEP$i가 사라졌다"; rc=1; }; done
grep -q 'token_count=12 total 300 cookies accepted' <<< "$OUT" && grep -q 'password reset requested' <<< "$OUT" || { echo "FAIL 보통 문장이 바뀌었다"; rc=1; }
[ "$rc" = 0 ] && echo "PASS 로그 가리기" || printf '%s\n' "$OUT"
exit "$rc"
