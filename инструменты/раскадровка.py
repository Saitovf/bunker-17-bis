"""Собирает раскадровку серии из текстового исходника.

Пример (из папки «Бункер Мультик»):

    python инструменты/раскадровка.py Раскадровка_Серия_1/кадры_исходник.txt

Рядом с исходником появятся:
    раскадровка.html  — кадры со схематичными эскизами, репликами и таймкодами (открыть в браузере, можно печатать)
    аниматик.html     — те же кадры в движении: дыхание, моргание, рот по репликам, камера, субтитры, голоса из папки аудио
    кадры.csv         — тот же список кадров таблицей для Excel (монтаж, аниматик, учёт готовности)

Реплики берутся из таблицы озвучки (Озвучка_Серия_N/все_реплики.csv) по номерам.
Скрипт проверяет, что каждая реплика серии стоит ровно в своём месте и что говорящий есть в кадре.
Формат исходника описан в его шапке.
"""

import argparse
import csv
import html
import json
import math
import re
import sys
import wave
from pathlib import Path

W, H = 320, 180  # кадр 16:9

PLAN_NAMES = {
    "ОП": "общий план", "СП": "средний план", "КП": "крупный план", "ДЕТ": "деталь",
    "ПЛ": "через плечо", "ВСТ": "вставка", "ТИТР": "титр",
}
CAMERA_NAMES = {
    "": "статика", "наезд": "наезд", "отъезд": "отъезд", "пан→": "панорама вправо",
    "пан←": "панорама влево", "вверх": "панорама вверх", "вниз": "панорама вниз",
    "тряска": "тряска", "снизу": "ракурс снизу", "сверху": "ракурс сверху",
}
STATES = {"спиной", "спит", "сидит", "испуг", "плачет", "закрыты", "злой", "радость", "далеко", "обморок"}   # обморок — только шортс.py

# Внешность героев. h — рост (1.0 = Тёма), w — ширина.
PEOPLE = {
    "ЗИНАИДА": dict(h=0.72, w=1.05, skin="#f0c8a0", top="#2c3e70", legs="#8b8f98", hair="платок", hair_c="#a01c34"),
    "ТЁМА": dict(h=1.0, w=0.85, skin="#f3cfa9", top="#f4cf2f", legs="#35598f", hair="кепка", hair_c="#d9443c"),
    "ЭДУАРД": dict(h=0.92, w=0.95, skin="#efc29b", top="#f7f9f9", legs="#5c6b7c", hair="лысина", hair_c="#7a6450"),
    "КАРИНА": dict(h=0.9, w=0.85, skin="#e9bf98", top="#203a60", legs="#203a60", hair="каре", hair_c="#191919"),
    "БЫЧОК": dict(h=1.38, w=1.5, skin="#e8b48f", top="#1d1d1f", legs="#2c2c30", hair="ёжик", hair_c="#4a3a29"),
    "ЛИЛИЯ": dict(h=0.93, w=0.95, skin="#f3d1b0", top="#7a3a9a", legs="#7a3a9a", hair="длинные", hair_c="#e2791f"),
    "МУХИН": dict(h=0.9, w=1.45, skin="#f4b896", top="#7c878c", legs="#5f686c", hair="начёс", hair_c="#2a2f33"),
    "МУЖЧИНА": dict(h=0.95, w=1.0, skin="#f0c8a0", top="#9fd3e6", legs="#9fd3e6", hair="лохматый", hair_c="#6b4b2e"),
}
HEROES = ["ЗИНАИДА", "ТЁМА", "ЭДУАРД", "КАРИНА", "БЫЧОК", "ЛИЛИЯ", "МУХИН"]
PROPS = {"КУЗЬМИЧ", "ДВЕРЬ", "ЯЩИК", "БАНКА", "ЛАМПА", "ДЕНЬГИ", "СПРАВКА", "КАРТА", "ТЕЛЕФОН", "ЛЕНТА",
         "ПЫЛЕСОС", "ПЫЛЕСОСЫ", "ЭКРАН", "ЧАЙНИКИ", "САМОКАТЫ", "ОСКОЛКИ", "ОБЛАЧКА", "ШАХТА", "ДЕРЕВНЯ",
         "КАРТОЧКА", "ТАРАКАН", "КОЙКИ", "ШТУРВАЛ", "КОЗА"}
SET_PIECES = {"КУЗЬМИЧ", "ДВЕРЬ", "КОЙКИ", "ЭКРАН"}  # стоят у стен, рисуются позади героев

# Кого надо видеть в кадре, когда звучит реплика этого персонажа.
SPEAKER_TOKENS = {
    "ВСЕ ХОРОМ": {"ВСЕ", "ШЕСТЕРО"},
    "МАМА": {"ЭКРАН"},
    "ПЫЛЕСОС": {"ПЫЛЕСОС", "ПЫЛЕСОСЫ"},
}
VOICE_OVER_PLANS = {"ДЕТ", "ВСТ", "ТИТР"}

# Темп речи, знаков в секунду с пробелами. Обычная русская речь ~16 зн/с (≈150 слов в минуту),
# медленные голоса (Кузьмич, Лилия, Бычок) ~13,5, быстрые (Тёма, Зинаида) ~17.
CPS = {"КУЗЬМИЧ": 13.5, "ЛИЛИЯ": 13.5, "БЫЧОК": 13.5, "МУХИН": 14.5, "КАРИНА": 15, "ЗИНАИДА": 16.5,
       "ЭДУАРД": 16, "ТЁМА": 17.5, "ВСЕ ХОРОМ": 9, "МАМА": 14.5, "ПЫЛЕСОС": 11}


# ----------------------------------------------------------------------------- разбор

def parse_source(path: Path):
    scenes, shots, problems = [], [], []
    scene = None
    for n, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        if line.startswith("#"):
            parts = [p.strip() for p in line.lstrip("#").split("|")]
            while len(parts) < 3:
                parts.append("")
            scene = dict(num=parts[0], title=parts[1], bg=parts[2] or "бункер", shots=[])
            scenes.append(scene)
            continue
        if scene is None:
            problems.append(f"строка {n}: кадр до первой сцены")
            continue
        f = [p.strip() for p in line.split("|")]
        if len(f) < 7:
            problems.append(f"строка {n}: меньше 7 полей, кадр пропущен")
            continue
        while len(f) < 8:
            f.append("")
        plan, cam, cast, reps, sec, action, sound, extra = f[:8]
        if plan not in PLAN_NAMES:
            problems.append(f"строка {n}: неизвестный план «{plan}»")
        if cam not in CAMERA_NAMES:
            problems.append(f"строка {n}: неизвестное движение камеры «{cam}»")
        ext = {}
        for item in filter(None, (x.strip() for x in extra.split(";"))):
            k, _, v = item.partition(":")
            ext[k.strip()] = v.strip()
        try:
            min_sec = float(sec.replace(",", ".")) if sec else 0.0
        except ValueError:
            problems.append(f"строка {n}: в поле СЕК не число «{sec}»")
            min_sec = 0.0
        shot = dict(line=n, scene=scene, plan=plan, cam=cam, cast_raw=cast,
                    cast=parse_cast(cast, n, problems), reps=[], vo=set(),
                    min_sec=min_sec, action=action, sound=sound, bg=ext.get("фон") or scene["bg"],
                    title=ext.get("титр", ""), vote=ext.get("плашка", ""), trans=ext.get("переход", ""))
        shot["reps"], shot["vo"] = parse_reps(reps, n, problems)
        scene["shots"].append(shot)
        shots.append(shot)
    return scenes, shots, problems


def parse_cast(text, n, problems):
    items = []
    for tok in filter(None, (t.strip() for t in text.split(","))):
        m = re.fullmatch(r"([А-ЯЁ]+)(?:@([\d.]+))?(?::([а-яё ]+))?", tok)
        if not m:
            problems.append(f"строка {n}: не понял «{tok}» в поле «в кадре»")
            continue
        name, pos, state = m.group(1), m.group(2), (m.group(3) or "").strip()
        if state and state not in STATES:
            problems.append(f"строка {n}: неизвестное состояние «{state}»")
        if name in ("ВСЕ", "ШЕСТЕРО"):
            group = HEROES if name == "ВСЕ" else [h for h in HEROES if h != "ТЁМА"]
            if state == "спиной":  # камера Б смотрит с обратной стороны: порядок зеркальный
                group = list(reversed(group))
            k = len(group)
            for i, g in enumerate(group):
                items.append(dict(name=g, pos=0.1 + 0.8 * i / (k - 1), state=state, group=name))
            continue
        if name not in PEOPLE and name not in PROPS:
            problems.append(f"строка {n}: «{name}» нет ни среди героев, ни среди предметов (нарисую подписанной рамкой)")
        items.append(dict(name=name, pos=float(pos) if pos else None, state=state, group=""))
    free = [it for it in items if it["pos"] is None]
    for i, it in enumerate(free):
        it["pos"] = (i + 1) / (len(free) + 1)
    return items


def parse_reps(text, n, problems):
    """«5-7, 9зк» -> ([5, 6, 7, 9], {9}). Суффикс «зк» — голос за кадром."""
    out, vo = [], set()
    for part in filter(None, (p.strip() for p in text.split(","))):
        m = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?\s*(зк)?", part)
        if not m:
            problems.append(f"строка {n}: не понял номер реплики «{part}»")
            continue
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        out.extend(range(a, b + 1))
        if m.group(3):
            vo.update(range(a, b + 1))
    return out, vo


def load_lines(csv_path: Path):
    with csv_path.open(encoding="utf-8-sig") as f:
        rows = list(csv.reader(f, delimiter=";"))
    head = rows[0]
    i_num, i_who, i_how, i_txt, i_file = (head.index(c) for c in
                                          ("№", "Персонаж", "Как сказать", "Текст для озвучки", "Имя аудиофайла"))
    return {int(r[i_num]): dict(who=r[i_who], how=r[i_how], text=r[i_txt], file=r[i_file]) for r in rows[1:] if r}


# ----------------------------------------------------------------------------- проверки и тайминг

def check(shots, lines):
    errors, warnings = [], []
    seen, last = {}, 0
    for i, s in enumerate(shots, 1):
        s["vo_marked"] = set(s["vo"])
        for r in s["reps"]:
            if r not in lines:
                errors.append(f"кадр {i}: реплики №{r} нет в таблице озвучки")
                continue
            if r < last:
                errors.append(f"кадр {i}: реплика №{r} стоит после №{last}, порядок нарушен")
            if r in seen and seen[r] not in (i - 1, i):
                errors.append(f"кадр {i}: реплика №{r} уже была в кадре {seen[r]} (повтор допустим только в соседнем кадре)")
            seen[r] = i
            last = max(last, r)
            who = lines[r]["who"]
            names = {c["name"] for c in s["cast"]} | {c["group"] for c in s["cast"]}
            need = SPEAKER_TOKENS.get(who, {who})
            in_frame = bool(names & need)
            if not in_frame:
                s["vo"].add(r)
            if s["plan"] not in VOICE_OVER_PLANS and not in_frame and r not in s["vo_marked"]:
                warnings.append(f"кадр {i}: говорит {who} (№{r}), но в кадре его нет: {s['cast_raw'] or 'пусто'}. "
                                f"Если так задумано, допишите «зк»: {r}зк")
    missing = sorted(set(lines) - set(seen))
    if missing:
        errors.append("реплики не попали ни в один кадр: " + ", ".join(map(str, missing)))
    return errors, warnings


MP3_KBPS = {1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],      # MPEG-1 Layer III
            2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}        # MPEG-2/2.5 Layer III
MP3_HZ = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def audio_seconds(p: Path):
    """Длина wav или mp3 в секундах без сторонних программ (mp3: подсчёт кадров). None, если файл не читается."""
    try:
        if p.suffix.lower() == ".wav":
            with wave.open(str(p)) as w:
                return w.getnframes() / w.getframerate()
        d = p.read_bytes()
        i = 10 + ((d[6] << 21) | (d[7] << 14) | (d[8] << 7) | d[9]) if d[:3] == b"ID3" else 0
        samples, rate = 0, 0
        while i + 4 <= len(d):
            if d[i] != 0xFF or d[i + 1] & 0xE0 != 0xE0:
                i += 1
                continue
            ver, layer = (d[i + 1] >> 3) & 3, (d[i + 1] >> 1) & 3
            br, sr, pad = d[i + 2] >> 4, (d[i + 2] >> 2) & 3, (d[i + 2] >> 1) & 1
            if ver == 1 or layer != 1 or br in (0, 15) or sr == 3:
                i += 1
                continue
            rate = MP3_HZ[ver][sr]
            kbps = MP3_KBPS[1 if ver == 3 else 2][br]
            size = (144 if ver == 3 else 72) * kbps * 1000 // rate + pad
            samples += 1152 if ver == 3 else 576
            i += max(size, 1)
        return samples / rate if rate else None
    except (OSError, IndexError, wave.Error, EOFError):
        return None


def attach_audio(lines, audio_dir: Path):
    """Если реплика уже озвучена, её длина берётся из файла, а не из оценки по числу знаков."""
    n = 0
    for l in lines.values():
        p = audio_dir / l["file"]
        l["real"] = audio_seconds(p) if p.exists() else None
        n += l["real"] is not None
    return n


def speech_seconds(line):
    if line.get("real"):
        return line["real"]
    text = line["text"]
    sec = len(text) / CPS.get(line["who"], 14)
    sec += 0.35 * text.count("...")
    sec += 0.15 * len(re.findall(r"[.!?]+(?=\s)", text))
    return sec


def time_shots(shots, lines):
    share = {}
    for s in shots:
        for r in s["reps"]:
            share[r] = share.get(r, 0) + 1
    t = 0.0
    for s in shots:
        speech = sum(speech_seconds(lines[r]) / share[r] for r in s["reps"] if r in lines)
        if s["reps"]:
            dur = max(s["min_sec"], speech + 0.4)
        else:
            dur = s["min_sec"] or 2.0
        dur = max(1.0, round(dur * 2) / 2)
        s["start"], s["dur"] = t, dur
        t += dur
    return t


def line_times(shots, lines):
    """Когда звучит каждая реплика (для аниматика): {номер: (начало, конец)} в секундах серии."""
    last_end = {}
    for s in shots:
        for r in s["reps"]:
            last_end[r] = s["start"] + s["dur"]
    times, cursor = {}, 0.0
    for s in shots:
        cursor = max(s["start"] + 0.15, min(cursor, s["start"] + s["dur"] * 0.5))
        for r in s["reps"]:
            if r in times:
                cursor = max(cursor, times[r][1] + 0.1)
                continue
            a = cursor
            b = min(a + speech_seconds(lines[r]), last_end[r] - 0.05)
            times[r] = (round(a, 2), round(max(b, a + 0.4), 2))
            cursor = b + 0.1
    return times


