# 업체 표 동기화 (mirror)

중앙 배포 묶음의 업체 데이터를 고객사 DB `common_mirror` 18표에 넣는다. 앱 코드와 환경 변수 설명은 `venfit-backend`의 `sync/README.md`에 있다. 그래프는 [`graph-sync/`](../graph-sync/)가 맡는다.

| CronJob | 언제 (평일, 한국 시간) | 하는 일 |
|---|---|---|
| `mirror` | 09~17시 매시 10분 | 중앙에 새 묶음이 있는지 보고 반영한다. 대기 요청이 있으면 그 요청으로 한 번만 돌린다 |
| `mirror-requests` | 09~17시 매시 0분, 15~55분에 5분마다 | 관리자가 화면에서 요청한 동기화(U-102)만 처리한다. 없으면 바로 끝난다 |

- 요청한 뒤 시작까지 길어도 10분쯤 걸린다. 17:55 뒤의 요청은 다음 평일 09:00에 처리한다.
- 둘은 같은 DB 잠금을 쓴다. 하나가 돌고 있으면 다른 하나는 건너뛰고, 대기 요청은 그대로 남는다.
- `mirror-requests`는 실패해도 다시 시도하지 않는다. 실패한 요청은 이력(U-101)에 남으니 관리자가 다시 요청한다.

이미지가 없어 둘 다 `suspend: true`이고, **Argo CD에 아직 등록하지 않았다**(`argocd/apps/`에 없음). DB 비밀 값 이름이 자리값이라 등록하면 ExternalSecret 오류가 난다.

## 켜는 순서

1. 고객사 DB에 `common_mirror`, `venfit` 스키마를 만들고 `venfit.app_config`에 `tenant` 설정을 넣는다.
2. `external-secret.yaml`의 `rds!cluster-TODO`를 고객사 `terraform output db_master_secret_arn`의 이름으로 바꾼다. ARN 끝에 붙는 `-`와 여섯 글자는 뺀다.
3. `config/`의 서명 키와 공개 키를 넣는다. [`graph-sync/config/`](../graph-sync/config/)와 같은 값이다.
4. `kustomization.yaml`에 `ACCOUNT_ID`와 이미지 다이제스트를 넣고 두 CronJob의 `suspend`를 `false`로 바꾼다.
5. `argocd/apps/mirror.yaml`을 더한다(`graph-sync.yaml`을 본뜬다).

## 통신

나가는 곳은 고객사 DB(5432)와 중앙 배포 API·S3(443)뿐이다. `platform/overlays/customer-a/network-policies.yaml`의 `app-traffic`이 이미 열어 두어 새로 여는 것은 없다.

## 손으로 돌리기

이름은 매번 새로 짓는다. 이미 끝난 이름을 다시 쓰면 아무것도 하지 않고 끝난다.

```
kubectl -n venfit-app create job --from=cronjob/mirror mirror-manual-1
```
