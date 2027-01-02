# 웹 탐색 서비스

공개 웹 페이지를 백엔드 대신 읽고(T-12), Tavily로 공개 웹을 검색한다(T-11). 코드는 venfit-backend의 `crawler/`에 있고 백엔드와 다른 이미지로 만든다. 아직 배포되지 않는다(Argo CD Application 없음).

## 부르는 길

백엔드만 `http://crawler.venfit-crawl.svc`(80 → 컨테이너 8092)로 부른다. 백엔드의 `CRAWLER_URL`에 이 주소를 넣는다.

이 서비스는 부른 쪽을 스스로 확인하지 않는다. **네트워크 정책이 유일한 확인이다.**

## 통신을 좁힌 이유

누가 만들었는지 모르는 페이지를 여는 파드다. 이 파드가 뚫려도 다른 파드로 넘어가지 못하게 한다. DB와 AWS 권한이 없고, 비밀 값은 Tavily 키 하나뿐이다.

| 방향 | 여는 것 |
|---|---|
| 받기 | 백엔드 파드에서 8092만 |
| 나가기 | DNS, 공개 인터넷 80·443(검색의 `api.tavily.com:443` 포함). VPC 안, 온프레미스, 메타데이터 주소, 다른 네임스페이스로는 나가지 못한다 |

정책은 `platform/overlays/customer-a/network-policies.yaml`의 `crawl-traffic`이다. 로그는 표준출력으로 남기고 Fluent Bit가 노드에서 모으므로 관측 도구로 나가는 길이 필요 없다. 같은 네임스페이스 안 통신은 공통 정책이 열어 두므로 **`venfit-crawl`에 다른 앱을 두지 않는다.**

## 비밀 값

- 파드의 `TAVILY_API_KEY`는 Secret `web-search`의 키 `api_key`에서 읽는다. Secret은 Secrets Manager `venfit-customer-a/web-search`를 가져온 것이다(`platform/overlays/customer-a/external-secrets.yaml`).
- 비밀 값 형식: `{"api_key": "<Tavily 키>"}`. 값은 배포 때 사람이 넣는다.
- 연결은 `optional: true`다. 값이 없어도 파드는 뜨고 검색(T-11)만 503으로 답한다. 페이지 읽기(T-12)는 그대로 동작한다.
- 모르는 페이지를 여는 파드에 들어가는 키라 **배포 전용 키**를 쓴다. 시험용 키와 나눠 두어, 새어 나가면 그 키만 폐기한다.
- 키를 바꾸면 Secret은 1시간 안에 바뀌지만 파드는 시작할 때만 읽으므로 파드를 다시 시작한다.
- 검색 주소(`TAVILY_URL`, 기본 `https://api.tavily.com`)와 국가(`TAVILY_COUNTRY`, 기본 `south korea`)는 앱 기본값을 쓴다.

## 크기

- 1개, 메모리 요청 256Mi·한도 512Mi. 앱은 읽기와 검색을 합쳐 동시에 8개를 받고(`FetchLimit.MAX_ACTIVE`), 넘으면 503으로 답한다.
- 메모리를 많이 쓰는 글 뽑기는 한 번에 하나씩 하고, 요소와 속성이 50만 개를 넘는 HTML은 422로 거절한다. 그래서 512MB 기준으로 맞춰져 있다(venfit-backend `crawler/README.md`).
- 앱의 동시 수나 글 뽑기 방식을 바꾸면 한도를 다시 잰다.

## 켜는 순서

1. venfit-infra-customer를 apply해 ECR 저장소 `crawler`를 만든다.
2. Jenkins 작업 `crawler`를 만들어 이미지를 빌드한다. venfit-backend `Jenkinsfile`의 `folders`에 `crawler`가 있어야 한다.
3. `kustomization.yaml`의 `ACCOUNT_ID`와 다이제스트를 바꾼다.
4. 앱이 동시에 받는 수와 위 메모리 한도가 맞는지 확인하고, Secrets Manager `venfit-customer-a/web-search`에 배포 전용 키를 넣는다.
5. `argocd/apps/crawler.yaml`을 더한다.

켜기 전에는 웹 페이지 읽기(T-12)와 웹 검색(T-11)이 503으로 답한다. 백엔드의 나머지 기능은 그대로 돈다.
