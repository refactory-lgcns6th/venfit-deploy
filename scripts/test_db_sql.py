#!/usr/bin/env python3
"""scripts/db_sql.py 시험. 합성 SQL만 쓰고 클러스터에는 접속하지 않는다."""
import tempfile
from pathlib import Path

from db_sql import changes, migrations, skipped


def stops(what, call, *args):
    try:
        call(*args)
    except ValueError:
        print("ok ", what)
        return
    raise SystemExit("실패 " + what)


def same(what, got, want):
    if got != want:
        raise SystemExit(f"실패 {what}: {got}")
    print("ok ", what)


with tempfile.TemporaryDirectory() as folder:
    def put(name, text):
        Path(folder, name).write_bytes(text.encode())

    put("01_central.sql", "SELECT 1;\n")
    head = "-- Venfit DB v6.0 · 시험\n"
    put("02_a.sql", "-- Venfit DB v6.0 · 시험\r\nBEGIN;\r\nSELECT 2;\r\nCOMMIT;")
    put("03_b.sql", head + "SELECT 3;\n")
    stops("필수 파일이 없으면 멈춤", migrations, folder)
    for old in ("SELECT 4;\n", "-- Venfit DB v5.7 · 시험\nSELECT 4;\n", "-- Venfit DB v6.01\nSELECT 4;\n"):
        put("04_c.sql", old)
        stops("v6.0이 아니면 멈춤", migrations, folder)
    put("04_c.sql", head + "SELECT 4;\n")
    stops("migrations 폴더가 없으면 멈춤", migrations, folder)
    Path(folder, "migrations").mkdir()
    first = migrations(folder)
    same("01은 빼고 02~04만", [n[:13] for n in first], ["V202612290001", "V202612290002", "V202612290003"])
    same("트랜잭션 줄과 CRLF 정리", first["V202612290001__temp_mirror_v60.sql"], head.encode() + b"SELECT 2;\n")
    same("처음에는 모두 추가", len(changes({}, first)), 3)
    same("그대로면 추가 없음", changes(first, first), [])
    stops("v5.6 이름으로 넣은 곳이면 멈춤", changes, {"V202612250001__temp_mirror_v56.sql": b"SELECT 2;\n"}, first)

    put("05_init.sql", "SELECT 5;\n")
    second = migrations(folder)
    same("05는 다음 번호", changes(first, second), ["V202612290004__db_05.sql"])
    stops("넣은 파일이 빠지면 멈춤", changes, second, first)
    put("07_late.sql", "SELECT 7;\n")
    third = migrations(folder)
    put("06_early.sql", "SELECT 6;\n")
    stops("넣은 번호보다 앞이면 멈춤", changes, third, migrations(folder))
    put("03_b.sql", head + "SELECT 33;\n")
    stops("넣은 파일이 바뀌면 멈춤", changes, third, migrations(folder))
    put("03_b.sql", head + "SELECT 3;\n")

    put("migrations/V4__central.sql", "SELECT 0;\n")
    put("migrations/V202612300001__inc.sql", "-- Venfit DB v6.0 · 시험\r\nBEGIN;\r\nSELECT 8;\r\nCOMMIT;\r\n")
    with_inc = migrations(folder)
    same("증분은 파일 이름 그대로", changes(first, with_inc)[-1], "V202612300001__inc.sql")
    same("증분도 트랜잭션 줄 정리", with_inc["V202612300001__inc.sql"], head.encode() + b"SELECT 8;\n")
    same("쓰지 않는 파일을 알림", skipped(folder), ["01_central.sql", "migrations/V4__central.sql"])
    for name in ["V202612300002__a-b.sql", "V20261230001__short.sql", "V2026123000021__long.sql", "v202612300002__lower.sql",
                 "V202612300002_one.sql", "V202612300002__한글.sql", "V202612300002__upper.SQL"]:
        put(f"migrations/{name}", head + "SELECT 8;\n")
        stops(f"증분 이름이 어긋나면 멈춤({name})", migrations, folder)
        Path(folder, "migrations", name).unlink()
    put("08_more.sql", "SELECT 8;\n")
    same("증분을 넣은 뒤에도 번호 파일을 더함", changes(with_inc, migrations(folder)), ["V202612290007__db_08.sql"])
    put("migrations/V202612290003__same.sql", head + "SELECT 9;\n")
    stops("Flyway 번호가 겹치면 멈춤", migrations, folder)
    Path(folder, "migrations/V202612290003__same.sql").rename(Path(folder, "migrations/V202701020001__inc2.sql"))
    last = migrations(folder)
    put("migrations/V202701010001__late.sql", head + "SELECT 10;\n")
    stops("넣은 증분보다 앞이면 멈춤", changes, last, migrations(folder))
    put("migrations/V202701010001__late.sql", "-- Venfit DB v7.0\nSELECT 10;\n")
    stops("증분이 v6.0이 아니면 멈춤", migrations, folder)
    Path(folder, "migrations/V202701010001__late.sql").unlink()

    put("05_dup.sql", "SELECT 5;\n")
    stops("같은 번호가 둘이면 멈춤", migrations, folder)
