"""Собирает готовый сценарий серии из заготовки по итогам зрительского голосования.

Примеры (из папки «Бункер Мультик»):

    # Проверить заготовку и собрать ВСЕ варианты для чтения (по одному на каждого изгнанного):
    python инструменты/собрать_серию.py 04_Серия_2_ЗАГОТОВКА.md --все

    # Опрос закрыт, выгнали Мухина — собрать серию и сразу таблицу для озвучки:
    python инструменты/собрать_серию.py 04_Серия_2_ЗАГОТОВКА.md МУХИН --голосов 1250 --процент 41 --комментарий "Он съел склад" --озвучка

Метки в заготовке (каждая на отдельной строке, в markdown они невидимы):

    <!-- В БУНКЕРЕ: ЗИНАИДА, ЭДУАРД, ... -->   кто может быть изгнан в этой серии
    <!-- ЕСЛИ ОСТАЛСЯ: КАРИНА, МУХИН -->      блок остаётся, только если ВСЕ перечисленные в бункере
    <!-- ЕСЛИ ИЗГНАН: КАРИНА -->              блок остаётся, только если изгнали именно этого героя
    <!-- ТОЛЬКО В ЗАГОТОВКЕ -->               блок всегда вырезается (инструкции для автора)
    <!-- КОНЕЦ -->                            закрывает ближайший блок (блоки можно вкладывать)
    <!-- ПОСЛЕ ИЗГНАНИЯ -->                   с этого места герой уже ушёл: скрипт проверяет,
                                              что его реплики и упоминания спрятаны в блоки

Заглушки {ГОЛОСОВ}, {ПРОЦЕНТ}, {КОММЕНТАРИЙ} заменяются значениями из параметров.
"""

import argparse
import importlib.util
import re
import sys
from pathlib import Path

MARK_RE = re.compile(r"^<!--\s*(.+?)\s*-->$")
SPEAKER_RE = re.compile(r"^([А-ЯЁ][А-ЯЁ ]*[А-ЯЁ])\s*(?:\([^)]*\))?\s*:")

# Как героя называют в тексте: по этим основам ищем упоминания.
MENTIONS = {
    "ЗИНАИДА": ["Зинаид", "Штык", "ЗИНАИД", "ШТЫК"],
    "ЭДУАРД": ["Эдуард", "ЭДУАРД"],
    "КАРИНА": ["Карин", "Вольт", "КАРИН"],
    "БЫЧОК": ["Бычок", "Бычк", "Бычков", "БЫЧК", "БЫЧОК"],
    "ЛИЛИЯ": ["Лили", "Звёздн", "Козлов", "ЛИЛИ"],
    "МУХИН": ["Мухин", "Святослав", "МУХИН"],
}

PLACEHOLDERS = ("{ГОЛОСОВ}", "{ПРОЦЕНТ}", "{КОММЕНТАРИЙ}")


def with_word(number: str | None, one: str, few: str, many: str) -> str | None:
    """«41» → «41 процент», «42» → «42 процента», «45» → «45 процентов», «41,5» → «41,5 процента»."""
    if number is None:
        return None
    raw = number.strip().replace(" ", "")
    if not re.fullmatch(r"\d+", raw):
        return f"{number.strip()} {few}"  # дробные: «41,5 процента»
    n = int(raw)
    if n % 10 == 1 and n % 100 != 11:
        word = one
    elif 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        word = few
    else:
        word = many
    return f"{number.strip()} {word}"


class TemplateError(Exception):
    pass


def parse_mark(line: str):
    """Возвращает (вид, [имена]) для строки-метки или None."""
    m = MARK_RE.match(line.strip())
    if not m:
        return None
    body = m.group(1)
    for kind in ("ЕСЛИ ОСТАЛСЯ", "ЕСЛИ ИЗГНАН", "В БУНКЕРЕ"):
        if body.startswith(kind + ":"):
            names = [n.strip().upper() for n in body[len(kind) + 1 :].split(",") if n.strip()]
            return kind, names
    if body in ("КОНЕЦ", "ТОЛЬКО В ЗАГОТОВКЕ", "ПОСЛЕ ИЗГНАНИЯ"):
        return body, []
    return None


