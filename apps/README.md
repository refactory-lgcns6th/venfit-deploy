# apps/

앱 배포 설정(Deployment, Service, Ingress, ExternalSecret, NetworkPolicy 등)을 앱마다 폴더 하나로 둔다.

| 폴더 | 네임스페이스 | 서비스 계정 | 우선순위 |
|---|---|---|---|
| [`backend/`](backend/) | `venfit-app` | `backend`. 로그인 설정만 있고 이미지가 나올 때까지 배포하지 않음 | `venfit-business` |
| [`frontend/`](frontend/) | `venfit-app` | (AWS 권한 없음). 화면 입구인 내부 ALB Ingress도 여기 있음. 이미지가 나올 때까지 배포하지 않음 | `venfit-business` |
| `event-handler/`, `scheduler/` | `venfit-app` | `event-handler`, `scheduler` | `venfit-business` |
| [`mirror/`](mirror/) | `venfit-app` | `mirror`(업체 표를 고객사 DB에 반영). 이미지가 나올 때까지 배포하지 않음 | `venfit-business` |
| [`graph-sync/`](graph-sync/) | `venfit-app` | `graph-sync`(mirror 버킷 `graph/`, Neo4j 다시 띄우기). 이미지가 나올 때까지 멈춤 | `venfit-business` |
| [`neo4j/`](neo4j/) | `venfit-app` | `graph-loader`(mirror 버킷 `graph/` 읽기), 계정은 ExternalSecret `neo4j-auth` | `venfit-business` |
| [`erp-adapter/`](erp-adapter/) | `venfit-erp` | (AWS 권한 없음). 1개만 띄움. 이미지가 나올 때까지 배포하지 않음 | `venfit-business` |
| [`agent/`](agent/) | `venfit-agent` | `agent`. 도구 API 토큰 설정만 있고 이미지가 나올 때까지 배포하지 않음 | `venfit-business` |
| [`pdf-converter/`](pdf-converter/) | `venfit-agent` | (AWS 권한 없음). 견적서 PDF 변환, 1개만 띄움. 이미지가 나올 때까지 배포하지 않음 | `venfit-business` |
| [`valkey/`](valkey/) | `venfit-agent` | (AWS 권한 없음, 비밀번호는 ExternalSecret `valkey`) | `venfit-business` |
| [`phoenix/`](phoenix/) | `observability` | (AWS 권한 없음, 비밀 값은 ExternalSecret `phoenix`). DB를 만들어 켤 때까지 배포하지 않음 | `venfit-platform` |
| [`crawler/`](crawler/) | `venfit-crawl` | (AWS 권한 없음). 공개 웹 페이지 읽기, 1개만 띄움. 이미지가 나올 때까지 배포하지 않음 | `venfit-business` |
| `observability/` | `observability` | `elasticsearch`, `grafana` | `venfit-platform` |

배포 방식별 틀 (배포 계획서 12/18판)

| 틀 | 쓰는 앱 | 방식 |
|---|---|---|
| [`_template/`](_template/) | ERP 어댑터, 동기화·이벤트 처리·스케줄러, 크롤러, Valkey | Deployment(한 번에 바꿈). 되돌리기는 이 레포를 직전 커밋으로 |
| [`_template-canary/`](_template-canary/) | 웹·백엔드 | Argo Rollouts 카나리: 새 파드 일부 → 대기 → 전체. 그동안 Elasticsearch(SQL)로 오류율을 보고 기준을 넘으면 자동으로 되돌림 |
| [`_template-bluegreen/`](_template-bluegreen/) | 에이전트 | Argo Rollouts 블루/그린: 새 판을 미리보기 서비스로 띄우고 평가 세트 Job이 통과해야 전환 |

- 카나리는 50%로 5분, 오류율 기준 5%로 시작한다. 바꾸려면 각 앱 폴더의 `rollout.yaml`을 고친다.
- 오류율 질의, 평가 세트 이미지와 기준은 **자리값**이다. 1월 초 팀이 정해 각 앱 폴더에서 바꾼다.
- 진행 상황은 Argo CD 화면이나 `kubectl argo rollouts get rollout <앱> -n <네임스페이스>`(플러그인)로 본다. 멈추거나 되돌아가면 Argo CD 알림이 Slack으로 온다(Degraded).

