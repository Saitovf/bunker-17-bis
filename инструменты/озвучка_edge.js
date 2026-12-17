// Озвучка серии живыми нейроголосами Microsoft Edge (Read Aloud). Нужен интернет; уходит только текст реплик.
// Читает ту же таблицу, что и озвучка_vosk.py, пишет mp3 с теми же именами в <папка таблицы>/аудио/.
// Старые mp3 (Vosk) перед перезаписью копируются в <папка таблицы>/аудио_vosk/.
//
// Запуск из папки «Бункер Мультик»:
//   node инструменты/озвучка_edge.js Шортс/Серия_02/реплики.csv            — только реплики без mp3
//   node инструменты/озвучка_edge.js Шортс/Серия_02/реплики.csv --заново   — перезаписать все
//   node инструменты/озвучка_edge.js Шортс/Серия_02/реплики.csv --только 3,7
// После озвучки пересоберите серию: python инструменты/шортс.py Шортс/Серия_NN/кадры.txt
//
// Лицензия: голоса Edge Read Aloud — для личного использования. Для монетизации надёжнее
// тот же голос через платный Azure Speech или ElevenLabs (файлы просто заменяются).

const fs = require('fs'), path = require('path'), os = require('os'), { execFileSync } = require('child_process');
const ENGINE = path.join(__dirname, '..', '..', 'ИИ видос зомби апокалипсис', 'движок', 'edge-voice.js');
const { synthRetry } = require(ENGINE);

// ---------------------------------------------------------------- кастинг
// voice — голос Edge, rate — темп в %, pitch — высота в Гц, fx — эффект ffmpeg.
const CAST = {
  // ru-RU-DmitryNeural у Edge нестабилен (декабрь 2026 обрывал соединение), поэтому мужские роли — на мультиязычных голосах
  'КУЗЬМИЧ': { voice: 'en-US-AndrewMultilingualNeural', rate: -6, pitch: -16, fx: 'evm' },
  'ЗИНАИДА': { voice: 'ru-RU-SvetlanaNeural', rate: 6, pitch: -14, fx: 'sharp' },
  'ТЁМА':    { voice: 'en-AU-WilliamMultilingualNeural', rate: 14, pitch: 14, fx: '' },
  'ЭДУАРД':  { voice: 'en-US-AndrewMultilingualNeural', rate: 4, pitch: 8, fx: '' },
  'КАРИНА':  { voice: 'en-US-EmmaMultilingualNeural', rate: -2, pitch: -10, fx: 'flat' },
  'БЫЧОК':   { voice: 'it-IT-GiuseppeMultilingualNeural', rate: -12, pitch: -24, fx: 'big' },
  'ЛИЛИЯ':   { voice: 'en-US-AvaMultilingualNeural', rate: -12, pitch: 4, fx: 'soft' },
  'МУХИН':   { voice: 'en-US-BrianMultilingualNeural', rate: -2, pitch: -10, fx: 'room' },
  'МАМА':    { voice: 'ru-RU-SvetlanaNeural', rate: -6, pitch: 18, fx: 'screen' },
  'ПЫЛЕСОС': { voice: 'en-US-AvaMultilingualNeural', rate: -8, pitch: 40, fx: 'robot' },
  'МУЖЧИНА': { voice: 'en-US-AndrewMultilingualNeural', rate: 12, pitch: -4, fx: '' },
};
const DEFAULT = { voice: 'en-US-BrianMultilingualNeural', rate: 0, pitch: 0, fx: '' };
const CHORUS = ['ЗИНАИДА', 'ЭДУАРД', 'КАРИНА', 'БЫЧОК', 'ЛИЛИЯ', 'МУХИН', 'ТЁМА'];

