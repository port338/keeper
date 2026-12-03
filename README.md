# Хранитель

**Личный архив жизни: документы, фото, видео, родословная — и передача доступа тем, кому нужно.**

[English](#english) · **Русский**

`keeper` собирает всё, что остаётся после человека и напоминает о его жизни: файлы, родословную,
истории. Каждый файл получает хеш, весь архив — один корневой хеш (дерево Меркла), который можно
распечатать и сверять раз в год. Родословная хранится в GEDCOM — формате, который понимают
Gramps, MyHeritage и Ancestry.

```
архив/                 keeper init
├── archive.db         люди, семьи, события, опись файлов
├── data/              сами файлы (документы, фото, видео, аудио)
├── keeper.json        настройки (путь к БД и к данным)
└── package.zip        «пакет наследия» — keeper export
```

## Зачем

Человек уходит, а вместе с ним — порядок вещей: где документы, какие счета, кто изображён на
фотографии 1962 года, что бабушка рассказывала о прадеде. Файлы есть, системы нет.

`keeper` даёт три вещи: **опись с доказательством целостности**, **родословную в открытом формате**
и **пакет, который можно открыть через сорок лет** — без нашего софта, по описанию внутри.

## Быстрый старт

```bash
pip install -e .

keeper init ~/архив
keeper import-gedcom family.ged          # из Gramps: Экспорт → GEDCOM
keeper add ~/фото ~/документы
keeper list
keeper verify                            # сверка хешей, корневой хеш
keeper export ~/архив/package.zip        # пакет наследия
```

`keeper verify` — самая важная команда: она показывает, что архив цел, и печатает корневой хеш.
Если хеш совпал с записанным на бумаге — данные не подменялись и не терялись.

## Что внутри пакета наследия

| Файл | Зачем |
|---|---|
| `files/…` | сами документы, фото, видео, аудио |
| `manifest.json` | опись: путь, SHA-256, размер, тип каждого файла |
| `MERKLE_ROOT.txt` | корневой хеш всего архива одной строкой |
| `README.txt` | как проверить целостность и какими форматами открывать |

`manifest.json` — обычный JSON (RFC 8259), читается любым языком и через десятилетия.
Родословная — GEDCOM 5.5.1, текстовый стандарт с 1980-х.

## Что уже работает

- импорт GEDCOM: люди, имена, пол, даты и места рождения/смерти, заметки, семьи;
- добавление файлов и каталогов с дедупликацией по хешу;
- дерево Меркла и проверка целостности (`verify` возвращает ненулевой код при расхождениях);
- сборка пакета наследия с описанием форматов;
- 7 тестов, без внешних зависимостей — только стандартная библиотека Python.

## Чего пока нет

- интерфейса (только CLI);
- «мёртвой руки» и доверенных лиц — следующий шаг;
- экспорта в HTML-таймлайн;
- работы с видео-метаданными (даты съёмки берутся из файла, если они есть).

## Юридическая рамка

Сервис — **технический**, а не завещание: он исполняет инструкцию владельца, но не заменяет
наследственное право. Подробный чек-лист вопросов к юристу — в `docs/legal.md`.

## Лицензия

MIT.

---

# English

**A personal life archive: documents, photos, video, family tree — and handing access to the people
who need it.**

`keeper` collects what a person leaves behind: files, genealogy, stories. Every file gets a hash,
the whole archive gets a single Merkle root you can print and re-check once a year. The family tree
is stored as GEDCOM — the format Gramps, MyHeritage and Ancestry understand.

## Why

When someone dies, the order of things dies with them: where the documents are, who is in that
1962 photograph, what grandma used to say about her grandfather. The files exist; the system
does not.

`keeper` provides three things: **an inventory with proof of integrity**, **a family tree in an open
format**, and **a package that can be opened forty years from now** — without our software, following
the instructions inside.

## Quick start

```bash
pip install -e .
keeper init ~/archive
keeper import-gedcom family.ged      # from Gramps: Export → GEDCOM
keeper add ~/photos ~/documents
keeper list
keeper verify                        # check hashes, print the Merkle root
keeper export ~/archive/package.zip  # the legacy package
```

## Inside the legacy package

`files/` (the data), `manifest.json` (path, SHA-256, size, type per file), `MERKLE_ROOT.txt`
(one line), `README.txt` (how to verify and which formats to use). The manifest is plain JSON;
the genealogy is GEDCOM 5.5.1 — a text standard since the 1980s.

## Status

Working: GEDCOM import, file ingestion with hash deduplication, Merkle tree and integrity check,
legacy package export, 7 tests, standard library only.

Not yet: UI, dead-man switch and trusted recipients, HTML timeline, video metadata.

## License

MIT.
