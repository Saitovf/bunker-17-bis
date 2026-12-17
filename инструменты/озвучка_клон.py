# Озвучка клоном голоса: Chatterbox Multilingual (github.com/resemble-ai/chatterbox, MIT), локально, без интернета.
# Тембр берётся из образца инструменты/голос_образец.wav (10 с речи). Каждой роли — своя высота, темп и эффект.
# Женские роли — тем же голосом, поднятым на 5–6 полутонов. Роли, которых нет в CAST (хор), не трогаются.
# Каждая реплика проверяется распознаванием речи (faster-whisper); при пропусках слов — до 3 попыток с другим зерном.
#
# Запуск из папки «Бункер Мультик» (Python из окружения Chatterbox):
#   & "$env:USERPROFILE\.den14-tts\chatterbox\Scripts\python.exe" -I инструменты\озвучка_клон.py Шортс\Серия_02\реплики.csv
#   ... --только 3,7     только эти реплики
# Перед перезаписью прежние mp3 копируются в <папка таблицы>/аудио_edge/. ~40 с на реплику на процессоре.

import argparse, csv, glob, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REF = HERE / "голос_образец.wav"

# pitch — во сколько раз выше (1.12 ≈ +2 полутона), tempo — темп, exag — подача (0.5 ровно, 0.8 ярко), fx — эффект ffmpeg
CAST = {
    "КУЗЬМИЧ": dict(pitch=0.94, tempo=0.97, exag=0.45, fx="evm"),
    "ТЁМА":    dict(pitch=1.13, tempo=1.10, exag=0.65, fx=""),
    "ЭДУАРД":  dict(pitch=1.06, tempo=1.03, exag=0.60, fx=""),
    "БЫЧОК":   dict(pitch=0.84, tempo=0.92, exag=0.50, fx="big"),
    "МУХИН":   dict(pitch=0.98, tempo=0.98, exag=0.60, fx="room"),
    "МУЖЧИНА": dict(pitch=1.04, tempo=1.08, exag=0.70, fx=""),
    # женские роли: тот же голос, выше на 5–6 полутонов, форманты сдвигаются вместе с высотой (fem=True)
    "ЗИНАИДА": dict(pitch=1.33, tempo=1.06, exag=0.70, fx="sharp", fem=True),
    "КАРИНА":  dict(pitch=1.38, tempo=1.00, exag=0.35, fx="", fem=True),
    "ЛИЛИЯ":   dict(pitch=1.45, tempo=0.90, exag=0.45, fx="soft", fem=True),
    "МАМА":    dict(pitch=1.45, tempo=0.95, exag=0.40, fx="screen", fem=True),
}
FX = {
    "evm":  "highpass=f=140,lowpass=f=5500,aecho=0.8:0.4:22:0.16",
    "big":  "bass=g=5",
    "room": "aecho=0.8:0.6:45:0.12",
    "sharp": "highpass=f=140,treble=g=3",
    "soft": "aecho=0.8:0.6:60:0.15",
    "screen": "aecho=0.8:0.7:90|180:0.3|0.15,highpass=f=120",
}
REMARKS = [  # ремарка → поправки подачи, темпа, громкости
    (r"кричит|орёт|в ужасе|возмущённо", dict(exag=0.25, tempo=1.04)),
    (r"громк|командно|горячо|торжественно", dict(exag=0.15)),
    (r"быстро|мгновенно", dict(tempo=1.08)),
    (r"медленно|медитативно", dict(tempo=0.92)),
    (r"тихо|смущённо|виновато|шёпот", dict(exag=-0.1, vol=0.75)),
    (r"басом", dict(pitch=0.92)),
]
SPELL = {"ЭВМ": "эвээм", "ТЦ": "тэцэ", "СМС": "эсэмэс"}
NUM = {"0": "ноль", "1": "один", "2": "два", "3": "три", "4": "четыре", "5": "пять", "7": "семь", "8": "восемь",
       "10": "десять", "12": "двенадцать", "17": "семнадцать", "20": "двадцать", "40": "сорок", "100": "сто", "110": "сто десять"}
NUMERAL = re.compile(r"^(ноль|один|одн|два|две|три|четыр|пят|шест|сем|восем|девят|десят|двенадцат|двадцат|сорок|сто)")
norm = lambda s: s.lower().replace("ё", "е").replace("-", "")


def normalize(t):
    for k, v in SPELL.items():
        t = re.sub(rf"\b{k}\b", v, t)
    t = re.sub(r"\d+", lambda m: NUM.get(m.group(0), m.group(0)), t)
    t = re.sub(r"\b[А-ЯЁ]{2,}\b", lambda m: m.group(0).lower(), t)
    t = re.sub(r"\s*—\s*([квсуо])\s", r"... \1 ", t, flags=re.I)
    t = t.replace("—", ",").replace("…", "...")
    t = re.sub(r"[«»\"“”„()*#]", "", t)
    return re.sub(r"\s+", " ", t).strip(" ,")


