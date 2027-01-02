#!/usr/bin/env python3
"""공개하지 않는 업무 표 SQL을 백엔드가 읽을 쿠버네티스 Secret으로 넣는다. 배포하는 사람이 실행한다.

  python scripts/db_sql.py --context <클러스터> <DB 설계 폴더>            무엇이 들어갈지 보기만 한다
  python scripts/db_sql.py --context <클러스터> <DB 설계 폴더> --apply    넣는다

폴더에서 02_*.sql, 03_*.sql, 04_*.sql(필수, DB v6.0)과 05_*.sql부터의 추가 파일, migrations/V<날짜와 번호 12자리>__*.sql(증분)을 읽는다.
01과 migrations/V4__*.sql 같은 중앙 DB용은 쓰지 않고 이름을 알린다. 그 밖의 이름이 migrations에 있으면 멈춘다.
이미 넣은 파일이 바뀌거나 빠지면 멈춘다. Flyway는 적용한 파일이 달라지면 백엔드를 띄우지 않는다.
"""
import argparse
import base64
import json
import re
import subprocess
import sys
from pathlib import Path

NAMESPACE, SECRET = "venfit-app", "backend-db-sql"  # apps/backend/rollout.yaml의 볼륨 db-sql과 같은 이름
# venfit-backend .github/scripts/db-sql.sh와 같은 이름. 바꾸면 이미 적용한 DB에서 백엔드가 뜨지 않는다
NAMES = {"02": "V202612290001__temp_mirror_v60.sql", "03": "V202612290002__temp_business_v60.sql",
         "04": "V202612290003__temp_login_v60.sql"}
VERSION = re.compile(r"-- Venfit DB v6\.0(\s|$)")  # 02~04와 증분의 첫 줄. DB 판이 바뀌면 위의 이름과 함께 바꾼다
INCREMENT = re.compile(r"V\d{12}__\w+\.sql", re.ASCII)  # 증분은 DB 설계의 파일 이름을 그대로 Flyway 이름으로 쓴다
CENTRAL = re.compile(r"V\d{1,3}__\w+\.sql", re.ASCII)  # 같은 폴더에 있는 중앙 DB용. 넣지 않는다
NUMBERED = "V20261229"  # 02~부터의 번호 파일. 증분보다 앞이라 새 DB에서는 먼저 돈다


def migrations(folder):
    """DB 설계 폴더의 SQL을 {Flyway 파일 이름: 내용}으로 돌려준다."""
    found = {}
    for path in sorted(Path(folder).glob("[0-9][0-9]_*.sql")):
        number = path.name[:2]
        if number < "02":
            continue
        if number in found:
            raise ValueError(f"{number}_*.sql이 둘 이상이다: {found[number].name}, {path.name}")
        found[number] = path
    missing = [f"{n}_*.sql" for n in NAMES if n not in found]
    if missing:
        raise ValueError(f"{folder}에 {', '.join(missing)}이 없다")
    increments = Path(folder, "migrations")
    if not increments.is_dir():
        raise ValueError(f"{folder}에 migrations 폴더가 없다. DB 설계 폴더를 통째로 받는다")
    odd = [p.name for p in sorted(increments.iterdir()) if p.suffix.lower() == ".sql"
           and not INCREMENT.fullmatch(p.name) and not CENTRAL.fullmatch(p.name)]
    if odd:
        raise ValueError(f"migrations의 파일 이름이 V<숫자 12자리>__<영문·숫자·밑줄>.sql이 아니다: {', '.join(odd)}")
    files = [(NAMES.get(n, f"{NUMBERED}{int(n) - 1:04d}__db_{n}.sql"), p, n in NAMES) for n, p in found.items()]
    files += [(p.name, p, True) for p in sorted(increments.glob("*.sql")) if INCREMENT.fullmatch(p.name)]
    versions = [name.split("__")[0] for name, _, _ in files]
    if len(set(versions)) != len(versions):
        raise ValueError("Flyway 번호가 겹친다: " + ", ".join(sorted(v for v in set(versions) if versions.count(v) > 1)))
    result = {}
    for name, path, versioned in files:
        # Flyway가 파일마다 트랜잭션을 연다. 줄바꿈을 맞춰 Windows에서 만들어도 같은 내용이 되게 한다
        text = re.sub(r"^(BEGIN|COMMIT);[ \t]*(\n|\Z)", "", path.read_text(encoding="utf-8"), flags=re.M)
        if not text.strip():
            raise ValueError(f"{path.name}이 비어 있다")
        if versioned and not VERSION.match(text):
            raise ValueError(f"{path.name}이 DB v6.0이 아니다. 첫 줄을 확인한다")
        result[name] = text.encode()
    return result


