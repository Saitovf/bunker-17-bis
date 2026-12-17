# Черновая озвучка серии голосами Vosk TTS (github.com/alphacep/vosk-tts, Apache 2.0: можно и с монетизацией).
# Русская модель, работает без интернета. 5 базовых голосов; из них ffmpeg делает 10 героев (высота, темп, эффекты).
# Каждая реплика проверяется распознаванием речи (faster-whisper): если слова потерялись, реплика перезаписывается.
#
# Запуск из PowerShell в папке «Бункер Мультик» (Python из окружения, которое поставил зомби-проект):
#   & "$env:USERPROFILE\.den14-tts\vosk\Scripts\python.exe" -I инструменты\озвучка_vosk.py Озвучка_Серия_1\все_реплики.csv
# Готовые файлы пропускаются, поэтому скрипт можно прервать и запустить снова. Ключи:
#   --заново            перезаписать всё
#   --только 83,109     только эти реплики (удобно переделать неудачные)
#   --часть 1/3         треть реплик: можно запустить три окна параллельно, будет быстрее
#   --без-проверки      не сверять распознаванием (быстрее, но пропущенные слова не заметите)

import argparse, csv, os, re, shutil, subprocess, sys, tempfile, time, wave
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------- кастинг
# spk: 0, 2 — женские пониже, 1 — женский высокий, 3, 4 — мужские. rate: темп (больше — быстрее).
# pitch: высота после синтеза (1.12 ≈ +2 полутона). fx: эффект ffmpeg.
CAST = {
    "КУЗЬМИЧ": dict(spk=3, rate=0.86, pitch=0.90, fx="lamp"),
    "ЗИНАИДА": dict(spk=2, rate=1.12, pitch=1.00, fx="sharp"),
    "ТЁМА":    dict(spk=4, rate=1.22, pitch=1.16, fx=""),
    "ЭДУАРД":  dict(spk=3, rate=1.06, pitch=1.20, fx=""),
    "КАРИНА":  dict(spk=0, rate=1.08, pitch=0.95, fx="flat"),
    "БЫЧОК":   dict(spk=4, rate=0.84, pitch=0.80, fx="big"),
    "ЛИЛИЯ":   dict(spk=1, rate=0.88, pitch=1.00, fx="soft"),
    "МУХИН":   dict(spk=3, rate=1.04, pitch=1.00, fx="room"),
    "МАМА":    dict(spk=1, rate=0.95, pitch=1.10, fx="screen"),
    "ПЫЛЕСОС": dict(spk=1, rate=0.92, pitch=1.25, fx="robot"),
    "МУЖЧИНА": dict(spk=4, rate=1.12, pitch=1.05, fx=""),
}
DEFAULT = dict(spk=3, rate=1.0, pitch=1.0, fx="")
CHORUS = [(0, 1.0, 0.00), (1, 0.97, 0.04), (2, 1.05, 0.02), (3, 1.0, 0.03), (4, 0.95, 0.01), (4, 1.12, 0.05), (3, 1.18, 0.02)]

FX = {
    "lamp":   "highpass=f=180,lowpass=f=3800,aecho=0.8:0.5:18|33:0.25|0.15,flanger=delay=1:depth=1:speed=0.3",
    "sharp":  "highpass=f=140,treble=g=4",
    "flat":   "lowpass=f=6000",
    "big":    "bass=g=5",
    "soft":   "lowpass=f=7000,aecho=0.8:0.6:60:0.2",
    "room":   "aecho=0.8:0.6:45:0.15",
    "screen": "aecho=0.8:0.7:90|180:0.3|0.15,highpass=f=120",
    "robot":  "acrusher=bits=6:mix=0.35,flanger=delay=3:depth=3:speed=2,highpass=f=300",
}

# ремарка из таблицы → поправки (темп, высота, громкость, дрожь)
REMARKS = [
    (r"ещё быстрее", dict(rate=1.3)),
    (r"быстро|мгновенно|на бегу", dict(rate=1.12)),
    (r"медленно|тягуче|медитативно|неторопливо|торжественно|задыхаясь|тяжело дыша|запинаясь", dict(rate=0.9)),
    (r"шёпот", dict(vol=0.45, rate=1.04)),
    (r"тихо|смущённо|виновато|неохотно", dict(vol=0.7)),
    (r"громк|громче|кричит|орёт|в ужасе|возмущённо|командно|горячо", dict(rate=1.06, pitch=1.04)),
    (r"басом|баритоном", dict(pitch=0.82)),
    (r"тонко|высоко|визгливо", dict(pitch=1.15)),
    (r"простодушно|деревенск", dict(rate=0.85, pitch=0.9)),
    (r"плач|слёз|рыда|растрогав|всхлип", dict(shake=True)),
]

