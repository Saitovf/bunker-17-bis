# Озвучка клоном голоса через ESpeech-TTS-1_RL-V2 (русская модель на F5-TTS), локально, без интернета.
# Тембр — из образца инструменты/голос_образец_8с.wav (его точный текст — REF_TEXT). Ударения ставит RUAccent.
# Роли, высота, темп и эффекты — общие с озвучка_клон.py (CAST, FX, REMARKS): женские — тот же голос выше.
# Около 3 минут на реплику на процессоре; можно запустить две части параллельно (--часть 1/2 и 2/2).
#
# Запуск из папки «Бункер Мультик» (Python из окружения F5):
#   & "$env:USERPROFILE\.den14-tts\f5\Scripts\python.exe" -I инструменты\озвучка_espeech.py Шортс\Серия_02\реплики.csv
#   ... --только 3,7 · --часть 1/2 · --потоки 6
# Перед перезаписью прежние mp3 копируются в <папка таблицы>/аудио_edge/.
# Проверка слов — отдельно, распознаванием (см. README): в окружении F5 нет faster-whisper.

import argparse, csv, glob, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from озвучка_клон import CAST, FX, REMARKS, normalize, find_ffmpeg  # noqa: E402

REF = HERE / "голос_образец_8с.wav"
REF_TEXT = "Этот ролик никто не монтировал. Его собрал Клод Код и пять бесплатных плагинов. Кадры, движения и субтитры он делает сам."


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("таблица")
    ap.add_argument("--только", default="")
    ap.add_argument("--часть", default="1/1")
    ap.add_argument("--потоки", type=int, default=0)
    ap.add_argument("--сид", type=int, default=0, help="сдвиг зерна: другой вариант той же реплики")
    ap.add_argument("--шаги", type=int, default=32, help="качество: 32 — как в пробе, 16 — вдвое быстрее")
    a = ap.parse_args()
    table = Path(a.таблица).resolve()
    out_dir, bak_dir = table.parent / "аудио", table.parent / "аудио_edge"
    with table.open(encoding="utf-8-sig") as f:
        rows = list(csv.reader(f, delimiter=";"))
    ix = {c: rows[0].index(c) for c in ("№", "Персонаж", "Как сказать", "Текст для озвучки", "Имя аудиофайла")}
    only = {int(x) for x in re.findall(r"\d+", a.только)}
    k, n = map(int, a.часть.split("/"))
    lines = [dict(n=int(r[ix["№"]]), who=r[ix["Персонаж"]], how=r[ix["Как сказать"]].lower(), text=r[ix["Текст для озвучки"]],
                  file=r[ix["Имя аудиофайла"]]) for r in rows[1:] if r]
    lines = [l for l in lines if l["who"] in CAST and (not only or l["n"] in only)]
    todo = [l for i, l in enumerate(lines) if i % n == k - 1]
    print(f"Реплик к озвучке ESpeech: {len(todo)} (часть {a.часть}).", flush=True)
    if not todo:
        return

    os.environ.setdefault("HF_HOME", str(Path.home() / ".den14-tts" / "hf"))
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    import torch, soundfile as sf
    if a.потоки:
        torch.set_num_threads(a.потоки)
    from ruaccent import RUAccent
    from f5_tts.infer.utils_infer import infer_process, load_model, load_vocoder, preprocess_ref_audio_text
    from f5_tts.model import DiT
    snap = glob.glob(str(Path.home() / ".den14-tts/hf/hub/models--ESpeech--ESpeech-TTS-1_RL-V2/snapshots/*"))[0]
    model = load_model(DiT, dict(dim=1024, depth=22, heads=16, ff_mult=2, text_dim=512, conv_layers=4),
                       os.path.join(snap, "espeech_tts_rlv2.pt"), vocab_file=os.path.join(snap, "vocab.txt"))
    voc = load_vocoder()
    acc = RUAccent(); acc.load(omograph_model_size="turbo3.1", use_dictionary=True, tiny_mode=False)
    ref_audio, ref_text = preprocess_ref_audio_text(str(REF), acc.process_all(REF_TEXT))
    ff, tmp = find_ffmpeg(), Path(tempfile.mkdtemp(prefix="bunker_espeech_"))

    t0 = time.time()
    for i, l in enumerate(todo, 1):
        c = dict(CAST[l["who"]]); vol = 1.0
        for pat, m in REMARKS:
            if re.search(pat, l["how"]):
                c["tempo"] *= m.get("tempo", 1); c["pitch"] *= m.get("pitch", 1); vol *= m.get("vol", 1)
        torch.manual_seed(l["n"] + a.сид)
        wav, sr, _ = infer_process(ref_audio, ref_text, acc.process_all(normalize(l["text"])), model, voc,
                                   nfe_step=a.шаги, speed=max(0.8, min(1.25, c["tempo"])))
        raw = tmp / f"raw{k}.wav"; sf.write(raw, wav, sr)
        out = out_dir / l["file"]
        if out.exists() and not (bak_dir / l["file"]).exists():
            bak_dir.mkdir(exist_ok=True); shutil.copy2(out, bak_dir / l["file"])
        chain = ["silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse,apad=pad_dur=0.1"]
        if abs(c["pitch"] - 1) > 0.01:
            keep = not c.get("fem") and (c["pitch"] > 1.1 or c["pitch"] < 0.9)
            chain.append(f"rubberband=pitch={c['pitch']:.3f}" + (":formant=preserved" if keep else ""))
        if FX.get(c["fx"]):
            chain.append(FX[c["fx"]])
        chain += ["loudnorm=I=-17:TP=-1.5:LRA=11", f"volume={vol:.2f}", "aresample=44100"]
        subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw), "-af", ",".join(chain),
                        "-ac", "1", "-c:a", "libmp3lame", "-b:a", "128k", str(out)], check=True)
        el = time.time() - t0
        print(f"  [{i}/{len(todo)}] №{l['n']} {l['who']}, осталось ≈ {el / i * (len(todo) - i) / 60:.0f} мин", flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"Готово за {(time.time() - t0) / 60:.0f} мин.")


if __name__ == "__main__":
    main()
