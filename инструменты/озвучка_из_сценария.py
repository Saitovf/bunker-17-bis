"""Достаёт реплики из сценария серии и раскладывает их для озвучки нейросетью.

Запуск (из папки «Бункер Мультик»):
    python инструменты/озвучка_из_сценария.py 02_Серия_1_Сценарий.md 1

Создаёт папку «Озвучка_Серия_<N>» рядом со сценарием:
    все_реплики.csv          — общая таблица в порядке сценария (открывается в Excel)
    по_персонажам/<ИМЯ>.csv  — реплики только одного персонажа
    по_персонажам/<ИМЯ>.txt  — те же реплики простым текстом, удобно вставлять в генератор

Формат реплик в сценарии: `ПЕРСОНАЖ (как сказать): текст`.
Строки ремарок `*[...]*` пропускаются. Разбор останавливается на «## Заметки для озвучки».
"""

import csv
import re
import sys
from pathlib import Path

# Латиница для имён аудиофайлов (кириллица в именах файлов ломает часть монтажек).
FILE_IDS = {
    "КУЗЬМИЧ": "KUZMICH",
    "ЗИНАИДА": "ZINAIDA",
    "ТЁМА": "TEMA",
    "ЭДУАРД": "EDUARD",
    "КАРИНА": "KARINA",
    "БЫЧОК": "BYCHOK",
    "ЛИЛИЯ": "LILIYA",
    "МУХИН": "MUHIN",
    "МАМА": "MAMA",
    "ПЫЛЕСОС": "PYLESOS",
    "МУЖЧИНА": "MUZHCHINA",
    "ВСЕ ХОРОМ": "VSE_HOROM",
    "ВАЛЕРА": "VALERA",
    "КОЗА": "KOZA",
}

# Ремарка → тег эмоции в квадратных скобках (английские теги понимает ElevenLabs v3).
# Ищем подстроку, поэтому «шёпот» ловит и «шёпотом».
EMOTION_TAGS = [
    ("шёпот", "whispers"),
    ("шепч", "whispers"),
    ("рыда", "crying"),
    ("всхлип", "sobbing"),
    ("плач", "crying"),
    ("шмыга", "sniffles"),
    ("в ужасе", "terrified"),
    ("в шоке", "shocked"),
    ("испуган", "scared"),
    ("нервно", "nervous"),
    ("задыха", "out of breath"),
    ("тяжело дыша", "out of breath"),
    ("бодро", "excited"),
    ("с восхищением", "excited"),
    ("с облегчением", "relieved"),
    ("грустно", "sad"),
    ("устало", "tired"),
    ("сочувств", "sympathetic"),
    ("виновато", "apologetic"),
    ("обиженно", "offended"),
    ("возмущ", "indignant"),
    ("визгл", "shrill"),
    ("торжествен", "solemn"),
    ("командн", "commanding"),
    ("жёстко", "stern"),
    ("загадочно", "mysterious"),
    ("медитатив", "calm"),
    ("тягуче", "calm"),
    ("спокойно", "calm"),
    ("ровно", "flat"),
    ("бархатно", "tender"),
    ("ласково", "sweet"),
    ("нежно", "sweet"),
    ("механическ", "robotic"),
    ("громко", "loud"),
    ("тонко", "high-pitched"),
    ("тихо", "quiet"),
]

DIALOGUE_RE = re.compile(r"^([А-ЯЁ][А-ЯЁ ]*[А-ЯЁ])\s*(?:\(([^)]*)\))?\s*:\s*(.+)$")
INLINE_REMARK_RE = re.compile(r"\(([^)]*)\)")
SCENE_RE = re.compile(r"^##\s+(СЦЕНА.*)$")
STOP_MARK = "## Заметки для озвучки"

HEADERS = [
    "№",
    "Сцена",
    "Персонаж",
    "Как сказать",
    "Текст для озвучки",
    "Текст с тегами эмоций",
    "Текст как в сценарии",
    "Имя аудиофайла",
    "Готово",
]


def tags_for(remark: str) -> list[str]:
    remark = remark.lower()
    found = []
    for key, tag in EMOTION_TAGS:
        if key in remark and tag not in found:
            found.append(tag)
    return found


def strip_markdown(text: str) -> str:
    return text.replace("**", "").replace("`", "").strip()


def tidy(text: str) -> str:
    """Склеивает паузы и многоточия в один вид: «...», «!..», «?..»."""
    text = text.replace("…", "...")
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.!?])", r"\1", text)
    text = re.sub(r"\.{2,}", "...", text)  # «насилия....» → «насилия...»
    text = re.sub(r"([!?])\.{2,}", r"\1..", text)  # «Везде!...» → «Везде!..»
    # Пробел после паузы внутри фразы; «...Ну дак» в начале реплики не трогаем.
    text = re.sub(r"(?<=[^\s.])(\.\.\.|[!?]\.\.)(?=[А-ЯЁA-Zа-яё])", r"\1 ", text)
    return text.strip()


