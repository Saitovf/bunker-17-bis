# Песня-заставка «БУНКЕР 17-БИС»: бодрый марш на синтезаторе + хоровая речёвка голосами Vosk.
# Музыка синтезируется с нуля (без чужих семплов), поэтому права на неё ваши.
#
#   & "$env:USERPROFILE\.den14-tts\vosk\Scripts\python.exe" -I инструменты\заставка.py
#
# Получится:
#   Звуки/zastavka.mp3        — 15 с, марш + хор (кадр 9, заставка)
#   Звуки/zastavka_instr.mp3  — 20 с, инструментальная версия (кадр 252, финальные титры)
# Мелодию, аккорды и слова можно поменять ниже (MELODY, CHORDS, CHANT) и запустить скрипт снова.

import os, shutil, subprocess, sys, tempfile, wave
from pathlib import Path

import numpy as np

SR = 44100
ROOT = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------- музыка (MIDI-ноты, длительность в долях)
# C5=72. None — пауза. 8 тактов по 4 доли.
MELODY = [
    [(72, 1), (67, .5), (67, .5), (72, 1), (76, 1)],
    [(74, 1.5), (72, .5), (71, 1), (67, 1)],
    [(69, 1), (69, .5), (71, .5), (72, 1), (74, 1)],
    [(76, 2), (79, 1), (None, 1)],
    [(77, 1), (76, .5), (74, .5), (76, 1), (72, 1)],
    [(74, 1), (71, .5), (72, .5), (74, 1), (67, 1)],
    [(72, 1), (76, 1), (79, 1), (76, 1)],
    [(84, 1.5), (None, 2.5)],
]
CHORDS = ["C", "G", "Am", "C", "F", "G", "C", "C!"]          # «!» — финальный удар всем оркестром
TRIADS = {"C": (60, 64, 67), "G": (55, 59, 62), "Am": (57, 60, 64), "F": (53, 57, 60)}
ROLLS = {3: 3, 6: 3}                                          # такт: с какой доли барабанная дробь

# хоровая речёвка: (доля от начала, слова, сколько долей длится). Такты 5–8.
CHANT = [(16, "Семь героев!", 1.7), (18, "Три места!", 1.7), (20, "Кто уйдёт,", 1.6), (22, "решаете вы!", 1.9),
         (24, "Бункер!", 0.95), (25.2, "Семнадцать!", 1.6), (28, "Бис!", 0.9)]
CHOIR = [(0, 1.0, 0.00), (3, 1.0, 0.02), (4, 0.94, 0.01), (2, 1.06, 0.03), (1, 0.97, 0.015), (3, 0.89, 0.025)]


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def adsr(n, a=0.01, d=0.08, s=0.7, r=0.06):
    t = np.arange(n) / SR
    dur = n / SR
    e = np.where(t < a, t / a, np.where(t < a + d, 1 - (1 - s) * (t - a) / d, s))
    rel = np.clip((dur - t) / r, 0, 1)
    return e * rel


def saw(freq, n, bright=14, vib=0.0, detune=0.0):
    t = np.arange(n) / SR
    f = freq * (1 + detune) * (1 + vib * np.sin(2 * np.pi * 5.5 * t) * np.clip(t / 0.25, 0, 1))
    ph = 2 * np.pi * np.cumsum(f) / SR
    out = np.zeros(n)
    for k in range(1, bright + 1):
        if k * freq > 12000:
            break
        out += np.sin(k * ph) / k
    return out


def square(freq, n, bright=9):
    ph = 2 * np.pi * freq * np.arange(n) / SR
    return sum(np.sin(k * ph) / k for k in range(1, bright + 1, 2))


def noise(n, seed):
    return np.random.default_rng(seed).uniform(-1, 1, n)


def kick():
    n = int(SR * 0.22); t = np.arange(n) / SR
    f = 48 + 95 * np.exp(-t / 0.025)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.12)


def snare(seed):
    n = int(SR * 0.16); t = np.arange(n) / SR
    nz = np.diff(noise(n + 1, seed))
    return (nz * 0.8 + 0.5 * np.sin(2 * np.pi * 185 * t)) * np.exp(-t / 0.045)


def hat(seed):
    n = int(SR * 0.04); t = np.arange(n) / SR
    return np.diff(np.diff(noise(n + 2, seed))) * np.exp(-t / 0.01)


