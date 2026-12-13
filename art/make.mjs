// Renders the README animations with pixelfx (https://github.com/patch-gg/pixelfx, MIT).
//   PIXELFX=/path/to/pixelfx node art/make.mjs      (needs ffmpeg)
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = process.env.PIXELFX;
if (!ROOT) throw new Error('set PIXELFX to a pixelfx checkout');
const load = (p) => import(pathToFileURL(join(ROOT, p)).href);
const { createFrame, clearFrame, createFx, composite, painterFor, hex, textWidth } = await load('src/core/index.js');
const { writeVideo } = await load('tools/lib/fxlib.mjs');
const coin = await load('src/fx/pickups/coin-spin.js');
const ribbon = await load('src/fx/ui/quest-complete.js');

const OUT = dirname(fileURLToPath(import.meta.url));
const FPS = 25;
const BG = hex('#060a08'), GRID = hex('#101a16'), LINE = hex('#26392f'), PANEL = hex('#0b120e');
const WHITE = hex('#eefaf3'), MUTE = hex('#8fa89a'), GREEN = hex('#2ee58f'), DEEP = hex('#12573a'), OK = hex('#6fe0b0');
const PALE = hex('#c9fbe0');

const frac = (n) => n - Math.floor(n);
const noise = (i) => frac(Math.sin(i * 127.1 + 11.7) * 43758.5453);

function render(name, w, h, seconds, draw, scale = 3) {
  const frame = createFrame(w, h);
  const frames = [];
  for (let n = 0; n < Math.round(seconds * FPS); n++) {
    clearFrame(frame);
    draw(frame, n / FPS, n);
    const out = new Uint8ClampedArray(w * h * 4);
    composite(frame, out, BG);
    frames.push({ color: new Uint32Array(out.buffer) });
  }
  writeVideo(join(OUT, `${name}.gif`), { w, h, frames, fps: FPS }, scale);
  console.log(`${name}.gif ${frames.length} frames`);
}

function backdrop(p, w, h, t, loop) {
  for (let x = 8; x < w; x += 16) p.rect(x, 0, 1, h, GRID);
  for (let y = 8; y < h; y += 16) p.rect(0, y, w, 1, GRID);
  for (let i = 0; i < 34; i++) {
    const x = Math.floor(noise(i) * w), y = Math.floor(noise(i + 99) * h);
    const k = 0.5 + 0.5 * Math.sin((t / loop + noise(i + 7)) * Math.PI * 2 * (1 + (i % 3)));
    if (k > 0.55) p.px(x, y, k > 0.9 ? WHITE : DEEP);
    if (k > 0.93) p.light(x, y, GREEN, 0.8);
  }
}

// ── title ────────────────────────────────────────────────────────────────
const left = createFx(coin, { x: 36, y: 68 });
const right = createFx(coin, { x: 264, y: 68 });
for (let i = 0; i < 20; i++) right.update(0.04); // the two coins turn out of step

render('banner', 300, 96, 3.2, (frame, t) => {
  let p = painterFor(frame);
  backdrop(p, 300, 96, t, 3.2);
  const title = 'ZERO-BILL', width = textWidth(title, 'big') * 4;
  const sweep = (t / 3.2) * (width / 4 + 30) - 12; // in glyph pixels
  p.text(title, 150, 22, (gx, gy) => {
    const d = gx + gy * 0.5 - sweep;
    return d > 0 && d < 3 ? WHITE : d >= 3 && d < 6 ? PALE : gy < 3 ? PALE : GREEN;
  }, { font: 'big', scale: 4, align: 'center', outline: BG, shadow: DEEP });
  p.text('SHIP YOUR APP. PAY NOTHING.', 150, 60, WHITE, { align: 'center' });
  // the pixel font has no "$": draw an S and strike it through
  const price = 'VERCEL + TELEGRAM = S0.00';
  p.text(price, 150, 72, MUTE, { align: 'center' });
  const stroke = Math.round(150 - textWidth(price, 'mini') / 2) + textWidth('VERCEL + TELEGRAM = ', 'mini') + 2;
  p.px(stroke, 71, MUTE);
  p.px(stroke, 77, MUTE);
  for (const c of [left, right]) {
    c.draw(frame);
    c.update(1 / FPS);
  }
});

