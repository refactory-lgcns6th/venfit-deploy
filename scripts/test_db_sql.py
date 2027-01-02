#!/usr/bin/env python3
"""scripts/db_sql.py 시험. 합성 SQL만 쓰고 클러스터에는 접속하지 않는다."""
import tempfile
from pathlib import Path

from db_sql import changes, migrations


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
    put("05_dup.sql", "SELECT 5;\n")
    stops("같은 번호가 둘이면 멈춤", migrations, folder)