const FX = {
  evm:    'highpass=f=140,lowpass=f=5500,aecho=0.8:0.4:22:0.16',   // ЭВМ: чуть «ламповый», но живой
  sharp:  'highpass=f=120,treble=g=3',
  flat:   'lowpass=f=7000',
  big:    'bass=g=5',
  soft:   'aecho=0.8:0.6:60:0.15',
  room:   'aecho=0.8:0.6:45:0.12',
  screen: 'aecho=0.8:0.7:90|180:0.3|0.15,highpass=f=120',
  robot:  'acrusher=bits=6:mix=0.35,flanger=delay=3:depth=3:speed=2,highpass=f=300',
};

// ремарка из таблицы → поправки темпа (%), высоты (Гц), громкости
const REMARKS = [
  [/ещё быстрее/, { rate: 22 }],
  [/быстро|мгновенно|на бегу/, { rate: 10 }],
  [/медленно|тягуче|медитативно|неторопливо|задыхаясь|запинаясь/, { rate: -10 }],
  [/торжественно/, { rate: -6 }],
  [/шёпот/, { vol: 0.45 }],
  [/тихо|смущённо|виновато|неохотно/, { vol: 0.75, rate: -4 }],
  [/кричит|орёт|в ужасе|возмущённо/, { rate: 6, pitch: 10, vol: 1.1 }],
  [/громк|командно|горячо/, { rate: 4, pitch: 6 }],
  [/басом|баритоном/, { pitch: -10 }],
  [/тонко|высоко|визгливо/, { pitch: 18 }],
];

