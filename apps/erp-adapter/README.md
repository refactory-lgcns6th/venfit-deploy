# ERP 어댑터

아직 배포되지 않는다(Argo CD Application 없음). 이미지가 나오면 `kustomization.yaml`의 다이제스트를 넣고 `argocd/apps/erp-adapter.yaml`을 더한다. 앱 코드는 venfit-backend의 `erp-adapter/` 폴더에 있다(PR #13, 아직 병합 전).

백엔드만 `http://erp-adapter.venfit-erp.svc`(파드 포트 8090)로 부른다. 어댑터는 온프레미스의 ERP와 메일로만 나간다(네트워크 정책 `erp-traffic`).

## 1개만 띄우기

**`replicas`를 늘리지 않는다.** 도담 메일의 중복 방지가 프로세스 안에서만 동작해, 2개가 함께 뜨면 같은 메일이 두 번 나갈 수 있다. 배포 방식도 `Recreate`라 새 판을 올릴 때 옛 파드를 먼저 내린다.

- 새 판을 올리거나 노드가 바뀌면 새 파드가 준비될 때까지 ERP 조회·전송과 메일이 잠깐 멈춘다.
- 2개 이상이 필요하면 앱에 파드끼리 공유하는 중복 방지를 먼저 넣는다. 그다음 `replicas`를 올리고 영역 분산과 중단 예산을 더한다([`_template`](../_template/)).

## ERP 고르기

어댑터 하나는 ERP 하나만 맡는다. 지금 값은 **VDF**다. 백엔드의 `ERP_TYPE`(`apps/backend/rollout.yaml`)과 항상 함께 바꾼다.

| 환경 변수 | VDF(지금 값) | 도담 |
|---|---|---|
| `ERP_TYPE` | `VDF` | `DODAM` |
| `ERP_BASE_URL` | `http://10.40.0.10:8101` | `http://10.40.0.10:8201` |
| `ERP_SITE_CODE` | `IC`. 백엔드와 같은 값 | 필수. 맡을 사업장 하나. 백엔드와 같은 값 |
| `MAIL_MAILBOX_ID` | `purchase` | `purchase`. 백엔드와 같은 값 |
| `MAIL_ADDRESS` | 필요 없음 | 필수. 견적 메일을 보내고 회신을 받는 주소 |
| `MAILPIT_BASE_URL` | 필요 없음 | `http://10.40.0.10:8025` |
| `SPRING_MAIL_HOST`, `SPRING_MAIL_PORT` | 필요 없음 | `10.40.0.10`, `1025` |

- 도담으로 바꾸면 백엔드에 `MAIL_INTERNAL_DOMAINS`도 넣어야 한다. 비어 있으면 백엔드가 뜨지 않는다.
- 두 ERP를 함께 시연하려면 백엔드도 ERP를 하나만 고르므로 어댑터만 더 띄워서는 안 된다. 배포 구성을 팀이 먼저 정한다.
- ERP 호출에는 백엔드가 넘긴 사용자 토큰(`X-ERP-Access-Token`)을 쓴다. 지금 어댑터는 비밀 값을 읽지 않아 ExternalSecret `erp`를 연결하지 않았다.