def clean_for_voice(text: str) -> str:
    """Убирает внутренние ремарки в скобках; паузу превращает в многоточие."""

    def repl(m: re.Match) -> str:
        return " … " if "пауза" in m.group(1).lower() else " "

    return tidy(INLINE_REMARK_RE.sub(repl, strip_markdown(text)))


def with_tags(text: str, remark: str) -> str:
    """Тег эмоции в начале + внутренние ремарки как теги или паузы."""

    def repl(m: re.Match) -> str:
        inner = m.group(1)
        if "пауза" in inner.lower():
            return " … "
        t = tags_for(inner)
        return f" [{t[0]}] " if t else " "

    body = tidy(INLINE_REMARK_RE.sub(repl, strip_markdown(text)))
    lead = tags_for(remark)
    return (f"[{lead[0]}] " if lead else "") + body


def parse(script: str) -> list[dict]:
    rows: list[dict] = []
    scene = None
    last_speaker = None  # для продолжения реплики на следующей строке
    for raw in script.splitlines():
        line = raw.strip()
        if line.startswith(STOP_MARK):
            break
        m = SCENE_RE.match(line)
        if m:
            scene = m.group(1).strip()
            last_speaker = None
            continue
        if scene is None or not line:
            continue
        if line.startswith(("*[", "#", "|", "---", ">", "<!--")) or re.fullmatch(r"\*\*.*\*\*", line):
            last_speaker = None
            continue
        m = DIALOGUE_RE.match(line)
        if m:
            name, remark, text = m.group(1), (m.group(2) or "").strip(), m.group(3)
            last_speaker = (name, remark)
        elif last_speaker:
            # Продолжение монолога (абзац без имени сразу после реплики).
            name, remark = last_speaker
            text = line
        else:
            continue
        rows.append({"scene": scene, "name": name, "remark": remark, "text": text})
    return rows


def short_scene(title: str) -> str:
    m = re.match(r"СЦЕНА\s+([^.]+)\.?\s*(.*)", title)
    if not m:
        return title
    num, rest = m.group(1).strip(), m.group(2).strip()
    return f"{num}. {rest}" if rest else num


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit("Использование: python озвучка_из_сценария.py <сценарий.md> <номер серии>")
    build(Path(sys.argv[1]), int(sys.argv[2]))


def build(src: Path, ep: int) -> Path:
    """Создаёт папку «Озвучка_Серия_<ep>» рядом со сценарием и возвращает путь к ней."""
    rows = parse(src.read_text(encoding="utf-8"))

    out = src.parent / f"Озвучка_Серия_{ep}"
    per = out / "по_персонажам"
    per.mkdir(parents=True, exist_ok=True)

    table = []
    for i, r in enumerate(rows, 1):
        fid = FILE_IDS.get(r["name"], re.sub(r"\W+", "_", r["name"]))
        table.append(
            {
                "№": i,
                "Сцена": short_scene(r["scene"]),
                "Персонаж": r["name"],
                "Как сказать": r["remark"],
                "Текст для озвучки": clean_for_voice(r["text"]),
                "Текст с тегами эмоций": with_tags(r["text"], r["remark"]),
                "Текст как в сценарии": strip_markdown(r["text"]),
                "Имя аудиофайла": f"S{ep:02d}_{i:03d}_{fid}.mp3",
                "Готово": "",
            }
        )

    def write_csv(path: Path, data: list[dict]) -> None:
        # utf-8-sig + «;» — так русский Excel открывает файл двойным щелчком без кракозябр.
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=HEADERS, delimiter=";")
            w.writeheader()
            w.writerows(data)

    write_csv(out / "все_реплики.csv", table)

    by_name: dict[str, list[dict]] = {}
    for row in table:
        by_name.setdefault(row["Персонаж"], []).append(row)

    for name, data in by_name.items():
        write_csv(per / f"{name}.csv", data)
        lines = [f"# {name}: {len(data)} реплик, серия {ep}", ""]
        for row in data:
            note = f"  ({row['Как сказать']})" if row["Как сказать"] else ""
            lines.append(f"{row['Имя аудиофайла']}{note}")
            lines.append(row["Текст для озвучки"])
            lines.append("")
        (per / f"{name}.txt").write_text("\n".join(lines), encoding="utf-8")

    print(f"Реплик: {len(table)}")
    for name, data in sorted(by_name.items(), key=lambda kv: -len(kv[1])):
        print(f"  {name}: {len(data)}")
    print(f"Готово: {out}")
    return out


if __name__ == "__main__":
    main()
