# Neo4j (부품 스펙 그래프, 읽기 전용 사본 3개)

작업 지시 v10(2026-12-22), 목록 형식은 v11. 그래프의 정본은 **중앙 RDS**, 원본 Neo4j는 중앙 EC2에 있다. 고객사에는 읽기 전용 사본만 둔다.

| 항목 | 값 |
|---|---|
| 이미지 | `neo4j:5.26.35-community` (다이제스트는 [`versions.env`](../../versions.env). 5의 장기 지원판. 중앙·로컬도 같은 값) |
| 파드 | 3개, 영역마다 1개. Community는 클러스터링이 없어 저마다 전체 사본을 갖는다 |
| 메모리 | 요청 2Gi, 한도 3Gi(힙 1GB, 페이지 캐시 512MB) |
| 저장소 | 파드마다 gp3 볼륨 10Gi. **노드가 꺼져도 그래프가 남고, 켜질 때 새 변경분만 넣는다** |
| 주소 | `bolt://neo4j.venfit-app:7687` (`neo4j://`가 아니다. HTTP 7474는 끔) |
| 계정 | Secret `neo4j-auth`의 `username`, `password` |
| 접속 허용 | 라벨 `venfit.io/graph-query: "true"`가 있는 `venfit-app` 파드만 |

## 백엔드가 할 일

- 그래프를 조회하는 파드 틀에 라벨 `venfit.io/graph-query: "true"`를 단다.
- 드라이버는 **읽기 트랜잭션 함수**(`executeRead` 등 재시도가 있는 방식)를 쓴다. 롤링 재시작 때 끊긴 연결을 드라이버가 다시 맺는다.
- 쓰기는 서버가 거부한다(`server.databases.default_to_read_only=true`).

## 파드가 뜰 때 하는 일

1. `graph-fetch`(AWS CLI 이미지, Neo4j 이미지에는 AWS CLI가 없다): mirror 버킷 `graph/`에서 manifest를 받아 해시를 대조하고, 디스크에 없는 파일만 받는다.
2. `graph-init`(Neo4j 이미지): 파일 해시와 버전 순서를 확인하고, 디스크에 넣은 목록(`/data/graph-applied`)과 manifest를 비교한다.
   - **새 변경분이 없으면** 바로 끝난다(Neo4j를 띄우지 않는다).
   - **새 변경분이 있으면** 문장 검사 → 쓰기 모드로 잠깐 시작(127.0.0.1만) → 새 변경분만 적용 → 인덱스 대기 → 노드·관계 수와 라벨 확인.
   - **처음이거나, 기준 덤프가 바뀌었거나, 앞 적용이 끝나지 못했으면** 기준 덤프부터 다시 넣는다. 덤프도 디스크에 남아 있어 다시 받지 않는다.
3. `neo4j`: 읽기 전용으로 시작한다. bolt가 답하고 적용한 버전이 받은 manifest와 같아야 Ready가 된다.

하나라도 어긋나면 그 파드는 뜨지 않고, 롤링 재시작이면 나머지 두 파드가 옛 버전으로 계속 답한다.
첫 묶음이 `graph/`에 오기 전에는 세 파드가 모두 `Init` 상태로 기다린다.
계정은 파드가 뜰 때마다 Secret `neo4j-auth`로 새로 만든다. 비밀번호를 바꾸면 파드를 다시 시작한다.

## 처음 설치할 때: 그 시점의 중앙 그래프를 넣는다

기준 덤프는 **고객사에 처음 설치할 때 한 번** 만든다. 그 뒤로는 변경분만 보낸다(주기적으로 새 덤프를 내지 않는다. 사용자 결정 2026-12-22).

1. (중앙) 중앙 Neo4j를 멈추고 덤프를 뜬다. 지금 버전이 N이면 이름은 `base-vN.dump`다.
2. (중앙) `datasets.graph.full.version`이 N이고 `deltas`가 빈 목록인 배포 묶음 목록을 만들어 서명한다.
3. (고객사 설치 담당) 서명과 해시를 확인한 뒤 payload를 `manifest.json`으로 저장하고 아래 순서로 올린다. `graph-sync` 앱이 나오면 이 일도 앱이 한다.
   ```
   aws s3 cp base-vN.dump         s3://<mirror 버킷>/graph/base-vN.dump
   aws s3 cp manifest.json        s3://<mirror 버킷>/graph/manifest.json
   aws s3 cp manifest.json.sha256 s3://<mirror 버킷>/graph/manifest.json.sha256
   ```
4. 다음 변경분은 `delta-v(N+1).cypher`부터 이어진다. manifest의 `full`은 그대로 두고 `deltas`에 더한다.

S3의 기준 덤프와 변경분은 지우지 않는다. 볼륨이 고장 나 새로 만들어지면 여기서 처음부터 다시 채운다.

## S3 `graph/` 형식 (중앙 배치 → graph-sync → 이 파드)

