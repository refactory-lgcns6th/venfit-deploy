# 프런트엔드와 화면 입구

아직 배포되지 않는다(Argo CD Application 없음). 프런트엔드 이미지가 나오면 아래 "켜는 순서"대로 켠다.

```
사내망(10.40.0.0/16) → VPN → 내부 ALB(HTTPS 443) ─ /api/*  → backend  8080
                                                  └ 나머지  → frontend 8080
```

`ingress.yaml`이 내부 ALB 하나를 만든다. 백엔드로 가는 길도 이 파일에 있다.

## 프런트엔드 이미지가 지킬 것

| 항목 | 값 |
|---|---|
| 포트 | 8080(HTTP). HTTPS는 ALB가 맡는다 |
| 실행 사용자 | UID 10001. root로 뜨지 않는다 |
| 파일 쓰기 | `/tmp`에만 쓸 수 있다. nginx라면 pid와 임시 폴더를 `/tmp`로 옮긴다 |
| 상태 확인 | `/readyz`와 `/healthz`가 200으로 답한다 |
| 화면 경로 | 없는 경로는 `index.html`을 준다. 새로 고침해도 화면이 열린다 |
| API 주소 | `/api/v1/...`처럼 앞에 주소를 붙이지 않는다. 화면과 API의 주소가 같아 CORS 설정이 필요 없다 |

## 로그인 주소 (백엔드와 맞출 것)

- **로그인 시작·콜백·로그아웃 경로는 `/api` 아래에 둔다.** 그 밖의 경로는 화면으로 간다. Spring Security 기본 경로(`/oauth2/...`, `/login/oauth2/...`)를 그대로 쓰려면 `ingress.yaml`에 경로를 더한다.
- **콜백 주소의 포트에 주의한다.** 팀원은 `https://localhost:8000`으로 들어오지만 ALB는 `X-Forwarded-Port: 443`을 붙인다. 이 헤더로 주소를 만들면 포트 8000이 빠져 Keycloak이 거절할 수 있다. 콜백 주소는 설정값으로 정하는 편이 안전하다.
- Keycloak이 받는 주소는 `https://localhost:8000/*`과 `https://venfit.demo.internal/*`이다([sso](https://github.com/refactory-lgcns6th/sso) 레포의 realm).

## 켜는 순서

1. `ingress.yaml`의 `certificate-arn`을 venfit-infra-customer `terraform output -raw web_certificate_arn` 값으로 바꾼다. 자리값이면 ALB가 만들어지지 않는다.
2. `kustomization.yaml`의 `ACCOUNT_ID`와 이미지 다이제스트를 바꾼다.
3. `argocd/apps/valkey.yaml`을 본떠 `argocd/apps/frontend.yaml`을 더한다. 네임스페이스는 `venfit-app`이다.
4. 주소를 확인한다: `kubectl -n venfit-app get ingress venfit-web`. 비어 있으면 `kubectl -n venfit-app describe ingress venfit-web`의 이벤트를 본다.
5. 그 주소로 포트 포워딩한다. 방법은 venfit-infra-customer README "팀원 접속"에 있다.

백엔드가 아직 없으면 화면은 열리고 `/api`만 503으로 답한다.

카나리 판정에 쓰는 Secret `es-canary-reader`는 아직 없고 오류율 질의는 자리값이다([apps/README.md](../README.md)).
