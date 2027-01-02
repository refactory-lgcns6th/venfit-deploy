# 에이전트

아직 배포되지 않는다(Argo CD Application 없음). 이미지가 나오면 `kustomization.yaml`의 다이제스트를 넣고 `argocd/apps/agent.yaml`을 더한다.

## 모델 주소

`LLM_MODEL_DEFAULT`에는 모델 ID가 아니라 venfit-infra-customer가 만든 **애플리케이션 추론 프로필의 ARN**을 넣는다. 그래야 모델 비용이 따로 나뉜다. 에이전트는 Haiku 5.5로 정해 두고 부르므로 다른 모델의 ARN을 넣지 않는다.

- `ACCOUNT_ID`와 `LLM_PROFILE_ID`는 자리값이다. 인프라를 apply한 뒤 `terraform output bedrock_app_profile_arns`에서 `anthropic.claude-haiku-5-5`의 값으로 통째로 바꾼다. 프로필을 다시 만들면 값이 바뀐다.
- 바꾸지 않아도 파드는 뜨고 `/readyz`도 정상이다. 모델을 부를 때만 실패하므로, 배포한 뒤 채팅을 한 번 보내 본다.

## 부르는 길

| 방향 | 주소 | 확인 |
|---|---|---|
| 백엔드 → 에이전트 | `http://agent.venfit-agent.svc` (80 → 컨테이너 **8000**) | 네트워크 정책(`venfit-app`에서만) + 서비스 계정 토큰 |
| 에이전트 → 백엔드 도구 API | `http://backend.venfit-app.svc:8081/tools/v1` | 네트워크 정책 + 서비스 계정 토큰 + `X-Run-Id` |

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

## 백엔드가 부를 때 (R-01~R-03)

백엔드는 `Authorization: Bearer <파일 /var/run/secrets/venfit-agent/token 의 내용>`을 붙인다. 이 토큰은 에이전트에만 통한다(audience `venfit-agent`).

에이전트는 `TokenReview`를 부르지 않고 **클러스터의 공개 키로 서명을 직접 확인한다.** 에이전트에 쿠버네티스 API 권한이나 토큰을 주지 않으려는 것이다. 공개 키 주소는 EKS가 인터넷에 열어 두어 지금 네트워크 정책(HTTPS 443)으로 닿는다.

```python
import os

import jwt  # PyJWT[crypto]

ISSUER = os.environ["CALLER_TOKEN_ISSUER"]
KEYS = jwt.PyJWKClient(f"{ISSUER}/keys")  # 키를 잠시 기억하고, 모르는 kid가 오면 다시 받는다


def verify_caller(token: str) -> None:
    claims = jwt.decode(
        token, KEYS.get_signing_key_from_jwt(token).key, algorithms=["RS256"],
        issuer=ISSUER, audience=os.environ["CALLER_TOKEN_AUDIENCE"],
        options={"require": ["exp", "iss", "aud", "sub"]},
    )
    if claims["sub"] != os.environ["CALLER_ALLOWED_SUBJECT"]:
        raise PermissionError("허용하지 않은 호출자")
```

- **`sub`까지 꼭 본다.** 다른 서비스 계정도 같은 audience로 토큰을 받을 수 있다.
- 실패하면 401, 공개 키를 받지 못하면 503으로 답한다. 토큰은 로그에 남기지 않는다.
- `CLUSTER_OIDC_ID`는 자리값이다. 클러스터를 만든 뒤 `kubectl get --raw /.well-known/openid-configuration`의 `issuer`로 바꾼다. 클러스터를 다시 만들면 값이 바뀐다.
- 서명 확인은 파드가 지워진 것을 모른다. 그래서 토큰을 10분으로 짧게 둔다.
