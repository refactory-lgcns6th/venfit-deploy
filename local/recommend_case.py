"""추천 연결 시험 자료(python local/stack.py recommend). 업체, 상품, 규격은 손으로 만든 가상 값이다.

같은 상품을 미러 표(PostgreSQL), 스펙 그래프(Neo4j), 검색 색인(Elasticsearch)에 같은 번호로 넣는다. 번호가 어긋나면 추천이 근거를 확인하지 못한다.
"""
import collections
import json

TENANT = "00000000-0000-4000-8000-0000000000c1"  # stack.compose.yaml의 TENANT_ID
INDEX = "venfit-listing-item"
BASE = 910_000_000  # 중앙에서 받은 자료와 겹치지 않는 번호
ITEM_CODE, ITEM_NAME = "MAT-100122", "카트리지 히터"  # VDF 시연 데이터의 품목
ASKED = [("직경", "mm", 10), ("정격 전압", "V", 220), ("소비 전력", "W", 500)]

# 규격 이름: 뜻, 그래프가 비교하는 물리량, 기본 단위로 바꾸는 배수
SPECS = {
    "직경": ("히터 몸통의 바깥지름", "length", 0.001),
    "정격 전압": ("히터에 거는 전압", "voltage", 1),
    "소비 전력": ("정격 전압에서 쓰는 전력", "power", 1),
    "Sheath Diameter": ("Outer diameter of the heater sheath", "length", 0.001),
    "Rated Voltage": ("Voltage the heater is designed for", "voltage", 1),
    "Wattage": ("Power the heater consumes at its rated voltage", "power", 1),
}
# 업체, 사업자번호, 영업 상태, 상품 이름, 상품 설명, 규격, 기대하는 결과(None이면 추천).
# 사업자번호 0000010xxx는 VDF에 등록된 거래처, 0000009xxx는 등록되지 않은 가상 업체다.
# 백엔드는 번호의 마지막 검증 숫자도 확인한다
VENDORS = [
    ("유니진공", "0000010148", "계속사업자", "카트리지 히터 φ10 220V 500W", "금형과 챔버를 데우는 봉 모양 카트리지 히터",
     [("직경", 10, "mm"), ("정격 전압", 220, "V"), ("소비 전력", 500, "W")], None),
    ("시험전열", "0000009108", "계속사업자", "Cartridge Heater 10mm 220V 500W", "봉 모양 카트리지 히터",
     [("Sheath Diameter", 10, "mm"), ("Rated Voltage", 220, "V"), ("Wattage", 500, "W")], None),
    ("서해케이블", "0000010094", "계속사업자", "카트리지 히터 φ10 110V 300W", "110V용 카트리지 히터",
     [("직경", 10, "mm"), ("정격 전압", 110, "V"), ("소비 전력", 300, "W")], "REQUIRED_UNMET"),
    ("시험히터", "0000009113", "폐업자", "카트리지 히터 φ10 220V 500W 국산", "봉 모양 카트리지 히터",
     [("직경", 10, "mm"), ("정격 전압", 220, "V"), ("소비 전력", 500, "W")], "CLOSED"),
    ("종합상사", "0000010207", "계속사업자", "카트리지 히터 φ10 220V 500W 단품", "봉 모양 카트리지 히터",
     [("직경", 10, "mm"), ("정격 전압", 220, "V"), ("소비 전력", 500, "W")], "ERP_RESTRICTED"),
    ("시험전선", "0000009127", "계속사업자", "카트리지 히터 연결용 내열 전선 1m", "카트리지 히터에 잇는 전선",
     [("정격 전압", 220, "V")], "ITEM_NOT_HANDLED"),
]
RECOMMENDED = sorted(name for name, *_, excluded in VENDORS if excluded is None)
EXCLUDED = dict(collections.Counter(v[-1] for v in VENDORS if v[-1]))


def listings():
    """(상품이자 업체의 번호, 업체 자료, [(규격 번호, 이름, 값, 단위)])"""
    for n, vendor in enumerate(VENDORS, 1):
        yield BASE + n, vendor, [(BASE + n * 100 + k, *spec) for k, spec in enumerate(vendor[5], 1)]


def q(value):
    return "'" + str(value).replace("'", "''") + "'"


