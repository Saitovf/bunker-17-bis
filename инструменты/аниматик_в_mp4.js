// Экспорт аниматика в MP4: Edge без окна рисует кадры через renderAt(t), ffmpeg склеивает их в видео.
// Если в папке Озвучка_Серия_N/аудио/ лежат mp3 с именами из таблицы озвучки, они попадут в звуковую дорожку.
//
//   node инструменты/аниматик_в_mp4.js Раскадровка_Серия_1/аниматик.html
//   node инструменты/аниматик_в_mp4.js Раскадровка_Серия_1/аниматик.html --с 60 --по 90     (кусок с 1:00 до 1:30)
//   node инструменты/аниматик_в_mp4.js Раскадровка_Серия_1/аниматик.html --fps 12 --размер 960   (быстрее, хуже)
//   --потоки 4   сколько браузеров рисуют кадры одновременно (по умолчанию 4)
//
// Нужны: Node.js 22+, Microsoft Edge или Google Chrome, ffmpeg (winget install Gyan.FFmpeg).

"use strict";
const fs = require("fs"), path = require("path"), os = require("os");
const { spawn, execFileSync } = require("child_process");
const { pathToFileURL } = require("url");

// ---------- аргументы ----------
const argv = process.argv.slice(2);
if (!argv.length || argv[0].startsWith("--")) {
  console.log("Использование: node инструменты/аниматик_в_mp4.js <аниматик.html> [--выход файл.mp4] [--с сек] [--по сек] [--fps 24] [--размер 1280] [--потоки 4]");
  process.exit(1);
}
const html = path.resolve(argv[0]);
const opt = (name, def) => { const i = argv.indexOf("--" + name); return i > 0 && argv[i + 1] !== undefined ? argv[i + 1] : def; };
const FPS = +opt("fps", 24);
const VERT = argv.includes("--вертикально");   // 9:16 для Shorts / TikTok, по умолчанию 1080×1920
const W = Math.round(+opt("размер", VERT ? 1080 : 1280) / 2) * 2, H = Math.round(W * (VERT ? 16 / 9 : 9 / 16) / 2) * 2;
const FROM = +opt("с", 0);
const WORKERS = Math.max(1, Math.min(8, +opt("потоки", 4)));
const OUT = path.resolve(opt("выход", html.replace(/\.html?$/i, "") + (argv.includes("--с") || argv.includes("--по") ? "_кусок" : "") + ".mp4"));
if (!fs.existsSync(html)) { console.error("Нет файла: " + html); process.exit(1); }

// ---------- где лежат программы ----------
function findFfmpeg() {
  try { return execFileSync("where", ["ffmpeg"], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).split(/\r?\n/)[0].trim(); } catch {}
  const root = path.join(process.env.LOCALAPPDATA || "", "Microsoft", "WinGet", "Packages");
  if (fs.existsSync(root)) for (const p of fs.readdirSync(root).filter(d => d.startsWith("Gyan.FFmpeg"))) {
    for (const v of fs.readdirSync(path.join(root, p))) {
      const exe = path.join(root, p, v, "bin", "ffmpeg.exe");
      if (fs.existsSync(exe)) return exe;
    }
  }
  return null;
}
function findBrowser() {
  const pf = [process.env["ProgramFiles(x86)"], process.env.ProgramFiles, process.env.LOCALAPPDATA].filter(Boolean);
  for (const base of pf) for (const rel of ["Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"]) {
    const exe = path.join(base, rel);
    if (fs.existsSync(exe)) return exe;
  }
  return null;
}
const FFMPEG = findFfmpeg(), BROWSER = findBrowser();
if (!FFMPEG) { console.error("Не найден ffmpeg. Установите: winget install Gyan.FFmpeg"); process.exit(1); }
if (!BROWSER) { console.error("Не найден ни Edge, ни Chrome."); process.exit(1); }

// ---------- временная папка и уборка ----------
const sleep = ms => new Promise(r => setTimeout(r, ms));
const work = fs.mkdtempSync(path.join(os.tmpdir(), "bunker_mp4_"));
const procs = [];
async function finish(code) {
  const alive = procs.filter(p => p.exitCode === null && p.signalCode === null);
  for (const p of alive) try { p.kill(); } catch {}
  await Promise.race([Promise.all(alive.map(p => new Promise(r => p.once("exit", r)))), sleep(4000)]);
  try { fs.rmSync(work, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 }); } catch {}
  process.exit(code);
}
process.on("SIGINT", () => { console.log("\nОстановлено."); finish(1); });