# ---------------------------------------------------------------- текст
SPELL = {"ЭВМ": "эвээм", "ТЦ": "тэцэ", "ГОСТ": "гост", "СМС": "эсэмэс"}
NUM = {"0": "ноль", "1": "один", "2": "два", "3": "три", "4": "четыре", "5": "пять", "6": "шесть", "7": "семь", "8": "восемь", "9": "девять",
       "10": "десять", "17": "семнадцать", "40": "сорок", "100": "сто"}
WORD_RE = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
NUMERAL = re.compile(r"^(ноль|нол|один|одн|два|две|двух|три|трех|четыр|пят|шест|сем|восем|девят|десят|одиннадцат|двенадцат|"
                     r"двадцат|тридцат|сорок|пятьдесят|шестьдесят|семьдесят|восемьдесят|девяност|сто|двест|трист|четырест|"
                     r"пятьсот|шестьсот|семьсот|восемьсот|девятьсот|тысяч|миллион|полтор)")


def normalize(t):
    for k, v in SPELL.items():
        t = re.sub(rf"\b{k}\b", v, t)
    t = re.sub(r"\d+", lambda m: NUM.get(m.group(0), " ".join(NUM[c] for c in m.group(0))), t)
    t = re.sub(r"\b[А-ЯЁ]{2,}\b", lambda m: m.group(0).lower(), t)          # КАПСЛОК читает по буквам
    t = t.replace("—", ",").replace("–", ",").replace("…", "...")
    t = re.sub(r"[«»\"“”„()\[\]*#]", "", t)
    t = re.sub(r"\s*,\s*([,.!?])", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip(" ,")
    return t


norm = lambda s: s.lower().replace("ё", "е").replace("-", "")

# ---------------------------------------------------------------- программы


def find_ffmpeg():
    p = shutil.which("ffmpeg")
    if p:
        return p
    root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    for exe in sorted(root.glob("Gyan.FFmpeg*/*/bin/ffmpeg.exe")):
        return str(exe)
    sys.exit("Не найден ffmpeg. Установите: winget install Gyan.FFmpeg")


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("таблица")
    ap.add_argument("--заново", action="store_true")
    ap.add_argument("--только", default="")
    ap.add_argument("--часть", default="1/1")
    ap.add_argument("--без-проверки", dest="nocheck", action="store_true")
    a = ap.parse_args()

    table = Path(a.таблица).resolve()
    out_dir = table.parent / "аудио"
    out_dir.mkdir(exist_ok=True)
    with table.open(encoding="utf-8-sig") as f:
        rows = list(csv.reader(f, delimiter=";"))
    head = rows[0]
    ix = {c: head.index(c) for c in ("№", "Персонаж", "Как сказать", "Текст для озвучки", "Имя аудиофайла")}
    lines = [dict(n=int(r[ix["№"]]), who=r[ix["Персонаж"]], how=r[ix["Как сказать"]], text=r[ix["Текст для озвучки"]],
                  file=r[ix["Имя аудиофайла"]]) for r in rows[1:] if r]
    only = {int(x) for x in re.findall(r"\d+", a.только)}
    k, n = map(int, a.часть.split("/"))
    todo = [l for i, l in enumerate(lines) if i % n == k - 1 and (not only or l["n"] in only)
            and (a.заново or only or not (out_dir / l["file"]).exists())]
    print(f"Реплик к озвучке: {len(todo)} из {len(lines)}. Папка: {out_dir}", flush=True)
    if not todo:
        return

    ffmpeg = find_ffmpeg()
    from vosk_tts import Model, Synth
    synth = Synth(Model(model_name="vosk-model-tts-ru-0.9-multi"))
    asr = None
    if not a.nocheck:
        os.environ.setdefault("HF_HOME", str(Path.home() / ".den14-tts" / "hf"))
        from faster_whisper import WhisperModel
        asr = WhisperModel("small", device="cpu", compute_type="int8")
    tmp = Path(tempfile.mkdtemp(prefix="bunker_tts_"))

    def say(text, spk, rate, path):
        synth.synth(text, str(path), speaker_id=spk, speech_rate=rate)
        with wave.open(str(path)) as w:
            sr = w.getframerate()
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        idx = np.where(np.abs(x) > 0.01)[0]                                   # обрезать тишину по краям
        if len(idx):
            x = x[max(0, idx[0] - int(0.04 * sr)): idx[-1] + int(0.1 * sr)]
        return x, sr

    def score(x, sr, text):
        if asr is None:
            return 1.0
        a16 = np.interp(np.arange(0, len(x), sr / 16000), np.arange(len(x)), x).astype(np.float32)
        segs, _ = asr.transcribe(a16, language="ru", beam_size=5)
        said = " ".join(s.text for s in segs)
        heard = [norm(w) for w in re.findall(r"[^\W\d_]+", said)]
        need = [norm(w) for w in re.findall(r"[^\W\d_]+", text)]
        if re.search(r"\d", said):          # распознавание пишет числа цифрами: числительные не считаем
            need = [w for w in need if not NUMERAL.match(w)]
        if not need:
            return 1.0
        pool, hit = list(heard), 0
        for w in need:
            if w in pool:
                pool.remove(w); hit += 1
        return hit / len(need)

    def write_wav(path, x, sr):
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())

    t_start, bad = time.time(), []
    for i, l in enumerate(todo, 1):
        text = normalize(l["text"])
        c = dict(CAST.get(l["who"], DEFAULT))
        rate, pitch, vol, shake = c["rate"], c["pitch"], 1.0, False
        for pat, m in REMARKS:
            if re.search(pat, l["how"].lower()):
                rate *= m.get("rate", 1); pitch *= m.get("pitch", 1); vol *= m.get("vol", 1); shake |= m.get("shake", False)
        raw = tmp / "raw.wav"
        if l["who"] == "ВСЕ ХОРОМ":
            parts = []
            for j, (spk, p, d) in enumerate(CHORUS):
                x, sr = say(text, spk, 1.0, tmp / f"c{j}.wav")
                write_wav(tmp / f"c{j}.wav", x, sr)
                parts.append((tmp / f"c{j}.wav", p, d))
            inputs = sum((["-i", str(p)] for p, _, _ in parts), [])
            g = ";".join(f"[{j}]rubberband=pitch={p},adelay={int(d * 1000)}:all=1[v{j}]" for j, (_, p, d) in enumerate(parts))
            g += ";" + "".join(f"[v{j}]" for j in range(len(parts))) + f"amix=inputs={len(parts)}:normalize=0,aecho=0.8:0.6:40:0.2"
            subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *inputs, "-filter_complex", g, str(raw)], check=True)
            sc, tries = 1.0, 1
        else:
            best = None
            for tries, r in enumerate([rate, rate * 0.93, rate * 1.05], 1):
                x, sr = say(text, c["spk"], r, raw)
                sc = score(x, sr, text)
                if best is None or sc > best[0]:
                    best = (sc, x, sr)
                if sc >= 0.9:
                    break
            sc, x, sr = best
            write_wav(raw, x, sr)
        chain = []
        if abs(pitch - 1) > 0.01:
            chain.append(f"rubberband=pitch={pitch:.3f}:formant=preserved" if pitch > 1.12 or pitch < 0.88 else f"rubberband=pitch={pitch:.3f}")
        if FX.get(c["fx"]):
            chain.append(FX[c["fx"]])
        if shake:
            chain.append("vibrato=f=6.5:d=0.35")
        chain += ["loudnorm=I=-17:TP=-1.5:LRA=11", f"volume={vol:.2f}", "aresample=44100"]
        subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw), "-af", ",".join(chain),
                        "-ac", "1", "-c:a", "libmp3lame", "-b:a", "128k", str(out_dir / l["file"])], check=True)
        if sc < 0.9:
            bad.append(l["n"])
        el = time.time() - t_start
        print(f"  [{i}/{len(todo)}] №{l['n']} {l['who']}: распознано {sc:.0%} (попыток {tries}), "
              f"осталось ≈ {el / i * (len(todo) - i) / 60:.0f} мин", flush=True)

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"Готово за {(time.time() - t_start) / 60:.0f} мин.")
    if bad:
        print("Стоит переслушать (распознано меньше 90% слов): " + ", ".join(map(str, bad)))
        print("Переделать только их: --только " + ",".join(map(str, bad)))


if __name__ == "__main__":
    main()