def tc(sec):
    sec = int(round(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


# ----------------------------------------------------------------------------- рисование

def esc(t):
    return html.escape(str(t), quote=True)


INK = "#1f1a22"

# Бункер: крашеные стены «больничного» зелёного, трубы под потолком, вентрешётка, плакат, тёплая лампа и пятно света.
BUNKER = (
    '<defs><linearGradient id="bkWall" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#71877a"/><stop offset="1" stop-color="#5b6f62"/></linearGradient>'
    '<linearGradient id="bkPanel" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4b5e50"/><stop offset="1" stop-color="#394a3e"/></linearGradient>'
    '<linearGradient id="bkFloor" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3d423e"/><stop offset="1" stop-color="#1e2220"/></linearGradient>'
    '<radialGradient id="bkGlow" cx=".5" cy=".08" r=".8"><stop offset="0" stop-color="#ffe9a8" stop-opacity=".5"/>'
    '<stop offset=".45" stop-color="#ffe9a8" stop-opacity=".12"/><stop offset="1" stop-color="#ffe9a8" stop-opacity="0"/></radialGradient></defs>'
    '<rect width="320" height="96" fill="url(#bkWall)"/>'
    '<g stroke="#000" stroke-opacity=".09" stroke-width=".8"><path d="M64 20 V94 M128 20 V94 M192 20 V94 M256 20 V94 M0 58 H320"/></g>'
    '<ellipse cx="222" cy="34" rx="20" ry="8" fill="#000" opacity=".05"/><ellipse cx="96" cy="72" rx="14" ry="6" fill="#000" opacity=".05"/>'
    f'<path d="M57 38 l6 6 -3 5 7 7 -2 4 M262 66 l-5 4 2 5 -6 5" fill="none" stroke="{INK}" stroke-opacity=".4" stroke-width=".7"/>'
    f'<g stroke="{INK}" stroke-width=".7" stroke-linejoin="round">'
    '<rect x="-2" y="5" width="324" height="5.5" fill="#8f948a"/><rect x="-2" y="12.5" width="324" height="3.6" fill="#9a6a4c"/>'
    '<rect x="30" y="3" width="3.5" height="14" fill="#5a5a5a"/><rect x="112" y="3" width="3.5" height="14" fill="#5a5a5a"/>'
    '<rect x="206" y="3" width="3.5" height="14" fill="#5a5a5a"/><rect x="288" y="3" width="3.5" height="14" fill="#5a5a5a"/>'
    '<rect x="18" y="30" width="28" height="17" rx="1.5" fill="#4b5a4e"/>'
    '<g transform="rotate(3 290 49)"><rect x="276" y="30" width="28" height="38" fill="#efe2c2"/><rect x="276" y="30" width="28" height="8" fill="#b3161f"/></g>'
    '<rect x="292" y="104" width="16" height="22" rx="1.5" fill="#8c9a8a"/>'
    '<rect x="-2" y="93.5" width="324" height="4.5" fill="#a9b79d"/></g>'
    '<path d="M21 34.5 H43 M21 38.5 H43 M21 42.5 H43" stroke="#2b332d" stroke-width="1.4"/>'
    '<path d="M-2 7 H322" stroke="#fff" stroke-opacity=".3" stroke-width="1"/>'
    f'<text x="290" y="36.5" font-size="5" text-anchor="middle" font-family="Arial Black, Arial" font-weight="900" fill="#fff" transform="rotate(3 290 49)">★ ★ ★</text>'
    f'<text x="290" y="51" font-size="6.5" text-anchor="middle" font-family="Arial Black, Arial" font-weight="900" fill="#3a2a20" transform="rotate(3 290 49)">ТИШЕ!</text>'
    f'<text x="290" y="60" font-size="3.6" text-anchor="middle" font-family="Arial" fill="#3a2a20" transform="rotate(3 290 49)">ЭВМ РАБОТАЕТ</text>'
    '<path d="M301 108 l-3 6 h3 l-2 6 5 -8 h-3 l2 -4Z" fill="#ffd23f"/>'
    '<rect y="98" width="320" height="47" fill="url(#bkPanel)"/>'
    '<rect y="145" width="320" height="35" fill="url(#bkFloor)"/>'
    f'<path d="M0 145 H320" stroke="{INK}" stroke-width="1"/>'
    + "".join(f'<path d="M{160 + (xb - 160) * 0.4167:.1f} 145 L{xb} 180" stroke="#000" stroke-opacity=".18" stroke-width=".7"/>'
              for xb in range(-160, 481, 80))
    + f'<path d="M160 0 V6" stroke="{INK}" stroke-width="1"/>'
    f'<path d="M151 6 L169 6 L177 17 L143 17Z" fill="#39473b" stroke="{INK}" stroke-width=".8" stroke-linejoin="round"/>'
    f'<ellipse cx="160" cy="18" rx="6" ry="3.2" fill="#fff5c8" stroke="{INK}" stroke-width=".5"/>'
    '<rect width="320" height="180" fill="url(#bkGlow)"/>'
    '<path d="M143 17 L177 17 L236 145 L84 145Z" fill="#fff3c4" opacity=".06"/>'
    '<ellipse cx="160" cy="153" rx="95" ry="10" fill="#fff1b8" opacity=".07"/>'
)
VIGNETTE = ('<radialGradient id="vign" cx=".5" cy=".45" r=".78"><stop offset=".58" stop-color="#000" stop-opacity="0"/>'
            '<stop offset="1" stop-color="#0a0710" stop-opacity=".5"/></radialGradient><rect width="320" height="180" fill="url(#vign)"/>')


def cloud(x, y, s=1.0):
    return (f'<path transform="translate({x},{y}) scale({s})" d="M-18 6 Q-24 6 -22 0 Q-24 -8 -14 -7 Q-12 -15 -2 -13 Q4 -19 11 -12 '
            f'Q22 -13 20 -3 Q27 2 20 6Z" fill="#fff" stroke="{INK}" stroke-width=".8" stroke-linejoin="round"/>')


def background(name, idx):
    g = []

    def sky(top, bottom):
        return (f'<defs><linearGradient id="sky{idx}" x1="0" y1="0" x2="0" y2="1">'
                f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/>'
                f'</linearGradient></defs><rect width="{W}" height="{H}" fill="url(#sky{idx})"/>')

    bunker = BUNKER
    if name == "улица":
        g.append(sky("#8fd0f0", "#dff3fb"))
        g.append('<circle cx="275" cy="30" r="16" fill="#ffe27a"/>')
        for x, w_, h_, c in [(0, 70, 110, "#d98e73"), (75, 55, 140, "#e9c46a"), (135, 80, 95, "#a3b8c8"), (220, 100, 125, "#c9a3c4")]:
            g.append(f'<rect x="{x}" y="{165-h_}" width="{w_}" height="{h_}" fill="{c}"/>')
            for wy in range(165 - h_ + 10, 150, 22):
                for wx in range(x + 8, x + w_ - 10, 18):
                    g.append(f'<rect x="{wx}" y="{wy}" width="9" height="11" fill="#fdf6e3" opacity=".8"/>')
        g.append('<rect x="88" y="120" width="26" height="45" fill="#6d4c41"/>')
        g.append('<rect y="160" width="320" height="20" fill="#c8ccd0"/>')
    elif name == "площадь":
        g.append(sky("#9ad6f2", "#e8f6fc"))
        for x, h_ in [(0, 60), (40, 80), (95, 50), (230, 75), (275, 55)]:
            g.append(f'<rect x="{x}" y="{130-h_}" width="45" height="{h_}" fill="#b7c4cf"/>')
        g.append('<rect y="130" width="320" height="50" fill="#d9d2c5"/>')
        for x in range(0, 360, 20):
            g.append(f'<line x1="{x}" y1="130" x2="{x-30}" y2="180" stroke="#c4bba9"/>')
    elif name in ("подвал", "лестница"):
        g.append('<rect width="320" height="180" fill="#3b2f2a"/>')
        for y in range(8, 150, 14):
            off = 0 if (y // 14) % 2 else 12
            for x in range(-12 + off, 320, 24):
                g.append(f'<rect x="{x}" y="{y}" width="22" height="12" fill="#45362f"/>')
        g.append('<rect y="150" width="320" height="30" fill="#241c18"/>')
        if name == "подвал":
            g.append('<path d="M0 40 L60 40 L60 52 L75 52 L75 64 L90 64 L90 76 L105 76 L105 88 L120 88 L120 150 L0 150Z" fill="#2a211d"/>')
            g.append('<rect x="0" y="0" width="60" height="40" fill="#8a7a55" opacity=".35"/>')
        else:
            for i in range(8):
                g.append(f'<rect x="{60+i*25}" y="{150-i*16}" width="{260-i*25}" height="16" fill="#{"2f2520" if i % 2 else "382c26"}"/>')
            g.append('<rect x="250" y="0" width="70" height="30" fill="#fff3b0" opacity=".55"/>')
    elif name in ("бункер", "бункер-тьма", "тревога", "ночь", "стоп-кадр"):
        g.append(bunker)
        overlay = {"бункер-тьма": ("#000", .72), "тревога": ("#d0101a", .35), "ночь": ("#0b1640", .6),
                   "стоп-кадр": ("#a0782d", .35)}.get(name)
        if overlay:
            g.append(f'<rect width="320" height="180" fill="{overlay[0]}" opacity="{overlay[1]}"/>')
    elif name == "луч":
        g.append('<rect width="320" height="180" fill="#0d0d0f"/>')
        g.append('<path d="M140 0 L180 0 L240 180 L80 180Z" fill="#fff8d6" opacity=".22"/>')
    elif name == "поле":
        g.append(sky("#f6a26b", "#ffe1b8"))
        g.append('<circle cx="250" cy="120" r="26" fill="#ffd27a"/>')
        g.append('<path d="M0 120 L0 104 L20 100 L30 108 L50 92 L65 110 L90 104 L110 120Z" fill="#9b7a8c" opacity=".6"/>')
        g.append('<rect y="120" width="320" height="60" fill="#7fae5a"/><rect y="150" width="320" height="30" fill="#6b9a4b"/>')
    elif name == "карточка":
        g.append('<rect width="320" height="180" fill="#2a2a2e"/>')
        g.append('<rect x="20" y="14" width="280" height="152" rx="4" fill="#efe1bc"/><path d="M20 14 L44 14 L20 38Z" fill="#2a2a2e"/>')
        for col in range(150, 290, 14):
            for row in range(40, 150, 16):
                if (col * 7 + row * 3) % 5 < 2:
                    g.append(f'<rect x="{col}" y="{row}" width="5" height="9" fill="#2a2a2e"/>')
    elif name == "схема":
        g.append('<rect width="320" height="180" fill="#173a63"/>')
        for x in range(0, 320, 16):
            g.append(f'<line x1="{x}" y1="0" x2="{x}" y2="180" stroke="#24507f" stroke-width=".7"/>')
        for y in range(0, 180, 16):
            g.append(f'<line x1="0" y1="{y}" x2="320" y2="{y}" stroke="#24507f" stroke-width=".7"/>')
    elif name == "деревня":
        g.append('<rect width="320" height="180" fill="#e9d6ae"/><rect y="125" width="320" height="55" fill="#c9ad7a"/>')
        g.append('<circle cx="60" cy="40" r="18" fill="#f4e2b8"/>')
        g.append('<path d="M170 125 L170 80 L215 55 L260 80 L260 125Z" fill="#8a6a43"/><rect x="200" y="95" width="22" height="30" fill="#5c4528"/>')
        g.append('<rect x="182" y="88" width="14" height="12" fill="#f4e2b8"/>')
    elif name == "плакат":
        g.append('<rect width="320" height="180" fill="#b3161f"/>')
        for a in range(0, 360, 15):
            r1, r2 = math.radians(a), math.radians(a + 6)
            g.append(f'<path d="M160 90 L{160 + 400*math.cos(r1):.0f} {90 + 400*math.sin(r1):.0f} '
                     f'L{160 + 400*math.cos(r2):.0f} {90 + 400*math.sin(r2):.0f}Z" fill="#c9262f"/>')
    else:  # чёрный и всё неизвестное
        g.append('<rect width="320" height="180" fill="#0b0b0b"/>')
    if name in ("улица", "площадь", "подвал", "лестница", "поле", "деревня", "карточка"):
        # нарисованные фоны тоже с контуром, как у героев (небо и задник — без)
        g[1:] = [f'<g stroke="{INK}" stroke-width=".7" stroke-linejoin="round">' + "".join(g[1:]) + "</g>"]
    if name in ("улица", "площадь"):
        g.insert(1, cloud(60, 22, 1.0) + cloud(190, 14, .8) + cloud(300, 40, .7))
    return "".join(g)


# ----------------------------------------------------------------------------- стиль рисовки
# Как в русских YouTube-мультиках (ZAKATOON, Мирби): жирный тёмный контур, большая голова и огромные глаза,
# плоская заливка с одной жёсткой тенью, выразительные веки и брови, румянец и капли пота.

HEAD_R = {"ЗИНАИДА": 15, "ТЁМА": 16, "ЭДУАРД": 17, "КАРИНА": 16, "БЫЧОК": 14.5, "ЛИЛИЯ": 16, "МУХИН": 16.5, "МУЖЧИНА": 15.5}
LEGS_C = {"ЗИНАИДА": "#6f5d55"}
SHOES_C = {"ТЁМА": "#ffffff", "ЛИЛИЯ": "#7a4a2e", "ЗИНАИДА": "#4a3226", "МУЖЧИНА": "#5a8fb0"}
BROW_C = {"ЗИНАИДА": "#6a6a6a", "ТЁМА": "#6b4b2e", "ЭДУАРД": "#c2702e", "ЛИЛИЯ": "#c2601a"}

# Лицо героя в покое. lid — верхние веки: (внешний край, внутренний край) в долях высоты глаза, минус — выше центра.
FACE = {
    "ЗИНАИДА": dict(lid=(-0.55, -0.2), brow="строгие", mouth="поджат", glasses=True),
    "ТЁМА": dict(brow="вверх", mouth="улыбка", look=(0.7, 0.2)),
    "ЭДУАРД": dict(lid=(-0.62, -0.62), brow="домик", mouth="нервная", glasses=True),
    "КАРИНА": dict(lid=(-0.08, -0.08), brow="ровные", mouth="прямой", bags=True, pupil=0.85),
    "БЫЧОК": dict(brow="домик", mouth="улыбка", small=True),
    "ЛИЛИЯ": dict(lid=(-0.05, -0.15), brow="мягкие", mouth="улыбка", lashes=True, blush=True),
    "МУХИН": dict(lid=(-0.3, -0.38), brow="бровь", mouth="оскал", blush=True),
    "МУЖЧИНА": dict(brow="ровные", mouth="улыбка"),
}


def n(v):
    """Число для SVG: не больше двух знаков после запятой."""
    return f"{v:.2f}".rstrip("0").rstrip(".")


def shade(c, k=0.8):
    c = c.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (int(r * k * 0.96), int(g * k * 0.97), min(255, int(b * k + 14)))


def cel(c, k=0.8):
    """Заливка с жёсткой тенью справа (cel shading). Возвращает (определение градиента, ссылку)."""
    gid = "cel" + c.lstrip("#") + str(int(k * 100))
    return (f'<linearGradient id="{gid}" x1="0" y1="0" x2="1" y2=".25"><stop offset=".64" stop-color="{c}"/>'
            f'<stop offset=".64" stop-color="{shade(c, k)}"/></linearGradient>', f"url(#{gid})")


def ink_w(s):
    """Толщина контура в единицах фигуры. Фигура потом масштабируется в s раз: в крупном плане
    контур на экране толще, но не во столько же раз, во сколько выросла фигура."""
    return round(1.35 * s ** -0.62, 2)


def stroke(ow, c=INK):
    return f'stroke="{c}" stroke-width="{n(ow)}" stroke-linejoin="round" stroke-linecap="round"'


def lid_path(cx, ey, erx, ery, side, dy_out, dy_in):
    """Верхнее веко: срезает глаз выше линии от внешнего края к внутреннему. side=-1 — левый глаз."""
    def x_at(dy):
        return erx * math.sqrt(max(0.0, 1 - min(1.0, (dy / ery) ** 2)))
    yo, yi = ey + dy_out * ery, ey + dy_in * ery
    xo, xi = cx + side * x_at(dy_out * ery), cx - side * x_at(dy_in * ery)
    large = 1 if (dy_out + dy_in) / 2 > 0 else 0
    return f"M{n(xo)} {n(yo)} L{n(xi)} {n(yi)} A{n(erx)} {n(ery)} 0 {large} {1 if side > 0 else 0} {n(xo)} {n(yo)}Z"


def cap(cy, R, yb, c=0.0, grow=1.5):
    """Шапка волос (или головного убора): всё, что выше линии yb, с изгибом нижнего края c (плюс — дугой вверх)."""
    Ro = R + grow
    dy = yb - cy
    xr = Ro * math.sqrt(max(0.0, 1 - min(1.0, (dy / Ro) ** 2)))
    return f"M{n(-xr)} {n(yb)} Q0 {n(yb - c)} {n(xr)} {n(yb)} A{n(Ro)} {n(Ro)} 0 {1 if dy > 0 else 0} 0 {n(-xr)} {n(yb)}Z"


def face(p, state, R, cy, skin, ow):
    """Лицо в координатах фигуры: центр головы (0, cy).
    Глаза — в группе .eyes (моргание), рот — в группе .mouth: .mr — рот в покое, .mo — открытый рот для речи."""
    f = FACE.get(p, {})
    S = stroke(ow)
    small = f.get("small", False)
    erx, ery = R * (0.24 if small else 0.29), R * (0.29 if small else 0.36)
    ex, ey = R * 0.33, cy - R * 0.08
    my = cy + R * 0.56
    pup, look, lid = f.get("pupil", 1.0), f.get("look", (0, 0)), f.get("lid")
    brow, rest, blush, big = f.get("brow", "ровные"), f.get("mouth", "улыбка"), f.get("blush", False), 1.0
    flush = None
    if state == "испуг":
        big, pup, lid, brow, rest, look = 1.15, 0.5, None, "вверх", "о", (0, 0)
    elif state == "злой":
        lid, brow, rest, pup, flush = (-0.7, -0.05), "злые", "зубы", 0.85, "#ff3b3b"
    elif state == "плачет":
        lid, brow, rest, flush = (-0.1, -0.6), "домик", "плач", "#ff6f86"
    elif state == "радость":
        brow, rest, blush = "вверх", "смех", True
    closed, happy = state in ("закрыты", "спит"), state == "радость"
    under, eyes, extra = [], [], []
    if blush or flush:
        for side in (-1, 1):
            under.append(f'<ellipse cx="{n(side * R * 0.6)}" cy="{n(cy + R * 0.33)}" rx="{n(R * 0.19)}" ry="{n(R * 0.1)}" '
                         f'fill="{flush or "#ff6f86"}" opacity="{.38 if flush else .45}"/>')
    for side in (-1, 1):
        cx = side * ex
        if closed:
            eyes.append(f'<path d="M{n(cx - erx)} {n(ey + R * .04)} Q{n(cx)} {n(ey + R * .26)} {n(cx + erx)} {n(ey + R * .04)}" fill="none" {S}/>')
            continue
        if happy:
            eyes.append(f'<path d="M{n(cx - erx)} {n(ey + R * .12)} Q{n(cx)} {n(ey - R * .34)} {n(cx + erx)} {n(ey + R * .12)}" fill="none" {S}/>')
            continue
        rx, ry = erx * big, ery * big
        eyes.append(f'<ellipse cx="{n(cx)}" cy="{n(ey)}" rx="{n(rx)}" ry="{n(ry)}" fill="#fff" {S}/>')
        px, py = cx + look[0] * R * .08, ey + R * .05 + look[1] * R * .08
        eyes.append(f'<circle cx="{n(px)}" cy="{n(py)}" r="{n(R * .095 * pup)}" fill="{INK}"/>'
                    f'<circle cx="{n(px + R * .035)}" cy="{n(py - R * .035)}" r="{n(R * .033 * pup)}" fill="#fff"/>')
        if lid:
            eyes.append(f'<path d="{lid_path(cx, ey, rx, ry, side, *lid)}" fill="{skin}" {S}/>')
            if f.get("lashes"):
                lx, ly = cx + side * rx * .93, ey + lid[0] * ry
                eyes.append(f'<path d="M{n(lx)} {n(ly)} l{n(side * R * .13)} {n(-R * .05)} M{n(lx - side * R * .06)} {n(ly - R * .03)} '
                            f'l{n(side * R * .1)} {n(-R * .11)}" fill="none" {S}/>')
        if f.get("bags"):
            extra.append(f'<path d="M{n(cx - erx * .8)} {n(ey + ery * 1.08)} Q{n(cx)} {n(ey + ery * 1.5)} {n(cx + erx * .8)} {n(ey + ery * 1.08)}" '
                         f'fill="none" stroke="#7d5a86" stroke-width="{n(ow * .9)}" stroke-linecap="round"/>')
        if state == "плачет":
            extra.append(f'<path d="M{n(cx)} {n(ey + ery * .8)} q{n(-side * R * .05)} {n(R * .4)} 0 {n(R * .75)}" fill="none" '
                         f'stroke="#7cc8ff" stroke-width="{n(R * .11)}" stroke-linecap="round" opacity=".85"/>')
    if state == "плачет":  # капли, которые катятся (их двигает аниматик)
        extra.append(f'<g class="tear">' + "".join(
            f'<path d="M{n(side * ex)} {n(ey + ery + R * .55)} q{n(-R * .08)} {n(R * .13)} 0 {n(R * .17)} q{n(R * .08)} {n(-R * .04)} 0 {n(-R * .17)}Z" '
            f'fill="#7cc8ff" {stroke(ow * .6)}/>' for side in (-1, 1)) + "</g>")
    # брови
    bc = BROW_C.get(p, INK)
    BS = f'fill="none" stroke="{bc}" stroke-width="{n(max(ow * 1.5, R * .1))}" stroke-linecap="round"'
    by = ey - ery * big - R * .13
    for side in (-1, 1):
        o, i_, m = side * (ex + erx * .9), side * (ex - erx * .9), side * ex
        if brow in ("злые", "строгие"):
            d = .22 if brow == "злые" else .12
            extra.append(f'<path d="M{n(o)} {n(by - R * d)} L{n(i_)} {n(by + R * d * .6)}" {BS}/>')
        elif brow == "домик":
            extra.append(f'<path d="M{n(o)} {n(by + R * .06)} Q{n(m)} {n(by - R * .02)} {n(i_)} {n(by - R * .14)}" {BS}/>')
        elif brow == "вверх":
            extra.append(f'<path d="M{n(o)} {n(by)} Q{n(m)} {n(by - R * .17)} {n(i_)} {n(by - R * .02)}" {BS}/>')
        elif brow == "бровь":
            up = R * .13 if side > 0 else 0
            extra.append(f'<path d="M{n(o)} {n(by - up)} Q{n(m)} {n(by - R * .08 - up)} {n(i_)} {n(by - up * .3)}" {BS}/>')
        elif brow == "мягкие":
            extra.append(f'<path d="M{n(o)} {n(by + R * .02)} Q{n(m)} {n(by - R * .07)} {n(i_)} {n(by)}" fill="none" stroke="{bc}" '
                         f'stroke-width="{n(ow)}" stroke-linecap="round"/>')
        else:
            extra.append(f'<path d="M{n(o)} {n(by)} L{n(i_)} {n(by)}" {BS}/>')
    if f.get("glasses"):
        gr = erx * 1.32
        extra.append(f'<g fill="none" {stroke(ow * 1.1, "#2a2430")}>'
                     f'<circle cx="{n(-ex)}" cy="{n(ey)}" r="{n(gr)}" fill="#dff3ff" fill-opacity=".18"/>'
                     f'<circle cx="{n(ex)}" cy="{n(ey)}" r="{n(gr)}" fill="#dff3ff" fill-opacity=".18"/>'
                     f'<path d="M{n(-ex + gr)} {n(ey)} Q0 {n(ey - R * .08)} {n(ex - gr)} {n(ey)} M{n(-ex - gr)} {n(ey)} L{n(-R * .97)} {n(ey - R * .04)} '
                     f'M{n(ex + gr)} {n(ey)} L{n(R * .97)} {n(ey - R * .04)}"/></g>'
                     f'<path d="M{n(-ex - gr * .5)} {n(ey - gr * .45)} l{n(gr * .35)} {n(-gr * .2)} M{n(ex - gr * .5)} {n(ey - gr * .45)} '
                     f'l{n(gr * .35)} {n(-gr * .2)}" stroke="#fff" stroke-width="{n(ow * .8)}" stroke-linecap="round" opacity=".8"/>')
    if state == "испуг":  # капля пота
        x, y = R * .95, cy - R * .45
        extra.append(f'<path d="M{n(x)} {n(y)} q{n(-R * .17)} {n(R * .26)} 0 {n(R * .32)} q{n(R * .17)} {n(-R * .06)} 0 {n(-R * .32)}Z" '
                     f'fill="#9fdcff" {S}/>')
    # нос
    if p == "МУХИН":   # красный нос картошкой
        nose = (f'<ellipse cx="0" cy="{n(cy + R * .22)}" rx="{n(R * .23)}" ry="{n(R * .17)}" fill="#e8806e" {S}/>'
                f'<ellipse cx="{n(-R * .07)}" cy="{n(cy + R * .16)}" rx="{n(R * .06)}" ry="{n(R * .04)}" fill="#fff" opacity=".75"/>')
    elif p == "БЫЧОК":
        nose = f'<ellipse cx="0" cy="{n(cy + R * .24)}" rx="{n(R * .15)}" ry="{n(R * .11)}" fill="{shade(skin, .88)}" {S}/>'
    else:
        nose = f'<path d="M{n(R * .03)} {n(cy + R * .12)} q{n(R * .14)} {n(R * .12)} {n(-R * .03)} {n(R * .22)}" fill="none" {stroke(ow * .85)}/>'
    # рот в покое
    w_ = R * .3
    MD = "#6e1423"
    mr = {
        "улыбка": f'<path d="M{n(-w_)} {n(my - R * .04)} Q0 {n(my + R * .2)} {n(w_)} {n(my - R * .04)}" fill="none" {S}/>',
        "поджат": f'<path d="M{n(-w_ * .7)} {n(my)} L{n(w_ * .7)} {n(my)} M{n(-w_ * .85)} {n(my - R * .05)} l{n(R * .04)} {n(R * .06)} '
                  f'M{n(w_ * .85)} {n(my - R * .05)} l{n(-R * .04)} {n(R * .06)}" fill="none" {S}/>',
        "нервная": f'<path d="M{n(-w_)} {n(my)} q{n(w_ / 2)} {n(-R * .09)} {n(w_)} 0 q{n(w_ / 2)} {n(R * .09)} {n(w_)} 0" fill="none" {S}/>',
        "прямой": f'<path d="M{n(-w_ * .6)} {n(my)} L{n(w_ * .7)} {n(my + R * .02)}" fill="none" {S}/>',
        "ухмылка": f'<path d="M{n(-w_)} {n(my - R * .01)} Q{n(w_ * .2)} {n(my + R * .14)} {n(w_ * 1.15)} {n(my - R * .13)}" fill="none" {S}/>',
        "о": f'<ellipse cx="0" cy="{n(my)}" rx="{n(R * .12)}" ry="{n(R * .16)}" fill="{MD}" {S}/>',
        "оскал": f'<path d="M{n(-w_ * 1.45)} {n(my - R * .12)} Q0 {n(my + R * .4)} {n(w_ * 1.45)} {n(my - R * .12)} Q0 {n(my + R * .04)} {n(-w_ * 1.45)} {n(my - R * .12)}Z" '
                 f'fill="#fff" {S}/>'
                 f'<rect x="{n(w_ * .2)}" y="{n(my - R * .03)}" width="{n(w_ * .38)}" height="{n(R * .1)}" fill="#f2c14e" {stroke(ow * .5)}/>'
                 f'<path d="M{n(-w_ * 1.15)} {n(my + R * .02)} Q0 {n(my + R * .16)} {n(w_ * 1.15)} {n(my + R * .02)} '
                 f'M{n(-w_ * .6)} {n(my - R * .01)} L{n(-w_ * .6)} {n(my + R * .1)} M{n(-w_ * .2)} {n(my)} L{n(-w_ * .2)} {n(my + R * .12)}" fill="none" {stroke(ow * .55)}/>'
                 f'<path d="M{n(w_ * 1.55)} {n(my - R * .2)} l{n(R * .05)} {n(R * .1)} M{n(w_ * 1.75)} {n(my - R * .15)} l{n(-R * .1)} {n(R * .03)}" '
                 f'fill="none" stroke="#f2c14e" stroke-width="{n(ow * .7)}" stroke-linecap="round"/>',
        "зубы": f'<rect x="{n(-w_ * 1.1)}" y="{n(my - R * .11)}" width="{n(w_ * 2.2)}" height="{n(R * .22)}" rx="{n(R * .06)}" fill="#fff" {S}/>'
                f'<path d="M{n(-w_ * 1.1)} {n(my)} L{n(w_ * 1.1)} {n(my)} M{n(-w_ * .4)} {n(my - R * .11)} L{n(-w_ * .4)} {n(my + R * .11)} '
                f'M{n(w_ * .4)} {n(my - R * .11)} L{n(w_ * .4)} {n(my + R * .11)}" fill="none" {stroke(ow * .7)}/>',
        "плач": f'<path d="M{n(-w_)} {n(my + R * .1)} Q0 {n(my - R * .16)} {n(w_)} {n(my + R * .1)}Z" fill="{MD}" {S}/>',
        "смех": f'<path d="M{n(-w_ * 1.25)} {n(my - R * .08)} Q0 {n(my + R * .45)} {n(w_ * 1.25)} {n(my - R * .08)}Z" fill="{MD}" {S}/>'
                f'<ellipse cx="0" cy="{n(my + R * .15)}" rx="{n(w_ * .5)}" ry="{n(R * .06)}" fill="#ff7d8c"/>',
    }[rest]
    return ("".join(under) + f'<g class="eyes" data-y="{n(ey)}">{"".join(eyes)}</g>' + "".join(extra) + nose
            + f'<g class="mouth" data-y="{n(my)}"><g class="mr">{mr}</g>'
            f'<ellipse class="mo" cx="0" cy="{n(my)}" rx="{n(R * .22)}" ry="0" fill="{MD}" {S}/></g>')


def polka(points, r):
    return "".join(f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(r)}" fill="#fff"/>' for x, y in points)


def person(name, state, s=1.0):
    """Фигура героя: ступни в (0,0), рост 100*h единиц, вверх по -y. s — масштаб в кадре (для толщины контура)."""
    p = PEOPLE[name]
    ow = ink_w(s)
    S = stroke(ow)
    h, w = p["h"], p["w"]
    Hh = 100 * h
    R = HEAD_R.get(name, 15.5)
    back, sit = state == "спиной", state == "сидит"
    skin, top, hc, hs = p["skin"], p["top"], p["hair_c"], p["hair"]
    legs = LEGS_C.get(name, p["legs"])
    cy = -Hh + R + 2.5
    sh = cy + R * .9                                  # плечи сразу под подбородком
    hip = -(0.13 if sit else (0.19 if name == "МУХИН" else 0.25)) * Hh
    tw = 27 * w
    a, b = tw * .42, tw * .5
    armw, legw = max(5.5, tw * .19), max(6.5, tw * .26)
    g, defs = [], []

    def fill(c, k=0.8):
        d, u = cel(c, k)
        defs.append(d)
        return u

    def limb(d, color, width):
        return (f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="{n(width + 2 * ow)}" stroke-linecap="round" stroke-linejoin="round"/>'
                f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{n(width)}" stroke-linecap="round" stroke-linejoin="round"/>')

    long_hair = (f'<path d="M{n(-R * 1.05)} {n(cy)} Q{n(-R * 1.35)} {n(cy + R * 1.6)} {n(-R * 1.2)} {n(cy + R * 2.4)} '
                 f'Q{n(-R * .6)} {n(cy + R * 2.6)} 0 {n(cy + R * 2.25)} Q{n(R * .6)} {n(cy + R * 2.6)} {n(R * 1.2)} {n(cy + R * 2.4)} '
                 f'Q{n(R * 1.35)} {n(cy + R * 1.6)} {n(R * 1.05)} {n(cy)}Z" fill="{fill(hc, .82)}" {S}/>')
    if hs == "длинные" and not back:
        g.append(long_hair)
    # ноги и обувь
    lx = tw * .21
    for sx in (-1, 1):
        g.append(limb(f"M{n(sx * lx)} {n(hip)} L{n(sx * lx)} -3", legs, legw))
    for sx in (-1, 1):
        g.append(f'<ellipse cx="{n(sx * (lx + 1.6))}" cy="-2.7" rx="{n(legw * .8)}" ry="3" fill="{SHOES_C.get(name, "#2a2a2e")}" {S}/>')
    # шея
    g.append(f'<rect x="{n(-R * .22)}" y="{n(sh - 7)}" width="{n(R * .44)}" height="9" fill="{shade(skin, .82)}" {S}/>')
    # корпус
    bot = hip + (9 if name == "ЭДУАРД" else 3)        # у Эдуарда халат ниже пояса
    T = (f"M{n(-a)} {n(sh + 5)} Q{n(-a)} {n(sh)} {n(-a + 5)} {n(sh)} L{n(a - 5)} {n(sh)} Q{n(a)} {n(sh)} {n(a)} {n(sh + 5)} "
         f"L{n(b)} {n(bot - 4)} Q{n(b)} {n(bot)} {n(b - 4)} {n(bot)} L{n(-b + 4)} {n(bot)} Q{n(-b)} {n(bot)} {n(-b)} {n(bot - 4)}Z")
    if name == "ЛИЛИЯ":                               # платье-балахон до пола
        T = (f"M{n(-a)} {n(sh + 5)} Q{n(-a)} {n(sh)} {n(-a + 5)} {n(sh)} L{n(a - 5)} {n(sh)} Q{n(a)} {n(sh)} {n(a)} {n(sh + 5)} "
             f"L{n(b + 8)} -7 Q0 -3 {n(-b - 8)} -7Z")
    body_c = "#8b8f98" if name == "ЗИНАИДА" else top
    g.append(f'<path d="{T}" fill="{fill(body_c)}" {S}/>')
    if back and hs == "длинные":
        g.append(long_hair)
    mid = (sh + hip) / 2
    if name == "ЗИНАИДА":                             # жилет вахтёра поверх серого платья, юбка
        g.append(f'<path d="M{n(-b)} {n(hip)} L{n(b)} {n(hip)} L{n(b + 3)} -8 Q0 -6 {n(-b - 3)} -8Z" fill="{fill(body_c)}" {S}/>')
        if not back:
            for sx in (-1, 1):
                g.append(f'<path d="M{n(sx * (a - 4))} {n(sh)} L{n(sx * 2.5)} {n(sh + 5)} L{n(sx * 3)} {n(hip + 2)} L{n(sx * b)} {n(hip + 2)} '
                         f'L{n(sx * a)} {n(sh + 5)}Z" fill="{fill(top)}" {S}/>')
            g.append(f'<rect x="{n(a - 9)}" y="{n(sh + 7)}" width="6" height="3.5" fill="#f1e6c8" {stroke(ow * .6)}/>')
        else:
            g.append(f'<path d="{T}" fill="{fill(top)}" {S}/>')
    elif name == "ТЁМА":                              # худи: капюшон, шнурки, карман
        g.append(f'<path d="M{n(-a)} {n(sh + 3)} Q{n(-a + 1)} {n(sh - 4)} 0 {n(sh + 1.5)} Q{n(a - 1)} {n(sh - 4)} {n(a)} {n(sh + 3)} '
                 f'Q0 {n(sh + (2 if back else 10))} {n(-a)} {n(sh + 3)}Z" fill="{shade(top, .86)}" {S}/>')
        if not back:
            g.append(f'<path d="M-2.5 {n(sh + 5)} l-.5 9 M2.5 {n(sh + 5)} l.5 9" fill="none" {stroke(ow * .8, "#f6f6f6")}/>'
                     f'<path d="M{n(-b * .65)} {n(hip - 1)} L{n(-b * .5)} {n(hip - 9)} L{n(b * .5)} {n(hip - 9)} L{n(b * .65)} {n(hip - 1)}" '
                     f'fill="none" {stroke(ow * .7)}/>')
    elif name == "ЭДУАРД":                            # халат с лацканами и пятнышком
        if not back:
            g.append(f'<path d="M{n(-R * .22)} {n(sh)} L0 {n(sh + 12)} L{n(R * .22)} {n(sh)}" fill="#bfe3f2" {S}/>'
                     f'<path d="M0 {n(sh + 12)} L0 {n(bot)} M{n(-a + 2)} {n(sh + 2)} L-3 {n(sh + 15)} M{n(a - 2)} {n(sh + 2)} L3 {n(sh + 15)}" '
                     f'fill="none" {stroke(ow * .8)}/>'
                     f'<circle cx="{n(-b * .55)}" cy="{n(mid + 6)}" r="2" fill="#d33a3a" opacity=".75"/>'
                     f'<rect x="{n(b * .3)}" y="{n(sh + 8)}" width="{n(b * .5)}" height="6" fill="none" {stroke(ow * .7)}/>'
                     f'<path d="M{n(b * .45)} {n(sh + 9)} l0 -4" {stroke(ow * 1.4, "#2f6fe0")}/>')
    elif name == "КАРИНА":                            # комбинезон: нагрудник, оранжевые лямки
        if not back:
            g.append(f'<rect x="{n(-b * .55)}" y="{n(sh + 9)}" width="{n(b * 1.1)}" height="{n(mid - sh - 4)}" rx="2" fill="{shade(top, .9)}" {S}/>'
                     f'<rect x="-3" y="{n(sh + 12)}" width="6" height="4" fill="#ffb02e" {stroke(ow * .6)}/>')
        g.append(f'<path d="M{n(-a + 3)} {n(sh)} L{n(-b * .45)} {n(sh + 10)} M{n(a - 3)} {n(sh)} L{n(b * .45)} {n(sh + 10)}" '
                 f'fill="none" {stroke(3, "#ff9f1c")}/>')
    elif name == "БЫЧОК":                             # форма ОХРАНА, розовый шарф
        g.append(f'<text x="0" y="{n(mid + 4)}" font-size="{n(tw * .17)}" textLength="{n(tw * .78)}" lengthAdjust="spacingAndGlyphs" fill="#f2f2f2" text-anchor="middle" font-family="Arial Black, Arial" '
                 f'font-weight="900" stroke="{INK}" stroke-width="{n(ow * .5)}" paint-order="stroke">ОХРАНА</text>')
        g.append(f'<path d="M{n(-a + 1)} {n(sh + 1)} Q0 {n(sh + 9)} {n(a - 1)} {n(sh + 1)} L{n(a - 1)} {n(sh + 7)} Q0 {n(sh + 15)} {n(-a + 1)} {n(sh + 7)}Z" '
                 f'fill="{fill("#f48fb6")}" {S}/>')
        if not back:
            g.append(f'<path d="M{n(a * .35)} {n(sh + 10)} l2 18 l5 -1 l-1 -17Z" fill="{fill("#f48fb6")}" {S}/>'
                     f'<path d="M{n(a * .35 + 1)} {n(sh + 16)} l5 -.5 M{n(a * .35 + 1.6)} {n(sh + 22)} l5 -.5" fill="none" {stroke(ow * .6, "#c45a86")}/>')
    elif name == "ЛИЛИЯ":                             # звёзды на платье, живот
        if not back:
            g.append(f'<path d="M{n(-b * .7)} {n(hip - 2)} Q0 {n(hip + 8)} {n(b * .8)} {n(hip - 2)}" fill="none" {stroke(ow * .8)}/>')
        for sx, sy in ((-6, sh + 11), (7, sh + 22), (-3, hip + 4), (10, hip + 12), (-12, -14)):
            g.append(f'<path d="M{sx} {n(sy - 3)} l1 2 2 .3 -1.5 1.4 .4 2.2 -1.9 -1 -1.9 1 .4 -2.2 -1.5 -1.4 2 -.3Z" fill="#ffd54a" '
                     f'{stroke(ow * .4)}/>')
    elif name == "МУХИН":                             # огромное пузо, пуговицы на пределе, галстук не достаёт, значок депутата
        by_, ry_ = mid + 7, (hip - sh) * .5
        g.append(f'<ellipse cx="0" cy="{n(by_)}" rx="{n(b + 8)}" ry="{n(ry_)}" fill="{fill(top)}" {S}/>')
        if not back:
            g.append(f'<path d="M{n(-R * .32)} {n(sh)} L0 {n(sh + 14)} L{n(R * .32)} {n(sh)}Z" fill="#f7f7f2" {S}/>'
                     f'<path d="M{n(-R * .32)} {n(sh)} Q{n(-b * .55)} {n(sh + 12)} {n(-2)} {n(by_ - ry_ * .55)} L0 {n(by_ + ry_ * .97)} '
                     f'M{n(R * .32)} {n(sh)} Q{n(b * .55)} {n(sh + 12)} {n(2)} {n(by_ - ry_ * .55)}" fill="none" {S}/>'
                     f'<path d="M0 {n(by_ + ry_ * .3 - 3.5)} Q2.4 {n(by_ + ry_ * .3)} 0 {n(by_ + ry_ * .3 + 3.5)} Q-2.4 {n(by_ + ry_ * .3)} 0 {n(by_ + ry_ * .3 - 3.5)}Z" fill="#f7f7f2" {stroke(ow * .7)}/>'
                     f'<path d="M-2 {n(sh + 1)} L2 {n(sh + 1)} L1.3 {n(sh + 3.5)} L2.6 {n(sh + 12)} L0 {n(sh + 15)} L-2.6 {n(sh + 12)} L-1.3 {n(sh + 3.5)}Z" '
                     f'fill="#d0102e" {S}/>')
            for yy in (by_ - ry_ * .15, by_ + ry_ * .65):     # пуговицы, вокруг — складки натяжения
                g.append(f'<circle cx="0" cy="{n(yy)}" r="1.6" fill="#3a3f42" {stroke(ow * .6)}/>'
                         f'<path d="M-2.4 {n(yy - 1.6)} l-3.5 -1.8 M-2.4 {n(yy + 1.6)} l-3.5 1.8 M2.4 {n(yy - 1.6)} l3.5 -1.8 M2.4 {n(yy + 1.6)} l3.5 1.8" '
                         f'fill="none" {stroke(ow * .6)}/>')
            g.append(f'<rect x="{n(-b * .62)}" y="{n(sh + 6)}" width="4" height="2.8" rx=".5" fill="#d0102e" {stroke(ow * .5, "#c9a227")}/>')
    elif name == "МУЖЧИНА":
        if not back:
            g.append(f'<path d="M{n(-R * .25)} {n(sh)} Q0 {n(sh + 6)} {n(R * .25)} {n(sh)}" fill="none" {S}/>')
    # руки
    shx, shy = a - 1.5, sh + 3.5
    if state == "испуг":
        hands = [(-1, max(b + 3, R + 4), cy + R * .5), (1, max(b + 3, R + 4), cy + R * .5)]
    elif state == "радость":
        hands = [(-1, b + 4, hip + 1), (1, max(b + 9, R + 6), cy - R * .7)]
    elif state == "злой":
        hands = [(-1, b - .5, mid + 4), (1, b - .5, mid + 4)]
    elif name == "ТЁМА" and not back and state in ("", "сидит"):
        hands = [(-1, b + 3.5, hip + 1), (1, b + 7, sh + 2)]      # телефон всегда перед собой
    else:
        hands = [(-1, b + 3.5, hip + 1), (1, b + 3.5, hip + 1)]
    sleeve = {"ЗИНАИДА": "#8b8f98"}.get(name, top)
    hand_at = {}
    for side, hx, hy in hands:
        hx *= side
        if state == "злой":                         # руки в боки: локоть торчит в сторону
            g.append(limb(f"M{n(side * shx)} {n(shy)} L{n(side * (b + 8))} {n(mid - 3)} L{n(hx)} {n(hy)}", sleeve, armw))
            g.append(f'<circle cx="{n(hx)}" cy="{n(hy)}" r="{n(armw * .6)}" fill="{skin}" {S}/>')
            hand_at[side] = (hx, hy)
            continue
        if hy < shy + 6:
            ctrl = (side * (b + 9), shy + 6)
        else:
            ctrl = (side * (b + 5), (shy + hy) / 2)
        g.append(limb(f"M{n(side * shx)} {n(shy)} Q{n(ctrl[0])} {n(ctrl[1])} {n(hx)} {n(hy)}", sleeve, armw))
        if name == "КАРИНА" and side > 0:   # синяя изолента на запястье
            g.append(f'<circle cx="{n(hx)}" cy="{n(hy)}" r="{n(armw * .62)}" fill="#2f6fe0" {S}/>')
        g.append(f'<circle cx="{n(hx)}" cy="{n(hy + (1.2 if name == "КАРИНА" and side > 0 else 0))}" r="{n(armw * .6)}" fill="{skin}" {S}/>')
        hand_at[side] = (hx, hy)
    # что в руках
    if not back and state not in ("испуг", "спит"):
        (lhx, lhy), (rhx, rhy) = hand_at[-1], hand_at[1]
        if name == "ЗИНАИДА":                         # авоська с огурцами
            g.append(f'<g transform="translate({n(lhx)},{n(lhy)})"><path d="M-1 0 L-9 7 L-8 19 L8 19 L9 7 L1 0" fill="none" {stroke(ow * .7, "#2e7d32")}/>'
                     f'<rect x="-7.5" y="8" width="6.5" height="10" rx="1.5" fill="#bfe6a5" {stroke(ow * .6)}/>'
                     f'<rect x=".5" y="8" width="6.5" height="10" rx="1.5" fill="#bfe6a5" {stroke(ow * .6)}/>'
                     f'<path d="M-5.5 10 l2 6 M2.5 10 l2 6" {stroke(1.6, "#4e8a3a")}/>'
                     f'<path d="M-7 13 L7 13 M-8 9 L8 9" fill="none" {stroke(ow * .5, "#2e7d32")}/></g>')
        elif name == "ТЁМА":                          # телефон
            g.append(f'<rect x="{n(rhx - 3.5)}" y="{n(rhy - 12)}" width="7" height="12" rx="1.5" fill="#22222a" {S}/>'
                     f'<rect x="{n(rhx - 2.3)}" y="{n(rhy - 10.8)}" width="4.6" height="8.5" fill="#6ec6ff"/>')
        elif name == "ЭДУАРД":                        # чемоданчик
            g.append(f'<path d="M{n(lhx - 3)} {n(lhy)} L{n(lhx - 3)} {n(lhy - 2.5)} L{n(lhx + 3)} {n(lhy - 2.5)} L{n(lhx + 3)} {n(lhy)}" fill="none" {S}/>'
                     f'<rect x="{n(lhx - 9)}" y="{n(lhy)}" width="18" height="12" rx="2" fill="{fill("#7b4a26")}" {S}/>'
                     f'<path d="M{n(lhx - 2.5)} {n(lhy + 5)} l5 0 M{n(lhx)} {n(lhy + 2.5)} l0 5" {stroke(1.5, "#e53935")}/>')
        elif name == "БЫЧОК":                         # клубок пряжи
            g.append(f'<circle cx="{n(lhx - 2)}" cy="{n(lhy + 5)}" r="6.5" fill="{fill("#f48fb6")}" {S}/>'
                     f'<path d="M{n(lhx - 7)} {n(lhy + 3)} Q{n(lhx - 2)} {n(lhy)} {n(lhx + 3)} {n(lhy + 6)} M{n(lhx - 6)} {n(lhy + 8)} '
                     f'Q{n(lhx - 1)} {n(lhy + 4)} {n(lhx + 2)} {n(lhy + 10)}" fill="none" {stroke(ow * .6, "#c45a86")}/>')
        elif name == "МУХИН":                         # чемодан с деньгами
            g.append(f'<rect x="{n(rhx - 5)}" y="{n(rhy - 3)}" width="9" height="5" fill="#7cc576" transform="rotate(-18 {n(rhx)} {n(rhy)})" {stroke(ow * .6)}/>'
                     f'<rect x="{n(rhx + 2)}" y="{n(rhy - 4)}" width="9" height="5" fill="#8fd488" transform="rotate(14 {n(rhx + 6)} {n(rhy)})" {stroke(ow * .6)}/>'
                     f'<rect x="{n(rhx - 8)}" y="{n(rhy)}" width="20" height="14" rx="2" fill="{fill("#4a3320")}" {S}/>'
                     f'<rect x="{n(rhx - .5)}" y="{n(rhy + 5)}" width="3" height="3" fill="#e2b23a" {stroke(ow * .5)}/>')
        elif name == "МУЖЧИНА":                       # кружка
            g.append(f'<rect x="{n(rhx - 3)}" y="{n(rhy - 7)}" width="7" height="8" rx="1" fill="#fff" {S}/>'
                     f'<path d="M{n(rhx + 4)} {n(rhy - 5)} q3 0 3 2.5 q0 2.5 -3 2.5" fill="none" {S}/>')
    # голова
    hd = []
    fr = []        # то, что поверх лица (чёлка, узел платка)
    if hs != "платок":
        for side in (-1, 1):
            hd.append(f'<ellipse cx="{n(side * R * .97)}" cy="{n(cy + R * .08)}" rx="{n(R * .2)}" ry="{n(R * .26)}" fill="{skin}" {S}/>')
    head_shape = f'<ellipse cx="0" cy="{n(cy)}" rx="{n(R)}" ry="{n(R * .98)}" fill="{skin}" {S}/>'
    if back:
        hd.append(head_shape)
        if hs == "платок":
            hd.append(f'<ellipse cx="0" cy="{n(cy + 1)}" rx="{n(R + 3)}" ry="{n(R + 3.2)}" fill="{fill(hc)}" {S}/>'
                      + polka([(-R * .5, cy - R * .4), (R * .3, cy - R * .6), (R * .6, cy + R * .1), (-R * .2, cy + R * .3), (-R * .8, cy + R * .4), (R * .1, cy + R * .8)], R * .07))
            hd.append(f'<path d="M-3 {n(cy + R + 2)} l-5 6 l6 -1Z M3 {n(cy + R + 2)} l5 6 l-6 -1Z" fill="{hc}" {S}/>')
        elif hs == "кепка":
            hd.append(f'<path d="{cap(cy, R, cy + R * .45, 0, 1)}" fill="{BROW_C.get(name, hc)}" {S}/>'
                      f'<path d="{cap(cy, R, cy - R * .2, -R * .05, 1.5)}" fill="{fill(hc)}" {S}/>'
                      f'<ellipse cx="0" cy="{n(cy - R * .2)}" rx="{n(R * .75)}" ry="{n(R * .22)}" fill="{shade(hc, .8)}" {S}/>')
        elif hs == "лысина":
            hd.append(f'<path d="M{n(-R * .98)} {n(cy - R * .1)} Q0 {n(cy + R * .5)} {n(R * .98)} {n(cy - R * .1)} L{n(R * .88)} {n(cy + R * .45)} '
                      f'Q0 {n(cy + R * 1.0)} {n(-R * .88)} {n(cy + R * .45)}Z" fill="{hc}" {S}/>'
                      f'<ellipse cx="{n(-R * .3)}" cy="{n(cy - R * .55)}" rx="{n(R * .25)}" ry="{n(R * .13)}" fill="#fff" opacity=".5"/>')
        elif hs == "каре":
            hd.append(f'<rect x="{n(-R - 2.6)}" y="{n(cy - R - 2.4)}" width="{n(2 * R + 5.2)}" height="{n(R * 2.1)}" rx="{n(R * .6)}" fill="{fill(hc)}" {S}/>')
        elif hs == "длинные":
            hd.append(f'<ellipse cx="0" cy="{n(cy)}" rx="{n(R + 2.4)}" ry="{n(R + 2.2)}" fill="{fill(hc, .82)}" {S}/>')
        elif hs == "ёжик":
            hd.append(f'<path d="{cap(cy, R, cy + R * .55, 0, .8)}" fill="{fill(hc, .85)}" {S}/>')
        elif hs == "зализ":
            hd.append(f'<path d="{cap(cy, R, cy + R * .35, -R * .1, 1.2)}" fill="{fill(hc, .85)}" {S}/>')
        elif hs == "начёс":
            hd.append(f'<path d="M{n(-R * .98)} {n(cy - R * .1)} Q0 {n(cy + R * .5)} {n(R * .98)} {n(cy - R * .1)} L{n(R * .88)} {n(cy + R * .45)} '
                      f'Q0 {n(cy + R * 1.0)} {n(-R * .88)} {n(cy + R * .45)}Z" fill="{hc}" {S}/>'
                      f'<ellipse cx="{n(-R * .3)}" cy="{n(cy - R * .55)}" rx="{n(R * .25)}" ry="{n(R * .13)}" fill="#fff" opacity=".5"/>'
                      + "".join(f'<path d="M{n(-R * .95)} {n(cy - R * (.3 + .09 * k))} Q0 {n(cy - R * (1.2 - .05 * k))} {n(R * (.85 - .07 * k))} '
                                f'{n(cy - R * (.6 + .07 * k))}" fill="none" {stroke(ow * 1.2, hc)}/>' for k in range(3)))
        else:
            hd.append(f'<path d="{cap(cy, R, cy + R * .4, 0, 2)}" fill="{fill(hc)}" {S}/>')
    else:
        if hs == "платок":
            hd.append(f'<ellipse cx="0" cy="{n(cy + 1)}" rx="{n(R + 3.2)}" ry="{n(R + 3.5)}" fill="{fill(hc)}" {S}/>'
                      + polka([(-R - 1.6, cy + R * .1), (R + 1.6, cy + R * .2), (-R - .8, cy + R * .7), (R + .9, cy + R * .65)], R * .07))
        elif hs == "кепка":
            hd.append(f'<path d="M{n(R * .1)} {n(cy - R * .72)} L{n(R * 1.4)} {n(cy - R * 1.1)} Q{n(R * 1.6)} {n(cy - R * .85)} {n(R * 1.25)} {n(cy - R * .55)}Z" '
                      f'fill="{shade(hc, .8)}" {S}/>')
        elif hs == "каре":
            hd.append(f'<path d="M{n(-R - 2.6)} {n(cy)} A{n(R + 2.6)} {n(R + 2.4)} 0 0 1 {n(R + 2.6)} {n(cy)} L{n(R + 2.4)} {n(cy + R * .85)} '
                      f'Q{n(R + 1)} {n(cy + R * 1.1)} {n(R * .6)} {n(cy + R * 1.0)} L{n(-R * .6)} {n(cy + R * 1.0)} '
                      f'Q{n(-R - 1)} {n(cy + R * 1.1)} {n(-R - 2.4)} {n(cy + R * .85)}Z" fill="{fill(hc)}" {S}/>')
        elif hs == "длинные":
            hd.append(f'<ellipse cx="0" cy="{n(cy - .5)}" rx="{n(R + 2.4)}" ry="{n(R + 2.4)}" fill="{fill(hc, .82)}" {S}/>')
        if name == "МУХИН":   # второй подбородок
            hd.append(f'<ellipse cx="0" cy="{n(cy + R * .88)}" rx="{n(R * .62)}" ry="{n(R * .3)}" fill="{skin}" {S}/>')
        hd.append(head_shape)
        hd.append(face(name, state, R, cy, skin, ow))
        if hs == "платок":
            yb = cy - R * .38
            fr.append(f'<path d="{cap(cy, R, yb, -R * .14, 1.8)}" fill="{fill(hc)}" {S}/>'
                      + polka([(-R * .55, cy - R * .62), (-R * .05, cy - R * .85), (R * .5, cy - R * .66), (-R * .25, cy - R * .5), (R * .2, cy - R * .5)], R * .07))
            fr.append(f'<path d="M0 {n(cy + R * .97)} q{n(-R * .5)} {n(-R * .1)} {n(-R * .45)} {n(R * .28)} q{n(R * .25)} {n(R * .05)} {n(R * .45)} {n(-R * .28)}Z '
                      f'M0 {n(cy + R * .97)} q{n(R * .5)} {n(-R * .1)} {n(R * .45)} {n(R * .28)} q{n(-R * .25)} {n(R * .05)} {n(-R * .45)} {n(-R * .28)}Z" '
                      f'fill="{hc}" {S}/><circle cx="0" cy="{n(cy + R * .99)}" r="{n(R * .1)}" fill="{shade(hc, .85)}" {S}/>')
        elif hs == "кепка":
            fringe = BROW_C.get(name, "#6b4b2e")
            fr.append(f'<path d="{cap(cy, R, cy - R * .2, -R * .1, .6)}" fill="{fringe}" {S}/>'
                      f'<path d="{cap(cy, R, cy - R * .45, R * .06, 1.6)}" fill="{fill(hc)}" {S}/>'
                      f'<path d="M{n(-R * .18)} {n(cy - R * .43)} A{n(R * .18)} {n(R * .18)} 0 0 1 {n(R * .18)} {n(cy - R * .43)}Z" fill="{fringe}" {S}/>'
                      f'<circle cx="0" cy="{n(cy - R - 1.3)}" r="{n(R * .09)}" fill="{shade(hc, .8)}" {S}/>'
                      f'<path d="M{n(-R * .55)} {n(cy - R * .95)} Q{n(-R * .2)} {n(cy - R * .6)} {n(-R * .25)} {n(cy - R * .47)} '
                      f'M{n(R * .55)} {n(cy - R * .95)} Q{n(R * .2)} {n(cy - R * .6)} {n(R * .25)} {n(cy - R * .47)}" fill="none" {stroke(ow * .7)}/>')
        elif hs == "лысина":
            fr.append(f'<ellipse cx="{n(-R * .35)}" cy="{n(cy - R * .62)}" rx="{n(R * .24)}" ry="{n(R * .12)}" fill="#fff" opacity=".55" '
                      f'transform="rotate(-25 {n(-R * .35)} {n(cy - R * .62)})"/>')
            for side in (-1, 1):
                x0 = side * R * .93
                fr.append(f'<path d="M{n(x0)} {n(cy - R * .42)} q{n(side * R * .38)} {n(R * .02)} {n(side * R * .28)} {n(R * .3)} '
                          f'q{n(side * R * .26)} {n(R * .16)} {n(side * R * .02)} {n(R * .4)} q{n(-side * R * .16)} {n(R * .08)} {n(-side * R * .26)} {n(-R * .06)}Z" '
                          f'fill="{hc}" {S}/>')
            fr.append(f'<path d="M{n(-R * .15)} {n(cy - R * .97)} q{n(R * .12)} {n(-R * .3)} {n(R * .32)} {n(-R * .18)} '
                      f'M{n(R * .05)} {n(cy - R * .98)} q{n(R * .15)} {n(-R * .22)} {n(R * .34)} {n(-R * .08)}" fill="none" {stroke(ow * 1.1, hc)}/>')
        elif hs == "каре":
            yb = cy - R * .5
            fr.append(f'<path d="{cap(cy, R, yb, 0, 2.6)}" fill="{fill(hc)}" {S}/>')
            for side in (-1, 1):
                fr.append(f'<path d="M{n(side * (R + 2.2))} {n(yb + 1)} L{n(side * (R + 2.4))} {n(cy + R * .8)} '
                          f'Q{n(side * (R + 1.6))} {n(cy + R * 1.12)} {n(side * R * .72)} {n(cy + R * .95)} '
                          f'Q{n(side * R * .6)} {n(cy + R * .2)} {n(side * R * .74)} {n(yb + 1)}Z" fill="{hc}" {S}/>')
            fr.append(f'<path d="M{n(-R * .3)} {n(yb)} l0 -3.5 M{n(R * .25)} {n(yb)} l0 -3.5" fill="none" {stroke(ow * .6, "#55556a")}/>'
                      f'<path d="M{n(-R * .6)} {n(cy - R * .9)} Q0 {n(cy - R * 1.2)} {n(R * .55)} {n(cy - R * .92)}" fill="none" '
                      f'stroke="#6a6a80" stroke-width="{n(ow * 1.2)}" stroke-linecap="round"/>')
        elif hs == "ёжик":
            fr.append(f'<path d="{cap(cy, R, cy - R * .5, -R * .06, .9)}" fill="{fill(hc, .85)}" {S}/>'
                      f'<path d="M{n(-R * .5)} {n(cy - R * .75)} l1 -1.5 M{n(-R * .1)} {n(cy - R * .85)} l1 -1.5 M{n(R * .35)} {n(cy - R * .78)} l1 -1.5" '
                      f'fill="none" {stroke(ow * .6, shade(hc, .6))}/>')
        elif hs == "длинные":
            for side in (-1, 1):
                fr.append(f'<path d="M0 {n(cy - R - 2.3)} Q{n(side * R * .95)} {n(cy - R * 1.05)} {n(side * (R + 2.5))} {n(cy + R * .35)} '
                          f'L{n(side * R * .93)} {n(cy + R * .1)} Q{n(side * R * .78)} {n(cy - R * .55)} {n(side * R * .05)} {n(cy - R * .62)}Z" '
                          f'fill="{fill(hc, .82)}" {S}/>')
            fr.append(f'<path d="M{n(R * .55)} {n(cy - R * .9)} l1 2 2 .3 -1.5 1.4 .4 2.2 -1.9 -1 -1.9 1 .4 -2.2 -1.5 -1.4 2 -.3Z" fill="#ffd54a" {stroke(ow * .5)}/>')
        elif hs == "зализ":
            yb = cy - R * .42
            fr.append(f'<path d="{cap(cy, R, yb, R * .02, 1.4)}" fill="{fill(hc, .85)}" {S}/>'
                      f'<path d="M{n(-R * .35)} {n(cy - R * 1.02)} Q{n(-R * .3)} {n(yb - R * .1)} {n(-R * .38)} {n(yb)} '
                      f'M{n(-R * .1)} {n(cy - R * .9)} Q{n(R * .4)} {n(cy - R * 1.0)} {n(R * .8)} {n(cy - R * .7)}" fill="none" '
                      f'stroke="#fff" stroke-opacity=".45" stroke-width="{n(ow)}" stroke-linecap="round"/>')
            for side in (-1, 1):
                fr.append(f'<path d="M{n(side * R * .9)} {n(yb)} L{n(side * R * .99)} {n(cy + R * .25)} L{n(side * R * .82)} {n(cy + R * .2)}Z" fill="{hc}" {S}/>')
        elif hs == "начёс":
            fr.append(f'<ellipse cx="{n(R * .3)}" cy="{n(cy - R * .66)}" rx="{n(R * .22)}" ry="{n(R * .1)}" fill="#fff" opacity=".6" '
                      f'transform="rotate(20 {n(R * .3)} {n(cy - R * .66)})"/>')
            for side in (-1, 1):
                fr.append(f'<path d="M{n(side * R * .93)} {n(cy - R * .4)} l{n(side * R * .2)} {n(-R * .02)} l{n(-side * R * .06)} {n(R * .16)} '
                          f'l{n(side * R * .14)} {n(R * .06)} l{n(-side * R * .1)} {n(R * .14)} l{n(side * R * .08)} {n(R * .1)} l{n(-side * R * .2)} {n(R * .02)}Z" '
                          f'fill="{fill(hc, .85)}" {S}/>')
            fr.append("".join(f'<path d="M{n(-R * .95)} {n(cy - R * (.36 + .08 * k))} Q{n(-R * .1)} {n(cy - R * (1.28 - .05 * k))} '
                              f'{n(R * (.82 - .08 * k))} {n(cy - R * (.62 + .06 * k))}" fill="none" {stroke(max(ow * 1.6, R * .07), hc)}/>' for k in range(4)))
            fr.append(f'<path d="M{n(R * .05)} {n(cy - R * .99)} q{n(-R * .12)} {n(-R * .35)} {n(R * .1)} {n(-R * .5)} q{n(R * .2)} {n(-R * .08)} {n(R * .16)} {n(R * .14)}" '
                      f'fill="none" {stroke(ow * .9, hc)}/>')
        elif hs == "лохматый":
            pts = []
            for k in range(11):
                th = math.radians(190 + k * 16)
                rr = R + (5 if k % 2 else 1.5)
                pts.append(f"{n(rr * math.cos(th))} {n(cy + rr * math.sin(th))}")
            fr.append(f'<path d="M{n(-R)} {n(cy - R * .3)} L{" L".join(pts)} L{n(R)} {n(cy - R * .3)} Q0 {n(cy - R * .55)} {n(-R)} {n(cy - R * .3)}Z" '
                      f'fill="{fill(hc)}" {S}/>')
    g.append(f'<g class="head" data-y="{n(sh)}">' + "".join(hd) + "".join(fr) + "</g>")
    svg = "".join(defs) + "".join(g)
    if state == "спит":  # лежит на боку головой влево
        svg = (f'<g transform="translate({n(Hh / 2)},{n(-tw / 2 - 4)}) rotate(-90)">{svg}</g>'
               f'<text x="{n(-Hh / 2)}" y="{n(-tw - 12)}" font-size="11" fill="#cfe3ff" font-family="Arial Black, Arial" font-weight="900" '
               f'stroke="{INK}" stroke-width="1" paint-order="stroke">Z z z</text>')
    return f'<g class="fig" data-who="{name}" data-st="{state}">{svg}</g>', Hh


def kuzmich(state="", s=1.0):
    """Шкаф-ЭВМ: основание в (0,0), высота 165. Бобины — глаза, ряд ламп — рот, железные «брови» — настроение."""
    ow = ink_w(s)
    S = stroke(ow)
    lamp = {"злой": "#ff3b30", "радость": "#ff8fc7"}.get(state, "#ffc23c")
    d1, body = cel("#dccb9c", .84)
    d2, panel = cel("#c7b686", .86)
    g = [d1, d2,
         f'<rect x="-36" y="-6" width="11" height="6" rx="1" fill="#3a3530" {S}/><rect x="25" y="-6" width="11" height="6" rx="1" fill="#3a3530" {S}/>',
         f'<rect x="-40" y="-165" width="80" height="160" rx="5" fill="{body}" {S}/>',
         f'<rect x="-43" y="-171" width="86" height="10" rx="3" fill="#bba979" {S}/>',
         f'<rect x="-34" y="-156" width="68" height="57" rx="5" fill="{panel}" {S}/>',
         '<path d="M-36 -158 L-36 -14" stroke="#fff" stroke-opacity=".35" stroke-width="2.2" stroke-linecap="round"/>']
    for x, y in ((-37, -167), (37, -167), (-30, -152), (30, -152), (-30, -103), (30, -103)):
        g.append(f'<circle cx="{x}" cy="{y}" r="1.2" fill="#8d7c55"/>')
    for cx in (-16.5, 16.5):
        g.append(f'<circle cx="{cx}" cy="-128" r="14.5" fill="#34323a" {S}/>')
        holes = "".join(f'<circle cx="{n(cx + 6.2 * math.cos(t))}" cy="{n(-128 + 6.2 * math.sin(t))}" r="2.7" fill="#34323a"/>' for t in (0, 2.094, 4.189))
        g.append(f'<g class="reel" data-x="{cx}" data-y="-128"><circle cx="{cx}" cy="-128" r="11.5" fill="#a3a5af" stroke="{INK}" stroke-width="{n(ow * .7)}"/>'
                 f'{holes}<circle cx="{cx}" cy="-128" r="2.6" fill="#ececf0" stroke="{INK}" stroke-width="{n(ow * .6)}"/></g>')
        g.append(f'<path d="M{cx - 8} -136 A9 9 0 0 1 {cx + 3} -138" fill="none" stroke="#fff" stroke-opacity=".45" stroke-width="1.4" stroke-linecap="round"/>')
        if state in ("злой", "радость", "испуг"):
            outer, inner = {"злой": (-147, -141), "радость": (-147, -150), "испуг": (-151, -148)}[state]
            xo, xi = (cx - 13, cx + 13) if cx < 0 else (cx + 13, cx - 13)
            g.append(f'<path d="M{xo} {outer} L{xi} {inner}" fill="none" {stroke(3.2, "#3a3530")}/>')
    g.append('<path d="M-16.5 -113.6 L16.5 -113.6" stroke="#5a4a32" stroke-width="2.4"/>')
    g.append(f'<rect x="-31" y="-94" width="62" height="17" rx="5" fill="#2b2620" {S}/>')
    g.append('<g class="lamps">')
    for i in range(7):
        x = -24 + i * 8
        g.append(f'<g><circle cx="{x}" cy="-85.5" r="5.2" fill="{lamp}" opacity=".35"/><circle cx="{x}" cy="-85.5" r="3.1" fill="{lamp}" '
                 f'stroke="{INK}" stroke-width="{n(ow * .6)}"/><circle cx="{x - 1}" cy="-86.6" r="1" fill="#fff" opacity=".85"/></g>')
    g.append('</g>')
    g.append(f'<rect x="-21" y="-71" width="42" height="10" rx="1.5" fill="#f1e8cc" {S}/>'
             f'<text x="0" y="-63.6" font-size="6" text-anchor="middle" font-family="Arial Black, Arial" font-weight="900" fill="#3a3530">КУЗЬМИЧ-2</text>')
    g.append(f'<rect x="-22" y="-55" width="44" height="4" rx="1" fill="{INK}"/>')
    for row in range(2):
        for col in range(6):
            x, y = -27 + col * 10, -44 + row * 14
            g.append(f'<rect x="{x}" y="{y}" width="7" height="9" rx="1" fill="#b6a575" {stroke(ow * .6)}/>'
                     f'<rect x="{x + 2}" y="{y + (1 if (row + col) % 2 else 5)}" width="3" height="3" fill="#3a3530"/>')
    for i in range(5):
        g.append(f'<circle cx="{-20 + i * 10}" cy="-13" r="1.8" fill="{["#7ad151", "#ff5a4e", "#ffc23c", "#7ad151", "#6ec6ff"][i]}" {stroke(ow * .5)}/>')
    return "".join(g)


def vacuum(x, y, s=1.0, eye="#e53935"):
    """Робот-пылесос: злой красный глаз и нахмуренные «брови»."""
    S = f'stroke="{INK}" stroke-width=".9" stroke-linejoin="round" stroke-linecap="round"'
    return (f'<g transform="translate({x},{y}) scale({s})">'
            f'<path d="M-17 -8 L-17 -4 A17 6 0 0 0 17 -4 L17 -8Z" fill="#8f96a0" {S}/>'
            f'<ellipse cx="0" cy="-8" rx="17" ry="6.2" fill="#eef0f4" {S}/>'
            f'<ellipse cx="0" cy="-9" rx="9" ry="3.1" fill="#d3d8e0" stroke="{INK}" stroke-width=".6"/>'
            f'<ellipse cx="0" cy="-9.3" rx="5.5" ry="3" fill="{eye}" opacity=".35"/>'
            f'<ellipse cx="0" cy="-9.3" rx="3.2" ry="1.9" fill="{eye}" stroke="{INK}" stroke-width=".6"/>'
            f'<circle cx="-1" cy="-9.9" r=".7" fill="#fff"/>'
            f'<path d="M-6 -13.4 L-1.5 -11.6 M6 -13.4 L1.5 -11.6" fill="none" {S}/>'
            f'<path d="M-12 -6 Q-6 -4.5 0 -4.4" fill="none" stroke="#fff" stroke-opacity=".7" stroke-width=".8" stroke-linecap="round"/></g>')


def inked(svg, s):
    """Контур для предметов, нарисованных без него (толщина как у героев на том же плане)."""
    svg = svg.replace("<text ", '<text stroke="none" ')
    return f'<g stroke="{INK}" stroke-width="{ink_w(s)}" stroke-linejoin="round">{svg}</g>'


def prop(name, state="", s=1.0):
    """Предмет: основание в (0,0). Возвращает (svg, высота в единицах)."""
    if name == "КУЗЬМИЧ":
        return f'<g class="fig" data-who="КУЗЬМИЧ">{kuzmich(state, s)}</g>', 165
    if name == "ДВЕРЬ":
        return ('<rect x="-50" y="-120" width="100" height="120" fill="#4b4b4b" opacity=".35"/>'
                '<circle cx="0" cy="-62" r="46" fill="#6f7a7f" stroke="#3d4448" stroke-width="4"/>'
                '<circle cx="0" cy="-62" r="38" fill="#7f8b90"/>'
                '<circle cx="0" cy="-62" r="17" fill="none" stroke="#8b3a1e" stroke-width="4"/>'
                '<path d="M-17 -62 L17 -62 M0 -79 L0 -45 M-12 -74 L12 -50 M12 -74 L-12 -50" stroke="#8b3a1e" stroke-width="3"/>'
                '<rect x="-24" y="-118" width="48" height="10" fill="#e8dfc4"/><text x="0" y="-111" font-size="5.5" text-anchor="middle" font-family="Arial">ОБЪЕКТ 17-БИС</text>'), 120
    if name == "ЯЩИК":
        return ('<rect x="-26" y="-26" width="52" height="26" fill="#a8743f" stroke="#6b4423" stroke-width="1.5"/>'
                '<path d="M-26 -13 L26 -13" stroke="#6b4423"/><text x="0" y="-16" font-size="6" text-anchor="middle" font-family="Arial" font-weight="bold" fill="#3a2410">СГУЩЁНКА</text>'), 26
    if name == "БАНКА":
        return ('<rect x="-16" y="-44" width="32" height="44" rx="5" fill="#cde8d6" opacity=".9" stroke="#7aa"/><rect x="-17" y="-50" width="34" height="7" rx="2" fill="#c9a227"/>'
                '<rect x="-6" y="-38" width="12" height="34" rx="6" fill="#4e8a3a"/>'
                '<circle cx="-2.5" cy="-28" r="2.4" fill="#fff"/><circle cx="2.5" cy="-28" r="2.4" fill="#fff"/><circle cx="-2" cy="-28" r="1" fill="#000"/><circle cx="3" cy="-28" r="1" fill="#000"/>'), 50
    if name == "ЛАМПА":
        return ('<path d="M0 0 L0 -48" stroke="#333" stroke-width="2"/><path d="M-10 0 L0 -12 L10 0" stroke="#333" stroke-width="2" fill="none"/>'
                '<circle cx="0" cy="-66" r="18" fill="none" stroke="#fffbe6" stroke-width="6"/><circle cx="0" cy="-66" r="18" fill="none" stroke="#ccc" stroke-width="1"/>'), 84
    if name == "ДЕНЬГИ":
        return ('<circle cx="0" cy="-28" r="34" fill="#ffe27a" opacity=".3"/><rect x="-30" y="-18" width="60" height="18" fill="#3b2a1a"/><path d="M-30 -18 L-24 -48 L36 -48 L30 -18Z" fill="#4a3522"/>'
                '<rect x="-26" y="-24" width="16" height="8" fill="#6fbf73"/><rect x="-8" y="-24" width="16" height="8" fill="#6fbf73"/><rect x="10" y="-24" width="16" height="8" fill="#6fbf73"/>'), 48
    if name == "СПРАВКА":
        return ('<rect x="-24" y="-60" width="48" height="60" fill="#fbfbf5" stroke="#999"/><text x="0" y="-50" font-size="6" text-anchor="middle" font-family="Arial" font-weight="bold">СПРАВКА</text>'
                + "".join(f'<line x1="-18" y1="{-42 + i*6}" x2="18" y2="{-42 + i*6}" stroke="#bbb"/>' for i in range(4))
                + '<path d="M2 -12 q4 -8 8 0 q3 -5 8 -2" stroke="#1f4fbf" fill="none"/><circle cx="-12" cy="-10" r="7" fill="none" stroke="#6a5acd" stroke-width="1.4"/>'), 60
    if name == "КАРТА":
        return ('<rect x="-22" y="-70" width="44" height="70" rx="3" fill="#f3e5c0" stroke="#8a6d3b" stroke-width="2"/>'
                '<rect x="-8" y="-46" width="16" height="36" fill="#7a6a5a"/><path d="M-10 -46 L0 -56 L10 -46Z" fill="#7a6a5a"/>'
                '<path d="M8 -68 L0 -56 L6 -56 L-2 -44" stroke="#ffcc00" stroke-width="2.4" fill="none"/>'
                '<text x="0" y="-4" font-size="6.5" text-anchor="middle" font-family="Arial">БАШНЯ</text>'), 70
    if name == "ТЕЛЕФОН":
        return ('<rect x="-20" y="-76" width="40" height="76" rx="5" fill="#111"/><rect x="-17" y="-70" width="34" height="62" fill="#2a2f45"/>'
                '<circle cx="0" cy="-40" r="8" fill="none" stroke="#6ec6ff" stroke-width="2.5" stroke-dasharray="30 20"/>'), 76
    if name == "ЛЕНТА":
        return ('<path d="M-25 -70 L-25 -20 Q-25 -5 0 -5 Q25 -5 25 -15 Q25 -25 5 -25 Q-10 -25 -10 -12" fill="none" stroke="#f3ecd5" stroke-width="7"/>'
                '<rect x="-38" y="-80" width="26" height="10" fill="#3b3426"/>'), 80
    if name == "ПЫЛЕСОС":
        return f'<g class="fig" data-who="ПЫЛЕСОС">{vacuum(0, 0, 1.3)}</g>', 18
    if name == "ОСКОЛКИ":
        return (vacuum(-10, 0, 1.4) + '<path d="M18 -2 l6 -6 2 7Z M28 0 l4 -5 4 5Z M10 0 l3 -4 3 4Z" fill="#fafafa" stroke="#888"/>'), 20
    if name == "ПЫЛЕСОСЫ":
        eye = "#888" if state == "испуг" else "#e53935"
        if state == "испуг":  # перевёрнуты кверху колёсиками
            return "".join(f'<g transform="translate({dx},{dy}) rotate(180)">{vacuum(0, 6, 1.0, eye)}'
                           f'<circle cx="-8" cy="4" r="2" fill="#333"/><circle cx="8" cy="4" r="2" fill="#333"/></g>'
                           for dx, dy in [(-40, 0), (-14, -2), (12, 0), (38, -2)]), 20
        return "".join(vacuum(dx, dy, 1.0, eye) for dx, dy in
                       [(-36, 0), (-12, -4), (12, 0), (36, -4), (-24, -16), (0, -18), (24, -16)]), 30
    if name == "ЭКРАН":
        return ('<rect x="-4" y="-40" width="8" height="40" fill="#555"/><rect x="-70" y="-130" width="140" height="92" rx="4" fill="#222"/>'
                '<rect x="-64" y="-124" width="128" height="80" fill="#ffd1e3"/>'
                '<circle cx="0" cy="-84" r="30" fill="#ffe9a8"/><circle cx="-10" cy="-90" r="3.5" fill="#333"/><circle cx="10" cy="-90" r="3.5" fill="#333"/>'
                '<g class="fig" data-who="МАМА"><g class="mouth" data-y="-74"><g class="mr"><path d="M-14 -78 Q0 -64 14 -78" stroke="#333" stroke-width="2.5" fill="none"/></g>'
                '<ellipse class="mo" cx="0" cy="-74" rx="9" ry="0" fill="#7a2a3a"/></g></g>'
                '<circle cx="-19" cy="-78" r="5" fill="#ff8fb3" opacity=".7"/><circle cx="19" cy="-78" r="5" fill="#ff8fb3" opacity=".7"/>'
                '<text x="0" y="-48" font-size="8" text-anchor="middle" font-family="Arial" font-weight="bold" fill="#b03070">МАМА</text>'), 130
    if name == "ЧАЙНИКИ":
        return "".join(f'<g transform="translate({dx},0)"><ellipse cx="0" cy="-14" rx="12" ry="10" fill="#e0e0e0" stroke="#888"/><path d="M12 -16 l9 -6" stroke="#888" stroke-width="3"/>'
                       f'<circle cx="-6" cy="-2" r="3" fill="#333"/><circle cx="6" cy="-2" r="3" fill="#333"/><circle cx="-3" cy="-16" r="1.5" fill="#e53935"/><circle cx="3" cy="-16" r="1.5" fill="#e53935"/></g>'
                       for dx in (-30, 0, 30)), 26
    if name == "САМОКАТЫ":
        return "".join(f'<g transform="translate({dx},0)"><circle cx="-12" cy="-4" r="4" fill="#333"/><circle cx="12" cy="-4" r="4" fill="#333"/><path d="M-12 -6 L12 -6 L10 -40 L4 -40" stroke="#2bb673" stroke-width="3" fill="none"/></g>'
                       for dx in (-24, 24)), 40
    if name == "ШАХТА":
        return ('<g stroke="#cfe3ff" fill="none" stroke-width="1.5"><line x1="-140" y1="-110" x2="140" y2="-110"/><rect x="-60" y="-50" width="120" height="44"/>'
                '<path d="M30 -50 L30 -110 M40 -110 L40 -50"/></g><text x="0" y="-24" font-size="8" text-anchor="middle" fill="#cfe3ff" font-family="Arial">БУНКЕР</text>'
                + "".join(f'<ellipse cx="{50 + i*14}" cy="-114" rx="6" ry="3" fill="#fff"/>' for i in range(6))), 120
    if name == "ДЕРЕВНЯ":
        return ('<g transform="translate(-60,0)"><ellipse cx="0" cy="-16" rx="18" ry="10" fill="#f5f5f5" stroke="#7a6a50"/><circle cx="18" cy="-24" r="7" fill="#f5f5f5" stroke="#7a6a50"/>'
                '<path d="M-12 -8 L-12 0 M10 -8 L10 0" stroke="#7a6a50" stroke-width="2"/><path d="M14 -30 l-3 -6 M21 -30 l3 -6" stroke="#7a6a50"/></g>'
                '<g transform="translate(-36,0)"><circle cx="0" cy="-30" r="5" fill="#f3cfa9"/><rect x="-5" y="-25" width="10" height="16" fill="#c0504d"/><rect x="-4" y="-9" width="8" height="9" fill="#666"/></g>'
                '<rect x="20" y="-10" width="14" height="10" fill="#8a6a43"/><path d="M27 -10 L37 -30" stroke="#5c4528" stroke-width="2"/>'), 40
    if name == "ТАРАКАН":
        return ('<ellipse cx="0" cy="-3" rx="5" ry="3" fill="#5a2d0c"/><path d="M-3 -4 l-3 -3 M3 -4 l3 -3 M5 -3 l5 -4 M5 -3 l5 -1" stroke="#5a2d0c" stroke-width=".8"/>'), 8
    if name == "КОЙКИ":
        return ('<g stroke="#556" stroke-width="3" fill="none"><line x1="-36" y1="0" x2="-36" y2="-120"/><line x1="36" y1="0" x2="36" y2="-120"/></g>'
                + "".join(f'<rect x="-36" y="{-12 - i*40}" width="72" height="8" fill="#8899aa"/><rect x="-34" y="{-20 - i*40}" width="30" height="8" rx="3" fill="#eef"/>' for i in range(3))), 120
    if name == "ШТУРВАЛ":
        return ('<circle cx="0" cy="-60" r="50" fill="none" stroke="#8b3a1e" stroke-width="7"/><path d="M-50 -60 L50 -60 M0 -110 L0 -10 M-35 -95 L35 -25 M35 -95 L-35 -25" stroke="#8b3a1e" stroke-width="5"/>'
                '<path d="M30 -110 q20 -6 30 6 l8 20 q-4 8 -14 4 l-10 -12 q-10 0 -14 -8Z" fill="#e8b48f" stroke="#a7795a"/>'), 112
    if name == "КОЗА":
        return ('<ellipse cx="0" cy="-26" rx="22" ry="12" fill="#f4f1ea" stroke="#8a7f6a"/><path d="M-14 -16 L-14 0 M-6 -16 L-6 0 M8 -16 L8 0 M15 -16 L15 0" stroke="#8a7f6a" stroke-width="3"/>'
                '<ellipse cx="-24" cy="-40" rx="8" ry="7" fill="#f4f1ea" stroke="#8a7f6a"/><path d="M-27 -46 q-4 -8 -1 -12 M-21 -46 q2 -8 6 -10" stroke="#8a7f6a" stroke-width="2" fill="none"/>'
                '<circle cx="-26" cy="-41" r="1.3" fill="#222"/><path d="M-27 -34 l-2 6 l3 -1" fill="#d8d2c2"/>'), 58
    return (f'<rect x="-28" y="-30" width="56" height="30" fill="#fff" opacity=".7" stroke="#333" stroke-dasharray="3 2"/>'
            f'<text x="0" y="-12" font-size="7" text-anchor="middle" font-family="Arial">{esc(name)}</text>'), 30


def overlay_clouds():
    items = [(64, 30, "Беременную не выгонишь"), (160, 22, "Беременная = голоса"), (256, 30, "корова?!")]
    out = []
    for x, y, t in items:
        out.append(f'<g transform="translate({x},{y})"><ellipse cx="0" cy="0" rx="50" ry="14" fill="#fff" stroke="#888"/>'
                   f'<circle cx="-6" cy="20" r="3.5" fill="#fff" stroke="#888"/><circle cx="-9" cy="28" r="2" fill="#fff" stroke="#888"/>'
                   f'<text x="0" y="3" font-size="7.5" text-anchor="middle" font-family="Arial">{esc(t)}</text></g>')
    return "".join(out)


def camera_marks(cam):
    c = 'stroke="#fff" stroke-width="2.2" fill="none" opacity=".9" stroke-linecap="round" stroke-linejoin="round"'
    if cam == "наезд":
        return (f'<g {c}><path d="M8 22 L24 34 M24 26 L24 34 L16 34"/><path d="M312 22 L296 34 M296 26 L296 34 L304 34"/>'
                f'<path d="M8 172 L24 160 M24 168 L24 160 L16 160"/><path d="M312 172 L296 160 M296 168 L296 160 L304 160"/></g>')
    if cam == "отъезд":
        return (f'<g {c}><path d="M24 34 L8 22 M8 30 L8 22 L16 22"/><path d="M296 34 L312 22 M312 30 L312 22 L304 22"/>'
                f'<path d="M24 160 L8 172 M8 164 L8 172 L16 172"/><path d="M296 160 L312 172 M312 164 L312 172 L304 172"/></g>')
    if cam in ("пан→", "пан←"):
        a, b, d = (40, 280, 1) if cam == "пан→" else (280, 40, -1)
        return f'<g {c}><path d="M{a} 168 L{b} 168 M{b - 10*d} 162 L{b} 168 L{b - 10*d} 174"/></g>'
    if cam in ("вверх", "вниз"):
        a, b, d = (150, 30, -1) if cam == "вверх" else (30, 150, 1)
        return f'<g {c}><path d="M300 {a} L300 {b} M294 {b - 10*d} L300 {b} L306 {b - 10*d}"/></g>'
    if cam == "тряска":
        return f'<g {c}><path d="M262 12 l6 8 6 -8 6 8 6 -8 6 8 6 -8"/></g>'
    if cam in ("снизу", "сверху"):
        return (f'<rect x="262" y="5" width="54" height="15" rx="3" fill="#000" opacity=".6"/>'
                f'<text x="289" y="16" font-size="9.5" text-anchor="middle" font-family="Arial" font-weight="bold" fill="#fff">'
                f'{"▲ снизу" if cam == "снизу" else "▼ сверху"}</text>')
    return ""


def place(svg, x, ground, s):
    return f'<g transform="translate({x:.1f},{ground:.1f}) scale({s:.3f})">{svg}</g>'


def render_frame(shot, idx):
    plan, cast = shot["plan"], shot["cast"]
    bg = shot["bg"]
    if plan == "ТИТР":
        bg = "чёрный" if shot["reps"] else ("схема" if "КОНЕЦ" in shot["title"] else "плакат")
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" class="frame"><g class="cam">', background(bg, idx)]
    people = [c for c in cast if c["name"] in PEOPLE]
    crate = next((c for c in cast if c["name"] == "ЯЩИК"), None)
    backs = any(c["group"] and c["state"] == "спиной" for c in cast)
    layers = []  # (слой, svg): 0 стены, 1 дальний план, 2 герои, 3 спины на переднем плане, 4 плечо

    if plan in ("ОП", "СП", "КП", "ПЛ"):
        near = [c for c in people if c["state"] != "далеко"]
        tallest = max((PEOPLE[c["name"]]["h"] * 100 for c in near), default=100)
        for k, c in enumerate(cast):
            name, st = c["name"], c["state"]
            x = c["pos"] * W
            far = st == "далеко"
            if name in ("ОБЛАЧКА", "КАРТОЧКА"):
                continue
            if name in PEOPLE:
                hh = PEOPLE[name]["h"] * 100
                if plan == "ОП":
                    s, ground = (0.95, 168) if not far else (0.55, 128)
                    if c["group"] and st == "спиной":
                        s, ground = 1.15, 205
                    if st == "спит":
                        ground = 166
                elif plan == "СП":
                    s, ground = (2.0, 14 + tallest * 2.0) if not far else (1.1, 150)
                    if st == "спит":
                        ground = 176
                elif plan == "ПЛ":
                    s, ground = (4.0, 105 + (hh - HEAD_R.get(name, 15.5) - 2.5) * 4.0) if k == 0 else (1.9, 20 + tallest * 1.9)
                else:  # КП
                    s, ground = 3.4, 6 + hh * 3.4
                lift = 26 * s if crate and name == "МУХИН" and abs(c["pos"] - crate["pos"]) < 0.06 else 0
                svg, _ = person(name, "спиной" if (plan == "ПЛ" and k == 0) else st, s)
                layer = 1 if far else (3 if c["group"] and st == "спиной" else 2)
                if plan == "ПЛ" and k == 0:
                    layer = 4
                layers.append((layer, place(svg, x, ground - lift, s)))
                continue
            svg, ph = prop(name, st)
            if name == "КУЗЬМИЧ":
                if plan == "КП":
                    s, ground = 1.9, 8 + 165 * 1.9
                elif plan == "ОП":
                    s, ground = (0.75, 150) if (far or backs) else (0.95, 168)
                else:
                    s, ground = 1.0, 176
                layers.append((0, place(prop(name, st, s)[0], x, ground, s)))
            elif name in ("ДВЕРЬ", "КОЙКИ"):
                s, ground = (1.0, 150) if plan == "ОП" else (1.25, 172)
                layers.append((0, place(inked(svg, s), x, ground, s)))
            elif name == "ЭКРАН":
                s, ground = (1.1, 160) if plan == "ОП" else (2.4, 300)
                layers.append((0, place(inked(svg, s), x, ground, s)))
            elif name == "ЯЩИК":
                s, ground = (0.95, 170) if plan == "ОП" else (2.0, 196)
                layers.append((1, place(inked(svg, s), x, ground, s)))
            else:
                if far:
                    s, ground = 0.6, 128
                elif plan == "ОП":
                    s, ground = 1.0, 170
                elif plan == "СП":
                    s, ground = 2.0, 176
                else:
                    s, ground = min(2.4, 150 / max(ph, 1)), 172
                layers.append((2, place(inked(svg, s), x, ground, s)))
    elif plan in ("ДЕТ", "ВСТ"):
        card = any(c["name"] == "КАРТОЧКА" for c in cast)
        for c in cast:
            name = c["name"]
            if name in ("КАРТОЧКА", "ОБЛАЧКА"):
                continue
            if name in PEOPLE:
                hh = PEOPLE[name]["h"] * 100
                s = 3.0 if card else 3.2
                svg, _ = person(name, c["state"], s)
                if card:  # портрет на перфокарте
                    layers.append((2, f'<clipPath id="pc{idx}"><rect x="34" y="30" width="96" height="120"/></clipPath>'
                                      f'<rect x="34" y="30" width="96" height="120" fill="#d9c99d"/>'
                                      f'<g clip-path="url(#pc{idx})">{place(svg, 82, 44 + hh * s, s)}</g>'
                                      f'<rect x="34" y="30" width="96" height="120" fill="none" stroke="#6b5a3a" stroke-width="2"/>'))
                else:
                    layers.append((2, place(svg, c["pos"] * W, 8 + hh * s, s)))
                continue
            svg, ph = prop(name, c["state"])
            if name == "ШАХТА":
                s = 1.0
            elif name == "ДЕРЕВНЯ":
                s = 2.0
            else:
                s = min(2.4, 150 / max(ph, 1))
            layers.append((1, place(inked(svg, s), c["pos"] * W, 172, s)))
    for _, svg in sorted(layers, key=lambda t: t[0]):
        out.append(svg)
    if any(c["name"] == "ОБЛАЧКА" for c in cast):
        out.append(f'<g class="pop" data-x="160" data-y="40">{overlay_clouds()}</g>')
    out.append("</g>")  # конец .cam
    if plan != "ТИТР":
        out.append(VIGNETTE)
    t = shot["title"]
    if plan == "ТИТР" and " / " in t:
        # многострочный титр «шапка / ГЛАВНОЕ / строка / строка»: строки всплывают по очереди
        lines = [x.strip() for x in t.split(" / ")]
        sizes = [12, 30] + [11] * (len(lines) - 2)
        ys, y = [], 0
        for k, fs in enumerate(sizes):
            y += fs + (8 if k == 2 else 4)
            ys.append(y)
        top = (H - ys[-1]) / 2 - 4
        for k, (line, fs) in enumerate(zip(lines, sizes)):
            yy = top + ys[k]
            big = k < 2
            fit = f' textLength="296" lengthAdjust="spacingAndGlyphs"' if len(line) * fs * (0.72 if big else 0.56) > 296 else ""
            look = (f'font-family="Arial Black, Arial" font-weight="900" fill="#ffd23f" stroke="#5a0a0f" stroke-width="{1.4 if k else .5}"' if big
                    else 'font-family="Arial" font-weight="bold" fill="#fff" stroke="#3a0608" stroke-width=".35"')
            out.append(f'<g class="pop" data-x="160" data-y="{yy - fs * .35:.1f}" data-delay="{[0, .25, .9, 1.6, 2.3][min(k, 4)]}">'
                       f'<text x="160" y="{yy:.1f}" font-size="{fs}" text-anchor="middle"{fit} {look}>{esc(line)}</text></g>')
    elif plan == "ТИТР":
        fs = 26 if len(t) < 16 else 18
        out.append(f'<g class="pop" data-x="160" data-y="90"><text x="160" y="98" font-size="{fs}" text-anchor="middle" font-family="Arial Black, Arial" '
                   f'font-weight="900" fill="#ffd23f" stroke="#5a0a0f" stroke-width="1.2">{esc(t)}</text></g>')
    elif t:
        out.append(f'<g class="pop" data-x="160" data-y="158"><rect x="60" y="146" width="200" height="24" rx="3" fill="#000" opacity=".65"/>'
                   f'<text x="160" y="163" font-size="12" text-anchor="middle" font-family="Arial" font-weight="bold" fill="#ffe082">{esc(t)}</text></g>')
    if shot["vote"]:
        out.append(f'<g class="pop" data-x="160" data-y="159" data-delay="0.3"><rect x="70" y="148" width="180" height="22" rx="3" fill="#b3161f"/>'
                   f'<text x="160" y="163.5" font-size="11.5" text-anchor="middle" font-family="Arial" font-weight="bold" fill="#fff">{esc(shot["vote"])}</text></g>')
    out.append('<g class="marks">' + camera_marks(shot["cam"]))
    if shot["trans"]:
        out.append(f'<text x="314" y="{176 if not shot["vote"] and not t else 142}" font-size="8" text-anchor="end" font-family="Arial" fill="#fff" '
                   f'stroke="#000" stroke-width=".3">→ {esc(shot["trans"])}</text>')
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="none" stroke="#111" stroke-width="2"/></g></svg>')
    return "".join(out)


# ----------------------------------------------------------------------------- лист персонажей и план бункера

def model_sheet():
    out = ['', '<rect width="100%" height="240" fill="#f4f1e8"/>']
    for y in range(20, 210, 20):
        out.append(f'<line x1="0" y1="{y}" x2="2000" y2="{y}" stroke="#e2dccb"/>')
    x = 10
    for name in HEROES:
        svg, _ = person(name, "")
        w = PEOPLE[name]["w"] * 30 * 1.3
        x += w / 2 + 22
        out.append(f'<g transform="translate({x:.0f},205) scale(1.3)">{svg}</g>')
        out.append(f'<text x="{x:.0f}" y="228" font-size="11" text-anchor="middle" font-family="Arial" font-weight="bold">{name}</text>')
        x += w / 2 + 22
    out.append(f'<g transform="translate({x + 45:.0f},205) scale(1.1)">{kuzmich()}</g>')
    out.append(f'<text x="{x + 45:.0f}" y="228" font-size="11" text-anchor="middle" font-family="Arial" font-weight="bold">КУЗЬМИЧ</text>')
    out.append("</svg>")
    out[0] = f'<svg viewBox="0 0 {x + 100:.0f} 240" xmlns="http://www.w3.org/2000/svg" class="sheet">'
    return "".join(out)


def bunker_plan():
    return """<svg viewBox="0 0 420 300" xmlns="http://www.w3.org/2000/svg" class="plan">
<rect width="420" height="300" fill="#f4f1e8"/>
<text x="210" y="20" font-size="11" text-anchor="middle" font-family="Arial">Вид сверху. Герои стоят дугой и смотрят на Кузьмича</text>
<rect x="40" y="30" width="340" height="230" fill="#dfe6dc" stroke="#333" stroke-width="4"/>
<rect x="175" y="34" width="70" height="26" fill="#c9b98c" stroke="#7a6d4d"/><text x="210" y="51" font-size="11" text-anchor="middle" font-family="Arial">КУЗЬМИЧ</text>
<rect x="44" y="70" width="40" height="120" fill="#aab6c4" stroke="#556"/><text x="64" y="134" font-size="10" text-anchor="middle" font-family="Arial" transform="rotate(-90 64 130)">КОЙКИ</text>
<rect x="374" y="105" width="12" height="70" fill="#6f7a7f"/><text x="402" y="140" font-size="10" text-anchor="middle" font-family="Arial" transform="rotate(90 402 140)">ГЕРМОДВЕРЬ</text>
<rect x="56" y="224" width="84" height="30" fill="#a8743f"/><text x="98" y="243" font-size="8" text-anchor="middle" font-family="Arial" fill="#fff">ЯЩИКИ СГУЩЁНКИ</text>
<g font-family="Arial" font-size="10" text-anchor="middle" font-weight="bold">
<circle cx="345" cy="150" r="11" fill="#a01c34"/><text x="345" y="154" fill="#fff">З</text>
<circle cx="318" cy="180" r="11" fill="#f4cf2f"/><text x="318" y="184">Т</text>
<circle cx="282" cy="198" r="11" fill="#f7f9f9" stroke="#999"/><text x="282" y="202">Э</text>
<circle cx="244" cy="206" r="11" fill="#203a60"/><text x="244" y="210" fill="#fff">К</text>
<circle cx="204" cy="208" r="14" fill="#1d1d1f"/><text x="204" y="212" fill="#fff">Б</text>
<circle cx="164" cy="202" r="11" fill="#7a3a9a"/><text x="164" y="206" fill="#fff">Л</text>
<circle cx="126" cy="206" r="12" fill="#7c878c"/><text x="126" y="210" fill="#fff">М</text>
</g>
<path d="M330 120 L90 120" stroke="#999" stroke-dasharray="5 4"/><text x="210" y="133" font-size="9" text-anchor="middle" font-family="Arial" fill="#777">линия, которую камера не пересекает</text>
<path d="M210 64 L196 92 L224 92Z" fill="#1565c0" opacity=".85"/><text x="150" y="86" font-size="12" text-anchor="middle" font-family="Arial" font-weight="bold" fill="#1565c0">КАМЕРА А</text>
<path d="M210 292 L196 264 L224 264Z" fill="#c62828" opacity=".85"/><text x="272" y="286" font-size="12" text-anchor="middle" font-family="Arial" font-weight="bold" fill="#c62828">КАМЕРА Б</text>
</svg>"""


# ----------------------------------------------------------------------------- вывод

CSS = """
*{box-sizing:border-box} body{font-family:Segoe UI,Arial,sans-serif;margin:0;background:#ece8df;color:#1d1d1f}
header{background:#b3161f;color:#fff;padding:22px 32px} header h1{margin:0 0 6px;font-size:28px;letter-spacing:.5px}
header p{margin:0;opacity:.92} main{padding:18px 32px 60px;max-width:1500px;margin:auto}
h2{margin:34px 0 10px;border-bottom:3px solid #b3161f;padding-bottom:6px} h3{margin:4px 0 10px}
a{color:#b3161f}
.stats{display:flex;gap:14px;flex-wrap:wrap;margin:14px 0}.stat{background:#fff;border-radius:8px;padding:10px 16px;box-shadow:0 1px 3px #0002}
.stat b{display:block;font-size:22px}
table{border-collapse:collapse;background:#fff;font-size:14px} td,th{border:1px solid #d6d0c2;padding:5px 9px;text-align:left;vertical-align:top}
th{background:#f4f1e8}
.intro{display:grid;grid-template-columns:3fr 2fr;gap:20px}.intro>div{background:#fff;border-radius:8px;padding:14px 18px;box-shadow:0 1px 3px #0002}
svg.sheet,svg.plan{width:100%;height:auto;border-radius:6px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:14px}
.card{background:#fff;border-radius:8px;box-shadow:0 1px 3px #0003;overflow:hidden;break-inside:avoid;page-break-inside:avoid}
.card svg{display:block;width:100%;height:auto}
.meta{display:flex;justify-content:space-between;align-items:center;padding:6px 10px;background:#1d1d1f;color:#fff;font-size:13px}
.meta .n{font-weight:700;font-size:15px}.meta .tc{font-family:Consolas,monospace;opacity:.85}
.tags{padding:6px 10px 0;display:flex;gap:6px;flex-wrap:wrap}.tag{font-size:11.5px;background:#f0ebe0;border-radius:10px;padding:2px 8px}
.tag.cam{background:#dbe9ff}.tag.tr{background:#ffe0e0}
.body{padding:6px 10px 10px;font-size:13.5px;line-height:1.38}
.line{margin-top:6px;padding:5px 8px;background:#fbf7ec;border-left:3px solid #b3161f;border-radius:3px}
.line .who{font-weight:700}.line .how{color:#8a7d63;font-style:italic}.line .file{display:block;font-family:Consolas,monospace;font-size:11px;color:#8a8a8a}
.sfx{margin-top:6px;font-size:12.5px;color:#4a5d7a}
.scene-h{display:flex;justify-content:space-between;align-items:baseline;gap:12px}.scene-h span{color:#777;font-size:14px;font-weight:400}
.warn{background:#fff3cd;border:1px solid #e0c36a;padding:10px 14px;border-radius:6px;font-size:14px}
@media print{body{background:#fff}header{padding:10px 16px}main{padding:6px 12px;max-width:none}.grid{grid-template-columns:repeat(3,1fr);gap:8px}
.card{box-shadow:none;border:1px solid #bbb}.body{font-size:10.5px}h2.scene-h{break-before:page}}
"""


def build_html(src, scenes, shots, lines, total, notes, episode):
    o = ['<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8">',
         f'<title>Раскадровка. Бункер 17-БИС, серия {episode}</title><style>{CSS}</style></head><body>',
         f'<header><h1>«БУНКЕР 17-БИС». Серия {episode}: раскадровка</h1>'
         '<p>Схематичные кадры для аниматика и анимации. Эскиз показывает крупность, расстановку героев, '
         'движение камеры и титры, а не финальный рисунок.</p></header><main>']
    o.append('<div class="stats">'
             f'<div class="stat"><b>{len(shots)}</b>кадров</div>'
             f'<div class="stat"><b>{tc(total)}</b>хронометраж (оценка)</div>'
             f'<div class="stat"><b>{len(lines)}</b>реплик озвучки</div>'
             f'<div class="stat"><b>{total / len(shots):.1f} с</b>средний кадр</div></div>')
    if notes:
        o.append('<div class="warn"><b>Замечания проверки:</b><br>' + "<br>".join(map(esc, notes)) + "</div>")
    o.append('<h2>Сцены</h2><table><tr><th>Сцена</th><th>Кадры</th><th>Начало</th><th>Длительность</th></tr>')
    for sc in scenes:
        if not sc["shots"]:
            continue
        a, b = sc["shots"][0], sc["shots"][-1]
        o.append(f'<tr><td><a href="#sc{esc(sc["num"])}">{esc(sc["num"])}. {esc(sc["title"])}</a></td>'
                 f'<td>{a["idx"]}–{b["idx"]}</td><td>{tc(a["start"])}</td><td>{tc(b["start"] + b["dur"] - a["start"])}</td></tr>')
    o.append("</table>")
    o.append('<h2>Герои и бункер</h2><div class="intro"><div><h3>Лист моделей: рост и силуэты</h3>' + model_sheet() +
             '<p>Каждого героя узнают по силуэту даже в общем плане: платок Зинаиды, жёлтое худи и кепка Тёмы, '
             'белый халат Эдуарда, чёрное каре Карины, гора-Бычок с розовым шарфом, фиолетовое платье Лилии со звёздами, '
             'широкий серый Мухин с красным галстуком. Подробнее в 06_Раскадровка_Серия_1.md.</p></div>'
             '<div><h3>План бункера и две камеры</h3>' + bunker_plan() +
             '<p><b>Камера А</b> стоит у Кузьмича и смотрит на героев: дверь слева, Мухин и ящики справа. '
             '<b>Камера Б</b> снимает из-за спин героев на Кузьмича, поэтому порядок героев зеркальный. '
             'Линию «герои — Кузьмич» камера не пересекает, иначе в споре герои «поменяются местами».</p></div></div>')
    o.append('<h3 style="margin-top:18px">Обозначения на эскизах</h3><table>'
             '<tr><th>Крупность</th><th>Что в кадре</th><th>Камера</th><th>Как отмечено</th></tr>'
             '<tr><td>общий</td><td>герои в полный рост и обстановка</td><td>наезд / отъезд</td><td>уголки-стрелки внутрь / наружу</td></tr>'
             '<tr><td>средний</td><td>по пояс, 1–2 героя</td><td>панорама</td><td>стрелка вдоль нижнего края</td></tr>'
             '<tr><td>крупный</td><td>голова и плечи</td><td>тряска</td><td>зигзаг справа вверху</td></tr>'
             '<tr><td>деталь / вставка</td><td>предмет или графика, голос за кадром</td><td>ракурс снизу / сверху</td><td>надпись справа вверху</td></tr>'
             '<tr><td>через плечо</td><td>первый герой спиной на переднем плане</td><td>переход</td><td>надпись справа внизу</td></tr></table>')
    for sc in scenes:
        if not sc["shots"]:
            continue
        a, b = sc["shots"][0], sc["shots"][-1]
        o.append(f'<h2 id="sc{esc(sc["num"])}" class="scene-h">Сцена {esc(sc["num"])}. {esc(sc["title"])}'
                 f'<span>кадры {a["idx"]}–{b["idx"]} · {tc(a["start"])}–{tc(b["start"] + b["dur"])}</span></h2><div class="grid">')
        for s in sc["shots"]:
            o.append('<div class="card">' + s["svg"])
            o.append(f'<div class="meta"><span class="n">Кадр {s["idx"]}</span><span class="tc">{tc(s["start"])} · {s["dur"]:g} с</span></div>')
            o.append(f'<div class="tags"><span class="tag">{PLAN_NAMES.get(s["plan"], s["plan"])}</span>'
                     f'<span class="tag cam">{CAMERA_NAMES.get(s["cam"], s["cam"])}</span>'
                     + (f'<span class="tag tr">{esc(s["trans"])}</span>' if s["trans"] else "") + '</div><div class="body">')
            if s["action"]:
                o.append(f'<div>{esc(s["action"])}</div>')
            for r in s["reps"]:
                ln = lines[r]
                notes = [ln["how"]] if ln["how"] else []
                if r in s["vo"]:
                    notes.append("за кадром")
                how = f' <span class="how">({esc(", ".join(notes))})</span>' if notes else ""
                o.append(f'<div class="line"><span class="who">{r}. {esc(ln["who"])}</span>{how}: {esc(ln["text"])}'
                         f'<span class="file">{esc(ln["file"])}</span></div>')
            if s["sound"]:
                o.append(f'<div class="sfx">Звук: {esc(s["sound"])}</div>')
            o.append("</div></div>")
        o.append("</div>")
    o.append(f'<p style="margin-top:40px;color:#777">Собрано из {esc(src.name)} скриптом инструменты/раскадровка.py. '
             'Хронометраж оценён по длине реплик: после озвучки поставьте реальные длительности.</p></main></body></html>')
    return "".join(o)


def build_csv(path, shots, lines):
    head = ["№", "Сцена", "Начало", "Длительность, с", "План", "Камера", "Фон", "В кадре", "Действие",
            "Реплики №", "Текст реплик", "Аудиофайлы", "Звук", "Титр / плашка / переход",
            "Аниматик", "Анимация", "Готово"]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(head)
        for s in shots:
            reps = s["reps"]
            txt = " / ".join(f'{lines[r]["who"]}: {lines[r]["text"]}' for r in reps)
            files = " ".join(dict.fromkeys(lines[r]["file"] for r in reps))
            extra = "; ".join(x for x in (f'титр: {s["title"]}' if s["title"] else "",
                                          f'плашка: {s["vote"]}' if s["vote"] else "",
                                          f'переход: {s["trans"]}' if s["trans"] else "") if x)
            w.writerow([s["idx"], f'{s["scene"]["num"]}. {s["scene"]["title"]}', tc(s["start"]),
                        f'{s["dur"]:g}'.replace(".", ","), PLAN_NAMES.get(s["plan"], s["plan"]),
                        CAMERA_NAMES.get(s["cam"], s["cam"]), s["bg"], s["cast_raw"], s["action"],
                        ", ".join(map(str, reps)), txt, files, s["sound"], extra, "", "", ""])


# Звуки по колонке «Звук» раскадровки: (подсказка, файл из папки Звуки/, громкость, длина в с или None = до конца кадра,
# когда вступает в долях кадра, группа — из одной группы в кадре звучит только первый подошедший)
SFX_RULES = [
    (r"песня-заставка, инструментальная", "zastavka_instr.mp3", 0.75, None, 0.0, "музыка"),   # инструменты/заставка.py
    (r"песня-заставка", "zastavka.mp3", 0.9, None, 0.0, "музыка"),
    (r"храп 110", "snore_loud.mp3", 0.85, None, 0.0, "храп"),                  # инструменты/синтез_звуков.py
    (r"храп", "snore.mp3", 0.6, None, 0.0, "храп"),
    (r"стук спиц", "spicy.mp3", 0.35, None, 0.0, ""),
    (r"блеян", "goat.mp3", 0.85, 1.4, 0.05, ""),
    (r"топоток", "steps_tiny.mp3", 0.4, 1.4, 0.0, "шаги"),
    (r"тяжёлые шаги", "steps_heavy.mp3", 0.8, None, 0.0, "шаги"),
    (r"топот", "steps_run.mp3", 0.5, None, 0.0, "шаги"),
    (r"шаги", "steps.mp3", 0.45, None, 0.0, "шаги"),
    (r"гонг", "gong.mp3", 0.7, 2.2, 0.0, "удар"),
    (r"бум.{0,3}головой|хлопок|шлепок", "hit_small.mp3", 0.6, 1.5, 0.3, "удар"),
    (r"\bбум\b|грохот", "hit_big.mp3", 0.55, 3.0, 0.45, "удар"),
    (r"сирен", "siren.mp3", 0.3, None, 0.0, ""),
    (r"сверч", "crickets.mp3", 0.4, 3.0, 0.0, ""),
    (r"капает", "drip.mp3", 0.45, None, 0.0, ""),
    (r"звон банок", "cans_rattle.mp3", 0.45, 2.0, 0.0, ""),
    (r"скрип", "wood_creak.mp3", 0.4, 2.0, 0.1, ""),
    (r"свисток", "kettle.mp3", 0.25, 3.0, 0.0, ""),
    (r"гром", "thunder.mp3", 0.3, 4.0, 0.0, ""),
    (r"треск ламп|рёв динамика", "glitch2.mp3", 0.4, 2.0, 0.0, "треск"),
    (r"треск|стрекот", "glitch1.mp3", 0.3, 2.0, 0.0, "треск"),
    (r"вжу|фьють", "whoosh1.mp3", 0.4, 1.2, 0.1, ""),
    (r"«пуф»", "whoosh3.mp3", 0.35, 1.0, 0.1, ""),
    (r"уведомлен", "vibration.mp3", 0.4, 1.5, 0.0, ""),
    (r"щелч", "flashlight_click.mp3", 0.6, 1.0, 0.0, ""),
    (r"шелест", "calendar.mp3", 0.35, 1.5, 0.0, ""),
    (r"шорох", "bush_rustle.mp3", 0.35, 2.0, 0.0, ""),
    (r"хлюп", "pour.mp3", 0.4, 0.8, 0.4, ""),
    (r"тревожная музыка", "heartbeat.mp3", 0.45, None, 0.0, ""),
    (r"гул", "engine.mp3", 0.15, None, 0.0, ""),
    (r"дзынь» плашки|колокольчик", "dzyn.mp3", 0.45, 1.2, 0.0, "дзынь"),
    (r"варган", "vargan.mp3", 0.6, 1.4, 0.1, "дзынь"),
    (r"писк", "pisk.mp3", 0.45, 0.9, 0.3, ""),
    (r"бип", "bip.mp3", 0.7, 0.2, 0.25, ""),
]


def sfx_cues(shots, sfx_dir: Path):
    out = []
    for s in shots:
        snd, used = s["sound"].lower(), set()
        for pat, f, vol, dur, at, grp in SFX_RULES:
            if (grp and grp in used) or not re.search(pat, snd) or not (sfx_dir / f).exists():
                continue
            if grp:
                used.add(grp)
            t = s["start"] + s["dur"] * at
            d = min(dur or s["dur"], s["start"] + s["dur"] - t + 0.3)
            out.append(dict(t=round(t, 2), f=f, v=vol, d=round(d, 2)))
    return out


def build_animatic(path, scenes, shots, lines, total, episode):
    times = line_times(shots, lines)
    sfx_dir = path.parent.parent / "Звуки"
    data = dict(
        total=round(total, 2), heroes=HEROES,
        audioDir=f"../Озвучка_Серия_{episode}/аудио/",
        sfxDir="../Звуки/", sfx=sfx_cues(shots, sfx_dir),
        scenes=[dict(n=sc["num"], name=sc["title"], s=sc["shots"][0]["start"]) for sc in scenes if sc["shots"]],
        shots=[dict(s=s["start"], d=s["dur"], idx=s["idx"], scene=s["scene"]["num"], plan=PLAN_NAMES.get(s["plan"], s["plan"]),
                    cam=CAMERA_NAMES.get(s["cam"], s["cam"]), tr=s["trans"], bg=s["bg"], ov=bool(s["title"] or s["vote"]) and s["plan"] != "ТИТР", act=esc(s["action"]), snd=esc(s["sound"]))
               for s in shots],
        lines=[dict(r=r, who=lines[r]["who"], text=esc(lines[r]["text"]), file=lines[r]["file"], a=a, b=b)
               for r, (a, b) in sorted(times.items(), key=lambda kv: kv[1][0])],
        svg=[s["svg"] for s in shots],
    )
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    tpl = (Path(__file__).parent / "аниматик_шаблон.html").read_text(encoding="utf-8")
    path.write_text(tpl.replace("{{ДАННЫЕ}}", blob).replace("{{СЕРИЯ}}", str(episode)), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Раскадровка серии из текстового исходника")
    ap.add_argument("исходник", type=Path)
    ap.add_argument("--озвучка", type=Path, help="таблица реплик (по умолчанию Озвучка_Серия_N/все_реплики.csv)")
    args = ap.parse_args()
    src = args.исходник.resolve()
    m = re.search(r"Серия_(\d+)", src.parent.name) or re.search(r"Серия_(\d+)", str(src))
    episode = m.group(1) if m else "?"
    voice = args.озвучка or (src.parent.parent / f"Озвучка_Серия_{episode}" / "все_реплики.csv")
    if not voice.exists():
        sys.exit(f"Не нашёл таблицу реплик: {voice}. Укажите её через --озвучка.")
    lines = load_lines(voice)
    voiced = attach_audio(lines, voice.parent / "аудио")
    print(f"Длительность по настоящей озвучке: {voiced} из {len(lines)} реплик"
          + ("" if voiced == len(lines) else ", остальные — оценка по числу знаков"))
    scenes, shots, problems = parse_source(src)
    errors, warnings = check(shots, lines)
    for p in problems:
        print("!", p)
    for e in errors:
        print("ОШИБКА:", e)
    for wmsg in warnings:
        print("замечание:", wmsg)
    if errors or any("пропущен" in p for p in problems):
        sys.exit("Раскадровка не собрана: исправьте ошибки в исходнике.")
    total = time_shots(shots, lines)
    for i, s in enumerate(shots, 1):
        s["idx"] = i
        s["svg"] = render_frame(s, i)
    out_html = src.parent / "раскадровка.html"
    out_csv = src.parent / "кадры.csv"
    out_html.write_text(build_html(src, scenes, shots, lines, total, problems + warnings, episode), encoding="utf-8")
    build_csv(out_csv, shots, lines)
    out_anim = src.parent / "аниматик.html"
    build_animatic(out_anim, scenes, shots, lines, total, episode)
    print(f"Кадров: {len(shots)}, реплик: {len(lines)}, хронометраж ≈ {tc(total)}")
    for sc in scenes:
        if sc["shots"]:
            a, b = sc["shots"][0], sc["shots"][-1]
            print(f"  сцена {sc['num']:>11}: кадры {a['idx']:>3}–{b['idx']:<3} {tc(b['start'] + b['dur'] - a['start'])}")
    print(f"Готово: {out_html}\n        {out_anim}\n        {out_csv}")


if __name__ == "__main__":
    main()
