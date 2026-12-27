// The falling squares from the Aperture project (pixel-seam.tsx), without its types.
import { useEffect, useRef } from 'react';

// The grid: 42 squares across the full width; the band is the 9 rows just below the seam (sizes in landing.css match these).
const COLS = 42;
const ROWS_UP = 0; // nothing spills up over the dark section: the band only falls into the light one
const ROWS_DOWN = 9;
const ACCENTS = ['#E9542C', '#19B38F', '#F4B400']; // orange, teal and yellow squares sprinkled through the band
const ENTER_MS = 900; // the entrance: how long the squares take to come back to full, working out from the seam,
const POP_MS = 350; // how long each square takes to ease back to full,
const DIP = 0.55; // and how faint and small (0 to 1) they start: a subtle dip, not a full disappearance
const DROP_SHARE = 0.2; // the share of squares that fall into place from above on arrival
const SCAN_MS = 1500; // the colour scan: how long it takes to sweep across the band
const SPARKLE_SHARE = 0.12; // the share of squares that sparkle once after arriving,
const SPARKLE_START_MS = 900; // from this long after arriving,
const SPARKLE_SPREAD_MS = 2200; // each at its own moment within this time,
const SPARKLE_MS = 500; // and each flash lasts this long
const POINTER_RADIUS = 3.5; // the pointer ripple: how many squares out it reaches,
const POINTER_FADE_MS = 700; // and how long it takes to settle once the pointer stops
const STEP_MS = 170; // on average how long a falling pixel stays on each row before dropping to the next (each column varies)
const DRIP_DELAY_MS = 1200; // after arriving, the columns launch their drip at their own moment within this time
const ANIMATION_MS = 7000; // the whole arrival animation is over (and the band goes still) this long after it starts
const TRAIL_MIN = 2; // the fewest and most fading squares that follow a falling pixel (each drip picks its own)
const TRAIL_MAX = 5;
const DRIP_SHARE = 0.55; // the share of columns that drip

/** A fixed pseudo random number in [0, 1) for a square, so the pattern is the same on every draw. */
const hash = (a, b) => { const n = Math.sin(a * 127.1 + b * 311.7) * 43758.5453; return n - Math.floor(n); };

/**
 * The join between a dark section (above) and a light one (below), drawn as a band of squares fixed to the page, so it scrolls
 * with the content: dark squares fade down into the light section over a few rows, with a few orange, teal and yellow squares
 * sprinkled through, reaching a little further. (ROWS_UP can add a matching spill of light squares up into the dark section;
 * it is 0, so nothing is drawn over the dark side.) The band is always shown; while it is on
 * screen, pixels drip from it: under some columns a square steps down row by row, trailing
 * a few fading squares, then the column rests before the next drip, each column on its own rhythm. `dark` and `light` are the two sections' background colours.
 */