def build_music(bpm, bars, chant_duck=False):
    beat = 60 / bpm
    total = int(SR * (bars * 4 * beat + 1.8))
    mix = {k: np.zeros(total) for k in ("lead", "bass", "chord", "kick", "snare", "hat", "crash")}

    def put(track, start_sec, sig):
        i = int(start_sec * SR)
        j = min(total, i + len(sig))
        mix[track][i:j] += sig[: j - i]

    for b in range(bars):
        mb = b % 8                                     # инструменталка повторяет 8 тактов по кругу
        t0 = b * 4 * beat
        final = CHORDS[mb].endswith("!") and b == bars - 1
        # мелодия: «медь» из двух расстроенных пил и квадратной волны октавой ниже
        pos = 0.0
        for note, d in MELODY[mb]:
            if note is not None:
                n = int(SR * d * beat * (2.2 if final else 0.92))
                s = (saw(hz(note), n, vib=0.006, detune=0.0035) + saw(hz(note), n, vib=0.006, detune=-0.0035)) * 0.5
                s += 0.3 * square(hz(note - 12), n)
                g = 0.45 if (chant_duck and 4 <= mb <= 6) else 1.0
                put("lead", t0 + pos * beat, s * adsr(n, 0.015, 0.12, 0.75, 0.08) * g)
            pos += d
        root, third, fifth = TRIADS[CHORDS[mb].rstrip("!")]
        if final:
            n = int(SR * 2.4)
            put("bass", t0, square(hz(root - 24), n) * adsr(n, 0.005, 0.3, 0.5, 1.2))
            for m in (root, third, fifth, root + 12):
                put("chord", t0, saw(hz(m), n, bright=8) * adsr(n, 0.005, 0.3, 0.4, 1.2))
            put("crash", t0, np.diff(noise(int(SR * 2.2) + 1, b)) * np.exp(-np.arange(int(SR * 2.2)) / SR / 0.7))
            put("kick", t0, kick())
            continue
        # «ум-па»: бас и бочка на 1 и 3, аккорд и малый барабан на 2 и 4
        for q in range(4):
            if q % 2 == 0:
                m = root if q == 0 else fifth
                n = int(SR * beat * 0.55)
                put("bass", t0 + q * beat, square(hz(m - 24 if m >= 60 else m - 12), n) * adsr(n, 0.005, 0.1, 0.6, 0.05))
                put("kick", t0 + q * beat, kick())
            else:
                n = int(SR * beat * 0.35)
                for m in (root, third, fifth):
                    put("chord", t0 + q * beat, saw(hz(m), n, bright=8) * adsr(n, 0.004, 0.06, 0.5, 0.05))
                put("snare", t0 + q * beat, snare(b * 10 + q))
            for h in (0, 0.5):
                put("hat", t0 + (q + h) * beat, hat(b * 100 + q * 2 + int(h * 2)))
        if mb in ROLLS:                                # дробь шестнадцатыми с нарастанием
            start = ROLLS[mb]
            steps = int((4 - start) * 4)
            for k in range(steps):
                put("snare", t0 + (start + k / 4) * beat, snare(b * 1000 + k) * (0.4 + 0.6 * k / steps))
        if b == 0:
            put("crash", t0, np.diff(noise(int(SR * 1.6) + 1, 7)) * np.exp(-np.arange(int(SR * 1.6)) / SR / 0.5))

    levels = dict(lead=0.30, bass=0.34, chord=0.10, kick=0.55, snare=0.22, hat=0.05, crash=0.16)
    return sum(mix[k] * v for k, v in levels.items()), beat


# ---------------------------------------------------------------- хор


def find_ffmpeg():
    p = shutil.which("ffmpeg")
    if p:
        return p
    root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    for exe in sorted(root.glob("Gyan.FFmpeg*/*/bin/ffmpeg.exe")):
        return str(exe)
    sys.exit("Не найден ffmpeg. Установите: winget install Gyan.FFmpeg")


def read_wav(p):
    with wave.open(str(p)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64) / 32768
        return x, w.getframerate()


def write_wav(p, x, sr=SR):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def build_chant(beat, total_len, ffmpeg, tmp):
    from vosk_tts import Model, Synth
    synth = Synth(Model(model_name="vosk-model-tts-ru-0.9-multi"))
    out = np.zeros(total_len)
    voices = sorted({s for s, _, _ in CHOIR})
    for k, (at, words, dur) in enumerate(CHANT):
        print(f"  хор: «{words}»", flush=True)
        raw = {}
        for spk in voices:
            p = tmp / f"w{k}_{spk}.wav"
            synth.synth(words, str(p), speaker_id=spk, speech_rate=1.15)
            x, sr = read_wav(p)
            idx = np.where(np.abs(x) > 0.02)[0]
            x = x[idx[0]: idx[-1] + int(0.03 * sr)] if len(idx) else x
            write_wav(p, x, sr)
            raw[spk] = (p, len(x) / sr)
        target = dur * beat
        for j, (spk, pitch, delay) in enumerate(CHOIR):
            p, length = raw[spk]
            tempo = min(2.2, max(0.6, length / target))
            q = tmp / f"c{k}_{j}.wav"
            subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(p), "-af",
                            f"rubberband=tempo={tempo:.3f}:pitch={pitch * 1.04:.3f},aresample={SR}", str(q)], check=True)
            y, _ = read_wav(q)
            y = y / max(1e-6, np.abs(y).max())
            i = int((at * beat + delay) * SR)
            j2 = min(total_len, i + len(y))
            out[i:j2] += y[: j2 - i] * (1.3 if words == "Бис!" else 1.0)
    return out / len(CHOIR) * 2.2


def export(ffmpeg, x, path, tmp, fx):
    x = x / max(1e-6, np.abs(x).max()) * 0.95
    w = tmp / "mix.wav"
    write_wav(w, x)
    subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(w), "-af",
                    f"{fx}aecho=0.8:0.5:55|110:0.18|0.08,loudnorm=I=-15:TP=-1:LRA=9,aresample={SR}",
                    "-ac", "2", "-c:a", "libmp3lame", "-b:a", "192k", str(path)], check=True)
    print(f"Готово: {path}")


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ffmpeg = find_ffmpeg()
    out_dir = ROOT / "Звуки"
    out_dir.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="bunker_song_"))
    try:
        # заставка: 8 тактов при 128 ударах в минуту = ровно 15 секунд
        music, beat = build_music(128, 8, chant_duck=True)
        music = music[: int(SR * 15.0)]
        chant = build_chant(beat, len(music), ffmpeg, tmp)
        song = music / max(1e-6, np.abs(music).max()) + chant * 0.9
        export(ffmpeg, song, out_dir / "zastavka.mp3", tmp, "afade=t=out:st=14.3:d=0.7,")
        # титры: 12 тактов при 144 ударах в минуту = ровно 20 секунд
        instr, _ = build_music(144, 12)
        instr = instr[: int(SR * 20.0)]
        export(ffmpeg, instr, out_dir / "zastavka_instr.mp3", tmp, "afade=t=out:st=19.0:d=1.0,")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
