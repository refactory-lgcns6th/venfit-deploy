# 백엔드

아직 배포되지 않는다(Argo CD Application 없음). 로그인 쪽 설정만 먼저 정했다(작업 지시 v11). 이미지가 나오면 `kustomization.yaml`의 다이제스트를 넣고 `argocd/apps/backend.yaml`을 더한다.

## 로그인: Keycloak에 직접 연결

백엔드만 `https://keycloak.demo.internal:8443` 하나로 나간다(네트워크 정책 `backend-to-keycloak`). ERP와 메일은 지금처럼 ERP 어댑터만 지난다.

| 환경 변수 | 값 |
|---|---|
| `OIDC_ISSUER` | `https://keycloak.demo.internal:8443/realms/venfit-demo` |
| `OIDC_CLIENT_ID` | `venfit-backend` |
| `OIDC_CLIENT_SECRET`, `SVC_ERP_VDF_READ_CLIENT_SECRET`, `SVC_ERP_DODAM_READ_CLIENT_SECRET` | ExternalSecret `backend-oidc` ← `venfit-customer-a/backend-oidc` |
| `JAVA_TOOL_OPTIONS` | 사설 CA를 더한 트러스트스토어. 앱 코드는 바꾸지 않아도 된다 |

- 이름 `keycloak.demo.internal`은 CoreDNS가 풀어 준다. EKS 애드온 설정값이라 venfit-infra-customer `eks.tf`(`coredns_corefile`)에 있다. 여기서 `coredns` ConfigMap을 고치면 애드온 업데이트 때 기본값으로 돌아가므로 고치지 않는다.
- 로그인·토큰 교환 규칙(scope, 역할)은 realm 설명 `demo/keycloak/README.md`에 있다.
- 로그인 시작·콜백·로그아웃 경로와 콜백 주소는 [`apps/frontend/README.md`](../frontend/README.md) "로그인 주소"에 맞춘다. ALB는 `/api`만 백엔드로 보낸다.

## 사설 CA 넣기

`venfit-demo-ca.crt`는 지금 자리값이다. 이대로 배포하면 초기화 컨테이너 `truststore`가 실패한다.

1. venfit-infra-customer에서 `make precheck-demo-tls ENV=edu`를 돌린다.
2. 나온 `precheck-results/edu/venfit-demo-ca.crt`(**공개 인증서**)로 이 폴더의 `venfit-demo-ca.crt`를 바꿔 PR로 올린다. 개인 키는 커밋하지 않는다.
3. 이미 떠 있는 파드에는 자동으로 들어가지 않는다: `kubectl argo rollouts restart backend -n venfit-app`

실제 고객사 IdP가 공인 인증서를 쓰면 초기화 컨테이너, ConfigMap, `JAVA_TOOL_OPTIONS`를 뺀다.

## DB 접속

`SPRING_DATASOURCE_URL`, `SPRING_DATASOURCE_USERNAME`, `SPRING_DATASOURCE_PASSWORD`를 ExternalSecret `backend-db`가 만든다. 주소는 Aurora writer이고 TLS로 붙는다.

- **켜기 전에** `external-secret.yaml`의 `rds!cluster-TODO`를 venfit-infra-customer `terraform output db_master_secret_arn`의 이름으로 바꾼다. ARN 끝에 붙는 `-`와 여섯 글자는 뺀다. [`apps/mirror/`](../mirror/)와 같은 값이다.
- 지금은 DB 관리자 계정을 쓴다. 백엔드 전용 계정을 만들지는 팀 결정 전이다. Flyway가 `vector` 확장을 만들므로 전용 계정에도 그 권한이 필요하다.
- **관리자 비밀번호는 RDS가 7일마다 자동으로 바꾼다.** 떠 있는 파드는 옛 값을 계속 쓰므로 새 DB 연결이 실패하고 `/readyz`가 내려갈 수 있다. Secret이 새 값으로 바뀐 뒤(최대 1시간) 다시 띄운다: `kubectl argo rollouts restart backend -n venfit-app`