const SPELL = { 'ЭВМ': 'эвээм', 'ТЦ': 'тэцэ', 'СМС': 'эсэмэс' };
function normalize(t) {
  for (const [k, v] of Object.entries(SPELL)) t = t.replace(new RegExp(`(^|[^А-ЯЁа-яё])${k}(?=[^А-ЯЁа-яё]|$)`, 'g'), `$1${v}`);
  t = t.replace(/[А-ЯЁ]{2,}/g, w => w.toLowerCase());     // КАПСЛОК иначе читается по буквам
  t = t.replace(/\s*—\s*([квсуо])\s/gi, '... $1 ');       // «Остальные — к пылесосам»: без паузы предлог проглатывается
  return t.replace(/[«»"“”„*#]/g, '').replace(/\s+/g, ' ').trim();
}

function findFfmpeg() {
  const root = path.join(process.env.LOCALAPPDATA || '', 'Microsoft', 'WinGet', 'Packages');
  for (const d of fs.existsSync(root) ? fs.readdirSync(root).filter(n => n.startsWith('Gyan.FFmpeg')) : [])
    for (const v of fs.readdirSync(path.join(root, d))) {
      const exe = path.join(root, d, v, 'bin', 'ffmpeg.exe');
      if (fs.existsSync(exe)) return exe;
    }
  return 'ffmpeg';
}

const sgn = n => (n >= 0 ? '+' : '') + Math.round(n);

(async () => {
  const args = process.argv.slice(2);
  const table = path.resolve(args.find(a => !a.startsWith('--')) || '');
  if (!fs.existsSync(table)) { console.error('Нет таблицы:', table); process.exit(1); }
  const again = args.includes('--заново');
  const oi = args.indexOf('--только');
  const only = new Set(oi >= 0 ? (args[oi + 1] || '').match(/\d+/g).map(Number) : []);

  const rows = fs.readFileSync(table, 'utf8').replace(/^﻿/, '').split(/\r?\n/).filter(Boolean).map(r => r.split(';'));
  const head = rows[0], ix = c => head.indexOf(c);
  const lines = rows.slice(1).map(r => ({ n: +r[ix('№')], who: r[ix('Персонаж')], how: (r[ix('Как сказать')] || '').toLowerCase(),
    text: r[ix('Текст для озвучки')], file: r[ix('Имя аудиофайла')] }));
  const outDir = path.join(path.dirname(table), 'аудио'), bakDir = path.join(path.dirname(table), 'аудио_vosk');
  fs.mkdirSync(outDir, { recursive: true });
  const todo = lines.filter(l => (only.size ? only.has(l.n) : true) && (again || only.size || !fs.existsSync(path.join(outDir, l.file))));
  console.log(`Реплик к озвучке: ${todo.length} из ${lines.length}. Папка: ${outDir}`);

  const ff = findFfmpeg(), tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'bunker_edge_'));
  const say = async (text, c, adj, file) => {
    const r = await synthRetry(text, { voice: c.voice, rate: sgn(c.rate + adj.rate) + '%', pitch: sgn(c.pitch + adj.pitch) + 'Hz' }, 6);
    fs.writeFileSync(file, r.mp3);
  };
  const trim = 'silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse,apad=pad_dur=0.08';

  const failed = [];
  for (const [i, l] of todo.entries()) try {
    const text = normalize(l.text), c = CAST[l.who] || DEFAULT, adj = { rate: 0, pitch: 0, vol: 1 };
    for (const [re, m] of REMARKS) if (re.test(l.how)) { adj.rate += m.rate || 0; adj.pitch += m.pitch || 0; adj.vol *= m.vol || 1; }
    const out = path.join(outDir, l.file);
    if (fs.existsSync(out) && !fs.existsSync(path.join(bakDir, l.file))) {
      fs.mkdirSync(bakDir, { recursive: true }); fs.copyFileSync(out, path.join(bakDir, l.file));
    }
    const chain = [];
    if (l.who === 'ВСЕ ХОРОМ') {                    // хор: семь героев с небольшим разбросом
      const ins = [];
      for (const [j, who] of CHORUS.entries()) {
        const f = path.join(tmp, `c${j}.mp3`); await say(text, CAST[who], adj, f); ins.push('-i', f);
      }
      const g = CHORUS.map((_, j) => `[${j}]${trim},adelay=${[0, 40, 20, 30, 10, 50, 25][j]}:all=1[v${j}]`).join(';')
        + ';' + CHORUS.map((_, j) => `[v${j}]`).join('') + `amix=inputs=${CHORUS.length}:normalize=0,aecho=0.8:0.6:40:0.2`;
      execFileSync(ff, ['-y', '-hide_banner', '-loglevel', 'error', ...ins, '-filter_complex', g, path.join(tmp, 'raw.wav')]);
    } else {
      await say(text, c, adj, path.join(tmp, 'raw.mp3'));
      execFileSync(ff, ['-y', '-hide_banner', '-loglevel', 'error', '-i', path.join(tmp, 'raw.mp3'), '-af', trim, path.join(tmp, 'raw.wav')]);
    }
    if (FX[c.fx] && l.who !== 'ВСЕ ХОРОМ') chain.push(FX[c.fx]);
    chain.push('loudnorm=I=-17:TP=-1.5:LRA=11', `volume=${adj.vol.toFixed(2)}`, 'aresample=44100');
    execFileSync(ff, ['-y', '-hide_banner', '-loglevel', 'error', '-i', path.join(tmp, 'raw.wav'), '-af', chain.join(','),
      '-ac', '1', '-c:a', 'libmp3lame', '-b:a', '128k', out]);
    console.log(`  [${i + 1}/${todo.length}] №${l.n} ${l.who}: ${c.voice} ${sgn(c.rate + adj.rate)}% ${sgn(c.pitch + adj.pitch)}Hz`);
  } catch (e) {                                       // сервис иногда «роняет» отдельный голос — идём дальше
    failed.push(l.n); console.log(`  [${i + 1}/${todo.length}] №${l.n} ${l.who}: НЕ ВЫШЛО (${e.message})`);
  }
  fs.rmSync(tmp, { recursive: true, force: true });
  if (failed.length) console.log(`Не озвучены: ${failed.join(',')}. Повторить позже: --только ${failed.join(',')}`);
  console.log('Готово. Пересоберите серию: python инструменты/шортс.py <кадры.txt>');
})().catch(e => { console.error('Ошибка:', e.message); process.exit(1); });
