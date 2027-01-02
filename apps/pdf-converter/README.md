# PDF 변환 서버

견적서 PDF를 글로 바꾼다(R-05). 코드는 venfit-agent에 있고 에이전트와 다른 이미지(`Dockerfile.converter`)로 만든다. 아직 배포되지 않는다(Argo CD Application 없음).

## 부르는 길

백엔드만 `http://pdf-converter.venfit-agent.svc/convert`(80 → 컨테이너 8000)로 부른다. `PDF_CONVERTER_URL`에는 `/convert` 없이 주소만 넣는다.

- 백엔드는 `PDF_CONVERTER_TOKEN_FILE`의 토큰을 `Authorization: Bearer`로 붙인다. 10분마다 바뀌므로 **부를 때마다 파일을 다시 읽는다.**
- 변환 서버가 토큰을 확인하는 방법은 에이전트와 같고([`apps/agent/README.md`](../agent/README.md)) audience만 `venfit-pdf-converter`다.

## 통신을 좁힌 이유

외부 업체가 보낸 파일을 여는 파드다. 이 파드가 뚫려도 다른 파드로 넘어가지 못하게 한다.

| 방향 | 여는 것 |
|---|---|
| 받기 | 백엔드 파드에서 8000만 |
| 나가기 | DNS, 바깥 443(토큰 확인용 공개 키). VPC 안, 온프레미스, 다른 파드로는 나가지 못한다 |

정책은 `platform/overlays/customer-a/network-policies.yaml`의 `pdf-converter-traffic`이다. 정책은 더해지기만 하므로 `venfit-agent`의 공통 정책 두 개는 이 파드를 뺀다. **라벨 `app.kubernetes.io/name: pdf-converter`를 바꾸면 이 제한이 풀린다.**

AWS 권한은 없다.

## 크기

- 1개, 메모리 요청 3Gi·한도 5Gi. 노드(8GiB) 하나에 이만큼 빈 자리가 있어야 뜬다. `Pending`이면 `kubectl -n venfit-agent describe pod`로 이유를 본다.
- 변환 중에 파드가 `OOMKilled`로 꺼지면 한도를 올리거나 앱의 쪽 크기 제한을 낮춘다.
- 늘리려면 `replicas`를 2 이상으로 바꾸고 영역 분산과 중단 예산을 더한다([`_template`](../_template/)).

## 켜는 순서

1. venfit-infra-customer를 apply해 ECR 저장소 `pdf-converter`를 만든다.
2. 이미지를 빌드해 `kustomization.yaml`의 `ACCOUNT_ID`와 다이제스트를 바꾼다.
3. `deployment.yaml`의 `CLUSTER_OIDC_ID`를 바꾼다. `apps/agent/rollout.yaml`과 같은 값이다.
4. `argocd/apps/pdf-converter.yaml`을 더한다.
5. 백엔드에 변환 서버를 부르는 코드(R-05)가 들어간 뒤 `QUOTE_EXTRACT_ENABLED`를 켠다. **먼저 켜면 백엔드가 뜨지 않는다.**
