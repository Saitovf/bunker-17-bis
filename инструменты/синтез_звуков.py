# Мультяшные звуки без чужих записей (права ваши): храп, коза, стук спиц, шаги.
# Храп и коза — «голос актёра», как в мультфильмах: Vosk TTS произносит «Хрррр… Пффф…» и «Мээээ»,
# дальше обработка: храп превращается в шёпот с хлопками нёба, коза — выше и с дрожью блеяния.
# Спицы и шаги синтезируются с нуля.
#
#   & "$env:USERPROFILE\.den14-tts\vosk\Scripts\python.exe" -I инструменты\синтез_звуков.py
#
# Получится в папке Звуки/:
#   snore_loud.mp3 — богатырский храп Бычка «на 110 дБ» (кадр 223)
#   snore.mp3      — обычный храп (кадр 234)
#   spicy.mp3      — стук вязальных спиц (кадр 234)
#   goat.mp3       — коза: «Мэ-э-э» (кадр 257)
#   steps_run.mp3, steps_heavy.mp3, steps.mp3, steps_tiny.mp3 — топот, тяжёлые шаги Бычка,
#                    шарканье лунатика, топоток таракана (кадры 19, 32, 42, 282, 259)
#
# Vosk каждый раз произносит чуть по-разному, поэтому готовые файлы не перезаписываются.
# Не понравился звук — удалите его файл (или запустите с --заново) и переслушайте новый дубль.

import os, shutil, subprocess, sys, tempfile, wave
from pathlib import Path

import numpy as np

SR = 44100
ROOT = Path(__file__).resolve().parent.parent
rng = np.random.default_rng(9)


