# Phoenix (LLM 추적)

에이전트의 LLM 호출을 단계별로 본다(걸린 시간, 토큰 수, 오류). 에이전트가 `http://phoenix.observability.svc:6006/v1/traces`로 바로 보내고, 기록은 Aurora의 DB `phoenix`에 30일 남는다.

**아직 배포되지 않는다(Argo CD Application 없음).** 버전이 정해지지 않아 이미지 자리를 0으로 채운 다이제스트로 두었다.

- 입력, 출력, 프롬프트 내용은 에이전트가 보내기 전에 가린다(`apps/agent/rollout.yaml`의 `OPENINFERENCE_HIDE_*`). 이 설정은 OpenInference 계측이 남기는 값에만 통한다. **LangChain 프롬프트 틀(`PromptTemplate`, `ChatPromptTemplate`)의 원문과 채운 값(`llm.prompt_template.*`)은 가리는 환경 변수가 없다.** 틀을 쓴다면 에이전트 코드에서 이 속성을 지워야 하고, 지워지는지 확인한 뒤 등록한다. 코드에서 직접 붙이는 속성이나 오류 메시지는 가려지지 않으므로 업무 내용을 넣지 않는다.
- 화면은 port-forward로만 본다. Ingress와 gRPC(4317)는 열지 않는다.

## 처음 켜는 순서

1. venfit-infra-customer README "앱 팀에 전달할 것"의 SQL로 DB `phoenix`와 계정 `venfit_phoenix`를 만든다.
2. 아래 "확인 필요"를 보고 버전을 정한다. `kustomization.yaml`에 다이제스트를 넣고 `argocd/apps/phoenix.yaml`을 더한다(`argocd/apps/valkey.yaml`을 본뜨고, 네임스페이스가 둘이라 `destination.namespace`는 뺀다).
   - 이때 ExternalSecret `phoenix-api-key`는 값이 없어 오류로 보인다. 5번 뒤에 정상이 된다.
3. `kubectl -n observability port-forward svc/phoenix 6006:6006`으로 화면(http://localhost:6006)을 열고 `admin@localhost`로 로그인한다. 비밀번호는 비밀 값 `venfit-customer-a/phoenix`의 `admin_initial_password`다. 처음 들어가면 비밀번호를 바꾸라고 한다. 바꾼 비밀번호는 비밀 값에 반영되지 않으니 담당자가 따로 보관한다.
4. 사람마다 계정을 만든다. 보기만 할 사람은 Viewer로 한다.
5. 시스템 API 키를 만들어 Secrets Manager `venfit-customer-a/phoenix-api-key`에 `{"api_key": "<키>"}`로 넣는다. 에이전트가 이미 떠 있으면 Secret이 생긴 뒤 파드를 다시 띄운다(환경 변수는 뜰 때만 읽는다).
6. 기본 보관 정책의 삭제 시각을 `0 1 * * 1-5`로 바꾼다. 시각은 UTC라서 평일 10:00(KST)이다. 처음 값 `0 0 * * 0`은 일요일 09:00(KST)이라 노드가 꺼져 있어 지워지지 않는다. 환경 변수로는 바꿀 수 없다.

## 확인 필요 (버전을 정할 때 그 버전 문서로)

| 무엇 | 지금 값과 근거 |
|---|---|
| 환경 변수 이름 | 2026-12-26에 원본 [config.py](https://github.com/Arize-ai/phoenix/blob/main/src/phoenix/config.py)에서 모두 확인했다. 정한 버전에도 있는지 본다 |
| 상태 확인 경로 | `/healthz`(살아 있음), `/readyz`(준비됨). 23.3.0으로 노트북에서 확인했다 |
| 실행 사용자 | 65532. 23.3.0 이미지는 root로 만들어졌지만 65532와 읽기 전용 디스크에서도 떴다. 이름이 `-nonroot`로 끝나는 이미지도 있다 |
| Aurora TLS | 23.3.0은 따로 정하지 않아도 TLS로 붙었다(TLS만 받는 PostgreSQL 16으로 확인). 다만 인증서는 확인하지 않는다. `PHOENIX_POSTGRES_*`로는 TLS 방식을 정할 수 없다. TLS를 꼭 쓰게 하거나 인증서를 확인하려면 `PHOENIX_SQL_DATABASE_URL`에 `sslmode`를 적어야 한다 |
| 자원 | 요청 100m·512Mi, 한도 1Gi는 자리값이다. 띄운 뒤 사용량을 보고 고친다 |