## 접속 허용 대역 (`ALLOWED_CLIENT_CIDRS`)

업무 API(8080)를 쓸 수 있는 사내망 대역이다. 백엔드가 이 대역 밖의 요청을 403 `NETWORK_NOT_ALLOWED`로 거절한다. 값은 venfit-infra-customer의 `onprem_cidr`(시연 `10.40.0.0/16`)와 같아야 한다.

- **8080의 업무 API에만 적용한다.** 도구 API(8081)는 에이전트 파드가, `/readyz`와 `/healthz`는 쿠버네티스가 VPC 안 주소(`10.30.0.0/16`)로 부른다. 여기까지 막으면 도구 API가 막히고 파드가 준비 상태가 되지 않는다.
- 백엔드에 바로 붙는 상대는 내부 ALB다. 실제 사용자 주소는 ALB가 붙인 `X-Forwarded-For`로 본다. 이 헤더는 VPC 대역(`10.30.0.0/16`)에서 온 요청일 때만 믿는다.
- 포트 포워딩으로 접속한 팀원은 시연 EC2 주소(`10.40.0.10`)로 보이므로 허용된다.

## ERP 어댑터를 부를 때

| 환경 변수 | 값 | 뜻 |
|---|---|---|
| `ERP_ADAPTER_URL` | `http://erp-adapter.venfit-erp.svc` | ERP 조회·전송과 메일은 이 주소로만 부른다 |
| `ERP_TYPE` | `VDF` | 연동할 ERP 하나. 어댑터의 `ERP_TYPE`과 항상 함께 바꾼다 |
| `MAIL_INTERNAL_DOMAINS` | `vdf.example` | 견적 메일을 보내지 않을 사내 도메인(쉼표로 구분). 도담은 비우면 백엔드가 뜨지 않는다 |
| `RFQ_DEFAULT_REPLY_DAYS` | `7` | 업체를 고를 때 넣는 기본 회신 기한(일) |

이름은 venfit-backend PR #15(아직 병합 전) 기준이다. ERP를 바꾸는 방법은 [`apps/erp-adapter/README.md`](../erp-adapter/README.md)에 있다.

## 도구 API (에이전트 전용, 8081)

업무 API(8080)와 **포트를 나눠** 띄운다. 8081에는 에이전트 파드만 들어온다(네트워크 정책 `backend-tools-from-agent`). 업무 API를 8081에, 도구 API를 8080에 함께 열지 않는다. 같은 포트면 정책으로 나눌 수 없다. 부른 쪽을 확인하는 방법은 [`apps/agent/README.md`](../agent/README.md)에 있다.

## 에이전트를 부를 때

`AGENT_API_URL`(`http://agent.venfit-agent.svc`)로 부르고 `AGENT_API_TOKEN_FILE`의 토큰을 `Authorization: Bearer`로 붙인다. 토큰은 10분마다 바뀌므로 **부를 때마다 파일을 다시 읽는다.** 사용자 토큰은 넘기지 않는다. 에이전트가 확인하는 방법은 [`apps/agent/README.md`](../agent/README.md)에 있다.

## 임베딩 (Bedrock Titan V2)

품목 표현을 검색할 때 백엔드가 검색어를 임베딩한다. 백엔드 역할은 임베딩 모델만 부를 수 있고 LLM은 부를 수 없다(venfit-infra-customer `irsa.tf`).

- 모델: `terraform output bedrock_embedding_model` 값을 `modelId`로 쓴다.
- `InvokeModel`만 쓴다. `Converse`와 스트리밍은 안 된다.
- 요청에 `"dimensions": 1024`를 꼭 적는다.
- 중앙이 만든 정의 임베딩과 모델이나 차원이 다르면 검색하지 않고 `422 EMBEDDING_MODEL_MISMATCH`로 답한다.
- **확인 필요**: 모델과 차원을 넣을 환경 변수 이름. 백엔드와 정한 뒤 `rollout.yaml`에 더한다.
