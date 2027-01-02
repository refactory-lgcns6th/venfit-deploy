# 백엔드

아직 배포되지 않는다(Argo CD Application 없음). 로그인 쪽 설정만 먼저 정했다(작업 지시 v11). 이미지가 나오면 `kustomization.yaml`의 다이제스트를 넣고 `argocd/apps/backend.yaml`을 더한다.

## 로그인: Keycloak에 직접 연결

백엔드만 `https://keycloak.demo.internal:8443` 하나로 나간다(네트워크 정책 `backend-to-keycloak`). ERP와 메일은 지금처럼 ERP 어댑터만 지난다.

| 환경 변수 | 값 |
|---|---|
| `OIDC_ISSUER` | `https://keycloak.demo.internal:8443/realms/venfit-demo` |
| `OIDC_CLIENT_ID` | `venfit-backend` |
| `OIDC_CLIENT_SECRET`, `SVC_ERP_VDF_READ_CLIENT_SECRET`, `SVC_ERP_DODAM_READ_CLIENT_SECRET` | ExternalSecret `backend-oidc` ← `venfit-customer-a/backend-oidc` |
| `PUBLIC_BASE_URL` | `https://localhost:8000`. 브라우저가 보는 벤핏 주소다. 팀원은 포트 포워딩으로 들어온다. sso realm에 등록된 주소여야 하고, 다르면 로그인 뒤 돌아오지 못한다 |
| `SESSION_ENCRYPTION_KEY` | ExternalSecret `backend-session` ← `venfit-customer-a/backend-session`의 `session_encryption_key`. 로그인 토큰을 암호화하는 키. 바꾸면 모두 다시 로그인한다 |
| `TENANT_ID` | `00000000-0000-4000-8000-0000000000c1`. 고객사 번호(UUID). venfit-backend 시험 데이터와 같은 값이다. 모든 업무 데이터에 붙으므로 데이터가 생긴 뒤에는 바꾸지 않는다 |
| `JAVA_TOOL_OPTIONS` | 사설 CA를 더한 트러스트스토어. 앱 코드는 바꾸지 않아도 된다 |