def read_cast(lines: list[str]) -> list[str]:
    for line in lines:
        mark = parse_mark(line)
        if mark and mark[0] == "В БУНКЕРЕ":
            return mark[1]
    raise TemplateError("В заготовке нет метки <!-- В БУНКЕРЕ: ... --> со списком героев.")


def check_template(lines: list[str], cast: list[str]) -> tuple[list[str], list[str]]:
    """Статическая проверка заготовки.

    Ошибки: несбалансированные метки, неизвестные имена, реплика героя после
    изгнания вне блока, гарантирующего, что он в бункере.
    Предупреждения: упоминание героя после изгнания вне такого блока
    (часто это нормально, но стоит перечитать).
    """
    errors, warnings = [], []
    stack: list[tuple[str, list[str], int]] = []
    after_exile = False
    for no, line in enumerate(lines, 1):
        if line.startswith("## Заметки"):
            after_exile = False  # заметки для озвучки — не сюжет, упоминания там нормальны
        mark = parse_mark(line)
        if mark:
            kind, names = mark
            if kind == "КОНЕЦ":
                if not stack:
                    errors.append(f"строка {no}: лишний <!-- КОНЕЦ -->")
                else:
                    stack.pop()
            elif kind == "ПОСЛЕ ИЗГНАНИЯ":
                if stack:
                    errors.append(f"строка {no}: ПОСЛЕ ИЗГНАНИЯ внутри блока")
                after_exile = True
            elif kind in ("ЕСЛИ ОСТАЛСЯ", "ЕСЛИ ИЗГНАН", "ТОЛЬКО В ЗАГОТОВКЕ"):
                for n in names:
                    if n not in cast:
                        errors.append(f"строка {no}: «{n}» нет в списке В БУНКЕРЕ")
                if kind == "ЕСЛИ ИЗГНАН" and len(names) != 1:
                    errors.append(f"строка {no}: в ЕСЛИ ИЗГНАН должно быть ровно одно имя")
                stack.append((kind, names, no))
            continue
        if not after_exile:
            continue

        def guaranteed(name: str) -> bool:
            # Герой точно в бункере (или это сцена с ним как с изгнанным).
            return any(
                (k == "ЕСЛИ ОСТАЛСЯ" and name in ns) or (k == "ЕСЛИ ИЗГНАН" and ns == [name])
                for k, ns, _ in stack
            )

        stripped = line.strip()
        sp = SPEAKER_RE.match(stripped)
        if sp and sp.group(1) in cast and not guaranteed(sp.group(1)):
            errors.append(f"строка {no}: реплика {sp.group(1)} не защищена блоком ЕСЛИ ОСТАЛСЯ: {stripped[:70]}")
        for name, stems in MENTIONS.items():
            if name not in cast or guaranteed(name):
                continue
            body = stripped[sp.end():] if sp else stripped
            if any(s in body for s in stems):
                warnings.append(f"строка {no}: упомянут {name} вне блока: {stripped[:90]}")
    for kind, names, no in stack:
        errors.append(f"строка {no}: блок {kind} {', '.join(names)} не закрыт <!-- КОНЕЦ -->")
    return errors, warnings


def assemble(lines: list[str], cast: list[str], exiled: str, values: dict[str, str]) -> str:
    out: list[str] = []
    keep_stack: list[bool] = []
    for line in lines:
        mark = parse_mark(line)
        if mark:
            kind, names = mark
            if kind == "КОНЕЦ":
                keep_stack.pop()
            elif kind == "ЕСЛИ ОСТАЛСЯ":
                keep_stack.append(exiled not in names)
            elif kind == "ЕСЛИ ИЗГНАН":
                keep_stack.append(names == [exiled])
            elif kind == "ТОЛЬКО В ЗАГОТОВКЕ":
                keep_stack.append(False)
            continue  # сами метки в готовый сценарий не попадают
        if all(keep_stack):
            out.append(line)

    text = "\n".join(out)
    for key, val in values.items():
        if val is not None:
            text = text.replace(key, val)
    # Убираем лишние пустые строки и двойные разделители, оставшиеся от вырезанных блоков.
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"(\n---\n)(\s*\n---\n)+", r"\1", text)
    return text.strip() + "\n"


