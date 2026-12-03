"""Импорт GEDCOM 5.5.1 — минимально достаточный парсер.

Читаем то, что реально есть в файлах Gramps/MyHeritage: INDI (имя, пол, рождение, смерть, заметки),
FAM (муж, жена), а также вложенные события и заметки. Сложные конструкции (ASSO, _UID, медиа-ссылки)
пропускаем — они не нужны для MVP, но структура готова к расширению.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

LEVEL_RE = re.compile(r"^(\d+)\s+(?:(@[^@]+@)\s+)?([A-Za-z_]+)(?:\s+(.*))?$")


@dataclass
class Individual:
    gedcom_id: str
    name: str = ""
    sex: str = ""
    birth_date: str = ""
    birth_place: str = ""
    death_date: str = ""
    death_place: str = ""
    note: str = ""
    events: list[tuple[str, str, str]] = field(default_factory=list)


@dataclass
class Family:
    gedcom_id: str
    husband: str = ""
    wife: str = ""
    children: list[str] = field(default_factory=list)


def parse_date(value: str) -> str:
    """GEDCOM-даты: '12 JAN 1950', 'ABT 1900', 'BET 1900 AND 1910'.

    Возвращаем человекочитаемую строку, не выдумывая точность.
    """
    v = value.strip()
    months = {m: i for i, m in enumerate(
        ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}
    # Квалификаторы проверяем первыми: «ABT 1900» иначе распознается как «месяц ABT».
    upper = v.upper()
    for prefix, word in (("ABT", "около"), ("EST", "около"), ("CAL", "около"),
                         ("BEF", "до"), ("AFT", "после")):
        if upper.startswith(prefix + " "):
            return f"{word} {parse_date(v.split(maxsplit=1)[1])}"
    m = re.match(r"^(\d{1,2})\s+([A-Z]{3})\s+(\d{3,4})$", v.upper())
    if m:
        return f"{int(m.group(3)):04d}-{months.get(m.group(2), 0):02d}-{int(m.group(1)):02d}"
    m = re.match(r"^([A-Z]{3})\s+(\d{3,4})$", v.upper())
    if m:
        return f"{int(m.group(2)):04d}-{months.get(m.group(1), 0):02d}"
    m = re.match(r"^(\d{3,4})$", v)
    if m:
        return f"{int(m.group(1)):04d}"
    return v


def parse(text: str) -> tuple[list[Individual], list[Family]]:
    """Разбирает GEDCOM в список людей и семей.

    Учитываем реальную структуру: NAME/BIRT/DEAT — level 1, а DATE/PLAC — level 2.
    """
    individuals: dict[str, Individual] = {}
    families: dict[str, Family] = {}

    current = None   # Individual | Family
    context = ""     # последний тег уровня 1 внутри записи (NAME, BIRT, DEAT, ...)

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = LEVEL_RE.match(line)
        if not m:
            continue
        level = int(m.group(1))
        tag = m.group(3)
        value = (m.group(4) or "").strip()

        if level == 0:
            current, context = None, ""
            ref = m.group(2) or ""
            if tag == "INDI" and ref:
                current = individuals.setdefault(ref, Individual(gedcom_id=ref))
            elif tag == "FAM" and ref:
                current = families.setdefault(ref, Family(gedcom_id=ref))
            continue

        if current is None:
            continue

        if level == 1:
            context = tag
            if isinstance(current, Individual):
                if tag == "NAME" and value:
                    current.name = value
                elif tag == "SEX":
                    current.sex = value
                elif tag == "NOTE":
                    current.note = (current.note + " " + value).strip()
            else:
                if tag == "HUSB":
                    current.husband = value
                elif tag == "WIFE":
                    current.wife = value
                elif tag == "CHIL":
                    current.children.append(value)
            continue

        if level == 2:
            if isinstance(current, Individual):
                if context == "NAME" and tag in ("GIVN", "SURN"):
                    # явные части имени точнее, чем строка со слэшами
                    parts = [v for v in (current.name.replace("/", " ").split()) if v]
                    if value and value not in parts:
                        current.name = " ".join(parts + [value])
                elif context in ("BIRT", "DEAT", "MARR", "BURI"):
                    if tag == "DATE":
                        when = parse_date(value)
                        if context == "BIRT":
                            current.birth_date = when
                        elif context == "DEAT":
                            current.death_date = when
                        else:
                            current.events.append((context, when, ""))
                    elif tag == "PLAC":
                        if context == "BIRT":
                            current.birth_place = value
                        elif context == "DEAT":
                            current.death_place = value
                        elif current.events:
                            kind, when, _ = current.events[-1]
                            current.events[-1] = (kind, when, value)
            continue

    for ind in individuals.values():
        ind.name = re.sub(r"\s+", " ", ind.name.replace("/", " ")).strip()
    return list(individuals.values()), list(families.values())