새 앱을 더하는 순서
1. 틀을 `apps/<앱>/`으로 복사하고 "바꿀 곳" 주석(이름, 네임스페이스, ECR 저장소, 포트, 서비스 계정)을 고친다. 상태 확인 주소는 팀 공통 규칙대로 `/readyz`(준비됨)와 `/healthz`(살아 있음)이고, 앱이 업무 포트에서 200으로 답해야 한다.
2. `argocd/apps/<앱>.yaml`에 Application을 하나 더한다(`argocd/apps/platform.yaml`을 본뜬다).
3. PR → 병합하면 Argo CD가 배포한다.

지킬 것 (작업 지시 v6: 영역 3개, t3.large 노드 6대, 평일 09~18시만 노드가 켜짐)

자동 검사(`scripts/check_rules.py`)가 업무 네임스페이스(`venfit-app`, `venfit-erp`, `venfit-agent`, `venfit-crawl`)의 워크로드마다 아래 1~8을 본다(6은 렌더 결과 전체, 8은 `NetworkPolicy`마다). 어기면 PR을 병합할 수 없다.

| # | 규칙 | 왜 |
|---|---|---|
| 1 | `priorityClassName: venfit-business` | 노드가 모자라면 Jenkins·관측 도구(`venfit-platform`)보다 먼저 뜬다 |
| 2 | 파드 라벨 `venfit.io/tier: business` | Jenkins(빌드)가 이 라벨이 있는 노드를 피한다(venfit-infra-customer 설정) |
| 3 | 모든 컨테이너에 requests(cpu, memory)와 limits(memory) | 노드 6대에 나눠 담을 수 있게. 요청 합이 노드(2 vCPU, 8GiB)를 넘으면 뜨지 않는다 |
| 4 | 2개 이상이면 `topology.kubernetes.io/zone` 기준 `topologySpreadConstraints` | 영역 하나가 멈춰도 남게 |
| 5 | 2개 이상이면 같은 파드를 고르는 `PodDisruptionBudget` | 노드 비우기(장애 전환 시험, Spot → 온디맨드 교체) 때 한꺼번에 내려가지 않게 |
| 6 | Anthropic API 키 환경 변수 금지, `LLM_PROVIDER`는 `bedrock`만 | EKS는 Bedrock만 쓴다. 키는 노트북 `.env`에만 |
| 7 | 이미지는 다이제스트(`@sha256:`)로만 | 같은 이름에 다른 이미지가 올라가도 모르고 배포되는 일을 막는다. 게이트를 통과해 올린 바로 그 이미지만 배포 |
| 8 | `NetworkPolicy`의 허용 정책은 `podSelector`에서 `venfit.io/quarantine` 라벨이 있는 파드를 뺌 | 감염이 의심되는 파드에 라벨을 붙이면 통신이 막히게(루트 README "파드 격리") |

- 웹·백엔드·에이전트는 2개 이상 돌린다. ERP 어댑터·Valkey·동기화·크롤러처럼 하나만 돌리는 것은 4·5번이 빠진다. ERP 어댑터는 메일이 두 번 나갈 수 있어 늘리지 않는다([`erp-adapter/`](erp-adapter/)).
- 노드는 평일 18:00에 0대가 되고 08:50에 다시 뜬다. 앱은 다시 떠도 상태를 잃지 않게 만든다(상태는 RDS·S3에).
- 1/12~1/15는 Spot이라 노드가 예고 2분 뒤 내려갈 수 있다. 상태 확인(readinessProbe)과 종료 처리(SIGTERM)를 넣는다.
- 이미지는 ECR `<계정>.dkr.ecr.ap-northeast-2.amazonaws.com/venfit-customer-a/<앱>@sha256:<다이제스트>`. Jenkins가 ECR에 올리고 받은 다이제스트로 `kustomization.yaml`의 `images[].digest`를 바꾸는 PR을 올리고, 사람이 병합한다(빌드 흐름은 venfit-infra-customer `docs/ci-build.md`).
- `priorityClassName`을 꼭 쓴다. 웹·백엔드·에이전트는 `topology.kubernetes.io/zone` 기준 `topologySpreadConstraints`로 영역에 나눈다.
- 비밀 값은 `ExternalSecret`(`secretStoreRef: {name: aws, kind: SecretStore}`)으로만 가져온다. 값을 이 레포에 넣지 않는다.
- 디스크가 필요하면 StorageClass `gp3`.