def mirror_sql():
    """이미 있는 행은 그대로 둔다."""
    rows = [("source", f"{BASE}, '추천 연결 시험'"), ("graph_schema_version", f"{BASE}, 'local-recommend'"),
            ("listing (listing_id, source_id, source_listing_key)", f"{BASE}, {BASE}, 'local-recommend'"),
            ("evidence (evidence_id, source_id, captured_at, locator)", f"{BASE}, {BASE}, now(), '업체 정보'")]
    for i, (name, number, status, title, _, _, _), specs in listings():
        rows += [("listing_item (listing_item_id, listing_id, raw_item_name)", f"{i}, {BASE}, {q(title)}"),
                 ("evidence (evidence_id, source_id, captured_at, locator, listing_item_id)", f"{i}, {BASE}, now(), '상품 정보', {i}"),
                 ("vendor", f"{i}, {q(name)}, {BASE}"), ("business_registration", f"{q(number)}, {i}, {BASE}"),
                 ("business_status", f"{i}, {BASE}, {q(number)}, {q(status)}, now()"), ("source_vendor", f"{i}, {BASE}, {i}, {q(name)}"),
                 ("supply_relation (supply_relation_id, evidence_id, source_id, listing_id, listing_item_id, source_vendor_id, role_code, vendor_id)",
                  f"{i}, {i}, {BASE}, {BASE}, {i}, {i}, 'SELLER', {i}")]
        rows += [("product_spec", f"{key}, {i}, {BASE}, {q(spec)}, '{value} {unit}', '수치', '{{}}', {i}") for key, spec, value, unit in specs]
    # 추천을 저장할 때 적용한 공통 자료의 판본을 함께 남기므로 판본이 있어야 한다. 화면은 시각도 읽는다. 받은 자료가 있으면 그대로 쓴다
    version = f"""INSERT INTO venfit.app_config (config_key, tenant_id, value, updated_by)
  VALUES ('mirror/applied/aurora', '{TENANT}', jsonb_build_object('bundle_version', 1, 'data_as_of', now(), 'applied_at', now()), 'local') ON CONFLICT DO NOTHING;
"""
    return "".join(f"INSERT INTO common_mirror.{table} VALUES ({values}) ON CONFLICT DO NOTHING;\n" for table, values in rows) + version


def draft_sql(request_id, emp_no, delivery_date):
    """바로 제출할 수 있는 구매요청 초안. 채팅이 만드는 것과 같은 모양이다."""
    specs = {"category": [ITEM_NAME], "specList": [{"specName": n, "unit": u, "value": v} for n, u, v in ASKED]}
    raw = f"{ITEM_NAME} 2개. " + ", ".join(f"{n} {v}{u}" for n, u, v in ASKED)
    return f"""WITH c AS (INSERT INTO venfit.conversation (tenant_id, emp_no, channel, title, status)
  VALUES ('{TENANT}', {q(emp_no)}, 'REQUESTER', '추천 연결 시험', 'OPEN') RETURNING conversation_id),
p AS (INSERT INTO venfit.purchase_request (purchase_request_id, tenant_id, conversation_id, requester_emp_no, status)
  SELECT '{request_id}', '{TENANT}', conversation_id, {q(emp_no)}, 'CONFIRM_WAIT' FROM c RETURNING purchase_request_id)
INSERT INTO venfit.purchase_request_line (tenant_id, purchase_request_id, line_no, raw_text, item_name, erp_item_code, specs,
  requested_qty, requested_uom, erp_qty, erp_uom, requested_delivery_date, line_status)
SELECT '{TENANT}', purchase_request_id, 1, {q(raw)}, '{ITEM_NAME}', '{ITEM_CODE}', {q(json.dumps(specs, ensure_ascii=False))},
  2, 'EA', 2, 'EA', '{delivery_date}', 'READY' FROM p;
"""


def graph():
    """(Cypher 문장, 값). 모양은 venfit-agent의 tools/spec_compare.py와 같다. 이 시험이 넣은 값만 지우고 다시 넣는다."""
    values = []
    for i, _, specs in listings():
        for key, name, value, unit in specs:
            definition, quantity, factor = SPECS[name]
            values.append({"item": i, "name": name, "definition": definition, "number": value * factor, "quantity": quantity,
                           "value": {"listingItemId": i, "productSpecId": key, "evidenceId": i, "rawValue": f"{value} {unit}",
                                     "status": "읽음", "layout": "하나", "specType": "수치"}})
    return [("MATCH (v:SpecValue) WHERE v.listingItemId IN $items OPTIONAL MATCH (v)-[:HAS_NUMBER]->(n) DETACH DELETE v, n",
             {"items": [i for i, *_ in listings()]}),
            ("""UNWIND $values AS x
MERGE (i:ListingItem {listingItemId: x.item})
MERGE (s:Spec {specName: x.name}) ON CREATE SET s.definition = x.definition
MERGE (i)-[:HAS_SPEC]->(s)
CREATE (s)-[:HAS_VALUE]->(v:SpecValue)-[:HAS_NUMBER]->(:SpecNumber {role: '기본값', context: '', order: 0, quantity: x.quantity,
  bound: '', minValue: toFloat(x.number), maxValue: toFloat(x.number)})
SET v = x.value""", {"values": values})]


# 형은 venfit-backend의 T-07 시험(ItemSearchTests)과 같다. 클러스터에서 색인을 만드는 코드는 아직 없고 색인 이름도 임시다(venfit-backend#20)
MAPPING = {"settings": {"number_of_replicas": 0}, "mappings": {"properties": {
    "listing_item_id": {"type": "long"}, "term_id": {"type": "keyword"},
    "raw_item_name": {"type": "text"}, "definition": {"type": "text"}}}}


def documents():
    """색인에 넣을 (번호, 문서)"""
    return [(i, {"listing_item_id": i, "raw_item_name": v[3], "definition": v[4]}) for i, v, _ in listings()]
