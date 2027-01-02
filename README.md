# venfit-deploy

작업 규칙: [AGENTS.md](AGENTS.md)

**사내 설치형 벤핏의 배포 설정 레포**(공개). Argo CD가 이 레포를 지켜보다가, 여기 적힌 대로 고객사 EKS에 앱을 올린다(GitOps).

```
앱 레포(BE·FE·AGENT 등) → Jenkins(EKS cicd) → ECR → 이 레포에 이미지 다이제스트 변경 PR(Jenkins) → 사람이 병합 → Argo CD(EKS argocd) → EKS
```

- 자원(EKS, IAM 역할, ECR, 비밀 값 자리, PriorityClass, gp3)은 [venfit-infra-customer](https://github.com/refactory-lgcns6th/venfit-infra-customer)가 만든다. 이 레포는 그 이름을 그대로 가져다 쓴다.
- 앱 코드와 이미지 빌드는 각 앱 레포가 맡는다.
- 이미지 변경 PR은 Jenkins가 [`scripts/open_image_pr.sh`](scripts/open_image_pr.sh)로 올린다. 브랜치 `jenkins/<앱>-image`는 Jenkins가 덮어쓰므로 직접 커밋하지 않는다.

## 구조

| 경로 | 내용 |
|---|---|
| `argocd/root.yaml` | 앱 묶음(app of apps). 처음 한 번만 사람이 적용한다 |
| `argocd/apps/` | Argo CD Application 목록. 파일을 더하면 자동 등록된다. 관측·점검 도구와 Argo Rollouts(카나리·블루/그린) |
| `platform/base/` | 네임스페이스 5개, 네임스페이스별 `SecretStore` |
| `platform/overlays/customer-a/` | 고객사 A 설정: 서비스 계정과 IRSA 역할 주석, 비밀 값 가져오기(`external-secrets.yaml`), 네트워크 정책(`network-policies.yaml`), 관측 화면을 보는 팀원 권한(`observability-viewers.yaml`) |
| `versions.env` | 여러 곳이 같이 쓰는 이미지 버전. Neo4j Community **5.26.35**(다이제스트 고정). 중앙 EC2와 로컬도 같은 값을 쓴다. 노트북이 받는 시연 Keycloak 설정([sso](https://github.com/refactory-lgcns6th/sso) 레포)의 커밋도 여기 있다 |
| `local/` | 노트북용 Neo4j compose(쓰기 가능). 사용법은 [local/README.md](local/README.md) |
| `apps/` | 앱별 배포 설정. 공통 틀은 `apps/_template/`(일반), `_template-canary/`(웹·백엔드), `_template-bluegreen/`(에이전트), 규칙은 [apps/README.md](apps/README.md) |

## 인프라와 맞춰야 하는 이름 (venfit-infra-customer 기준)

| 무엇 | 값 |
|---|---|
| 네임스페이스 | `venfit-app`, `venfit-erp`, `venfit-agent`, `venfit-crawl`, `observability` (+ 인프라가 만드는 `cicd`, `argocd`) |
| 비밀 값 읽기 | 네임스페이스마다 서비스 계정 `secret-reader` + `SecretStore` `aws` (`venfit-agent`는 Valkey 비밀번호, `agent-db`, `phoenix-api-key`만, `argocd`·`cicd`는 있음) |
| 비밀 값 이름 | `venfit-customer-a/central`·DB 관리자 비밀 값·`/db-endpoints`(Aurora writer·reader 주소)·`/neo4j-auth`(Neo4j 계정)·`/backend-oidc`(백엔드 로그인 클라이언트)·`/backend-session`(백엔드 세션 암호화 키)(`venfit-app`), `/valkey`(Valkey 비밀번호, `venfit-agent`·`venfit-app`), `/agent-db`(에이전트 체크포인트 전용 DB 계정, `venfit-agent`), `/erp`(`venfit-erp`), `/web-search`(`venfit-crawl`), `/slack`·`/grafana-admin`·`/grafana-db`(모델 비용 화면용 읽기 전용 DB 계정)·`/phoenix`(Phoenix DB 계정·로그인)(`observability`), `/phoenix-api-key`(추적을 보내는 키, `venfit-agent`), `/slack-deploy`(`argocd`), `/github-deploy`(`cicd`) |
| IRSA 역할 | `venfit-customer-a-<backend, mirror, graph-sync, graph-loader, agent, es-snapshot, grafana, secret-reader-<app, erp, agent, crawl, observability, argocd, cicd>>` |
| 우선순위 | `venfit-business`(업무 파드), `venfit-platform`(운영 도구) |
| 디스크 | StorageClass `gp3` |
| ECR | `venfit-customer-a/<backend, frontend, agent, pdf-converter, mirror, erp-adapter, crawler>` |

이름이 바뀌면 venfit-infra-customer와 이 레포를 함께 고친다.

## 처음 연결하는 순서 (인프라 apply 뒤, 사람이 실행)

1. `platform/overlays/customer-a/service-accounts.yaml`과 `observability/elastic/setup-job.yaml`(스냅샷 버킷 이름), `apps/neo4j/kustomization.yaml`·`apps/graph-sync/`(mirror 버킷 이름), `apps/backend/rollout.yaml`(documents 버킷 이름, 큐 주소)의 `ACCOUNT_ID`를 고객사 AWS 계정 ID로 바꿔 PR로 올린다. 값은 `terraform output irsa_role_arns`, `secret_reader_role_arns`에서 확인한다. `apps/agent/rollout.yaml`과 `apps/pdf-converter/deployment.yaml`의 `CLUSTER_OIDC_ID`, `apps/agent/rollout.yaml`의 `LLM_MODEL_DEFAULT`도 바꾼다([방법](apps/agent/README.md)).
2. 이 레포는 공개라 Argo CD에 따로 접근을 등록하지 않아도 읽을 수 있다.
3. `kubectl apply -n argocd -f argocd/root.yaml`
4. 그래프의 첫 묶음(그 시점의 중앙 그래프 덤프)을 mirror 버킷 `graph/`에 올린다. 순서는 [apps/neo4j/README.md](apps/neo4j/README.md) "처음 설치할 때". 올리기 전에는 Neo4j 파드가 `Init`에서 기다린다.
5. Argo CD 화면(`kubectl -n argocd port-forward svc/argo-cd-argocd-server 8080:80`)에서 `platform`이 Synced인지 본다.

## 비밀 값 가져오기

`external-secrets.yaml`이 Secrets Manager 비밀 값을 같은 네임스페이스의 쿠버네티스 Secret으로 가져온다(1시간마다 새로 읽음).

| 네임스페이스 | 비밀 값 | 만들어지는 Secret |
|---|---|---|
| `venfit-app` | `venfit-customer-a/central` | `central` |
| `venfit-app` | `venfit-customer-a/neo4j-auth` | `neo4j-auth`(키 `username`, `password`) |
| `venfit-app` | `venfit-customer-a/backend-oidc` | `backend-oidc`(키 `client_secret`, `svc_erp_vdf_read_client_secret`, `svc_erp_dodam_read_client_secret`) |
| `venfit-app` | `venfit-customer-a/backend-session` | `backend-session`(키 `session_encryption_key`) |
| `venfit-app` | 없음(클러스터 안에서 만든다) | `backend-es`(키 `username`, `password`, `ca.crt`). 업체 검색용 Elasticsearch 계정. `observability`의 Secret 두 개만 읽는 SecretStore `elastic`으로 가져온다([설명](apps/backend/README.md)) |
| `venfit-agent` | `venfit-customer-a/agent-db` | `agent-db`(키 `username`, `password`, `host`, `port`, `dbname`, `schema`) |
| `venfit-agent` | `venfit-customer-a/phoenix-api-key` | `phoenix-api-key`(키 `api_key`. `apps/phoenix/`에 있어 Phoenix를 등록한 뒤에 만들어진다) |
| `observability` | `venfit-customer-a/phoenix` | `phoenix`(위와 같음) |
| `venfit-erp` | `venfit-customer-a/erp` | `erp` |
| `venfit-crawl` | `venfit-customer-a/web-search` | `web-search` |
| `observability` | `venfit-customer-a/slack` | `slack` |
| `observability` | `venfit-customer-a/grafana-db` | `grafana-db`(키 `username`, `password`, `host`, `port`, `dbname`) |
| `argocd` | `venfit-customer-a/slack-deploy` | `argocd-notifications-secret`(Argo CD 배포 알림 봇 토큰 `slack-token`. 트리거·채널은 venfit-infra-customer `eks_addons.tf`) |
| `cicd` | `venfit-customer-a/github-deploy` | `github-deploy`(키 `appID`, `privateKey`, `owner`. 넣는 법은 venfit-infra-customer `docs/ci-build.md`) |

- 비밀 값 안의 JSON 키를 그대로 Secret 키로 옮긴다. 키 이름은 앱 팀이 정하고, 앱은 `envFrom.secretRef`나 `secretKeyRef`로 읽는다.
- RDS 관리자 비밀 값은 이름이 apply 때 정해지므로(`rds!db-...`) 백엔드 배포 설정에서 더한다.
- 값이 아직 비어 있으면 `ExternalSecret`이 오류 상태로 남는다. 인프라 README 8번(비밀 값 넣기) 뒤에 정상이 된다.

## 네트워크 정책

`network-policies.yaml`은 **기본안**이다. 네임스페이스마다 기본으로 막고, 필요한 통신만 연다. 포트는 앱이 정해지면 좁힌다.

| 네임스페이스 | 받는 곳 | 나가는 곳 |
|---|---|---|
| 공통 | 같은 네임스페이스 | 같은 네임스페이스, DNS |
| `venfit-app` | 내부 ALB(VPC 안 주소)에서 8080만 | agent·erp·crawl·observability, RDS 5432, 바깥 443(온프레미스·메타데이터 제외) |
| `venfit-app`의 백엔드 파드(라벨 `app.kubernetes.io/name: backend`) | 업무 API 8080은 위와 같음. **도구 API 8081은 `venfit-agent`의 에이전트 파드(라벨 `app.kubernetes.io/name: agent`)만** | 위에 더해 **IdP(Keycloak) 10.40.0.10의 8443만** |
| `venfit-app`의 Neo4j 파드 | 라벨 `venfit.io/graph-query: "true"` 파드만, 7687만 | DNS, 바깥 443(S3·STS) |
| `venfit-agent` | `venfit-app` | `venfit-app`(도구 API), observability, 바깥 443(Bedrock). 라벨 `app.kubernetes.io/name: agent` 파드만 DB 서브넷 5432(체크포인트) |
| `venfit-agent`의 PDF 변환 파드(라벨 `app.kubernetes.io/name: pdf-converter`) | **백엔드 파드에서 8000만** | DNS, 바깥 443만(토큰 확인용 공개 키) |
| `venfit-erp` | `venfit-app` | **온프레미스 10.40.0.0/16**, observability |
| `venfit-crawl` | **백엔드 파드에서 8092만** | 바깥 80·443만(VPC 안·클러스터 서비스·온프레미스·메타데이터 제외) |
| `observability` | 업무 네임스페이스(`venfit-crawl` 제외) | VPC 안 443·5432(쿠버네티스 API, Phoenix·Grafana DB), 바깥 443(S3·CloudWatch·Slack) |
| `cicd`의 Jenkins 컨트롤러 | 같은 네임스페이스에서 8080·50000만 | DNS, 443(쿠버네티스 API, GitHub, 플러그인. 온프레미스·메타데이터 제외) |
| `cicd`의 빌드·푸시 파드 | 없음 | DNS, 컨트롤러, 바깥 443만(레지스트리, ECR, S3, GitHub) |
| `argocd` | 같은 네임스페이스 | 같은 네임스페이스, DNS, 443(쿠버네티스 API, GitHub, Helm 저장소, Slack. 온프레미스·메타데이터 제외). Argo Rollouts만 Elasticsearch 9200 |

- 대역(10.30.0.0/16, 10.40.0.0/16)은 venfit-infra-customer의 `vpc_cidr`, `onprem_cidr` 기본값이다. Keycloak 주소 10.40.0.10은 `demo_onprem.tf`의 `demo_onprem_ip`, 8443은 `keycloak_port`다. 바뀌면 같이 고친다.
- 172.20.0.0/16과 10.100.0.0/16은 클러스터 서비스 주소 대역이다. EKS가 둘 중 하나를 고르므로 에이전트, PDF 변환, 웹 탐색, Neo4j, Jenkins 빌드·푸시 파드의 바깥 443에서 둘 다 뺀다. 다른 대역을 쓰게 되면 같이 고친다.
- 새 통신이 필요하면 이 파일에 규칙을 더하는 PR을 올린다. 정책이 없으면 막힌다.
- `kube-system`, `external-secrets`, `elastic-system`에는 정책을 두지 않는다(인프라가 설치한 도구).

### 파드 격리

감염이 의심되는 파드는 지우지 않고 통신만 끊는다. 지우면 조사할 것이 없어진다.

1. `scripts/quarantine_pod.sh <네임스페이스> <파드>`: 그 파드 안의 네트워크 경로를 지워 들어오고 나가는 통신과 이미 열린 연결을 모두 끊는다. 끊기 전 연결 목록을 보여 주고, 끝에 `격리함`이 나와야 된 것이다.
2. `kubectl -n <네임스페이스> label pod <파드> app.kubernetes.io/name-`: 서비스와 배포에서 빠지고 새 파드가 대신 뜬다(이 라벨로 파드를 고르는 앱만). StatefulSet(Neo4j 등)은 격리한 파드를 지워야 새 파드가 뜬다.
3. 로그와 필요한 파일을 저장한다. 평일 18:00에 노드가 꺼지면 격리한 파드도 사라진다. Java 앱 이미지에는 셸이 없어 `exec` 대신 `kubectl debug`를 쓴다.
4. 조사가 끝나면 파드를 지운다. 격리는 되돌리지 않고, 잘못 격리했어도 파드를 지워 새로 띄운다.

- 네트워크 정책으로는 파드 하나만 막을 수 없다. EKS는 [이름의 마지막 하이픈 앞부분이 같은 파드에 정책을 함께 적용한다](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy.html). 같은 이유로 2번 뒤에는 같은 노드의 같은 앱 파드에 다른 정책이 섞일 수 있으니 조사를 오래 끌지 않는다.
- 파드가 떠 있는 노드와의 통신은 남긴다. 막으면 상태 확인이 실패해 컨테이너가 다시 시작되고 메모리가 사라진다.
- 노드의 네트워크를 그대로 쓰는 파드(`hostNetwork`)는 스크립트가 거부한다. 노드 전체가 끊기기 때문이다.

## 관측·점검 도구 (`argocd/apps/`, 네임스페이스 `observability`)

| 앱 | 차트 (저장소) | 하는 일 |
|---|---|---|
| `elastic` | 이 레포 `observability/elastic/` (ECK 3.6.0이 관리, 오퍼레이터는 인프라) | Elasticsearch 9.6.0 3노드(영역마다 1, 2Gi, gp3 20Gi, nori) + Kibana. 운영 로그 데이터 스트림 `logs-venfit-*` 30일, 매일 스냅샷 S3 `es-snapshots`(IRSA `es-snapshot`, 30일). 업체 검색 인덱스(2단계)도 여기 |
| `grafana` | grafana 15.1.0 (grafana-community) | 화면. Elasticsearch(로그), CloudWatch(IRSA `grafana`), Aurora(모델 비용, 읽기 전용 계정 `grafana-db`). 관리자는 `grafana-admin` 비밀 값 |
| `fluent-bit` | fluent-bit 0.59.0 (fluent) | 노드마다 컨테이너 로그를 Elasticsearch(`logs-venfit-k8s`)로 보낸다. 보내기 전에 `Authorization`·`Cookie`와 토큰·client secret·비밀번호 값을 `***`로 가린다(시험 `scripts/test_log_mask.sh`) |
| `falco` | falco 9.2.2 (falcosecurity) | 실행 중 위협 탐지(modern eBPF). 결과는 로그로 Elasticsearch에 |
| `trivy-operator` | trivy-operator 0.39.0 (aquasecurity) | 이미지 취약점·설정·권한 점검. 결과는 쿠버네티스 자원 |

- 모두 우선순위 `venfit-platform`. 노드가 작아(t3.large) 캐시·테스트 파드는 끄고, 점검 작업은 한 번에 하나만 돈다.
- 화면을 볼 팀원의 권한은 `observability-viewers.yaml`(그룹 `venfit-observability-viewers`)이다. 이 네임스페이스의 port-forward만 되고 비밀 값·로그·`exec`은 안 된다. 접속 준비는 venfit-infra-customer README "관측 화면 보기"를 따른다.
- Grafana 화면: `kubectl -n observability port-forward svc/grafana 3000:80`
- **모델 비용 대시보드**: 설정은 `argocd/apps/grafana.yaml`에 있다(Grafana는 영구 저장이 없어 화면에서 고친 것은 남지 않는다). venfit-infra-customer README의 SQL로 계정 `venfit_grafana_ro`를 만든 뒤부터 숫자가 나온다. 그 전에는 이 대시보드만 오류이고 나머지 화면은 그대로다. Grafana가 뜬 뒤에 Secret `grafana-db`가 생겼으면 `kubectl -n observability rollout restart deploy/grafana`를 한 번 한다.
- `observability/elastic/setup-job.yaml`의 버킷 이름에도 `ACCOUNT_ID`가 있다. 서비스 계정과 같은 PR에서 바꾼다.
- Kibana 화면: `kubectl -n observability port-forward svc/venfit-kb-kb-http 5601` (사용자 `elastic`, 비밀번호는 Secret `venfit-logs-es-elastic-user`)
- 백엔드는 상품 색인만 읽는 계정 `venfit-backend`로 붙는다(`observability/elastic/backend-user.yaml`).
- 확인 필요: Fluent Bit·Grafana는 지금 ECK 기본 관리자(`elastic`)로 붙는다. 쓰기·읽기 전용 사용자는 1/12 뒤 만든다. 카나리 판정용 읽기 사용자(Secret `es-canary-reader`)도 그때.
- Phoenix(LLM 추적)는 배포 설정만 있고 아직 등록하지 않았다. 버전은 23.3.0이고, DB를 만든 뒤 [apps/phoenix/README.md](apps/phoenix/README.md)의 순서로 켠다. 화면: `kubectl -n observability port-forward svc/phoenix 6006:6006`

## 자동 검사

PR과 main 반영 때 `.github/workflows/check.yml`이 `scripts/check.sh`를 돌린다. 클러스터에는 접속하지 않는다.
**main은 PR로만 바뀐다.** 자동 검사 `check`, `pr-rules`, `self-review`와 리뷰 승인 1명이 필수이고, 리뷰 대화를 모두 해결해야 병합할 수 있다.

1. 비밀 값 파일(`.env`, `*.tfvars`, `*.tfstate`)이 없는지
2. `platform/overlays/*`, `apps/*`(kustomization.yaml이 있는 폴더)가 렌더되는지(kustomize 5.8.3)
3. 렌더 결과와 `argocd/`가 쿠버네티스 1.35 형식에 맞는지(kubeconform 0.8.0, Argo CD·External Secrets 형식 포함). 받은 형식 파일은 저장해 다시 쓰고, 내려받기 오류일 때만 3번까지 다시 해 본다
4. 평문 `Secret`이 없는지(비밀 값은 `ExternalSecret`으로만)
5. 업무 파드 규칙(`scripts/check_rules.py`, PyYAML 6.0.5): 우선순위, 업무 라벨, 자원 요청, 영역 분산, 중단 예산, API 키 금지, 다이제스트 이미지. 규칙은 [apps/README.md](apps/README.md)
6. Neo4j 이미지가 `versions.env`와 같은지
7. 그래프 변경분 검사기 시험(`apps/neo4j/tests/check-delta.sh`)
8. 이미지 변경 PR 스크립트 시험(`scripts/test_open_image_pr.sh`)
9. 업무 표 SQL 스크립트 시험(`scripts/test_db_sql.py`)

로컬에서는 kustomize, kubeconform, PyYAML을 설치한 뒤 `scripts/check.sh`를 돌린다. 렌더만 볼 때는:

```
kubectl kustomize platform/overlays/customer-a
```

## 하지 않는 것

- **공개 레포다.** 누구나 볼 수 있다는 전제로 쓴다. 비밀 값, `.env`, `*.tfvars`, `*.tfstate`를 커밋하지 않는다. 비밀 값은 Secrets Manager에 두고 `ExternalSecret`으로 가져온다.
- AWS 자원(IAM, S3, RDS 등)은 여기서 만들지 않는다(venfit-infra-customer).
- `main`에 바로 push하지 않는다. 이슈 → 브랜치 → PR(org 규칙).

## 나중에 할 것

- 앱별 배포 설정(`apps/`), Phoenix(LLM 추적) 켜기
- 네트워크 정책 포트 좁히기(앱 포트가 정해진 뒤)
- 그래프 동기화 작업(`apps/graph-sync`): 앱 이미지가 나오면 다이제스트를 넣고 `suspend: false`
