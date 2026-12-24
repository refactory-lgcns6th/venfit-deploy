# 로컬 Neo4j

중앙 적재 코드(쓰기)와 조회 코드(읽기)를 노트북에서 시험할 때 쓴다. 레포 맨 위 폴더에서 실행한다.

```
cp local/.env.example local/.env     # 값을 채운다
docker compose --env-file versions.env --env-file local/.env -f local/compose.yaml up -d --wait
docker compose --env-file versions.env --env-file local/.env -f local/compose.yaml down      # 끄기
```

- 브라우저 화면 http://localhost:7474, 앱 주소 `bolt://localhost:7687`
- `down -v`는 데이터까지 지운다. 비밀번호를 바꿀 때도 이렇게 새로 만든다.
- 버전은 `versions.env` 한 곳에서 정한다. 고객사(EKS)·중앙(EC2)과 같다.
- **고객사와 다른 점**: 로컬은 쓰기가 된다. 읽기 전용에서 거부될 쿼리가 로컬에서는 통과할 수 있으므로, 조회 코드는 드라이버의 읽기 트랜잭션으로 부른다.
- 변경분 파일을 고객사 규칙으로 미리 검사하려면(라벨·관계 종류는 쉼표로):
  ```
  perl apps/neo4j/scripts/check-delta.pl "Part,Spec" "HAS_SPEC" delta-v2.cypher
  ```

## 로그인(Keycloak)

시연 서버와 같은 realm 파일([`demo/keycloak/`](../demo/keycloak/README.md))을 노트북에서 띄운다.

1. `local/.env`의 `KC_ADMIN_PASSWORD`와 클라이언트 비밀 값 3개를 채운다(`openssl rand -hex 24`).
2. `docker compose --env-file local/.env -f local/keycloak.compose.yaml up -d --wait`
3. 발급자는 `http://localhost:8180/realms/venfit-demo`다(시연은 `https://keycloak.demo.internal:8443/realms/venfit-demo`). 사용자 비밀번호를 정하는 명령은 realm README에 있다.