def find_ffmpeg():
    p = shutil.which("ffmpeg")
    if p:
        return p
    for exe in sorted((Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages").glob("Gyan.FFmpeg*/*/bin/ffmpeg.exe")):
        return str(exe)
    sys.exit("Не найден ffmpeg")


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("таблица")
    ap.add_argument("--только", default="")
    a = ap.parse_args()
    table = Path(a.таблица).resolve()
    out_dir, bak_dir = table.parent / "аудио", table.parent / "аудио_edge"
    with table.open(encoding="utf-8-sig") as f:
        rows = list(csv.reader(f, delimiter=";"))
    ix = {c: rows[0].index(c) for c in ("№", "Персонаж", "Как сказать", "Текст для озвучки", "Имя аудиофайла")}
    only = {int(x) for x in re.findall(r"\d+", a.только)}
    todo = [dict(n=int(r[ix["№"]]), who=r[ix["Персонаж"]], how=r[ix["Как сказать"]].lower(), text=r[ix["Текст для озвучки"]],
                 file=r[ix["Имя аудиофайла"]]) for r in rows[1:] if r]
    todo = [l for l in todo if l["who"] in CAST and (not only or l["n"] in only)]
    print(f"Реплик к озвучке клоном: {len(todo)}. Образец: {REF.name}", flush=True)
    if not todo:
        return

    os.environ.setdefault("HF_HOME", str(Path.home() / ".den14-tts" / "hf"))
    import torch
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    from faster_whisper import WhisperModel
    tts = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    SR = tts.sr
    asr = WhisperModel("small", device="cpu", compute_type="int8")
    ff, tmp = find_ffmpeg(), Path(tempfile.mkdtemp(prefix="bunker_clone_"))

    def score(x, text):
        a16 = np.interp(np.arange(0, len(x), SR / 16000), np.arange(len(x)), x).astype(np.float32)
        said = " ".join(s.text for s in asr.transcribe(a16, language="ru", beam_size=5)[0])
        heard = [norm(w) for w in re.findall(r"[^\W\d_]+", said)]
        need = [norm(w) for w in re.findall(r"[^\W\d_]+", text)]
        if re.search(r"\d", said):
            need = [w for w in need if not NUMERAL.match(w)]
        pool, hit = list(heard), 0
        for w in need:
            if w in pool:
                pool.remove(w); hit += 1
        return hit / max(1, len(need))

    def trim(x):
        idx = np.where(np.abs(x) > 0.01)[0]
        return x[max(0, idx[0] - int(0.04 * SR)): idx[-1] + int(0.12 * SR)] if len(idx) else x

    import soundfile as sf
    t0, bad = time.time(), []
    for i, l in enumerate(todo, 1):
        c = dict(CAST[l["who"]]); vol = 1.0
        for pat, m in REMARKS:
            if re.search(pat, l["how"]):
                c["exag"] += m.get("exag", 0); c["tempo"] *= m.get("tempo", 1); c["pitch"] *= m.get("pitch", 1); vol *= m.get("vol", 1)
        text, best = normalize(l["text"]), None
        for attempt in range(3):
            torch.manual_seed(1000 * attempt + l["n"])
            x = tts.generate(text, language_id="ru", audio_prompt_path=str(REF), exaggeration=min(1.0, max(0.25, c["exag"])),
                             cfg_weight=0.5).squeeze().numpy().astype(np.float32)
            x = trim(x); sc = score(x, text)
            if best is None or sc > best[0]:
                best = (sc, x)
            if sc >= 0.9:
                break
        sc, x = best
        raw = tmp / "raw.wav"; sf.write(raw, x, SR)
        out = out_dir / l["file"]
        if out.exists() and not (bak_dir / l["file"]).exists():
            bak_dir.mkdir(exist_ok=True); shutil.copy2(out, bak_dir / l["file"])
        chain = []
        if abs(c["pitch"] - 1) > 0.01:
            keep = not c.get("fem") and (c["pitch"] > 1.1 or c["pitch"] < 0.9)   # женским — форманты вверх вместе с высотой
            chain.append(f"rubberband=pitch={c['pitch']:.3f}" + (":formant=preserved" if keep else ""))
        if abs(c["tempo"] - 1) > 0.01:
            chain.append(f"atempo={c['tempo']:.3f}")
        if FX.get(c["fx"]):
            chain.append(FX[c["fx"]])
        chain += ["loudnorm=I=-17:TP=-1.5:LRA=11", f"volume={vol:.2f}", "aresample=44100"]
        subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw), "-af", ",".join(chain),
                        "-ac", "1", "-c:a", "libmp3lame", "-b:a", "128k", str(out)], check=True)
        if sc < 0.9:
            bad.append(l["n"])
        el = time.time() - t0
        print(f"  [{i}/{len(todo)}] №{l['n']} {l['who']}: распознано {sc:.0%}, осталось ≈ {el / i * (len(todo) - i) / 60:.0f} мин", flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"Готово за {(time.time() - t0) / 60:.0f} мин.")
    if bad:
        print("Переслушать (распознано < 90%): --только " + ",".join(map(str, bad)))


if __name__ == "__main__":
    main()