def check_assembled(text: str, exiled: str) -> list[str]:
    """Финальная проверка: после сцены изгнания изгнанный говорит только в сцене после титров."""
    problems = []
    scene = ""
    state = "до"  # до сцены изгнания → «изгнание» → «после»
    for no, line in enumerate(text.splitlines(), 1):
        if line.startswith("## СЦЕНА"):
            scene = line
            if "ИЗГНАНИЕ" in line:
                state = "изгнание"
            elif state != "до":
                state = "после"
            continue
        sp = SPEAKER_RE.match(line.strip())
        if state == "после" and sp and sp.group(1) == exiled and "ПОСЛЕ ТИТРОВ" not in scene:
            problems.append(f"строка {no}: {exiled} говорит после изгнания ({scene[3:]}): {line[:60]}")
    for ph in PLACEHOLDERS:
        if ph in text:
            problems.append(f"заглушка {ph} не заменена (передайте её значение параметром)")
    return problems


def load_voice_module():
    path = Path(__file__).with_name("озвучка_из_сценария.py")
    spec = importlib.util.spec_from_file_location("ozvuchka", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    p = argparse.ArgumentParser(description="Сборка серии по итогам голосования.")
    p.add_argument("заготовка", type=Path)
    p.add_argument("изгнан", nargs="?", help="Имя изгнанного героя, например МУХИН")
    p.add_argument("--все", action="store_true", help="Собрать все варианты в отдельную папку")
    p.add_argument("--голосов")
    p.add_argument("--процент")
    p.add_argument("--комментарий")
    p.add_argument("--выход", type=Path, help="Куда сохранить готовый сценарий")
    p.add_argument("--озвучка", action="store_true", help="Сразу сделать таблицу для озвучки")
    a = p.parse_args()

    src: Path = a.заготовка
    lines = src.read_text(encoding="utf-8").splitlines()
    try:
        cast = read_cast(lines)
    except TemplateError as e:
        sys.exit(str(e))

    errors, warnings = check_template(lines, cast)
    if a.все:  # упоминания показываем только при авторской проверке, при обычной сборке они лишний шум
        for w in warnings:
            print("Проверьте упоминание:", w)
    if errors:
        for e in errors:
            print("ОШИБКА:", e)
        sys.exit("Заготовка содержит ошибки, сборка остановлена.")

    values = {
        "{ГОЛОСОВ}": with_word(a.голосов, "человек", "человека", "человек"),
        "{ПРОЦЕНТ}": with_word(a.процент, "процент", "процента", "процентов"),
        "{КОММЕНТАРИЙ}": a.комментарий,
    }
    m = re.search(r"Серия_(\d+)", src.stem)
    ep = int(m.group(1)) if m else 0
    base = src.stem.replace("_ЗАГОТОВКА", "")

    if a.все:
        folder = src.parent / f"{base}_варианты"
        folder.mkdir(exist_ok=True)
        bad = False
        for name in cast:
            text = assemble(lines, cast, name, values)
            problems = [x for x in check_assembled(text, name) if "заглушка" not in x]
            dest = folder / f"если_изгнан_{name}.md"
            dest.write_text(text, encoding="utf-8")
            status = "ок" if not problems else "ПРОБЛЕМЫ"
            print(f"{name}: {status}, реплик {sum(1 for l in text.splitlines() if SPEAKER_RE.match(l.strip()))} -> {dest.name}")
            for pr in problems:
                print("   ", pr)
                bad = True
        sys.exit(1 if bad else 0)

    if not a.изгнан:
        sys.exit("Укажите имя изгнанного героя или --все. Возможные имена: " + ", ".join(cast))
    exiled = a.изгнан.strip().upper()
    if exiled not in cast:
        sys.exit(f"«{a.изгнан}» нет в списке. Возможные имена: " + ", ".join(cast))

    text = assemble(lines, cast, exiled, values)
    problems = check_assembled(text, exiled)
    suffix = "_Сценарий.md" if "Серия" in base else ".md"
    dest = a.выход or src.parent / f"{base}{suffix}"
    dest.write_text(text, encoding="utf-8")
    print(f"Собрано: {dest.name} (изгнан {exiled})")
    for pr in problems:
        print("Внимание:", pr)

    if a.озвучка:
        load_voice_module().build(dest, ep)


if __name__ == "__main__":
    main()