- 이름 `keycloak.demo.internal`은 CoreDNS가 풀어 준다. EKS 애드온 설정값이라 venfit-infra-customer `eks.tf`(`coredns_corefile`)에 있다. 여기서 `coredns` ConfigMap을 고치면 애드온 업데이트 때 기본값으로 돌아가므로 고치지 않는다.
- 로그인·토큰 교환 규칙(scope, 역할)은 [sso README](https://github.com/refactory-lgcns6th/sso)에 있다.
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

## 업무 표 SQL 넣기

업무 표 SQL은 공개하지 않아 레포와 이미지에 없다. 배포하는 사람이 따로 받은 DB 설계 폴더로 Secret `backend-db-sql`을 만들고, 백엔드가 뜰 때 Flyway가 적용한다. **Secret이 없으면 파드가 `ContainerCreating`에서 기다린다.** 백엔드를 켜기 전에 한 번 한다.

```
python scripts/db_sql.py --context <클러스터> <DB 설계 폴더>            # 무엇이 들어갈지 보기
python scripts/db_sql.py --context <클러스터> <DB 설계 폴더> --apply    # 넣기
```

- `<클러스터>`는 `kubectl config get-contexts`에 나오는 이름이다.
- **DB 설계는 v6.0을 쓴다.** 판은 각 파일의 첫 줄에 있고, 다르면 스크립트가 멈춘다.
- **옛 판(v5.6, v5.7)을 적용한 DB에는 이어서 넣을 수 없다.** v6.0은 새로 만드는 DB용이라 기존 표를 고치지 않는다. 옛 데이터를 지우고 새 DB에 넣는다.
- `02_*.sql`, `03_*.sql`, `04_*.sql`은 꼭 있어야 한다. 초기 데이터처럼 더할 것은 `05_*.sql`부터 번호를 이어 넣는다.
- `migrations/`의 증분(`V<날짜와 번호 12자리>__*.sql`)도 파일 이름 그대로 함께 넣는다. `migrations` 폴더가 없거나 이름이 어긋난 SQL이 있으면 멈춘다. 중앙 DB용 파일(`01_`, `V4__` 등)은 넣지 않고 `쓰지 않음`으로 알린다.
- **넣은 파일은 고치거나 빼지 않는다.** Flyway가 다르다고 보고 백엔드를 띄우지 않는다. 고칠 내용은 새 번호 파일로 더한다. 스크립트도 바뀐 파일이 있으면 멈춘다.
- 백엔드가 떠 있을 때 파일을 더했으면 다시 띄워야 적용된다: `kubectl argo rollouts restart backend -n venfit-app`
- 백엔드가 적용하기 전에 잘못 넣은 것을 알았으면 `kubectl --context <클러스터> -n venfit-app delete secret backend-db-sql`로 지우고 다시 넣는다. 적용한 뒤에는 지우지 않는다.
- 번호 파일(`02_`~)의 Flyway 번호는 `V20261229…`, 증분은 파일 이름의 번호다. `venfit-backend`에 새로 더하는 파일은 `V<날짜와 번호 12자리>__…`로 더 큰 번호를 쓰고, `migrations/`의 증분과 번호가 겹치지 않게 한다. 겹치면 백엔드가 뜨지 않는다. `V2__…`처럼 작은 번호는 새 DB에서 업무 표보다 먼저 적용돼 실패할 수 있다.
- 이미 적용한 번호보다 작은 번호의 파일이 나중에 와도 적용한다(`SPRING_FLYWAY_OUT_OF_ORDER`). 예: 증분 `V202612300001`이 적용된 뒤 `06_*.sql`(`V202612290005`)을 더할 때. 새 DB에서는 번호 순서로 돌므로, 더하는 번호 파일은 증분이나 백엔드가 더한 표·열에 기대지 않게 쓴다.
- 동기화(`apps/mirror`)는 `app_config`의 `tenant` 설정이 있어야 돈다. 값은 위의 `TENANT_ID`와 같아야 한다.

## 업체 검색과 규격 그래프 (Elasticsearch, Neo4j)

후보 업체 조회(T-07)는 Elasticsearch에서, 규격 그래프 조회(T-25)는 Neo4j에서 읽는다.

| 환경 변수 | 값 |
|---|---|
| `ELASTICSEARCH_URL` | `https://venfit-logs-es-http.observability.svc:9200`. 운영 로그와 같은 클러스터다 |
| `ELASTICSEARCH_USERNAME`, `ELASTICSEARCH_PASSWORD` | Secret `backend-es`. 상품 색인 `venfit-listing-item`을 읽기만 하는 계정 `venfit-backend` |
| `NEO4J_URI` | `bolt://neo4j.venfit-app.svc:7687`. `neo4j://`는 쓰지 않는다([`apps/neo4j/`](../neo4j/)) |
| `NEO4J_USER`, `NEO4J_PASSWORD` | Secret `neo4j-auth` ← `venfit-customer-a/neo4j-auth` |

- **Elasticsearch 계정은 사람이 넣지 않는다.** 비밀번호는 `observability/elastic/backend-user.yaml`이 클러스터 안에서 한 번 만들고, `setup-job.yaml`이 Elasticsearch에 넣는다. 백엔드는 그 계정과 인증서를 SecretStore `elastic`으로 가져온다. 관리자 비밀번호는 가져올 수 없다.
- **Secret `backend-es`나 `neo4j-auth`가 없으면 파드가 뜨지 않고 기다린다.** `argocd/apps/elastic.yaml`이 먼저 떠야 한다.
- 색인은 동기화 작업이 만든다. 만들기 전에는 T-07만 503으로 답한다. 색인 이름은 `venfit-backend`의 `ItemSearch.INDEX`와 같아야 하고, 바꾸면 `setup-job.yaml`의 역할도 함께 고친다. 별칭을 쓰면 별칭 이름으로 권한을 준다.
- **`setup-job.yaml`만 고친 PR은 병합해도 저절로 적용되지 않는다.** 이 작업은 동기화 뒤에 도는 hook이라 Argo CD가 바뀐 것으로 보지 않는다. 병합한 뒤 Argo CD에서 `elastic` 앱 전체를 손으로 한 번 동기화한다.
- Neo4j는 라벨 `venfit.io/graph-query: "true"`가 있는 파드만 받는다. 이 라벨을 빼면 T-25가 확인하지 못함(`PENDING`)으로 답한다.
- 인증서는 Elasticsearch를 처음 만들 때 ECK가 만들고 1년 동안 쓴다. Elasticsearch를 지우고 다시 만들면 바뀐다. 이때는 Argo CD에서 `elastic` 앱 전체를 손으로 동기화해 계정을 넣고, Secret `backend-es`가 바뀐 뒤(최대 1시간) 백엔드를 다시 띄운다: `kubectl argo rollouts restart backend -n venfit-app`
- 비밀번호를 바꾸려면 `observability`의 ExternalSecret `es-backend`와 Secret `es-backend`를 둘 다 지운다(Secret만 지우면 다시 생기지 않는다). Argo CD가 둘을 다시 만든 뒤에는 위와 같이 `elastic` 앱 전체를 동기화하고 백엔드를 다시 띄운다.

## 접속 허용 대역 (`ALLOWED_CLIENT_CIDRS`)

업무 API(8080)를 쓸 수 있는 사내망 대역이다. 백엔드가 이 대역 밖의 요청을 403 `NETWORK_NOT_ALLOWED`로 거절한다. 값은 venfit-infra-customer의 `onprem_cidr`(시연 `10.40.0.0/16`)와 같아야 한다.

- **8080의 업무 API에만 적용한다.** 도구 API(8081)는 에이전트 파드가, `/readyz`와 `/healthz`는 쿠버네티스가 VPC 안 주소(`10.30.0.0/16`)로 부른다. 여기까지 막으면 도구 API가 막히고 파드가 준비 상태가 되지 않는다.
- 백엔드에 바로 붙는 상대는 내부 ALB다. 실제 사용자 주소는 ALB가 붙인 `X-Forwarded-For`로 본다. 이 헤더는 `TRUSTED_PROXY_CIDRS`(VPC 대역 `10.30.0.0/16`, venfit-infra-customer의 `vpc_cidr`)에서 온 요청일 때만 믿는다. 비우면 모든 사용자가 ALB 주소로 보여 403이 난다.
- 포트 포워딩으로 접속한 팀원은 시연 EC2 주소(`10.40.0.10`)로 보이므로 허용된다.

## ERP 어댑터를 부를 때

| 환경 변수 | 값 | 뜻 |
|---|---|---|
| `ERP_ADAPTER_URL` | `http://erp-adapter.venfit-erp.svc` | ERP 조회·전송과 메일은 이 주소로만 부른다 |
| `ERP_TYPE` | `VDF` | 연동할 ERP 하나. 어댑터의 `ERP_TYPE`과 항상 함께 바꾼다. 백엔드는 이 값으로 ERP용 토큰의 대상과 조회 전용 계정을 고른다 |
| `ERP_SITE_CODE` | `IC` | 이 설치본이 맡는 사업장 하나. 어댑터의 `ERP_SITE_CODE`와 같은 값. 구매요청에 저장되므로 데이터가 생긴 뒤에는 바꾸지 않는다. 없으면 백엔드가 뜨지 않는다 |
| `MAIL_INTERNAL_DOMAINS` | `vdf.example` | 견적 메일을 보내지 않을 사내 도메인(쉼표로 구분). 도담은 비우면 백엔드가 뜨지 않는다 |
| `MAIL_MAILBOX_ID` | `purchase` | 구매 메일함 이름. `apps/erp-adapter`와 같은 값. 다르면 어댑터가 404를 준다 |
| `RFQ_DEFAULT_REPLY_DAYS` | `7` | 업체를 고를 때 넣는 기본 회신 기한(일) |
| `VENFIT_MAIL_POLL_ENABLED` | `true` | 공급사 회신 수집. 백엔드 기본값은 꺼짐이고, 꺼져 있으면 회신이 들어오지 않는다. 평일 09~18시(한국 시각)에 5분마다 돈다. 파드가 2개여도 같은 메일을 두 번 저장하지 않는다 |
| `VENFIT_HANDOFF_POLL_ENABLED` | `true` | ERP 접수 결과 자동 확인. 백엔드 기본값은 꺼짐이다. 견적 전송 중 응답이 끊겨 접수를 확인하지 못한 건을 1분마다 조회 전용 계정으로 다시 묻는다. 조회만 하고 다시 보내지 않는다. 꺼져 있으면 담당자가 직접 다시 확인해야 풀린다 |
| `VENFIT_PURCHASE_DELETIONCHECKENABLED` | `true` | ERP에서 삭제된 구매요청과 품목행을 찾아 벤핏 업무를 끝낸다. 백엔드 기본값은 꺼짐이다. 평일 09~17시(한국 시각) 정각마다 조회 전용 계정으로 확인한다. 주기는 `VENFIT_PURCHASE_DELETIONCHECKCRON`으로 바꾼다 |

이름은 venfit-backend `application.properties` 기준이다. `VENFIT_`으로 시작하는 값은 그 파일에 없고 코드(`ReplyPolling`, `TransferReconciler`, `PrDeletions`)가 `venfit.mail.poll-enabled`, `venfit.handoff.poll-enabled`, `venfit.purchase.deletion-check-enabled`로 읽는다. ERP를 바꾸는 방법은 [`apps/erp-adapter/README.md`](../erp-adapter/README.md)에 있다.

## 도구 API (에이전트 전용, 8081)

업무 API(8080)와 **포트를 나눠** 띄운다. 8081에는 에이전트 파드만 들어온다(네트워크 정책 `backend-tools-from-agent`). 업무 API를 8081에, 도구 API를 8080에 함께 열지 않는다. 같은 포트면 정책으로 나눌 수 없다. 부른 쪽을 확인하는 방법은 [`apps/agent/README.md`](../agent/README.md)에 있다.

## 에이전트를 부를 때

`AGENT_API_URL`(`http://agent.venfit-agent.svc`)로 부르고 `AGENT_API_TOKEN_FILE`의 토큰을 `Authorization: Bearer`로 붙인다. 토큰은 10분마다 바뀌므로 **부를 때마다 파일을 다시 읽는다.** 사용자 토큰은 넘기지 않는다. 에이전트가 확인하는 방법은 [`apps/agent/README.md`](../agent/README.md)에 있다.

등록된 작업(추천, 메일 초안, 견적 비교 등)을 에이전트에 넘기는 스위치는 `AGENT_RUNS_ENABLED`이고 기본값은 `false`다. **에이전트가 작업 실행 API(R-02)를 받기 전에는 켜지 않는다.** 먼저 켜면 404를 받아 작업이 모두 실패로 끝난다.

넘길 작업은 `AGENT_RUN_TASKS`에 적는다. 지금은 `QUOTE_COMPARE`(견적 비교), `VENDOR_RECOMMEND`(업체 추천), `NEGO_TARGET`(협상 목표)를 넣었다. 목록에 없는 작업은 `PENDING`으로 기다리다가 이름을 넣으면 넘어간다. **에이전트가 새 작업을 처리하고, 그 작업이 부르는 도구가 백엔드에 모두 있으면 여기에 이름을 더한다.** 비우면 모든 작업을 넘기고, 모르는 이름이 있으면 백엔드가 뜨지 않는다.

메일 초안 작업 `RFQ_DRAFT`, `REINQUIRY_DRAFT`, `NEGOTIATION_DRAFT`는 에이전트에 있지만 아직 넣지 않았다. 이 작업들이 부르는 조회 도구(T-35~T-37)가 백엔드에 없어 넘기면 실패로 끝난다. 도구가 들어가면 세 이름을 더한다.

`PHOENIX_TRACE_URL`은 Phoenix에서 실행 하나를 여는 주소의 앞부분이다. 백엔드가 뒤에 추적 번호를 붙여 업무 실행 상세(U-111)에 준다. Phoenix 화면은 포트 포워딩으로만 열리므로 링크를 누르기 전에 [`apps/phoenix/README.md`](../phoenix/README.md)의 `port-forward`를 켜고 로그인한다. 에이전트가 같은 번호로 추적을 보내기 전에는 링크를 열어도 기록이 없다.

자동 독촉(`VENFIT_MAIL_REMINDER_ENABLED`)도 기본이 꺼짐이고, **`AGENT_RUNS_ENABLED`와 함께 켜고 `AGENT_RUN_TASKS`에 `REMINDER_DRAFT`를 더한다.** 독촉 글은 에이전트가 쓰므로 먼저 켜면 빈 초안과 기다리는 작업만 쌓인다. 켜도 메일은 담당자가 승인해야 나간다.

## PDF 변환 서버를 부를 때

`PDF_CONVERTER_URL`(`http://pdf-converter.venfit-agent.svc`)에 `/convert`를 붙여 부르고 `PDF_CONVERTER_TOKEN_FILE`의 토큰을 붙인다. 에이전트용 토큰과 다르다. 견적 추출 스위치 `QUOTE_EXTRACT_ENABLED`는 기본값이 `false`이고, **변환 서버가 배포되고 백엔드에 변환 호출(R-05)이 들어가기 전에는 켜지 않는다.** 먼저 켜면 백엔드가 뜨지 않는다. 순서는 [`apps/pdf-converter/README.md`](../pdf-converter/README.md)에 있다.

## 웹 탐색 서비스를 부를 때

공개 웹 페이지는 백엔드가 직접 읽지 않고 `CRAWLER_URL`(`http://crawler.venfit-crawl.svc`)로 부른다. 웹 탐색 서비스가 배포되기 전에는 웹 페이지 읽기(T-12)만 503으로 답한다. 통신과 켜는 순서는 [`apps/crawler/README.md`](../crawler/README.md)에 있다.

## AWS 자원 (S3, SQS)

| 환경 변수 | 값 | 없으면 |
|---|---|---|
| `DOCUMENTS_BUCKET` | `venfit-customer-a-documents-<계정 ID>`. 메일 원문과 첨부 | 파드 폴더에 저장하고 시작 로그에 경고만 남긴다. 파드가 바뀌면 사라진다 |
| `PR_EVENTS_QUEUE_URL` | `pr-events` 큐의 주소. 구매요청 등록 이벤트 | 등록은 되지만 추천 작업이 생기지 않는다 |

- **켜기 전에** `rollout.yaml`의 `ACCOUNT_ID`를 바꾼다. 값은 venfit-infra-customer의 `terraform output documents_bucket`, `terraform output pr_events_queue_url`과 같아야 한다.
- 권한은 서비스 계정 `backend`의 IAM 역할(IRSA)에 있다. 액세스 키를 넣지 않는다.

## 임베딩 (Bedrock Titan V2)

품목 표현을 검색할 때 백엔드가 검색어를 임베딩한다. 백엔드 역할은 임베딩 모델만 부를 수 있고 LLM은 부를 수 없다(venfit-infra-customer `irsa.tf`).

- 모델: 환경 변수 `TERM_EMBEDDING_MODEL_ID`(`amazon.titan-embed-text-v2:0`)를 `modelId`로 쓴다. venfit-infra-customer의 `bedrock_embedding_model_id`와 같은 값이다.
- `InvokeModel`만 쓴다. `Converse`와 스트리밍은 안 된다.
- 요청의 `"dimensions"`에 `TERM_EMBEDDING_DIMENSION`(`1024`)을 꼭 적는다.
- 중앙이 만든 정의 임베딩과 모델이나 차원이 다르면 검색하지 않고 `422 EMBEDDING_MODEL_MISMATCH`로 답한다.
- 두 변수는 동기화 작업([`apps/graph-sync/`](../graph-sync/))과 이름과 값이 같다. 바꿀 때는 함께 바꾼다. 백엔드 코드는 아직 이 변수를 읽지 않는다(2026-12-26 기준).
