# Neo4j (부품 스펙 그래프, 읽기 전용 사본 3개)

작업 지시 v10(2026-12-22). 그래프의 정본은 **중앙 RDS**, 원본 Neo4j는 중앙 EC2에 있다. 고객사에는 읽기 전용 사본만 둔다.

| 항목 | 값 |
|---|---|
| 이미지 | `neo4j:5.26.35-community` (다이제스트는 [`versions.env`](../../versions.env). 5의 장기 지원판. 중앙·로컬도 같은 값) |
| 파드 | 3개, 영역마다 1개. Community는 클러스터링이 없어 저마다 전체 사본을 갖는다 |
| 메모리 | 요청 2Gi, 한도 3Gi(힙 1GB, 페이지 캐시 512MB) |
| 저장소 | `emptyDir`. 파드가 새로 뜰 때마다 S3에서 다시 적재한다 |
| 주소 | `bolt://neo4j.venfit-app:7687` (`neo4j://`가 아니다. HTTP 7474는 끔) |
| 계정 | Secret `neo4j-auth`의 `username`, `password` |
| 접속 허용 | 라벨 `venfit.io/graph-query: "true"`가 있는 `venfit-app` 파드만 |

## 백엔드가 할 일

- 그래프를 조회하는 파드 틀에 라벨 `venfit.io/graph-query: "true"`를 단다.
- 드라이버는 **읽기 트랜잭션 함수**(`executeRead` 등 재시도가 있는 방식)를 쓴다. 롤링 재시작 때 끊긴 연결을 드라이버가 다시 맺는다.
- 쓰기는 서버가 거부한다(`server.databases.default_to_read_only=true`).

## 파드가 뜰 때 하는 일

1. `graph-fetch`(AWS CLI 이미지, Neo4j 이미지에는 AWS CLI가 없다): mirror 버킷 `graph/`에서 manifest와 파일을 받고 manifest 해시를 대조한다.
2. `graph-init`(Neo4j 이미지): 파일 해시와 버전 순서 확인 → 변경분 문장 검사 → 기준 덤프 적재 → 쓰기 모드로 잠깐 시작(127.0.0.1만) → 변경분 적용 → 인덱스 대기 → 노드·관계 수와 라벨 확인
3. `neo4j`: 읽기 전용으로 시작한다. bolt가 답하고 적용한 버전이 받은 manifest와 같아야 Ready가 된다.

하나라도 어긋나면 그 파드는 뜨지 않고, 롤링 재시작이면 나머지 두 파드가 옛 버전으로 계속 답한다.
첫 묶음이 `graph/`에 오기 전에는 세 파드가 모두 `Init` 상태로 기다린다.

## S3 `graph/` 형식 (중앙 배치 → graph-sync → 이 파드)

| 파일 | 내용 |
|---|---|
| `graph/base-vN.dump` | 기준 덤프(`neo4j-admin database dump neo4j`). 변경분이 10개를 넘거나 주 1회가 되면 새로 낸다 |
| `graph/delta-vN.cypher` | v(N-1) → vN 변경분 |
| `graph/manifest.json` | 아래 형식 |
| `graph/manifest.json.sha256` | 위 파일의 sha256(64자리). graph-sync가 서명 확인 뒤 만든다 |

```json
{
  "format": 1, "previous_version": 2, "version": 3, "base_version": 1,
  "base": {"key": "graph/base-v1.dump", "sha256": "..."},
  "deltas": [
    {"version": 2, "key": "graph/delta-v2.cypher", "sha256": "..."},
    {"version": 3, "key": "graph/delta-v3.cypher", "sha256": "..."}
  ],
  "labels": ["Part", "Spec"], "relationship_types": ["HAS_SPEC"],
  "node_count": 10, "relationship_count": 9
}
```

- `deltas`는 `base_version + 1`부터 `version`까지 하나도 빠지지 않아야 한다. 없으면 빈 목록.
- 노드·관계 수는 **변경분까지 모두 적용한 뒤**의 수다.

변경분 규칙(`scripts/check-delta.pl`이 검사, 예시는 `tests/check-delta.sh`)
- UTF-8, **한 줄에 한 문장**, `;`로 끝. `//`로 시작하는 설명 줄은 된다. 값 안의 줄바꿈은 `\n`으로 쓴다.
- `MERGE`, `SET`, `MATCH ... DETACH DELETE`, `CREATE INDEX <이름> IF NOT EXISTS`만. 함수, `CALL`, `LOAD CSV`, `REMOVE`, `UNWIND`, 백틱, `\u` 이스케이프는 안 된다.
- 노드에는 라벨을, 관계에는 종류를 꼭 쓴다. manifest의 `labels`·`relationship_types`에 있는 것만.

## graph-sync가 지킬 순서 (`apps/graph-sync/`, 앱은 백엔드 팀)

1. 배포 API에서 묶음을 받아 **KMS 공개 키로 서명을 확인**한다. 파일마다 해시도 본다.
2. 새 버전이면 mirror 버킷에 **덤프·변경분 → `manifest.json` → `manifest.json.sha256`** 순서로 올린다. 이미 올린 덤프·변경분은 같은 이름으로 덮지 않는다.
3. `GRAPH_RESTART_WINDOW`(예: `12:00-13:00`, 비우면 제한 없음) 안이면 StatefulSet `neo4j`의 `spec.template.metadata.annotations["venfit.io/graph-version"]`을 새 버전으로 patch한다. 파드가 하나씩 다시 뜬다. 시간 밖이면 다음 날 아침 노드가 켜질 때 적용된다.

## 확인

```
kubectl -n venfit-app get pods -l app.kubernetes.io/name=neo4j -o wide
kubectl -n venfit-app logs neo4j-0 -c graph-init
kubectl -n venfit-app rollout status statefulset/neo4j
```