def band(x, lo, hi):
    """Полосовой фильтр через БПФ (мягкие края)."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    m = 1 / (1 + (lo / np.maximum(f, 1)) ** 4) / (1 + (f / hi) ** 4)
    return np.fft.irfft(np.fft.rfft(x) * m, len(x))


def whisperize(x, keep=0.0):
    """Голос → шёпот: огибающая спектра остаётся, высота голоса заменяется шумом."""
    N, H = 2048, 512
    win = np.hanning(N)
    y = np.zeros(len(x) + N)
    for i in range(0, len(x) - N, H):
        X = np.fft.rfft(x[i:i + N] * win)
        mag = np.convolve(np.abs(X), np.ones(9) / 9, "same")
        Y = mag * np.exp(1j * rng.uniform(0, 2 * np.pi, len(mag))) * (1 - keep) + X * keep
        y[i:i + N] += np.fft.irfft(Y, N) * win
    return y[:len(x)]


def flutter(n, rate, depth, jit=0.15):
    """Хлопки мягкого нёба: короткие всплески громкости rate раз в секунду."""
    am = np.ones(n) * (1 - depth)
    bt = np.arange(int(SR * 0.012)) / SR
    b = np.sin(np.pi * bt / bt[-1]) ** 2
    pos = 0.0
    while pos < n - len(b):
        am[int(pos):int(pos) + len(b)] += depth * b
        pos += SR / rate * (1 + jit * rng.standard_normal())
    return am


def needles(total=3.0):
    n = int(SR * total)
    out = np.zeros(n)
    ct = np.arange(int(SR * 0.03)) / SR
    pos, k = 0.05, 0
    while pos < total - 0.05:
        f = 2600 if k % 2 else 3300
        click = (np.sin(2 * np.pi * f * ct) + 0.5 * np.sin(2 * np.pi * f * 1.6 * ct)) * np.exp(-ct / 0.004)
        i = int(pos * SR)
        m = min(len(click), n - i)
        out[i: i + m] += click[:m] * (0.7 + 0.3 * rng.random())
        pos += (0.11 if k % 2 == 0 else 0.19) * (1 + 0.1 * rng.standard_normal())
        k += 1
    return out


def footstep(lo, hi, decay, toe=0.6, toe_at=0.05, thump=0.0, thump_hi=120, drag=0.0):
    """Один шаг из шума: удар пятки в полосе lo–hi, через toe_at секунд шлепок носка.
    thump — глухой низ (тяжёлый шаг), drag — шарканье тапком после шага (лунатик)."""
    n = int(SR * (0.4 + 0.5 * (drag > 0)))
    t = np.arange(n) / SR
    att = np.clip(t / 0.003, 0, 1)
    out = band(rng.standard_normal(n), lo, hi) * np.exp(-t / decay) * att
    out += thump * 3 * band(rng.standard_normal(n), 20, thump_hi) * np.exp(-t / (decay * 3)) * att
    d = int(SR * toe_at * (0.8 + 0.4 * rng.random()))
    out[d:] += toe * band(rng.standard_normal(n), lo * 1.5, hi * 1.3)[:n - d] * np.exp(-t[:n - d] / (decay * 0.6))
    if drag:
        env = np.sin(np.pi * np.clip((t - 0.08) / 0.4, 0, 1)) ** 2
        out += drag * 0.15 * band(rng.standard_normal(n), 300, 3000) * env
    return out


def walk(total, interval, step, jitter=0.06, start=0.08):
    """Шаги друг за другом: левая нога чуть тише правой, интервал немного гуляет."""
    n = int(SR * total)
    out = np.zeros(n)
    pos, k = start, 0
    while pos < total - 0.1:
        s = step() * (1.0 if k % 2 else 0.8) * (0.85 + 0.3 * rng.random())
        i = int(pos * SR)
        m = min(len(s), n - i)
        out[i:i + m] += s[:m]
        pos += interval * (1 + jitter * rng.standard_normal())
        k += 1
    return out


# ---------------------------------------------------------------- файлы

def find_ffmpeg():
    p = shutil.which("ffmpeg")
    if p:
        return p
    root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    for exe in sorted(root.glob("Gyan.FFmpeg*/*/bin/ffmpeg.exe")):
        return str(exe)
    sys.exit("Не найден ffmpeg. Установите: winget install Gyan.FFmpeg")


def read_wav(p):
    with wave.open(str(p)) as f:
        x = np.frombuffer(f.readframes(f.getnframes()), np.int16) / 32768
        sr = f.getframerate()
    return np.interp(np.arange(0, len(x), sr / SR), np.arange(len(x)), x)


def write_wav(p, x):
    x = x / max(1e-9, np.abs(x).max()) * 0.95
    with wave.open(str(p), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(SR)
        f.writeframes((x * 32767).astype(np.int16).tobytes())


AGAIN = "--заново" in sys.argv


def to_mp3(ffmpeg, src, path, fx=""):
    if path.exists() and not AGAIN:
        print("Уже есть, оставлен как был:", path)
        return
    subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-af",
                    f"{fx}loudnorm=I=-18:TP=-1.5:LRA=11,aresample={SR}", "-c:a", "libmp3lame", "-b:a", "160k", str(path)], check=True)
    print("Готово:", path)


def fit(x, sec):
    n = int(SR * sec)
    return np.concatenate([x, np.zeros(max(0, n - len(x)))])[:n]


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ffmpeg = find_ffmpeg()
    out = ROOT / "Звуки"
    out.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="bunker_sfx_"))
    try:
        from vosk_tts import Model, Synth
        synth = Synth(Model(model_name="vosk-model-tts-ru-0.9-multi"))
        synth.synth("Хрррррр... Пфффф...", str(tmp / "hr.wav"), speaker_id=4, speech_rate=0.6)
        synth.synth("Мээээээ.", str(tmp / "me.wav"), speaker_id=1, speech_rate=0.5)

        hr = read_wav(tmp / "hr.wav")
        gap = np.zeros(int(SR * 0.4))
        # громкий: ниже, гуще, хлопки реже (по оценке «ушей» PANNs — ближе к рыку)
        loud = band(whisperize(hr, 0.15), 60, 1800) * flutter(len(hr), 24, 0.9)
        write_wav(tmp / "loud.wav", fit(np.concatenate([loud, gap, loud]), 4.6))
        subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp / "loud.wav"), "-af",
                        "rubberband=pitch=0.7,bass=g=5,aecho=0.8:0.6:60|120:0.3|0.15", str(tmp / "loud2.wav")], check=True)
        to_mp3(ffmpeg, tmp / "loud2.wav", out / "snore_loud.mp3")
        # обычный: шёпот с мягкими хлопками (по оценке PANNs — ближе к мурлыканью)
        soft = band(whisperize(hr, 0.15), 60, 1800) * flutter(len(hr), 24, 0.9)
        write_wav(tmp / "soft.wav", fit(np.concatenate([soft, gap, soft]), 3.4))
        to_mp3(ffmpeg, tmp / "soft.wav", out / "snore.mp3")

        write_wav(tmp / "needles.wav", needles(3.0))
        to_mp3(ffmpeg, tmp / "needles.wav", out / "spicy.mp3")

        # Топот. Шаги синтезированы из шума: удар пятки, шлепок носка, эхо бункера.
        room = "aecho=0.8:0.4:35|70:0.2|0.1,"
        write_wav(tmp / "run.wav", walk(4.0, 0.18, lambda: footstep(80, 2000, 0.04, toe=0.6, toe_at=0.06, thump=0.25)))
        to_mp3(ffmpeg, tmp / "run.wav", out / "steps_run.mp3", room)          # бегут (кадры 19, 32)
        write_wav(tmp / "heavy.wav", walk(5.0, 1.0, lambda: footstep(50, 800, 0.06, toe=0.4, toe_at=0.08, thump=0.8), jitter=0.03))
        to_mp3(ffmpeg, tmp / "heavy.wav", out / "steps_heavy.mp3",           # Бычок (кадр 42)
               "bass=g=6,aecho=0.8:0.6:60|120:0.35|0.2,")
        write_wav(tmp / "shuffle.wav", walk(5.0, 0.9, lambda: footstep(80, 1500, 0.035, toe=0.3, toe_at=0.07, drag=1.0)))
        to_mp3(ffmpeg, tmp / "shuffle.wav", out / "steps.mp3", "lowpass=f=3000," + room)  # лунатик в тапках (кадр 282)
        write_wav(tmp / "tiny.wav", walk(1.5, 0.07, lambda: footstep(800, 6000, 0.006, toe=0.5, toe_at=0.02), jitter=0.1))
        to_mp3(ffmpeg, tmp / "tiny.wav", out / "steps_tiny.mp3")             # таракан (кадр 259)

        write_wav(tmp / "me1.wav", read_wav(tmp / "me.wav"))
        to_mp3(ffmpeg, tmp / "me1.wav", out / "goat.mp3",
               "rubberband=pitch=1.6:formant=shifted,vibrato=f=10:d=0.7,tremolo=f=10:d=0.5,")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