// ── how a save travels ───────────────────────────────────────────────────
const BOXES = [
  { x: 10, label: 'YOUR APP', sub: 'ON VERCEL' },
  { x: 118, label: 'LOCKED', sub: 'AES-256' },
  { x: 226, label: 'A CHAT', sub: 'ON TELEGRAM' },
];

function icon(p, i, cx, cy, lit) {
  const c = lit ? WHITE : MUTE;
  if (i === 0) { // app window
    p.rect(cx - 8, cy - 6, 16, 12, c); p.rect(cx - 7, cy - 3, 14, 8, PANEL);
    p.rect(cx - 5, cy - 1, 6, 1, GREEN); p.rect(cx - 5, cy + 2, 9, 1, GREEN);
  } else if (i === 1) { // padlock
    p.rect(cx - 4, cy - 7, 8, 2, c); p.rect(cx - 5, cy - 6, 2, 6, c); p.rect(cx + 3, cy - 6, 2, 6, c);
    p.rect(cx - 7, cy - 1, 14, 9, lit ? GREEN : LINE); p.rect(cx - 1, cy + 2, 2, 3, BG);
  } else { // chat bubble
    p.rect(cx - 9, cy - 6, 18, 11, c); p.rect(cx - 7, cy + 5, 4, 2, c); p.rect(cx - 7, cy + 7, 2, 1, c);
    for (let k = -1; k <= 1; k++) p.rect(cx + k * 5 - 1, cy - 2, 2, 2, BG);
  }
}

render('flow', 300, 76, 3, (frame, t) => {
  const p = painterFor(frame);
  backdrop(p, 300, 76, t, 3);
  const u = t / 3; // the packet crosses the whole picture once per loop
  const px = 42 + u * 216;
  for (const x of [74, 182]) {
    p.rect(x, 33, 44, 1, LINE);
    for (let k = 0; k < 5; k++) p.px(x + Math.floor(frac(u * 4 + k / 5) * 44), 33, DEEP);
  }
  BOXES.forEach((box, i) => {
    const centre = box.x + 32, lit = Math.abs(px - centre) < 34;
    p.rect(box.x, 8, 64, 50, lit ? GREEN : LINE);
    p.rect(box.x + 1, 9, 62, 48, PANEL);
    icon(p, i, centre, 23, lit);
    p.text(box.label, centre, 40, lit ? WHITE : MUTE, { align: 'center' });
    p.text(box.sub, centre, 49, lit ? GREEN : LINE, { align: 'center' });
    if (lit) for (let x = box.x; x < box.x + 64; x += 2) p.light(x, 58, GREEN, 0.5);
  });
  for (const x of [74, 182]) {
    if (px > x && px < x + 44) {
      const col = x > 100 ? GREEN : WHITE; // sealed after the lock
      p.disc(px, 33.5, 3, col);
      for (let k = 1; k < 9; k++) p.light(Math.round(px - k * 2), 33, GREEN, 0.9 - k * 0.1);
      p.disc(px, 33.5, 6, () => GREEN, () => 0.25);
    }
  }
  p.text('EVERY SAVE IS ENCRYPTED BEFORE IT LEAVES', 150, 66, MUTE, { align: 'center' });
});

// ── the payoff ───────────────────────────────────────────────────────────
const done = createFx(ribbon, {
  x: 150, y: 46, text: 'DEPLOYED: FREE',
  ribbon: ['#04160e', '#082c1c', '#0c482e', '#106a43', '#18975f', '#2ee58f', '#c9fbe0'],
});
render('deployed', 300, 92, 3.2, (frame, t) => {
  backdrop(painterFor(frame), 300, 92, t, 3.2);
  done.draw(frame);
  done.update(1 / FPS);
});
