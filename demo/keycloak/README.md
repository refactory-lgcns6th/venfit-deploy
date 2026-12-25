# 시연 Keycloak realm `venfit-demo`

회사 SSO 역할을 하는 시연 Keycloak(26.8.2)의 설정이다. 시연 EC2와 노트북(`local/keycloak.compose.yaml`)이 같은 파일을 가져온다.
**비밀 값은 없다.** 클라이언트 비밀 값은 `${...}` 자리로 두고 Keycloak이 가져올 때 환경 변수로 채운다([문서](https://www.keycloak.org/server/importExport)).

| 항목 | 값 |
|---|---|
| 발급자(시연) | `https://keycloak.demo.internal:8443/realms/venfit-demo` (`KC_HOSTNAME=keycloak.demo.internal`, HTTPS 8443) |
| 공개 회원가입 | 끔 |
| 액세스 토큰 | 5분 |

## 클라이언트

| 클라이언트 | 쓰는 곳 | 설정 |
|---|---|---|
| `venfit-backend` | 사람 로그인, 토큰 교환 | 인가 코드 + PKCE(S256), 표준 토큰 교환 켬, 비밀번호 직접 로그인 끔, Full scope allowed 끔(아래 역할 4개만 연결) |
| `erp-vdf`, `erp-dodam` | ERP(토큰을 받아 확인만 함) | 로그인 흐름 모두 끔. **클라이언트 역할을 만들지 않는다**(만들면 로그인 토큰의 `aud`에 이 이름이 들어갈 수 있다) |
| `svc-erp-vdf-read`, `svc-erp-dodam-read` | 사람 없이 도는 조회 작업 | client credentials만, 역할 없음. `empNo`는 `VENFIT_COMM`, `E0900`. 기본 scope는 `erp-vdf-aud`(또는 `erp-dodam-aud`) 하나 |
| `account`, `account-console` | 내 정보 화면 | Keycloak 기본 클라이언트. 직접 정한 scope가 있으면 기본 scope가 붙지 않아 여기 적는다 |

## scope와 역할

| scope | 뜻 | 누가 |
|---|---|---|
| `erp-vdf-aud`, `erp-dodam-aud` | 토큰의 `aud`를 `erp-vdf`, `erp-dodam`으로 한다(액세스 토큰만) | `venfit-backend`가 요청할 때만(Optional) |
| `erp.write` | 등록·견적요청·메일 생성 | `venfit-backend`가 요청할 때만. **`REQUESTER`·`BUYER` 역할만** 받는다 |

- 역할(realm role): `REQUESTER`(구매 요청자), `BUYER`(구매 담당자), `ADMIN`(관리자), `OPERATOR`(운영 담당자). 뒤의 두 이름은 백엔드와 맞춰야 한다.
- 로그인 토큰의 `aud`에는 ERP 이름이 없다. ERP에는 교환한 토큰만 보낸다.
- 조회는 `aud`만 보고, 등록·견적요청·메일 생성은 `aud`와 `erp.write`를 함께 본다. `erp.read`는 없다.
- 관리자·운영 담당자가 `erp.write`를 요청하면 토큰은 나오지만 `scope`에 `erp.write`가 빠진다. **ERP와 백엔드는 요청한 값이 아니라 토큰에 든 `scope`를 본다.**
- `empNo`는 액세스 토큰에 들어간다.
- `empNo`는 본인과 관리자가 볼 수 있고 관리자만 고친다. realm에 정하지 않은 속성은 받지 않는다.

토큰 교환 요청(백엔드 → Keycloak):

```
POST /realms/venfit-demo/protocol/openid-connect/token
grant_type=urn:ietf:params:oauth:grant-type:token-exchange
subject_token=<사용자 액세스 토큰>  subject_token_type=urn:ietf:params:oauth:token-type:access_token
scope=erp-vdf-aud erp.write        (조회면 erp-vdf-aud만)
client_id=venfit-backend  client_secret=...
```

## 시연 사용자

| 사용자 | ERP | 역할 | `empNo` |
|---|---|---|---|
| `requester` | 도담 | 구매 요청자 `REQUESTER` | `E1001` |
| `buyer` | 도담 | 구매 담당자 `BUYER` | `E2001` |
| `venfit-admin` | 도담 | 관리자 `ADMIN` | `E0001` |
| `vdf-requester` | VDF | 구매 요청자 `REQUESTER` | `M20101` |
| `vdf-buyer` | VDF | 구매 담당자 `BUYER` | `P20101` |

사번은 두 ERP의 시연 데이터(venfit-mock-erp `mock_companies/`의 `dodam/master/seed.sql`, `vdf/master/seed.sql`)에 있는 값이다. 한 ERP의 사번은 다른 ERP에 없으므로 시험할 ERP에 맞는 사용자로 로그인한다. 비밀번호는 파일에 없다. 띄운 뒤 정한다(시연 EC2에서는 `sudo`를 붙이고 compose 파일은 `/opt/venfit-demo/keycloak/compose.yaml`):

```
docker compose --env-file local/.env -f local/keycloak.compose.yaml exec keycloak bash
K=/opt/keycloak/bin/kcadm.sh
$K config credentials --server http://localhost:8080 --realm master --user admin   # 비밀번호를 물어본다
$K set-password -r venfit-demo --username requester --new-password '<정한 비밀번호>'
```

## 바꿀 때

- realm은 **처음 뜰 때만** 가져온다. 이미 있으면 건너뛴다. 파일을 바꾸면 컨테이너를 지우고 다시 띄운다(사용자 비밀번호도 다시 정한다).
- 시연 EC2는 venfit-infra-customer `demo_realm_git_ref`에 적힌 커밋의 파일을 받는다. 파일을 바꾸면 그 값도 바꾼다.
- 자동 검사(`scripts/check_realm.py`)가 비밀 값이 들어갔는지와 위 설정이 그대로인지 본다.
- 동작 시험: `tests/token_test.py`(로그인, 토큰 교환, `erp.write` 제한, `empNo` 수정 거부, 자동 업무 계정). 시험 사용자의 비밀번호를 무작위로 바꾸므로 시험용으로 띄운 곳에서만 돌린다.
