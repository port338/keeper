import json

import pytest

from keeper import gedcom, store


SAMPLE_GED = """0 HEAD
1 SOUR Gramps
1 GEDC
2 VERS 5.5.1
0 @I1@ INDI
1 NAME Иван /Петров/
2 GIVN Иван
2 SURN Петров
1 SEX M
1 BIRT
2 DATE 12 JAN 1950
2 PLAC Москва
1 DEAT
2 DATE 3 MAR 2020
2 PLAC Москва
1 NOTE Любил рыбалку.
0 @I2@ INDI
1 NAME Мария /Петрова/
1 SEX F
1 BIRT
2 DATE ABT 1955
0 @F1@ FAM
1 HUSB @I1@
1 WIFE @I2@
1 CHIL @I3@
"""


def test_parse_people_and_family():
    people, families = gedcom.parse(SAMPLE_GED)
    assert len(people) == 2
    ivan = next(p for p in people if "Иван" in p.name)
    assert ivan.sex == "M"
    assert ivan.birth_date == "1950-01-12"
    assert ivan.birth_place == "Москва"
    assert ivan.death_date == "2020-03-03"
    assert "рыбалку" in ivan.note
    assert len(families) == 1
    assert families[0].husband == "@I1@"


def test_parse_date_variants():
    assert gedcom.parse_date("12 JAN 1950") == "1950-01-12"
    assert gedcom.parse_date("JAN 1950") == "1950-01"
    assert gedcom.parse_date("1950") == "1950"
    assert gedcom.parse_date("ABT 1900") == "около 1900"


def test_merkle_root_is_stable_and_order_independent():
    a = store.merkle_root(["aa", "bb", "cc"])
    b = store.merkle_root(["cc", "aa", "bb"])
    assert a == b
    assert a != store.merkle_root(["aa", "bb"])
    assert store.merkle_root([]) == store.merkle_root([])


def test_add_and_verify_roundtrip(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "photo.jpg").write_bytes(b"fake-jpeg")
    (data / "scan.pdf").write_bytes(b"fake-pdf")

    conn = store.connect(tmp_path / "a.db")
    added = store.add_paths(conn, data, [data])
    assert len(added) == 2
    store.save_root(conn)

    report = store.verify(conn, data)
    assert report["ok"] == 2
    assert report["missing"] == [] and report["changed"] == []
    assert report["merkle_match"] is True

    (data / "photo.jpg").write_bytes(b"changed")
    report = store.verify(conn, data)
    assert report["changed"] == ["photo.jpg"]


def test_missing_file_is_reported(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "a.txt").write_text("x", encoding="utf-8")
    conn = store.connect(tmp_path / "a.db")
    store.add_paths(conn, data, [data])
    (data / "a.txt").unlink()
    report = store.verify(conn, data)
    assert report["missing"] == ["a.txt"]


def test_export_package_contents(tmp_path):
    import zipfile

    data = tmp_path / "data"
    data.mkdir()
    (data / "doc.pdf").write_bytes(b"pdf")
    conn = store.connect(tmp_path / "a.db")
    store.add_paths(conn, data, [data])
    store.save_root(conn)

    out = tmp_path / "pkg.zip"
    store.export_package(conn, data, out, "readme")
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        assert "manifest.json" in names
        assert "MERKLE_ROOT.txt" in names
        assert "README.txt" in names
        assert any(n.startswith("files/") for n in names)
        man = json.loads(z.read("manifest.json"))
        assert man["count"] == 1
        assert man["merkle_root"] == z.read("MERKLE_ROOT.txt").decode().strip()


def test_cli_init_import_list(tmp_path, monkeypatch, capsys):
    from keeper import cli

    root = tmp_path / "arch"
    assert cli.main(["init", "--root", str(root)]) == 0
    ged_file = tmp_path / "f.ged"
    ged_file.write_text(SAMPLE_GED, encoding="utf-8")
    assert cli.main(["--root", str(root), "import-gedcom", str(ged_file)]) == 0
    assert cli.main(["--root", str(root), "list"]) == 0
    out = capsys.readouterr().out
    assert "людей в архиве: 2" in out
    assert "Иван Петров" in out