| 파일 | 내용 |
|---|---|
| `graph/base-vN.dump` | 기준 덤프(`neo4j-admin database dump neo4j`). 고객사 첫 설치 때 한 번. 새로 내면(변경분이 아주 많이 쌓였을 때 등) 파드가 알아서 처음부터 다시 넣는다 |
| `graph/delta-vN.cypher` | v(N-1) → vN 변경분 |
| `graph/manifest.json` | 아래 형식 |
| `graph/manifest.json.sha256` | 위 파일의 sha256(64자리). graph-sync가 서명 확인 뒤 만든다 |

`manifest.json`은 중앙이 서명한 **배포 묶음 목록 v2의 payload 바이트를 그대로** 저장한 것이다(작업 지시 v11, 형식 정본은 venfit-infra-central README). 다시 정렬하거나 줄이지 않는다. 이 파드는 `datasets.graph`만 본다.

```json
{
  "bundle_version": 12, "created_at": "2027-01-11T18:00:00Z", "schemas": [],
  "datasets": {
    "vendor": {"full": {}, "deltas": []},
    "graph": {
      "full": {"version": 1, "key": "graph/base-v1.dump", "sha256": "...",
               "labels": ["Part", "Spec"], "relationship_types": ["HAS_SPEC"],
               "node_count": 8, "relationship_count": 3},
      "deltas": [
        {"version": 2, "key": "graph/delta-v2.cypher", "sha256": "...", "node_count": 9, "relationship_count": 4},
        {"version": 3, "key": "graph/delta-v3.cypher", "sha256": "...", "node_count": 9, "relationship_count": 4}
      ]
    },
    "term_embedding": {"full": {}}
  }
}
```

- 그래프 버전은 `bundle_version`이 아니라 `datasets.graph` 마지막 변경분의 `version`이다(변경분이 없으면 `full.version`).
- `deltas`는 `full.version + 1`부터 하나도 빠지지 않고 순서대로여야 한다. 없으면 빈 목록.
- `deltas[]`의 노드·관계 수는 **그 변경분까지 적용한 뒤**의 수다. 여러 개를 한꺼번에 넣으면 마지막 것의 수와 대조한다.
- 적용 순서: 디스크의 버전 파일 확인 → 변경분을 순서대로 → 수 대조 → 어긋나면 표시를 지우고 다음 시도에서 기준 덤프부터.
- `labels`·`relationship_types`는 `full`에만 있다. 변경분이 새 라벨을 쓰려면 `full`의 목록에 먼저 있어야 한다.

변경분 규칙(`scripts/check-delta.pl`이 검사, 예시는 `tests/check-delta.sh`)
- UTF-8, **한 줄에 한 문장**, `;`로 끝. `//`로 시작하는 설명 줄은 된다. 값 안의 줄바꿈은 `\n`으로 쓴다.
- `MERGE`, `SET`, `MATCH ... DETACH DELETE`, `CREATE INDEX <이름> IF NOT EXISTS`만. 함수, `CALL`, `LOAD CSV`, `REMOVE`, `UNWIND`, 백틱, `\u` 이스케이프는 안 된다.
- 노드에는 라벨을, 관계에는 종류를 꼭 쓴다. manifest `full`의 `labels`·`relationship_types`에 있는 것만.

## graph-sync가 지킬 순서 (`apps/graph-sync/`, 앱은 백엔드 팀)

1. 배포 API에서 묶음을 받아 **KMS 공개 키로 서명을 확인**한다. 파일마다 해시도 본다.
2. 그래프 새 버전이면 mirror 버킷에 **덤프·변경분 → `manifest.json` → `manifest.json.sha256`** 순서로 올린다. 이미 올린 덤프·변경분은 같은 이름으로 덮지 않는다.
3. `GRAPH_RESTART_WINDOW`(예: `12:00-13:00`, 비우면 제한 없음) 안이면 StatefulSet `neo4j`의 `spec.template.metadata.annotations["venfit.io/graph-version"]`을 새 버전으로 patch한다. 파드가 하나씩 다시 뜬다. 시간 밖이면 다음 날 아침 노드가 켜질 때 적용된다.

## 확인

```
kubectl -n venfit-app get pods -l app.kubernetes.io/name=neo4j -o wide
kubectl -n venfit-app logs neo4j-0 -c graph-init
kubectl -n venfit-app rollout status statefulset/neo4j
```

파드 하나의 그래프를 일부러 처음부터 다시 채우려면(데이터가 의심스러울 때) 한 개씩 한다. 나머지 두 개가 계속 답한다.

```
kubectl -n venfit-app delete pvc data-neo4j-0 --wait=false
kubectl -n venfit-app delete pod neo4j-0
```

볼륨은 처음 만든 영역에 묶인다. 그 영역이 멈추면 그 파드는 기다리고, 나머지 두 개가 답한다. 볼륨은 StatefulSet을 지워도 남으므로 정리할 때는 PVC까지 지운다(venfit-infra-customer `90_destroy.sh`가 모든 PVC를 지운다).
