#!/usr/bin/env bash
# check-delta.pl 시험: 통과해야 할 문장과 막아야 할 문장. 사용: bash apps/neo4j/tests/check-delta.sh
set -uo pipefail
cd "$(dirname "$0")" || exit 1
T="$(mktemp)"; trap 'rm -f "$T"' EXIT
bad=0 n=0
one() { # $1 기대(ok|no), $2 문장
  printf '%s\n' "$2" > "$T"; n=$((n + 1))
  if perl ../scripts/check-delta.pl "Part,Spec,부품" "HAS_SPEC,SAME_AS" "$T" 2>/dev/null; then got=ok; else got=no; fi
  [ "$got" = "$1" ] || { echo "기대 $1, 결과 $got: $2"; bad=$((bad + 1)); }
}
while IFS= read -r s; do [ -z "$s" ] || one ok "$s"; done <<'OK'
MERGE (p:Part {code: 'A-1'}) SET p.name = '볼트', p.load = 12.5;
MERGE (p:Part {code: "A-1"}) ON CREATE SET p.name = "x; DROP" ON MATCH SET p.n = 1;
MERGE (p:부품 {코드: 'A'}) SET p.이름 = '너트';
MATCH (p:Part {code: 'A-1'}), (s:Spec {key: 'd'}) MERGE (p)-[r:HAS_SPEC]->(s) SET r.value = 10, r.unit = 'mm';
MATCH (p:Part {code: 'A-1'}) DETACH DELETE p;
MATCH (p:Part) WHERE p.code = 'A' AND NOT p.old = true SET p.x = null;
CREATE INDEX part_code IF NOT EXISTS FOR (p:Part) ON (p.code);
CREATE INDEX hs IF NOT EXISTS FOR ()-[r:HAS_SPEC]-() ON (r.value);
MERGE (p:Part {note: 'it\'s // not a comment'}) SET p.k = 1;
// 설명 줄
OK
while IFS= read -r s; do [ -z "$s" ] || one no "$s"; done <<'NO'
CREATE (n:Part {code: 'x'});
MATCH (n) DETACH DELETE n;
MATCH (p:Part) DELETE p;
MATCH (p:Part) REMOVE p.name;
MERGE (p:Other {code: 'x'});
MATCH (p:Part) SET p:Other;
MATCH (p:Part), (s:Spec) MERGE (p)-[:OTHER]->(s);
MATCH (p:Part)-[r]->(s:Spec) SET r.x = 1;
MATCH (p:Part)--(s:Spec) SET p.x = 1;
LOAD CSV FROM 'http://x' AS row MERGE (p:Part {code: row[0]});
CALL dbms.components();
MATCH (p:Part) CALL { MATCH (q:Part) DETACH DELETE q };
MATCH (p:Part) SET p.x = randomUUID();
MATCH (p:Part) SET p.x = apoc.load.json('http://x');
MATCH (p:Part) FOREACH (x IN [1] | SET p.y = 1);
MERGE (p:Part {code: 'a'}); MATCH (q:Part) DETACH DELETE q;
MERGE (p:Part {code: 'a'})
MERGE (p:`Part` {code: 'a'});
MERGE (p:Part {code: '\u0027}) DETACH DELETE p //'});
MERGE (p:Part {code: 'a'}) /* x */ SET p.y = 1;
:source /etc/passwd
DROP INDEX part_code;
CREATE CONSTRAINT c FOR (p:Part) REQUIRE p.code IS UNIQUE;
MERGE (p:Part {code: $x});
MATCH (p:Part) RETURN p;
MERGE (p:Part {code: 'a});
NO
echo "문장 ${n}개, 어긋남 ${bad}개"
[ "$bad" -eq 0 ]
