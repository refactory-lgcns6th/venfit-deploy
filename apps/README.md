# apps/

앱 배포 설정(Deployment, Service, Ingress, ExternalSecret, NetworkPolicy 등)을 앱마다 폴더 하나로 둔다.

| 폴더 | 네임스페이스 | 서비스 계정 | 우선순위 |
|---|---|---|---|
| `backend/` | `venfit-app` | `backend` | `venfit-business` |
| `frontend/` | `venfit-app` | (AWS 권한 없음) | `venfit-business` |
| `event-handler/`, `scheduler/` | `venfit-app` | `event-handler`, `scheduler` | `venfit-business` |
| `mirror/` | `venfit-app` | `mirror` | `venfit-business` |
| `erp-adapter/` | `venfit-erp` | (AWS 권한 없음) | `venfit-business` |
| `agent/` | `venfit-agent` | `agent` | `venfit-business` |
| `redis/` | `venfit-agent` | (AWS 권한 없음) | `venfit-business` |
| `crawler/` | `venfit-crawl` | (AWS 권한 없음) | `venfit-business` |
| `observability/` | `observability` | `loki`, `grafana` | `venfit-platform` |

새 앱을 더하는 순서
1. `apps/<앱>/`에 매니페스트(또는 kustomization.yaml)를 둔다.
2. `argocd/apps/<앱>.yaml`에 Application을 하나 더한다(`argocd/apps/platform.yaml`을 본뜬다).
3. PR → 병합하면 Argo CD가 배포한다.

지킬 것
- 이미지는 ECR `<계정>.dkr.ecr.ap-northeast-2.amazonaws.com/venfit-customer-a/<앱>:<태그>`. 태그는 Jenkins가 이 레포에서 바꾼다.
- `priorityClassName`을 꼭 쓴다. 웹·백엔드·에이전트는 `topology.kubernetes.io/zone` 기준 `topologySpreadConstraints`로 영역에 나눈다.
- 비밀 값은 `ExternalSecret`(`secretStoreRef: {name: aws, kind: SecretStore}`)으로만 가져온다. 값을 이 레포에 넣지 않는다.
- 디스크가 필요하면 StorageClass `gp3`.
