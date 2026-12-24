# 에이전트

아직 배포되지 않는다(Argo CD Application 없음). 이미지가 나오면 `kustomization.yaml`의 다이제스트를 넣고 `argocd/apps/agent.yaml`을 더한다.

## 부르는 길

| 방향 | 주소 | 확인 |
|---|---|---|
| 백엔드 → 에이전트 | `http://agent.venfit-agent.svc` (80 → 컨테이너 **8000**) | 네트워크 정책(`venfit-app`에서만) |
| 에이전트 → 백엔드 도구 API | `http://backend.venfit-app.svc:8081` | 네트워크 정책 + 서비스 계정 토큰 + `X-Run-Id` |

## 도구 API를 부를 때

에이전트에는 **사용자 토큰을 주지 않는다.** 백엔드가 `task_run`을 만들고 `taskRunId`만 넘긴다.

```
Authorization: Bearer <파일 /var/run/secrets/venfit/token 의 내용>
X-Run-Id: <taskRunId>
```

- 토큰은 10분짜리이고 kubelet이 자동으로 바꾼다. 시작할 때 한 번만 읽지 말고 **부를 때마다 파일을 다시 읽는다.**
- 백엔드는 `TokenReview`(audience `venfit-backend-tools`)를 불러 `status.authenticated`가 참이고 `status.user.username`이 `system:serviceaccount:venfit-agent:agent`인지 본다. 권한은 `platform/overlays/customer-a/token-review.yaml`이다.
- 그다음 `X-Run-Id`의 `task_run`이 누구 것이고 아직 도는 중인지 백엔드가 확인한다(백엔드 코드).

```json
{"apiVersion": "authentication.k8s.io/v1", "kind": "TokenReview",
 "spec": {"token": "<받은 토큰>", "audiences": ["venfit-backend-tools"]}}
```