// ---------- браузер без окна и протокол DevTools ----------
async function openPage(k) {
  const profile = path.join(work, "browser_" + k);
  fs.mkdirSync(profile);
  procs.push(spawn(BROWSER, ["--headless=new", "--disable-gpu", "--hide-scrollbars", "--mute-audio", "--no-first-run",
    "--no-default-browser-check", "--disable-extensions", "--remote-debugging-port=0", "--user-data-dir=" + profile,
    `--window-size=${W},${H}`, "about:blank"], { stdio: "ignore" }));
  const portFile = path.join(profile, "DevToolsActivePort");
  for (let i = 0; i < 150 && !fs.existsSync(portFile); i++) await sleep(100);
  if (!fs.existsSync(portFile)) throw new Error("браузер не запустился");
  const port = fs.readFileSync(portFile, "utf8").split("\n")[0].trim();
  let page = null;
  for (let i = 0; i < 50 && !page; i++) {
    try { page = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find(t => t.type === "page"); } catch {}
    if (!page) await sleep(100);
  }
  if (!page) throw new Error("не удалось подключиться к браузеру");
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = () => rej(new Error("нет связи с браузером")); });
  let id = 0; const wait = new Map();
  ws.onmessage = e => {
    const m = JSON.parse(e.data);
    if (m.id && wait.has(m.id)) { const w = wait.get(m.id); wait.delete(m.id); m.error ? w.rej(new Error(m.error.message)) : w.res(m.result); }
  };
  const send = (method, params = {}) => new Promise((res, rej) => { const i = ++id; wait.set(i, { res, rej }); ws.send(JSON.stringify({ id: i, method, params })); });

  await send("Emulation.setDeviceMetricsOverride", { width: W, height: H, deviceScaleFactor: 1, mobile: false });
  await send("Page.navigate", { url: pathToFileURL(html).href + "#export" });
  let info = null;
  for (let i = 0; i < 100 && !info; i++) {
    await sleep(150);
    try {
      const r = await send("Runtime.evaluate", { expression: "typeof renderAt === 'function' ? JSON.stringify({total: D.total, audioDir: D.audioDir, sfxDir: D.sfxDir || '', sfx: D.sfx || [], lines: D.lines.map(l => ({a: l.a, file: l.file}))}) : ''", returnByValue: true });
      if (r.result && r.result.value) info = JSON.parse(r.result.value);
    } catch {}
  }
  if (!info) throw new Error("аниматик не загрузился в браузере");
  await send("Runtime.evaluate", { expression: "document.fonts.ready", awaitPromise: true });
  return { send, info };
}

