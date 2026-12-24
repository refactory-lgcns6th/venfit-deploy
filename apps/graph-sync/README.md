# 배포 묶음 동기화 (graph-sync)

앱 코드는 백엔드 팀이 만든다. 여기는 일정, 권한, 설정값만 둔다. 이미지가 없어 `suspend: true`다.

## 이미지

- 업체 정보와 임베딩이 Parquet이라 이미지에 **DuckDB 또는 pyarrow**가 들어 있어야 한다. 쿠버네티스 Job은 이미지 다이제스트로만 실행한다.
- 다이제스트는 백엔드 팀이 준다. `kustomization.yaml`에 넣는 PR에서 `suspend`를 `false`로 바꾼다.

## 설정값

| 값 | 어디 | 내용 |
|---|---|---|
| `MANIFEST_ALG` | `config/bundle.env` | `ECDSA_SHA_256`(P-256, 서명은 DER) |
| `MANIFEST_KEY_ID` | `config/bundle.env` | 중앙 서명 키. **지금은 자리값** |
| `TERM_EMBEDDING_MODEL_ID`, `TERM_EMBEDDING_DIMENSION` | `config/bundle.env` | `amazon.titan-embed-text-v2:0`, `1024`. 12/27에 확정하고, 바뀌면 이 파일만 고친다 |
| 공개 키 | `config/public_key.pem` → `/etc/venfit/bundle/public_key.pem` | **지금은 자리값** |
| 중앙 주소, 고객사 키 | Secret `central` | `api_url`, `customer_id`, `customer_key` |

자리값은 중앙을 만든 뒤 사람이 넣는다. 공개 키는 비밀 값이 아니지만 **중앙 담당에게 직접 받은 값**인지 확인한다(배포 API가 준 값을 그대로 믿으면 서명 확인의 뜻이 없다). 사전 점검용으로 Secret `central`에 있는 `public_key_pem`과 같은 값이어야 한다.

## 순서

1. `GET /manifest` → `{payload, signature: {alg, key_id, value}}`. `alg`와 `key_id`가 설정값과 같은지 보고, base64를 푼 payload 바이트 **그대로** 서명을 확인한다. 틀리면 아무것도 바꾸지 않는다.
2. 데이터셋마다 저장해 둔 버전보다 새것만 `GET /files?key=`로 받고 `sha256`을 확인한다. 주소는 300초 동안만 쓸 수 있어 파일마다 받기 직전에 부른다.
3. `vendor`: 새로 시작하면 `vendor/full-vN.tar`, 아니면 `vendor/delta-vN.tar`를 순서대로(`<표>.upsert.parquet`, `<표>.delete.parquet`). `term_embedding`: 모델과 차원이 같을 때만 통째로 바꾼다.
4. `graph`: 파일과 payload를 mirror 버킷에 올리고 Neo4j를 하나씩 다시 띄운다. 순서와 형식은 [`apps/neo4j/README.md`](../neo4j/README.md).

밖으로 나가는 곳은 **중앙 배포 API 하나**다(파일은 그 API가 준 S3 서명 주소로 받는다). 네트워크 정책은 이름으로 막지 못해 HTTPS(443)까지만 좁힌다.