export default function PixelSeam({ dark, light }) {
  const host = useRef(null);
  const canvas = useRef(null);

  useEffect(() => {
    const el = host.current, cv = canvas.current, ctx = cv?.getContext('2d');
    if (!el || !cv || !ctx) return;
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const ptr = { x: -1e4, y: -1e4, t: -1e9 }; // the pointer's place on the band (px) and when it last moved
    let raf = 0, w = 0, h = 0, visible = false, burst = -1e9, visit = 0; // burst: when the arrival animation last started (ms, the animation clock); visit: how many arrivals so far

    const size = () => {
      const dpr = Math.min(devicePixelRatio || 1, 2);
      w = el.clientWidth; h = el.clientHeight;
      cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    // Which squares make up the still band, and for each column the lowest of them (where a drip hangs from).
    const filled = (col, row) => {
      const above = row < ROWS_UP, k = above ? ROWS_UP - row : row - ROWS_UP + 1; // k: 1 = the row touching the seam
      // above: light squares, about half the row by the seam, a few lone ones at the top. below: dark squares for five rows.
      const base = above ? 0.55 * Math.pow(1 - (k - 1) / ROWS_UP, 1.3) : k <= 5 ? 0.5 * Math.pow(1 - (k - 1) / 5, 1.6) : 0;
      // colour squares: thin, and they reach the whole band below the seam
      const accent = above ? 0.07 * (1 - (k - 1) / ROWS_UP) : 0.09 * (1 - (k - 1) / ROWS_DOWN);
      const r = hash(col, row);
      return r < accent ? ACCENTS[Math.floor(hash(col + 7, row + 3) * ACCENTS.length)] : r < accent + base ? (above ? light : dark) : null;
    };

    // t: time in ms. The band is still; under some columns single squares drip down from its lowest dark square, one row at a time.
    const draw = (t) => {
      ctx.globalAlpha = 1;
      ctx.clearRect(0, 0, w, h);
      const c = w / COLS, full = Math.ceil(c), rows = ROWS_UP + ROWS_DOWN;
      const b = t - burst; // ms since the arrival animation began (negative or huge when it is not playing)
      const live = !still && b >= 0;
      // pointer: how strongly it is stirring the band right now (fades over POINTER_FADE_MS after it stops moving)
      const stir = !still ? Math.max(0, 1 - (t - ptr.t) / POINTER_FADE_MS) : 0, px = ptr.x / c - 0.5, py = ptr.y / c - 0.5;
      const scan = live ? (b / SCAN_MS) * (COLS + 4) - 2 : -99; // where the colour scan is, in columns (it enters and leaves past the edges)
      for (let row = 0; row < rows; row++) for (let col = 0; col < COLS; col++) {
        let fill = filled(col, row);
        if (!fill) continue;
        const above = row < ROWS_UP, k = above ? ROWS_UP - row : row - ROWS_UP + 1, reach = above ? ROWS_UP : ROWS_DOWN;
        // arrival: the band dips a little, then its squares ease back to full from the seam outwards, each a touch early or late
        let e = 1, drop = 0;
        if (live && b < ENTER_MS + POP_MS) {
          const d = ((k - 1) / reach) * 0.6 + hash(col + 13, row + 29) * 0.4;
          const g = Math.max(0, Math.min(1, (b - d * ENTER_MS) / POP_MS));
          e = DIP + (1 - DIP) * g * g * (3 - 2 * g);
          // about a fifth of the squares fall into place from above instead, landing with a soft ease
          if (hash(col + 71, row + 19) < DROP_SHARE) drop = Math.pow(1 - g, 2) * (rows + 2 + hash(col, row + 91) * 4) * c;
        }
        let swell = 0;
        // colour scan: a bright strip sweeps left to right, turning the squares it passes into accent colours as it goes
        const nearScan = Math.abs(col - scan);
        if (nearScan < 1.6) { fill = ACCENTS[(col * 3 + row) % ACCENTS.length]; swell = 0.25 * (1 - nearScan / 1.6); }
        // sparkles: after the pop-in, scattered squares flash an accent colour once each
        if (live && hash(col + 5, row + 83) < SPARKLE_SHARE) {
          const sl = (b - (SPARKLE_START_MS + hash(col + 9, row + 41) * SPARKLE_SPREAD_MS)) / SPARKLE_MS;
          if (sl > 0 && sl < 1) { fill = ACCENTS[Math.floor(hash(col, row + 7) * ACCENTS.length)]; swell = Math.max(swell, 0.35 * Math.sin(Math.PI * sl)); }
        }
        // pointer: squares near it swell and flare up in accent colours
        if (stir > 0) {
          const dist = Math.hypot(col - px, row - py);
          if (dist < POINTER_RADIUS) {
            const near = (1 - dist / POINTER_RADIUS) * stir;
            swell = Math.max(swell, 0.5 * near);
            if (near > 0.35) fill = ACCENTS[(col + row) % ACCENTS.length];
          }
        }
        const sz = full * (0.8 + 0.2 * e) * (1 + swell), off = (full - sz) / 2;
        ctx.globalAlpha = e;
        ctx.fillStyle = fill;
        ctx.fillRect(Math.floor(col * c) + off, Math.floor(row * c) + off - drop, sz, sz);
      }
      ctx.globalAlpha = 1;
      if (still) return;
      for (let col = 0; col < COLS; col++) {
        if (hash(col, 999) >= DRIP_SHARE) continue; // only some columns drip
        // a pixel drips from the lowest dark square of its column, so only columns that reach down far enough get one
        let bottom = -1;
        for (let row = ROWS_UP; row < ROWS_UP + 5; row++) if (filled(col, row) === dark) bottom = row;
        if (bottom < ROWS_UP + 1) continue;
        const start = bottom + 1, steps = rows - start; // the rows it can fall through
        if (steps < 1) continue;
        // each column has its own pace (some fall twice as fast as others) and its own rest between drips
        const step = STEP_MS * (0.7 + 0.9 * hash(col, 12));
        const travel = (steps + TRAIL_MAX) * step;
        // drips happen only on arrival: each column gets at most one, launched at its own moment after the section comes into view
        const local = b - hash(col, 55) * DRIP_DELAY_MS;
        if (local < 0 || local >= travel) continue;
        const cycle = visit; // each arrival gets a fresh draw of which columns skip, and of colours and trail lengths
        // a quarter of the columns skip their drip, and the rest vary in colour and trail length
        if (hash(col, 300 + cycle) < 0.25) continue;
        const trail = TRAIL_MIN + Math.floor(hash(col, 200 + cycle) * (TRAIL_MAX - TRAIL_MIN + 1));
        const head = Math.floor(local / step); // how many rows below the start the falling pixel is, one square per step
        const fill = hash(col, 33 + cycle) < 0.3 ? ACCENTS[Math.floor(hash(col, 44 + cycle) * ACCENTS.length)] : dark;
        ctx.fillStyle = fill;
        // the falling pixel, and a trail of squares behind it that fade out
        for (let i = 0; i < trail + 1; i++) {
          const row = start + head - i;
          if (row < start || row >= rows) continue;
          ctx.globalAlpha = i === 0 ? 1 : Math.max(0, 0.65 - (i - 1) * (0.65 / trail));
          ctx.fillRect(Math.floor(col * c), Math.floor(row * c), full, full);
        }
        ctx.globalAlpha = 1;
      }
    };

    const loop = (now) => {
      raf = 0;
      draw(now);
      // once the arrival animation is over and the pointer has stopped stirring, nothing moves, so nothing is redrawn
      if (visible && (now - burst < ANIMATION_MS || now - ptr.t < POINTER_FADE_MS)) raf = requestAnimationFrame(loop);
    };
    const ro = new ResizeObserver(() => { size(); draw(performance.now()); });
    ro.observe(el);
    size();
    draw(performance.now());
    if (still) return () => ro.disconnect();
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible && !raf) raf = requestAnimationFrame(loop); });
    io.observe(el);
    // the entrance plays each time the section after the band is mostly in view, and re-arms once it has scrolled mostly away
    const next = el.parentElement;
    let inView = false;
    const entry = next && new IntersectionObserver(([e]) => {
      if (e.intersectionRatio >= 0.55 && !inView) { inView = true; burst = performance.now(); visit++; if (!raf) raf = requestAnimationFrame(loop); }
      else if (e.intersectionRatio < 0.15) inView = false;
    }, { threshold: [0.15, 0.55] });
    if (entry && next) entry.observe(next);
    // the pointer stirs the squares near it while it moves over the band
    const move = (e) => {
      const r = cv.getBoundingClientRect();
      if (e.clientY < r.top - 20 || e.clientY > r.bottom + 20) return;
      ptr.x = e.clientX - r.left; ptr.y = e.clientY - r.top; ptr.t = performance.now();
      if (visible && !raf) raf = requestAnimationFrame(loop);
    };
    addEventListener('pointermove', move, { passive: true });
    return () => { cancelAnimationFrame(raf); ro.disconnect(); io.disconnect(); entry?.disconnect(); removeEventListener('pointermove', move); };
  }, [dark, light]);

  return <div ref={host} className="seam" aria-hidden="true"><canvas ref={canvas} /></div>;
}