// ---------- кусок видео: кадры f0..f1-1 одним браузером ----------
const progress = { done: 0 };
async function renderPart(page, f0, f1, file) {
  const ff = spawn(FFMPEG, ["-y", "-hide_banner", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", String(FPS), "-i", "-",
    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-threads", "2", file], { stdio: ["pipe", "inherit", "inherit"] });
  procs.push(ff);
  const done = new Promise(res => ff.on("close", res));
  for (let f = f0; f < f1; f++) {
    if (ff.exitCode !== null) throw new Error("ffmpeg завершился с ошибкой");
    await page.send("Runtime.evaluate", { expression: `renderAt(${(FROM + f / FPS).toFixed(4)})` });
    const { data } = await page.send("Page.captureScreenshot", { format: "jpeg", quality: 92, optimizeForSpeed: true });
    if (!ff.stdin.write(Buffer.from(data, "base64"))) await new Promise(r => ff.stdin.once("drain", r));
    progress.done++;
  }
  ff.stdin.end();
  if (await done !== 0) throw new Error("ffmpeg не смог записать кусок видео");
}

// ---------- звуковая дорожка из mp3 ----------
// Каждая реплика и каждый эффект сдвигаются на своё время; дорожка сначала пишется в WAV, потом склеивается с видео.
// Пути в графе — относительно папки аниматика (ffmpeg запускается в ней).
function audioGraph(info, base, from, to) {
  const rel = (dir, f) => (decodeURIComponent(dir) + f).replace(/\\/g, "/").replace(/'/g, "");
  const voices = info.lines.filter(l => l.a >= from && l.a < to && fs.existsSync(path.resolve(base, rel(info.audioDir, l.file))))
    .map(l => ({ t: l.a, src: rel(info.audioDir, l.file), chain: "" }));
  const fx = (info.sfx || []).filter(x => x.t >= from && x.t < to && fs.existsSync(path.resolve(base, rel(info.sfxDir, x.f))))
    .map(x => ({ t: x.t, src: rel(info.sfxDir, x.f),
      chain: `silenceremove=start_periods=1:start_threshold=-45dB,atrim=0:${x.d},afade=t=out:st=${Math.max(0, x.d - 0.3).toFixed(2)}:d=0.3,volume=${x.v},` }));
  const used = [...voices, ...fx];
  if (!used.length) return null;
  const dur = (to - from).toFixed(3);
  const parts = used.map((u, k) => {
    const ms = Math.round((u.t - from) * 1000);
    return `amovie='${u.src}',aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,${u.chain}` +
      `asetpts=N/SR/TB,adelay=${ms}:all=1[a${k}]`;
  });
  parts.push(used.map((_, k) => `[a${k}]`).join("") +
    `amix=inputs=${used.length}:normalize=0:duration=longest,alimiter=limit=0.95,aresample=async=1:first_pts=0,apad=whole_dur=${dur},atrim=0:${dur}[aout]`);
  return { graph: parts.join(";\n"), voices: voices.length, fx: fx.length };
}

// ---------- главное ----------
(async () => {
  const t0 = Date.now();
  const first = await openPage(0), info = first.info;
  const TO = Math.min(opt("по", null) === null ? info.total : +opt("по"), info.total);
  if (!(TO > FROM)) throw new Error("пустой отрезок: --с должно быть меньше --по");
  const frames = Math.ceil((TO - FROM) * FPS);
  const n = Math.min(WORKERS, Math.max(1, Math.floor(frames / (FPS * 5))));

  const base = path.dirname(html);
  const audioDir = path.resolve(base, decodeURIComponent(info.audioDir));
  const au = audioGraph(info, base, FROM, TO);

  console.log(`Аниматик: ${path.basename(html)} → ${OUT}`);
  console.log(`Отрезок ${fmt(FROM)}–${fmt(TO)}, ${W}×${H}, ${FPS} кадров/с, всего ${frames} кадров, потоков: ${n}.`);
  console.log(au ? `Звук: реплик с mp3 — ${au.voices}, звуковых эффектов — ${au.fx}`
    : `Звука нет: mp3 в ${audioDir} не найдены, видео будет без звука.`);

  let wav = null;
  if (au) {
    const graphFile = path.join(work, "audio.txt");
    wav = path.join(work, "audio.wav");
    fs.writeFileSync(graphFile, au.graph);
    try {
      execFileSync(FFMPEG, ["-y", "-hide_banner", "-loglevel", "error", "-/filter_complex", graphFile, "-map", "[aout]", wav],
        { cwd: base, stdio: ["ignore", "inherit", "inherit"] });
    } catch { throw new Error("не удалось собрать звуковую дорожку из mp3"); }
  }

  // кадры делятся на n кусков, каждый рисует свой браузер
  const pages = [first, ...(await Promise.all([...Array(n - 1)].map((_, k) => openPage(k + 1))))];
  const bounds = [...Array(n + 1)].map((_, k) => Math.round(frames * k / n));
  const parts = pages.map((_, k) => path.join(work, `part_${k}.mp4`));
  const r0 = Date.now();
  const timer = setInterval(() => {
    const el = (Date.now() - r0) / 1000, d = progress.done;
    process.stdout.write(`\r  ${String(Math.floor(d * 100 / frames)).padStart(3)}%  кадр ${d}/${frames}` + (d ? `  осталось ≈ ${fmt(el / d * (frames - d))}   ` : "   "));
  }, 1000);
  try { await Promise.all(pages.map((p, k) => renderPart(p, bounds[k], bounds[k + 1], parts[k]))); }
  finally { clearInterval(timer); }
  process.stdout.write(`\r  100%  кадр ${frames}/${frames}                         \n`);

  // склейка кусков и звука без перекодирования видео
  const list = path.join(work, "parts.txt");
  fs.writeFileSync(list, parts.map(p => `file '${p.replace(/\\/g, "/")}'`).join("\n"));
  const args = ["-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", list];
  if (wav) args.push("-i", wav, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k");
  args.push("-c:v", "copy", "-movflags", "+faststart", "-t", (frames / FPS).toFixed(3), OUT);
  try { execFileSync(FFMPEG, args, { stdio: ["ignore", "inherit", "inherit"] }); }
  catch { throw new Error("не удалось склеить куски видео"); }

  const mb = (fs.statSync(OUT).size / 1048576).toFixed(1);
  console.log(`Готово за ${fmt((Date.now() - t0) / 1000)}: ${OUT} (${mb} МБ)`);
  await finish(0);
})().catch(e => { console.error("\nОшибка: " + e.message); finish(1); });

function fmt(s) { s = Math.max(0, Math.round(s)); return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0"); }
