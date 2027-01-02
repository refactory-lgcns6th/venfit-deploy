# 노트북에서 실행하기

레포 맨 위 폴더에서 실행한다.

| 하려는 일 | 볼 곳 |
|---|---|
| 전체를 띄워 서비스 사이의 연결을 시험한다 | [전체 한 번에 띄우기](#전체-한-번에-띄우기) |
| 그래프만 쓴다 | [Neo4j만](#neo4j만) |
| 로그인만 쓴다 | [로그인(Keycloak)만](#로그인keycloak만) |

## 전체 한 번에 띄우기

Docker와 Python 3.9 이상이 필요하다. Docker에는 메모리를 6GB 이상 준다(백엔드까지 띄우면 4GB쯤 쓴다).

```
python local/stack.py up       # 비밀 값 채우기 → 빌드 → 띄우기 → 연결 확인. 처음에는 6분쯤 걸린다
python local/stack.py check    # 연결만 다시 확인
python local/stack.py recommend  # 구매요청 등록부터 업체 추천까지 한 번 돌리기("추천 연결 시험")
python local/stack.py down     # 끄기. 데이터까지 지우려면 down -v
```

`local/.env`가 없으면 만들고, 비어 있는 비밀 값을 무작위로 채운다. 이미 있는 값은 바꾸지 않는다.

| 서비스 | 주소 | 클라우드에서는 |
|---|---|---|
| PostgreSQL(`venfit`, `venfit_test`) | `127.0.0.1:15432` | Aurora |
| Neo4j | http://localhost:7474, `bolt://localhost:7687` | EKS 파드 3개 |
| Keycloak | http://localhost:8180 | 시연 EC2 |
| 메일(Mailpit) | http://localhost:8025, SMTP 1025 | 시연 EC2 |
| 가상 ERP(VDF) | 직원 화면 http://localhost:8100, API 8101 | 시연 EC2 |
| ERP 어댑터 | http://localhost:8090 | EKS 파드 |
| 에이전트 | http://localhost:8000 | EKS 파드 |
| Elasticsearch(`DB_SQL_DIR`이 있을 때) | http://localhost:9200 (계정 없음) | EKS 파드 3개 |
| 구매요청 등록 이벤트 큐(`DB_SQL_DIR`이 있을 때) | 컨테이너끼리만 `http://aws:5000` | SQS |
| 서비스 계정 토큰 | 컨테이너끼리만 `http://cluster-tokens:8000/keys` | 쿠버네티스 |
| 화면과 백엔드(`DB_SQL_DIR`이 있을 때) | http://localhost:8080 (`/api`는 백엔드) | ALB와 EKS 파드 |

- 시연 사용자 `vdf-requester`, `vdf-buyer`의 비밀번호는 `local/.env`의 `DEMO_USER_PASSWORD`다.
- 아래 "Neo4j만", "로그인만", `venfit-backend`의 Compose와 포트가 같다. 함께 띄우지 않는다.

### 다른 브랜치나 고치는 중인 코드로 띄우기

앱은 각 레포의 `main`에서 바로 빌드한다. Keycloak 설정만 `versions.env`의 `SSO_REF` 커밋으로 고정한다. 아래 이름을 `local/.env`에 넣으면 받는 곳이 바뀐다. 로컬 폴더는 절대 경로로 적는다.

| 이름 | 예시 |
|---|---|
| `MOCK_ERP_SRC` | `https://github.com/refactory-lgcns6th/venfit-mock-erp.git#브랜치:mock_companies` |
| `ERP_ADAPTER_SRC` | `C:/work/venfit-backend/erp-adapter` |
| `AGENT_SRC` | `C:/work/venfit-agent` |
| `BACKEND_SRC` | `C:/work/venfit-backend` |
| `FRONTEND_SRC` | `C:/work/venfit-frontend` |
| `SSO_SRC` | `C:/work/sso` |

ERP를 다른 브랜치로 바꾸면 DB 구조가 다를 수 있다. `down -v`로 데이터를 지우고 다시 띄운다.

### 화면과 백엔드까지 띄우기

업무 표 SQL은 공개하지 않아 레포와 백엔드 이미지에 없다. 따로 받은 DB 설계 폴더(v6.0)를 알려 주면 화면과 백엔드도 함께 뜬다. 비워 두면 둘을 빼고 뜬다.

1. `local/.env`의 `DB_SQL_DIR`에 `02_*.sql`, `03_*.sql`, `04_*.sql`과 `migrations/`가 있는 폴더를 절대 경로로 적는다. `local/.env`가 없으면 `python local/stack.py up`을 한 번 돌리면 생긴다.
2. `python local/stack.py up`
3. 브라우저에서 http://localhost:8080 을 열고 `vdf-buyer`로 로그인한다. 벤핏 화면으로 돌아오면 된다.

- 고치는 중인 코드는 `BACKEND_SRC`, `FRONTEND_SRC`로 띄운다. 같은 이미지를 `docker build`로 만드므로 클러스터와 같은 조건(사용자 번호, 읽기 전용 파일, 메모리 제한)에서 돈다.
- 받은 SQL은 `local/.sql/`에 복사된다. 커밋되지 않는다. `05_*.sql`부터의 추가 파일(초기 데이터 등)과 `migrations/`의 증분이 있으면 함께 적용된다.
- SQL을 넣는 규칙은 EKS와 같다([`apps/backend/README.md`](../apps/backend/README.md) "업무 표 SQL 넣기"). 받은 파일이 고쳐졌거나 옛 판(v5.6, v5.7)으로 띄운 적이 있으면 `python local/stack.py down -v`로 데이터를 지우고 다시 띄운다. 지우지 않으면 백엔드가 뜨지 않는다.

#### 백엔드와 에이전트 연결

| 방향 | 토큰 | 클라우드와 다른 점 |
|---|---|---|
| 백엔드 → 에이전트 | `cluster-tokens`가 10분짜리로 만들어 5분마다 바꾼다. 확인하는 방법은 [`apps/agent/README.md`](../apps/agent/README.md) "백엔드가 부를 때"와 같다 | 발급자 주소만 다르다 |
| 에이전트 → 백엔드 도구 API | `local/.env`의 `TOOLS_LOCAL_TOKEN`(`up`이 채운다) | 백엔드가 `TokenReview` 대신 값을 비교한다(백엔드의 `local` 프로필) |

구매요청을 ERP에 등록하면 이벤트가 큐를 거쳐 추천 작업(`venfit.task_run`의 `VENDOR_RECOMMEND`)이 `PENDING`으로 만들어진다. 에이전트에 넘기는 것은 꺼 두었다. 켜는 방법은 아래 "추천 연결 시험"에 있다. `AGENT_RUN_TASKS`를 비우면 견적 비교(`QUOTE_COMPARE`)만 넘긴다. 에이전트가 받지 못하는 작업은 실패로 끝난다.

큐는 메모리에만 있어 컨테이너를 다시 켜면 남은 이벤트가 사라진다.

#### 추천 연결 시험

`python local/stack.py recommend`는 아래를 차례로 하고 결과를 기대한 값과 견준다.

1. 가상 업체 6곳의 자료를 DB, 그래프, 색인에 같은 번호로 넣는다([`recommend_case.py`](recommend_case.py)).
2. `vdf-requester`로 카트리지 히터 구매요청 초안을 만들어 화면과 같은 API로 제출한다. 초안만 DB에 직접 넣는다.
3. ERP에 등록되고 추천 작업이 만들어질 때까지 기다린다.
4. 에이전트가 추천을 끝내면 `vdf-buyer`로 결과를 읽는다.

4번은 `local/.env`에 아래 세 값을 넣고 `up`을 다시 해야 돈다. 비어 있으면 3번까지만 하고 끝난다. **4번은 실제 모델을 부르므로 돌릴 때마다 Anthropic API 비용이 든다.** 켜기 전에 만들어 둔 추천 작업도 `up` 뒤에 모두 돈다. 원하지 않으면 `down -v`로 지우고 시작한다.

```
AGENT_RUNS_ENABLED=true
AGENT_RUN_TASKS=QUOTE_COMPARE,VENDOR_RECOMMEND
ANTHROPIC_API_KEY=(직접 넣는다)
```

| 업체 | 기대하는 결과 | 보는 것 |
|---|---|---|
| 유니진공 | 추천 | ERP 거래처, 규격이 모두 맞음 |
| 시험전열 | 추천 | ERP에 없는 업체, 영어로 적힌 규격 이름을 이음 |
| 서해케이블 | 제외 `REQUIRED_UNMET` | 전압과 전력이 다름 |
| 시험히터 | 제외 `CLOSED` | 폐업 |
| 종합상사 | 제외 `ERP_RESTRICTED` | ERP에서 거래가 제한됨 |
| 시험전선 | 제외 `ITEM_NOT_HANDLED` | 히터가 아니라 전선 |

- 추천이 실패하거나 끝나지 않으면 `docker logs venfit-stack-agent-1`에서 `작업 실패`를 찾는다. 기록이 없으면 `local/.env`를 고친 뒤 `up`을 다시 했는지 본다.
- 종합상사가 추천에 나오면 옛 ERP 데이터가 남은 것이다. `down -v`로 지우고 다시 띄운다.
- 돌릴 때마다 구매요청이 하나씩 늘고 시험 자료는 그대로다. `recommend_case.py`가 바뀌었으면 `down -v`로 지우고 다시 띄운다.
- 결과는 http://localhost:8080 에서 `vdf-buyer`로 로그인해도 보인다.
- 임베딩은 에이전트가 만든 가짜 벡터다. 색인은 기본 분석기를 쓴다. 클러스터의 한국어 분석기(nori)와 Titan 임베딩은 여기서 확인할 수 없다.

#### 화면을 고치면서 보기

화면 개발 서버를 쓰면 저장할 때마다 바로 바뀐다. Keycloak에 등록된 화면 개발 주소가 3000번이라 **포트를 3000으로 준다**. 기본값인 5173으로 띄우면 로그인할 수는 있지만 개발 서버로 돌아오지 못한다.

1. `local/.env`에 `PUBLIC_BASE_URL=http://localhost:3000`을 넣고 `python local/stack.py up`을 다시 한다.
2. `venfit-frontend`에서 `npm run dev -- --port 3000 --strictPort`
3. http://localhost:3000 에서 로그인한다. `/api` 요청은 이 묶음의 백엔드로 간다.

묶음의 화면(8080)으로 돌아가려면 `PUBLIC_BASE_URL` 줄을 지우고 `up`을 다시 한다.

### 아직 안 되는 것 (2027-01-01)

| 구간 | 이유 | 풀리는 때 |
|---|---|---|
| 채팅으로 구매요청 만들기 | 에이전트가 말한 내용을 초안으로 저장하지 않는다. `recommend`는 초안을 DB에 직접 넣는다 | 에이전트의 초안 저장 |
| 구매 담당자 채팅 | 에이전트가 503을 준다 | 에이전트의 담당자 채팅 |
| 추천, 견적 요청, 견적 비교, 재문의를 뺀 AI 작업 | 에이전트가 받지 않아 넘기면 실패로 끝난다 | 에이전트의 작업별 구현 |
| 도담 | VDF만 넣었다 | 필요할 때 더한다 |

### 여기서 확인할 수 없는 것

Bedrock 호출과 IAM 권한, S3와 실제 SQS, 백엔드의 `TokenReview`, VPN, 네트워크 정책, HTTPS와 사설 CA, Jenkins → ECR → Argo CD 배포는 AWS에서만 확인할 수 있다. 어댑터, 에이전트, 백엔드, 화면의 메모리 제한, 읽기 전용 파일, 사용자 번호는 클러스터와 같게 맞췄다.

## Neo4j만

중앙 적재 코드(쓰기)와 조회 코드(읽기)를 노트북에서 시험할 때 쓴다.

```
cp local/.env.example local/.env     # 값을 채운다
docker compose --env-file versions.env --env-file local/.env -f local/compose.yaml up -d --wait
docker compose --env-file versions.env --env-file local/.env -f local/compose.yaml down      # 끄기
```

- 브라우저 화면 http://localhost:7474, 앱 주소 `bolt://localhost:7687`
- `down -v`는 데이터까지 지운다. 비밀번호를 바꿀 때도 이렇게 새로 만든다.
- 버전은 `versions.env` 한 곳에서 정한다. 고객사(EKS)·중앙(EC2)과 같다.
- **고객사와 다른 점**: 로컬은 쓰기가 된다. 읽기 전용에서 거부될 쿼리가 로컬에서는 통과할 수 있으므로, 조회 코드는 드라이버의 읽기 트랜잭션으로 부른다.
- 변경분 파일을 고객사 규칙으로 미리 검사하려면(라벨·관계 종류는 쉼표로):
  ```
  perl apps/neo4j/scripts/check-delta.pl "Part,Spec" "HAS_SPEC" delta-v2.cypher
  ```

## 로그인(Keycloak)만

시연 서버와 같은 realm 파일([sso](https://github.com/refactory-lgcns6th/sso) 레포)을 노트북에서 띄운다. 받는 커밋은 `versions.env`의 `SSO_REF`다. venfit-infra-customer의 `demo_realm_git_ref`와 함께 바꾼다.

1. `local/.env`의 `KC_ADMIN_PASSWORD`와 클라이언트 비밀 값 3개를 채운다(`openssl rand -hex 24`).
2. `docker compose --env-file versions.env --env-file local/.env -f local/keycloak.compose.yaml up -d --build --wait`
3. 발급자는 `http://localhost:8180/realms/venfit-demo`다(시연은 `https://keycloak.demo.internal:8443/realms/venfit-demo`). 사용자 비밀번호를 정하는 명령은 [sso README](https://github.com/refactory-lgcns6th/sso#시연-사용자)에 있다.