def skipped(folder):
    """읽지 않는 SQL 파일 이름. 빠뜨린 것을 알아볼 수 있게 화면에 알린다."""
    top = [p.name for p in Path(folder).glob("*.sql") if not re.match(r"\d\d_", p.name) or p.name < "02"]
    return sorted(top + [f"migrations/{p.name}" for p in Path(folder, "migrations").iterdir() if CENTRAL.fullmatch(p.name)])


def changes(old, new):
    """이미 넣은 파일은 그대로 두고 뒤에 더하기만 했는지 본다. 더한 파일 이름을 돌려준다."""
    broken = sorted(name for name in old if new.get(name) != old[name])
    if broken:
        raise ValueError("이미 넣은 파일이 바뀌었거나 빠졌다: " + ", ".join(broken)
                         + "\n고칠 내용은 새 번호의 SQL 파일로 더한다(apps/backend/README.md \"업무 표 SQL 넣기\")")
    added = sorted(set(new) - set(old))
    for numbered in (True, False):  # 번호 파일과 증분은 따로 본다. 증분을 넣은 뒤에도 05부터 더할 수 있다
        before, after = ([n for n in names if n.startswith(NUMBERED) == numbered] for names in (old, added))
        if before and after and min(after) < max(before):
            raise ValueError(f"{min(after)}의 번호가 이미 넣은 {max(before)}보다 앞이다. 더 큰 번호를 쓴다")
    return added


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder")
    parser.add_argument("--context", required=True, help="kubectl config get-contexts의 이름. 다른 클러스터에 넣지 않도록 꼭 적는다")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    def kubectl(*command, stdin=None):
        r = subprocess.run(["kubectl", "--context", args.context, "-n", NAMESPACE, *command], input=stdin, capture_output=True)
        if r.returncode:
            raise ValueError("kubectl 실패: " + r.stderr.decode(errors="replace").strip())
        return r.stdout

    new = migrations(args.folder)
    current = kubectl("get", "secret", SECRET, "--ignore-not-found", "-o", "json")
    old = {k: base64.b64decode(v) for k, v in (json.loads(current).get("data") or {}).items()} if current.strip() else {}
    added = changes(old, new)
    print(f"클러스터 {args.context}, {NAMESPACE}/{SECRET}")
    for name, content in sorted(new.items()):
        print(f"  {'추가' if name in added else '그대로'}  {name} ({len(content):,}바이트)")
    for name in skipped(args.folder):
        print(f"  쓰지 않음  {name}")
    if not added:
        print("바뀐 것이 없다")
    elif not args.apply:
        print("아직 넣지 않았다. 넣으려면 --apply를 붙인다")
    else:
        # 내용을 명령줄이나 임시 파일에 남기지 않고 표준 입력으로 넘긴다
        secret = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque", "metadata": {"name": SECRET, "namespace": NAMESPACE},
                  "data": {k: base64.b64encode(v).decode() for k, v in new.items()}}
        kubectl("replace" if current.strip() else "create", "-f", "-", stdin=json.dumps(secret).encode())
        print("넣었다. 백엔드가 떠 있으면 다시 띄운다(apps/backend/README.md)" if old else "넣었다")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (ValueError, OSError) as e:
        sys.exit(f"멈춤: {e}")
