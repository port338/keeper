"""CLI «Хранителя»: init / import-gedcom / add / list / verify / export.

    keeper init ~/keeper/archive.db --root ~/keeper/data
    keeper import-gedcom family.ged
    keeper add photos/2020 documents/passport.pdf
    keeper verify
    keeper export ~/keeper/package.zip
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

from . import gedcom as ged
from . import store

CONFIG_NAME = "keeper.json"


def _load_cfg(root: pathlib.Path) -> dict:
    path = root / CONFIG_NAME
    if not path.exists():
        print(f"нет {path}: сначала keeper init", file=sys.stderr)
        raise SystemExit(2)
    return json.loads(path.read_text(encoding="utf-8"))


def _open(root: pathlib.Path):
    cfg = _load_cfg(root)
    return store.connect(root / cfg["db"]), pathlib.Path(cfg["data"])


def cmd_init(args) -> int:
    root = pathlib.Path(args.root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    data = root / "data"
    data.mkdir(exist_ok=True)
    cfg = root / CONFIG_NAME
    if not cfg.exists():
        cfg.write_text(json.dumps({"db": "archive.db", "data": "data"}, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    conn = store.connect(root / "archive.db")
    conn.close()
    print(f"архив создан: {root}")
    print(f"  база:  {root / 'archive.db'}")
    print(f"  файлы: {data}")
    return 0


def cmd_import_gedcom(args) -> int:
    root = pathlib.Path(args.root).expanduser().resolve()
    conn, _ = _open(root)
    path = pathlib.Path(args.file).expanduser()
    text = path.read_text(encoding="utf-8", errors="replace")
    people, families = ged.parse(text)
    for p in people:
        conn.execute(
            "INSERT INTO person (gedcom_id, name, sex, birth_date, birth_place, death_date,"
            " death_place, note) VALUES (?,?,?,?,?,?,?,?)"
            " ON CONFLICT(gedcom_id) DO UPDATE SET name=excluded.name, sex=excluded.sex,"
            " birth_date=excluded.birth_date, birth_place=excluded.birth_place,"
            " death_date=excluded.death_date, death_place=excluded.death_place, note=excluded.note",
            (p.gedcom_id, p.name or "(без имени)", p.sex, p.birth_date, p.birth_place,
             p.death_date, p.death_place, p.note))
        row = conn.execute("SELECT id FROM person WHERE gedcom_id=?", (p.gedcom_id,)).fetchone()
        for kind, when, place in p.events:
            conn.execute("INSERT INTO person_event (person_id, kind, date, place) VALUES (?,?,?,?)",
                         (row["id"], kind, when, place))
    for f in families:
        def pid(ref: str):
            if not ref:
                return None
            r = conn.execute("SELECT id FROM person WHERE gedcom_id=?", (ref,)).fetchone()
            return r["id"] if r else None
        conn.execute(
            "INSERT INTO family (gedcom_id, husband_id, wife_id) VALUES (?,?,?)"
            " ON CONFLICT(gedcom_id) DO UPDATE SET husband_id=excluded.husband_id,"
            " wife_id=excluded.wife_id",
            (f.gedcom_id, pid(f.husband), pid(f.wife)))
    conn.commit()
    print(f"импортировано: людей {len(people)}, семей {len(families)}")
    return 0


def cmd_add(args) -> int:
    root = pathlib.Path(args.root).expanduser().resolve()
    conn, data = _open(root)
    # пути пользователя считаем от текущего каталога, а не от корня архива
    paths = [pathlib.Path(p).expanduser().resolve() for p in args.paths]
    added = store.add_paths(conn, data, paths)
    store.save_root(conn)
    total = conn.execute("SELECT COUNT(*) c FROM media").fetchone()["c"]
    print(f"добавлено файлов: {len(added)} (всего в архиве {total})")
    for e in added[:10]:
        print(f"  {e.kind:9} {e.rel_path}  {e.size} Б")
    if len(added) > 10:
        print(f"  … и ещё {len(added) - 10}")
    return 0


def cmd_list(args) -> int:
    root = pathlib.Path(args.root).expanduser().resolve()
    conn, _ = _open(root)
    people = conn.execute("SELECT name, birth_date, death_date FROM person ORDER BY name").fetchall()
    print(f"людей в архиве: {len(people)}")
    for p in people[:args.limit]:
        years = " — ".join(x for x in (p["birth_date"], p["death_date"]) if x) or "даты неизвестны"
        print(f"  {p['name']}  ({years})")
    if len(people) > args.limit:
        print(f"  … и ещё {len(people) - args.limit}")
    media = conn.execute("SELECT kind, COUNT(*) c, SUM(size) s FROM media GROUP BY kind").fetchall()
    if media:
        print("файлы:")
        for m in media:
            print(f"  {m['kind']:9} {m['c']:4} шт, {m['s'] / 1048576:.1f} МБ")
    return 0


def cmd_verify(args) -> int:
    root = pathlib.Path(args.root).expanduser().resolve()
    conn, data = _open(root)
    report = store.verify(conn, data)
    print(f"проверено файлов: {report['ok'] + len(report['missing']) + len(report['changed'])}")
    print(f"  целых:      {report['ok']}")
    print(f"  пропало:    {len(report['missing'])}")
    print(f"  изменилось: {len(report['changed'])}")
    for p in report["missing"][:10]:
        print(f"    нет файла: {p}")
    for p in report["changed"][:10]:
        print(f"    изменён:   {p}")
    print(f"корневой хеш (записан): {report['merkle_root_stored']}")
    print(f"корневой хеш (сейчас):  {report['merkle_root_computed']}")
    ok = not report["missing"] and not report["changed"] and report["merkle_match"] is not False
    print("ИТОГ: архив цел" if ok else "ИТОГ: есть расхождения")
    return 0 if ok else 1


def cmd_export(args) -> int:
    root = pathlib.Path(args.root).expanduser().resolve()
    conn, data = _open(root)
    out = pathlib.Path(args.out).expanduser()
    readme = (
        "ПАКЕТ НАСЛЕДИЯ\n\n"
        "Что внутри:\n"
        "  files/        — сами файлы (документы, фото, видео, аудио)\n"
        "  manifest.json — опись: путь, SHA-256, размер, тип каждого файла\n"
        "  MERKLE_ROOT.txt — корневой хеш всего архива\n\n"
        "Как проверить целостность через много лет:\n"
        "  1. Возьмите любую программу, считающую SHA-256 (например, sha256sum).\n"
        "  2. Сверьте хеши файлов с manifest.json.\n"
        "  3. Сложите корневой хеш так же, как это делает keeper verify.\n\n"
        "Форматы: manifest.json — это JSON (RFC 8259), читается любым языком.\n"
        "Родословная хранится отдельно в формате GEDCOM 5.5.1 (текстовый, стандарт).\n"
    )
    path = store.export_package(conn, data, out, readme)
    man = store.manifest(conn)
    print(f"пакет собран: {path}")
    print(f"  файлов: {man['count']}, объём: {man['total_size'] / 1048576:.1f} МБ")
    print(f"  корневой хеш: {man['merkle_root']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="keeper", description=__doc__)
    parser.add_argument("--root", default=".", help="каталог архива")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="создать архив")
    p.add_argument("--root", default=argparse.SUPPRESS)
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("import-gedcom", help="импортировать родословную")
    p.add_argument("file")
    p.add_argument("--root", default=argparse.SUPPRESS)
    p.set_defaults(func=cmd_import_gedcom)

    p = sub.add_parser("add", help="добавить файлы или каталоги")
    p.add_argument("paths", nargs="+")
    p.add_argument("--root", default=argparse.SUPPRESS)
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("list", help="что уже в архиве")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--root", default=argparse.SUPPRESS)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("verify", help="проверить целостность")
    p.add_argument("--root", default=argparse.SUPPRESS)
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("export", help="собрать пакет наследия")
    p.add_argument("out")
    p.add_argument("--root", default=argparse.SUPPRESS)
    p.set_defaults(func=cmd_export)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
