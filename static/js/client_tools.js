/* AliTools - client_tools.js
 * Browser-only tools. Nothing here uploads a file: everything runs on HTML5 Canvas.
 * Loaded by tool_page.html for the tools whose engine is not a server downloader.
 * Sections:  1. pure helpers (QR encoder, background removal, sheet layout)
 *            2. DOM helpers   3. tools   4. mount
 * Pure helpers are exposed as window.AliClientCore so they can be unit-tested.
 */
(() => {
  'use strict';
  const toast = (m, isError) => { if (typeof window !== 'undefined' && window.AliTools) window.AliTools.toast(m, isError); };
  const CORE = {};

  // ================================================================== 1a. QR code encoder
  // Byte mode, error-correction level M, versions 1-40, automatic mask choice.
  // Tables are indexed by version; index 0 is unused.
  const ECC_PER_BLOCK = [-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28];
  const NUM_BLOCKS = [-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49];

  const rawModules = (v) => {
    let r = (16 * v + 128) * v + 64;
    if (v >= 2) { const n = Math.floor(v / 7) + 2; r -= (25 * n - 10) * n - 55; if (v >= 7) r -= 36; }
    return r;
  };
  const dataCodewords = (v) => Math.floor(rawModules(v) / 8) - ECC_PER_BLOCK[v] * NUM_BLOCKS[v];

  // Reed-Solomon over GF(256) with the QR polynomial 0x11D.
  function gfMul(x, y) {
    let z = 0;
    for (let i = 7; i >= 0; i--) { z = (z << 1) ^ ((z >>> 7) * 0x11D); z ^= ((y >>> i) & 1) * x; }
    return z;
  }
  function rsDivisor(degree) {
    const r = new Array(degree - 1).fill(0); r.push(1);
    let root = 1;
    for (let i = 0; i < degree; i++) {
      for (let j = 0; j < degree; j++) { r[j] = gfMul(r[j], root); if (j + 1 < degree) r[j] ^= r[j + 1]; }
      root = gfMul(root, 2);
    }
    return r;
  }
  function rsRemainder(data, divisor) {
    const r = divisor.map(() => 0);
    for (const b of data) { const f = b ^ r.shift(); r.push(0); divisor.forEach((c, i) => { r[i] ^= gfMul(c, f); }); }
    return r;
  }

  /** Returns { size, modules } where modules[y][x] === true for a dark square. */
  function qrEncode(text) {
    const bytes = [...new TextEncoder().encode(text)];
    let ver = 1;
    for (;; ver++) {
      if (ver > 40) throw new Error('That text is too long for a QR code.');
      if (4 + (ver < 10 ? 8 : 16) + bytes.length * 8 <= dataCodewords(ver) * 8) break;
    }
    // 1) bit stream: mode, length, data, terminator, padding
    const bits = [];
    const put = (val, len) => { for (let i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1); };
    const cap = dataCodewords(ver) * 8;
    put(0b0100, 4); put(bytes.length, ver < 10 ? 8 : 16); bytes.forEach((b) => put(b, 8));
    put(0, Math.min(4, cap - bits.length));
    put(0, (8 - (bits.length % 8)) % 8);
    for (let pad = 0xEC; bits.length < cap; pad ^= 0xEC ^ 0x11) put(pad, 8);
    const data = [];
    for (let i = 0; i < bits.length; i += 8) data.push(parseInt(bits.slice(i, i + 8).join(''), 2));

    // 2) split into blocks, add error correction, interleave
    const nBlocks = NUM_BLOCKS[ver], eccLen = ECC_PER_BLOCK[ver];
    const raw = Math.floor(rawModules(ver) / 8);
    const nShort = nBlocks - (raw % nBlocks), shortLen = Math.floor(raw / nBlocks);
    const divisor = rsDivisor(eccLen);
    const blocks = [];
    for (let i = 0, k = 0; i < nBlocks; i++) {
      const dat = data.slice(k, k + shortLen - eccLen + (i < nShort ? 0 : 1));
      k += dat.length;
      const ecc = rsRemainder(dat, divisor);
      if (i < nShort) dat.push(0);
      blocks.push(dat.concat(ecc));
    }
    const words = [];
    for (let i = 0; i < blocks[0].length; i++) {
      blocks.forEach((blk, j) => { if (i !== shortLen - eccLen || j >= nShort) words.push(blk[i]); });
    }

    // 3) draw the matrix
    const size = ver * 4 + 17;
    const mod = Array.from({ length: size }, () => new Array(size).fill(false));
    const fn = Array.from({ length: size }, () => new Array(size).fill(false)); // true = reserved function module
    const setF = (x, y, v) => { mod[y][x] = v; fn[y][x] = true; };
    const bit = (n, i) => ((n >>> i) & 1) !== 0;

    for (let i = 0; i < size; i++) { setF(6, i, i % 2 === 0); setF(i, 6, i % 2 === 0); }
    const finder = (cx, cy) => {
      for (let dy = -4; dy <= 4; dy++) for (let dx = -4; dx <= 4; dx++) {
        const d = Math.max(Math.abs(dx), Math.abs(dy)), x = cx + dx, y = cy + dy;
        if (x >= 0 && x < size && y >= 0 && y < size) setF(x, y, d !== 2 && d !== 4);
      }
    };
    finder(3, 3); finder(size - 4, 3); finder(3, size - 4);
    if (ver > 1) {
      const n = Math.floor(ver / 7) + 2, step = ver === 32 ? 26 : Math.ceil((ver * 4 + 4) / (n * 2 - 2)) * 2;
      const pos = [6];
      for (let p = size - 7; pos.length < n; p -= step) pos.splice(1, 0, p);
      pos.forEach((py, i) => pos.forEach((px, j) => {
        if ((i === 0 && j === 0) || (i === 0 && j === n - 1) || (i === n - 1 && j === 0)) return;
        for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) setF(px + dx, py + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
      }));
    }
    const formatBits = (mask) => {
      const d = (0 << 3) | mask; // level M = 0
      let rem = d;
      for (let i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >>> 9) * 0x537);
      const b = ((d << 10) | rem) ^ 0x5412;
      for (let i = 0; i <= 5; i++) setF(8, i, bit(b, i));
      setF(8, 7, bit(b, 6)); setF(8, 8, bit(b, 7)); setF(7, 8, bit(b, 8));
      for (let i = 9; i < 15; i++) setF(14 - i, 8, bit(b, i));
      for (let i = 0; i < 8; i++) setF(size - 1 - i, 8, bit(b, i));
      for (let i = 8; i < 15; i++) setF(8, size - 15 + i, bit(b, i));
      setF(8, size - 8, true);
    };
    formatBits(0);
    if (ver >= 7) {
      let rem = ver;
      for (let i = 0; i < 12; i++) rem = (rem << 1) ^ ((rem >>> 11) * 0x1F25);
      const b = (ver << 12) | rem;
      for (let i = 0; i < 18; i++) { const a = size - 11 + (i % 3), c = Math.floor(i / 3); setF(a, c, bit(b, i)); setF(c, a, bit(b, i)); }
    }
    // zig-zag placement of the data bits
    let idx = 0;
    for (let right = size - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (let vert = 0; vert < size; vert++) for (let j = 0; j < 2; j++) {
        const x = right - j, y = ((right + 1) & 2) === 0 ? size - 1 - vert : vert;
        if (!fn[y][x] && idx < words.length * 8) { mod[y][x] = bit(words[idx >>> 3], 7 - (idx & 7)); idx++; }
      }
    }
    // 4) choose the mask with the lowest penalty
    const MASKS = [(x, y) => (x + y) % 2 === 0, (x, y) => y % 2 === 0, (x) => x % 3 === 0, (x, y) => (x + y) % 3 === 0,
      (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0, (x, y) => ((x * y) % 2) + ((x * y) % 3) === 0,
      (x, y) => (((x * y) % 2) + ((x * y) % 3)) % 2 === 0, (x, y) => (((x + y) % 2) + ((x * y) % 3)) % 2 === 0];
    const applyMask = (m) => { for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) if (!fn[y][x] && MASKS[m](x, y)) mod[y][x] = !mod[y][x]; };
    const penalty = () => {
      let p = 0, dark = 0;
      for (let pass = 0; pass < 2; pass++) for (let a = 0; a < size; a++) {
        let run = 1;
        for (let b = 1; b < size; b++) {
          const cur = pass ? mod[b][a] : mod[a][b], prev = pass ? mod[b - 1][a] : mod[a][b - 1];
          if (cur === prev) { run++; if (run === 5) p += 3; else if (run > 5) p++; } else run = 1;
        }
      }
      for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
        if (mod[y][x]) dark++;
        if (x < size - 1 && y < size - 1 && mod[y][x] === mod[y][x + 1] && mod[y][x] === mod[y + 1][x] && mod[y][x] === mod[y + 1][x + 1]) p += 3;
      }
      return p + Math.max(0, Math.ceil(Math.abs(dark * 20 - size * size * 10) / (size * size)) - 1) * 10;
    };
    let best = 0, bestScore = Infinity;
    for (let m = 0; m < 8; m++) {
      applyMask(m); formatBits(m);
      const s = penalty();
      if (s < bestScore) { best = m; bestScore = s; }
      applyMask(m);
    }
    applyMask(best); formatBits(best);
    return { size, modules: mod, version: ver };
  }
  CORE.qrEncode = qrEncode;

  // ================================================================== 1b. background removal + sheet layout
  /** Average colour of the four 5x5 corner patches: a good guess for a studio background. */
  function sampleCorners(data, w, h) {
    const sum = [0, 0, 0]; let n = 0;
    for (const [cx, cy] of [[0, 0], [w - 5, 0], [0, h - 5], [w - 5, h - 5]]) {
      for (let y = Math.max(0, cy); y < Math.min(h, cy + 5); y++) for (let x = Math.max(0, cx); x < Math.min(w, cx + 5); x++) {
        const i = (y * w + x) * 4; sum[0] += data[i]; sum[1] += data[i + 1]; sum[2] += data[i + 2]; n++;
      }
    }
    return sum.map((s) => Math.round(s / n));
  }
  /**
   * Makes the background transparent in place. Flood-fills from the image border over pixels within
   * `tol` (RGB distance) of `rgb`, so similar colours INSIDE the subject survive; then feathers the
   * edge over `soft` extra distance so the cut-out doesn't look jagged.
   */
  function removeBg(imageData, w, h, rgb, tol, soft) {
    const d = imageData.data;
    const dist = (p) => Math.hypot(d[p * 4] - rgb[0], d[p * 4 + 1] - rgb[1], d[p * 4 + 2] - rgb[2]);
    const gone = new Uint8Array(w * h), stack = [];
    const seed = (p) => { if (!gone[p] && dist(p) <= tol) { gone[p] = 1; stack.push(p); } };
    for (let x = 0; x < w; x++) { seed(x); seed((h - 1) * w + x); }
    for (let y = 0; y < h; y++) { seed(y * w); seed(y * w + w - 1); }
    while (stack.length) {
      const p = stack.pop(), x = p % w, y = (p / w) | 0;
      if (x > 0) seed(p - 1); if (x < w - 1) seed(p + 1); if (y > 0) seed(p - w); if (y < h - 1) seed(p + w);
    }
    for (let p = 0; p < w * h; p++) {
      if (gone[p]) { d[p * 4 + 3] = 0; continue; }
      if (soft <= 0) continue;
      const x = p % w, y = (p / w) | 0;
      const touches = (x > 0 && gone[p - 1]) || (x < w - 1 && gone[p + 1]) || (y > 0 && gone[p - w]) || (y < h - 1 && gone[p + w]);
      if (touches) { const dd = dist(p); if (dd < tol + soft) d[p * 4 + 3] = Math.min(d[p * 4 + 3], Math.round(255 * Math.max(0, (dd - tol) / soft))); }
    }
    return imageData;
  }
  CORE.removeBg = removeBg; CORE.sampleCorners = sampleCorners;

  const PAPERS = { '4x6': { w: 1800, h: 1200, name: '4x6 inch' }, a4: { w: 2480, h: 3508, name: 'A4' } }; // 300 dpi, portrait for A4
  /** Tiles as many photos as fit on the paper's normal orientation (4x6 landscape, A4 portrait);
   * only a photo too big for that orientation falls back to the rotated sheet. Margin 3 mm, gap 1 mm at 300 dpi. */
  function sheetLayout(paperKey, pw, ph) {
    const margin = 35, gap = 12, p = PAPERS[paperKey];
    const fit = (W, H) => ({ W, H, cols: Math.max(0, Math.floor((W - 2 * margin + gap) / (pw + gap))), rows: Math.max(0, Math.floor((H - 2 * margin + gap) / (ph + gap))) });
    const a = fit(p.w, p.h), b = fit(p.h, p.w);
    const L = a.cols * a.rows > 0 ? a : b;
    const totalW = L.cols * pw + (L.cols - 1) * gap, totalH = L.rows * ph + (L.rows - 1) * gap;
    return { ...L, pw, ph, gap, x0: Math.round((L.W - totalW) / 2), y0: Math.round((L.H - totalH) / 2), count: L.cols * L.rows };
  }
  CORE.sheetLayout = sheetLayout;

  function ytId(input) {
    const raw = (input || '').trim(), ok = (s) => (/^[\w-]{11}$/.test(s || '') ? s : null);
    try {
      const u = new URL(raw), host = u.hostname.replace(/^(www|m)\./, '');
      if (host === 'youtu.be') return ok(u.pathname.slice(1).split('/')[0]);
      if (host.endsWith('youtube.com') || host === 'youtube-nocookie.com') {
        if (u.searchParams.get('v')) return ok(u.searchParams.get('v'));
        const m = u.pathname.match(/^\/(shorts|embed|live|v)\/([\w-]{11})/);
        return m ? m[2] : null;
      }
    } catch (_) { /* not a URL */ }
    return ok(raw);
  }
  CORE.ytId = ytId;
  if (typeof window !== 'undefined') window.AliClientCore = CORE;

  // ================================================================== 2. DOM helpers
  const root = typeof document !== 'undefined' ? document.querySelector('#client-tool') : null;
  if (!root) return; // not a client-tool page (or running under test)

  const q = (s) => root.querySelector(s);
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
  const kb = (bytes) => (bytes / 1024).toFixed(bytes < 10240 ? 1 : 0) + ' KB';
  const hexToRgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const BTN = 'btn-primary';
  const BTN2 = 'btn-secondary';
  const CHECKER = 'background-color:#fff;background-image:linear-gradient(45deg,#d4d4d8 25%,transparent 25%,transparent 75%,#d4d4d8 75%),linear-gradient(45deg,#d4d4d8 25%,transparent 25%,transparent 75%,#d4d4d8 75%);background-size:16px 16px;background-position:0 0,8px 8px';
  const fileField = (id) => `<input id="${id}" type="file" accept="image/png,image/jpeg,image/webp,image/gif" class="block w-full text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-brand2 file:px-4 file:py-2 file:font-semibold file:text-white">`;
  const range = (id, label, min, max, val) => `<label class="block text-sm font-semibold">${label} <span id="${id}-v" class="font-normal text-slate-500">${val}</span><input id="${id}" type="range" min="${min}" max="${max}" value="${val}" class="mt-1 w-full accent-brand2"></label>`;
  const select = (id, label, opts) => `<label class="block text-sm font-semibold">${label}<select id="${id}" class="input mt-1 h-11 w-full">${opts.map(([v, t]) => `<option value="${v}">${t}</option>`).join('')}</select></label>`;
  const bindRange = (id, cb) => { const r = q('#' + id); r.addEventListener('input', () => { q('#' + id + '-v').textContent = r.value; cb(+r.value); }); return r; };

  function loadImage(file) {
    return new Promise((resolve, reject) => {
      if (!file || !/^image\//.test(file.type)) return reject(new Error('Please choose an image file (JPG, PNG, WebP or GIF).'));
      if (file.size > 25 * 1024 * 1024) return reject(new Error('That image is larger than 25 MB.'));
      const img = new Image(), url = URL.createObjectURL(file);
      img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
      img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('That file could not be read as an image.')); };
      img.src = url;
    });
  }
  /** Wires a file input (and drag-and-drop anywhere on the workspace): validates, decodes, then calls cb(img, file). */
  function onFile(input, cb) {
    const run = async (file) => { try { cb(await loadImage(file), file); } catch (err) { toast(err.message, true); } };
    input.addEventListener('change', () => { if (input.files[0]) run(input.files[0]); });
    ['dragenter', 'dragover'].forEach((ev) => root.addEventListener(ev, (e) => { e.preventDefault(); root.classList.add('drag-on'); }));
    ['dragleave', 'drop'].forEach((ev) => root.addEventListener(ev, (e) => { e.preventDefault(); root.classList.remove('drag-on'); }));
    root.addEventListener('drop', (e) => { const f = e.dataTransfer && e.dataTransfer.files[0]; if (f) run(f); });
  }
  const canvasBlob = (c, type, quality) => new Promise((res) => c.toBlob(res, type, quality));
  function saveBlob(blob, name) {
    const url = URL.createObjectURL(blob);
    Object.assign(document.createElement('a'), { href: url, download: name }).click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }
  const baseName = (file) => (file && file.name ? file.name.replace(/\.[^.]+$/, '') : 'image');
  /** Copy of an image on a canvas, shrunk so its longest edge is at most `max`. */
  function toCanvas(img, max = Infinity) {
    const w = img.naturalWidth || img.width, h = img.naturalHeight || img.height, s = Math.min(1, max / Math.max(w, h));
    const c = Object.assign(document.createElement('canvas'), { width: Math.round(w * s), height: Math.round(h * s) });
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
    return c;
  }
  const paint = (type, ctx, w, h) => { if (type === 'image/jpeg') { ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, w, h); } }; // JPEG has no alpha

  // ================================================================== 3. tools
  const TOOLS = {};

  // ---- Background remover
  TOOLS['bg-remover'] = () => {
    root.innerHTML = `<div class="space-y-4">${fileField('f')}
      <div id="work" class="hidden gap-4 md:grid md:grid-cols-[1fr_260px]">
        <div class="overflow-hidden rounded-2xl" style="${CHECKER}"><canvas id="cv" class="block w-full cursor-crosshair"></canvas></div>
        <div class="mt-4 space-y-3 md:mt-0">
          <label class="block text-sm font-semibold">Colour to remove<input id="col" type="color" value="#ffffff" class="mt-1 block h-10 w-full rounded-lg"></label>
          <button id="auto" type="button" class="${BTN2} w-full justify-center">Auto-detect from corners</button>
          ${range('tol', 'Tolerance', 5, 160, 45)}${range('soft', 'Edge softness', 0, 40, 12)}
          <button id="dl" type="button" class="${BTN} w-full">Download transparent PNG</button>
          <p class="text-xs text-slate-500">Tip: click the picture to choose the colour to remove. Works best on even backgrounds.</p>
        </div></div></div>`;
    let base, file, rgb = [255, 255, 255];
    const cv = q('#cv'), ctx = cv.getContext('2d', { willReadFrequently: true });
    const toHex = (c) => '#' + c.map((v) => v.toString(16).padStart(2, '0')).join('');
    const draw = debounce(() => {
      const copy = new ImageData(new Uint8ClampedArray(base.data), cv.width, cv.height);
      removeBg(copy, cv.width, cv.height, rgb, +q('#tol').value, +q('#soft').value);
      ctx.putImageData(copy, 0, 0);
    }, 100);
    onFile(q('#f'), (img, f) => {
      file = f;
      const c = toCanvas(img, 1600); cv.width = c.width; cv.height = c.height;
      ctx.drawImage(c, 0, 0); base = ctx.getImageData(0, 0, cv.width, cv.height);
      rgb = sampleCorners(base.data, cv.width, cv.height); q('#col').value = toHex(rgb);
      q('#work').classList.remove('hidden'); draw();
    });
    bindRange('tol', draw); bindRange('soft', draw);
    q('#col').addEventListener('input', () => { rgb = hexToRgb(q('#col').value); draw(); });
    q('#auto').addEventListener('click', () => { rgb = sampleCorners(base.data, cv.width, cv.height); q('#col').value = toHex(rgb); draw(); });
    cv.addEventListener('click', (e) => {
      if (!base) return;
      const r = cv.getBoundingClientRect(), x = Math.floor((e.clientX - r.left) * cv.width / r.width), y = Math.floor((e.clientY - r.top) * cv.height / r.height);
      const i = (y * cv.width + x) * 4; rgb = [base.data[i], base.data[i + 1], base.data[i + 2]]; q('#col').value = toHex(rgb); draw();
    });
    q('#dl').addEventListener('click', async () => { if (base) saveBlob(await canvasBlob(cv, 'image/png'), `${baseName(file)}-no-bg.png`); });
  };

  // ---- 2x image enhancer
  TOOLS['image-enhancer'] = () => {
    root.innerHTML = `<div class="space-y-4">${fileField('f')}
      <div class="grid gap-3 sm:grid-cols-3">${range('amt', 'Sharpness', 0, 100, 50)}${select('fmt', 'Save as', [['image/png', 'PNG'], ['image/jpeg', 'JPG']])}<button id="go" type="button" class="${BTN} self-end">Enhance 2x</button></div>
      <p id="info" class="text-sm text-slate-500"></p>
      <div class="overflow-hidden rounded-2xl" style="${CHECKER}"><canvas id="cv" class="hidden w-full"></canvas></div>
      <button id="dl" type="button" class="${BTN} hidden">Download</button></div>`;
    let img, file;
    onFile(q('#f'), (i, f) => { img = i; file = f; q('#info').textContent = `Loaded ${i.naturalWidth}×${i.naturalHeight}px. Press Enhance 2x.`; });
    q('#go').addEventListener('click', () => {
      if (!img) return toast('Choose an image first.', true);
      q('#info').textContent = 'Enhancing…';
      setTimeout(() => { // let the "Enhancing…" text paint before the heavy loop
        const w0 = img.naturalWidth, h0 = img.naturalHeight;
        // Cap the output so a huge photo cannot exhaust the browser's memory.
        const f = Math.min(2, 8000 / Math.max(w0, h0), Math.sqrt(36e6 / (w0 * h0)));
        const w = Math.round(w0 * f), h = Math.round(h0 * f), cv = q('#cv'), ctx = cv.getContext('2d', { willReadFrequently: true });
        cv.width = w; cv.height = h; ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high'; ctx.drawImage(img, 0, 0, w, h);
        const amount = (+q('#amt').value / 100) * 1.5, src = ctx.getImageData(0, 0, w, h), out = ctx.createImageData(w, h), s = src.data, o = out.data;
        // Unsharp mask: result = pixel + amount * (pixel - 3x3 box blur)
        for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
          const i = (y * w + x) * 4;
          for (let c = 0; c < 3; c++) {
            let sum = 0, n = 0;
            for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
              const xx = x + dx, yy = y + dy;
              if (xx >= 0 && xx < w && yy >= 0 && yy < h) { sum += s[(yy * w + xx) * 4 + c]; n++; }
            }
            o[i + c] = clamp(s[i + c] + amount * (s[i + c] - sum / n), 0, 255);
          }
          o[i + 3] = s[i + 3];
        }
        ctx.putImageData(out, 0, 0);
        cv.classList.remove('hidden'); q('#dl').classList.remove('hidden');
        q('#info').textContent = `${w0}×${h0} → ${w}×${h}px` + (f < 2 ? ' (limited to protect your browser memory)' : '');
      }, 30);
    });
    q('#dl').addEventListener('click', async () => {
      const type = q('#fmt').value;
      saveBlob(await canvasBlob(q('#cv'), type, 0.95), `${baseName(file)}-2x.${type === 'image/png' ? 'png' : 'jpg'}`);
    });
  };

  // ---- Compressor
  TOOLS['image-compressor'] = () => {
    root.innerHTML = `<div class="space-y-4">${fileField('f')}
      <div class="grid gap-3 sm:grid-cols-2">${range('qual', 'Quality %', 10, 100, 75)}${select('fmt', 'Output format', [['image/jpeg', 'JPG'], ['image/webp', 'WebP']])}</div>
      <div id="stats" class="hidden grid grid-cols-3 gap-3 text-center"><div class="glass-card p-3"><p class="text-xs text-slate-500">Original</p><p id="s-old" class="font-bold"></p></div><div class="glass-card p-3"><p class="text-xs text-slate-500">Compressed</p><p id="s-new" class="font-bold"></p></div><div class="glass-card p-3"><p class="text-xs text-slate-500">Saved</p><p id="s-pct" class="font-bold text-emerald-600"></p></div></div>
      <img id="pv" alt="Compressed preview" class="hidden max-h-96 rounded-2xl">
      <button id="dl" type="button" class="${BTN} hidden">Download</button></div>`;
    let img, file, blob, url;
    const run = debounce(async () => {
      if (!img) return;
      const type = q('#fmt').value, c = document.createElement('canvas');
      c.width = img.naturalWidth; c.height = img.naturalHeight;
      const ctx = c.getContext('2d'); paint(type, ctx, c.width, c.height); ctx.drawImage(img, 0, 0);
      blob = await canvasBlob(c, type, +q('#qual').value / 100);
      if (url) URL.revokeObjectURL(url);
      url = URL.createObjectURL(blob); q('#pv').src = url;
      q('#s-old').textContent = kb(file.size); q('#s-new').textContent = kb(blob.size);
      q('#s-pct').textContent = Math.max(0, Math.round((1 - blob.size / file.size) * 100)) + '%';
      ['#stats', '#pv', '#dl'].forEach((s) => q(s).classList.remove('hidden'));
    }, 150);
    onFile(q('#f'), (i, f) => { img = i; file = f; run(); });
    bindRange('qual', run); q('#fmt').addEventListener('change', run);
    q('#dl').addEventListener('click', () => blob && saveBlob(blob, `${baseName(file)}-compressed.${blob.type === 'image/webp' ? 'webp' : 'jpg'}`));
  };

  // ---- Converter
  TOOLS['image-converter'] = () => {
    const TYPES = { webp: ['image/webp', 'webp'], png: ['image/png', 'png'], jpg: ['image/jpeg', 'jpg'] };
    root.innerHTML = `<div class="space-y-4">${fileField('f')}
      <div class="grid gap-3 sm:grid-cols-3">${select('fmt', 'Convert to', [['webp', 'WebP'], ['png', 'PNG'], ['jpg', 'JPG']])}${range('qual', 'Quality % (WebP/JPG)', 40, 100, 90)}<button id="go" type="button" class="${BTN} self-end">Convert</button></div>
      <p id="info" class="text-sm text-slate-500"></p><img id="pv" alt="Converted preview" class="hidden max-h-96 rounded-2xl" style="${CHECKER}">
      <button id="dl" type="button" class="${BTN} hidden">Download</button></div>`;
    let img, file, blob, ext, url;
    onFile(q('#f'), (i, f) => { img = i; file = f; q('#info').textContent = `Loaded ${i.naturalWidth}×${i.naturalHeight}px (${kb(f.size)}).`; });
    bindRange('qual', () => {});
    q('#go').addEventListener('click', async () => {
      if (!img) return toast('Choose an image first.', true);
      const [type, e] = TYPES[q('#fmt').value], c = document.createElement('canvas');
      c.width = img.naturalWidth; c.height = img.naturalHeight;
      const ctx = c.getContext('2d'); paint(type, ctx, c.width, c.height); ctx.drawImage(img, 0, 0);
      blob = await canvasBlob(c, type, +q('#qual').value / 100); ext = e;
      if (!blob || blob.type !== type) return toast('Your browser cannot create this format. Try PNG or JPG.', true);
      if (url) URL.revokeObjectURL(url);
      url = URL.createObjectURL(blob); q('#pv').src = url; q('#pv').classList.remove('hidden'); q('#dl').classList.remove('hidden');
      q('#info').textContent = `Converted to ${e.toUpperCase()}: ${kb(blob.size)}`;
    });
    q('#dl').addEventListener('click', () => blob && saveBlob(blob, `${baseName(file)}.${ext}`));
  };

  // ---- Social media resizer
  TOOLS['image-resizer'] = () => {
    const PRESETS = [['1080x1080', 'Instagram post 1080×1080'], ['1080x1350', 'Instagram portrait 1080×1350'], ['1080x1920', 'Instagram / TikTok story 1080×1920'],
      ['1280x720', 'YouTube thumbnail 1280×720'], ['820x312', 'Facebook cover 820×312'], ['1500x500', 'X header 1500×500'], ['1000x1500', 'Pinterest pin 1000×1500'], ['custom', 'Custom size']];
    root.innerHTML = `<div class="space-y-4">${fileField('f')}
      <div class="grid gap-3 sm:grid-cols-2">${select('preset', 'Preset', PRESETS)}${select('fit', 'Fit', [['cover', 'Fill the frame (crop edges)'], ['contain', 'Fit inside (white bars)']])}</div>
      <div id="custom" class="hidden grid grid-cols-2 gap-3"><input id="cw" type="number" min="16" max="8000" value="1200" class="input h-11" aria-label="Width in pixels"><input id="ch" type="number" min="16" max="8000" value="800" class="input h-11" aria-label="Height in pixels"></div>
      ${select('fmt', 'Save as', [['image/png', 'PNG'], ['image/jpeg', 'JPG']])}
      <div class="overflow-hidden rounded-2xl" style="${CHECKER}"><canvas id="cv" class="mx-auto hidden max-h-[28rem] max-w-full"></canvas></div>
      <button id="dl" type="button" class="${BTN} hidden">Download</button></div>`;
    let img, file;
    const dims = () => {
      if (q('#preset').value === 'custom') return [clamp(+q('#cw').value || 1200, 16, 8000), clamp(+q('#ch').value || 800, 16, 8000)];
      return q('#preset').value.split('x').map(Number);
    };
    const draw = debounce(() => {
      if (!img) return;
      const [w, h] = dims(), cv = q('#cv'), ctx = cv.getContext('2d');
      cv.width = w; cv.height = h;
      const iw = img.naturalWidth, ih = img.naturalHeight, s = (q('#fit').value === 'cover' ? Math.max : Math.min)(w / iw, h / ih);
      if (q('#fit').value === 'contain' || q('#fmt').value === 'image/jpeg') { ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, w, h); }
      ctx.imageSmoothingQuality = 'high'; ctx.drawImage(img, (w - iw * s) / 2, (h - ih * s) / 2, iw * s, ih * s);
      cv.classList.remove('hidden'); q('#dl').classList.remove('hidden');
    }, 100);
    onFile(q('#f'), (i, f) => { img = i; file = f; draw(); });
    ['#preset', '#fit', '#fmt', '#cw', '#ch'].forEach((s) => q(s).addEventListener('input', () => { q('#custom').classList.toggle('hidden', q('#preset').value !== 'custom'); draw(); }));
    q('#dl').addEventListener('click', async () => {
      const type = q('#fmt').value;
      saveBlob(await canvasBlob(q('#cv'), type, 0.92), `${baseName(file)}-${q('#cv').width}x${q('#cv').height}.${type === 'image/png' ? 'png' : 'jpg'}`);
    });
  };

  // ---- YouTube thumbnail downloader
  TOOLS['yt-thumbnail'] = () => {
    const SIZES = [['maxresdefault', 'MaxRes HD (1280×720)'], ['sddefault', 'Standard (640×480)'], ['hqdefault', 'High (480×360)'], ['mqdefault', 'Medium (320×180)']];
    root.innerHTML = `<div class="space-y-4"><form id="f" class="flex flex-col gap-2 sm:flex-row"><input id="u" class="input h-12 flex-1" placeholder="Paste a YouTube video link" autocomplete="off"><button class="${BTN} h-12" type="submit">Get thumbnail</button></form>
      <p id="msg" class="form-msg err"></p><div id="out" class="hidden space-y-3"><img id="pv" alt="YouTube thumbnail preview" referrerpolicy="no-referrer" class="w-full max-w-xl rounded-2xl"><div id="opts" class="flex flex-wrap gap-2"></div><button id="dl" type="button" class="${BTN}">Save image</button></div></div>`;
    let id = '', pick = '';
    const url = (name) => `https://i.ytimg.com/vi/${id}/${name}.jpg`;
    // YouTube answers a missing size with a 120px placeholder, so a width above 120 means "exists".
    const exists = (name) => new Promise((res) => { const i = new Image(); i.referrerPolicy = 'no-referrer'; i.onload = () => res(i.naturalWidth > 120); i.onerror = () => res(false); i.src = url(name); });
    q('#f').addEventListener('submit', async (e) => {
      e.preventDefault();
      id = ytId(q('#u').value);
      if (!id) { q('#msg').textContent = 'That does not look like a YouTube video link.'; q('#out').classList.add('hidden'); return; }
      q('#msg').textContent = '';
      const found = (await Promise.all(SIZES.map(async ([n, l]) => ((await exists(n)) ? [n, l] : null)))).filter(Boolean);
      if (!found.length) { q('#msg').textContent = 'No thumbnail found for this video.'; return; }
      const opts = q('#opts'); opts.innerHTML = '';
      const choose = (n) => { pick = n; q('#pv').src = url(n); [...opts.children].forEach((b) => b.classList.toggle('is-active', b.dataset.n === n)); };
      found.forEach(([n, l]) => { const b = Object.assign(document.createElement('button'), { type: 'button', className: 'qchip', textContent: l }); b.dataset.n = n; b.addEventListener('click', () => choose(n)); opts.append(b); });
      choose(found[0][0]); q('#out').classList.remove('hidden');
    });
    q('#dl').addEventListener('click', async () => {
      try { // i.ytimg.com may refuse cross-origin reads; fall back to opening the image in a tab
        const res = await fetch(url(pick)); if (!res.ok) throw new Error('blocked');
        saveBlob(await res.blob(), `youtube-${id}-${pick}.jpg`);
      } catch (_) { window.open(url(pick), '_blank', 'noopener'); toast('Opened in a new tab: right-click or long-press the image to save it.'); }
    });
  };

  // ---- QR code generator
  TOOLS['qr-code'] = () => {
    root.innerHTML = `<div class="grid gap-5 md:grid-cols-[1fr_280px]"><div class="space-y-3">
      <label class="block text-sm font-semibold">Link or text<textarea id="t" rows="4" maxlength="1000" class="input mt-1 w-full py-3" placeholder="https://example.com"></textarea></label>
      <div class="grid gap-3 sm:grid-cols-3">${select('sz', 'Size', [['512', '512 px'], ['1024', '1024 px'], ['256', '256 px']])}
        <label class="block text-sm font-semibold">Colour<input id="fg" type="color" value="#111111" class="mt-1 block h-11 w-full rounded-lg"></label>
        <label class="block text-sm font-semibold">Background<input id="bg" type="color" value="#ffffff" class="mt-1 block h-11 w-full rounded-lg"></label></div>
      <p id="msg" class="form-msg err"></p><button id="dl" type="button" class="${BTN}">Download PNG</button></div>
      <div class="rounded-2xl p-3" style="${CHECKER}"><canvas id="cv" class="w-full rounded-lg"></canvas></div></div>`;
    const draw = () => {
      const text = q('#t').value.trim(), cv = q('#cv'), ctx = cv.getContext('2d');
      if (!text) { cv.width = cv.height = 256; ctx.clearRect(0, 0, 256, 256); q('#msg').textContent = ''; return; }
      try {
        const { size, modules } = qrEncode(text), total = size + 8, scale = Math.max(1, Math.floor(+q('#sz').value / total));
        cv.width = cv.height = total * scale; // 4-module quiet zone on every side
        ctx.fillStyle = q('#bg').value; ctx.fillRect(0, 0, cv.width, cv.height); ctx.fillStyle = q('#fg').value;
        for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) if (modules[y][x]) ctx.fillRect((x + 4) * scale, (y + 4) * scale, scale, scale);
        q('#msg').textContent = '';
      } catch (err) { q('#msg').textContent = err.message; }
    };
    ['#t', '#sz', '#fg', '#bg'].forEach((s) => q(s).addEventListener('input', draw));
    q('#dl').addEventListener('click', async () => {
      if (!q('#t').value.trim()) return toast('Type a link or some text first.', true);
      saveBlob(await canvasBlob(q('#cv'), 'image/png'), 'qr-code.png');
    });
    draw();
  };

  // ---- Word & character counter
  TOOLS['word-counter'] = () => {
    const LIMITS = [['X post', 280], ['YouTube title', 100], ['Instagram caption', 2200], ['TikTok caption', 2200], ['Meta description', 160]];
    root.innerHTML = `<div class="space-y-4"><textarea id="t" rows="9" class="input w-full py-3" placeholder="Type or paste your text here…"></textarea>
      <div class="grid grid-cols-2 gap-3 text-center sm:grid-cols-4">${[['w', 'Words'], ['c', 'Characters'], ['cn', 'No spaces'], ['s', 'Sentences'], ['p', 'Paragraphs'], ['r', 'Reading time'], ['sp', 'Speaking time']].map(([id, l]) => `<div class="glass-card p-3"><p class="text-xs text-slate-500">${l}</p><p id="${id}" class="text-xl font-bold">0</p></div>`).join('')}</div>
      <div id="lim" class="flex flex-wrap gap-2"></div><div class="flex gap-2"><button id="cp" type="button" class="${BTN2}">Copy text</button><button id="cl" type="button" class="${BTN2}">Clear</button></div></div>`;
    const t = q('#t'), mins = (n) => (n < 1 ? '< 1 min' : Math.round(n) + ' min');
    const update = () => {
      const txt = t.value, trimmed = txt.trim(), words = trimmed ? trimmed.split(/\s+/).length : 0;
      const set = (id, v) => { q('#' + id).textContent = v; };
      set('w', words); set('c', txt.length); set('cn', txt.replace(/\s/g, '').length);
      set('s', trimmed ? (trimmed.match(/[^.!?]+[.!?]+|[^.!?]+$/g) || []).length : 0);
      set('p', trimmed ? trimmed.split(/\n\s*\n/).filter((x) => x.trim()).length : 0);
      set('r', mins(words / 200)); set('sp', mins(words / 130));
      q('#lim').innerHTML = LIMITS.map(([n, max]) => { const left = max - txt.length; return `<span class="chip ${left < 0 ? 'text-red-500' : ''}">${n}: ${left >= 0 ? left + ' left' : -left + ' over'}</span>`; }).join('');
    };
    t.addEventListener('input', update);
    q('#cp').addEventListener('click', async () => { try { await navigator.clipboard.writeText(t.value); toast('Text copied.'); } catch (_) { toast('Could not copy. Select the text manually.', true); } });
    q('#cl').addEventListener('click', () => { t.value = ''; update(); t.focus(); });
    update();
  };

  // ---- Passport size photo maker
  TOOLS['passport-photo'] = () => {
    const SIZES = { '35x45': { w: 413, h: 531, label: '35 × 45 mm: Pakistan / UK / EU' }, '2x2': { w: 600, h: 600, label: '2 × 2 inch: USA / India' }, '35x35': { w: 413, h: 413, label: '35 × 35 mm' } };
    const COLORS = [['#1d70b8', 'Passport Blue'], ['#ffffff', 'Pure White'], ['#e5e7eb', 'Light Grey']];
    // px/py are pan positions from -1 to 1 (fraction of the available travel), so sliders and dragging share one value.
    const st = { img: null, cut: null, size: SIZES['35x45'], zoom: 1, px: 0, py: 0, bg: '#ffffff', remove: false, tol: 45, soft: 14, bright: 0, contrast: 0, compare: false, split: 50 };
    const swatch = ([c, n]) => `<button type="button" data-c="${c}" class="btn-secondary !h-[42px] !px-3 text-xs"><span class="h-4 w-4 rounded-full border border-black/20" style="background:${c}"></span>${n}</button>`;
    root.innerHTML = `<div class="grid gap-6 lg:grid-cols-[1fr_340px]"><div class="space-y-4">
      <label for="file" class="block cursor-pointer rounded-2xl border-2 border-dashed p-5 text-center" style="border-color:var(--border-strong)">
        <span id="drop-text" class="font-semibold">Drag &amp; drop a photo here, or click to upload</span>
        <span class="mt-1 block text-xs text-slate-500">JPG, PNG or WebP · stays on your device</span>
        <input id="file" type="file" accept="image/png,image/jpeg,image/webp" class="sr-only"></label>
      ${select('size', 'Photo size', Object.entries(SIZES).map(([k, v]) => [k, v.label]))}
      <div class="grid gap-x-4 sm:grid-cols-3">${range('zoom', 'Zoom', 100, 400, 100)}${range('panx', 'Pan left / right', -100, 100, 0)}${range('pany', 'Pan up / down', -100, 100, 0)}</div>
      <div><p class="mb-1 text-sm font-semibold">Studio background</p><div id="sw" class="flex flex-wrap gap-2">${COLORS.map(swatch).join('')}
        <label class="btn-secondary !px-3 text-xs">Custom <input id="custom" type="color" value="#ffffff" class="!h-7 w-9"></label></div></div>
      <label class="flex items-center gap-2 text-sm font-semibold"><input id="remove" type="checkbox" class="h-5 w-5"> Remove original background (one click)</label>
      <div id="tolbox" class="hidden grid gap-x-4 sm:grid-cols-2">${range('tol', 'Edge tolerance', 10, 120, 45)}${range('soft', 'Edge feather', 0, 40, 14)}</div>
      <div class="grid gap-x-4 sm:grid-cols-2">${range('bright', 'Brightness', -40, 40, 0)}${range('contrast', 'Contrast', -40, 40, 0)}</div>
      <div class="flex flex-wrap gap-x-6 gap-y-2">
        <label class="flex items-center gap-2 text-sm"><input id="guide-on" type="checkbox" checked class="h-4 w-4"> Face guide (not printed)</label>
        <label class="flex items-center gap-2 text-sm font-semibold"><input id="cmp" type="checkbox" class="h-4 w-4"> Before / After split</label></div>
      <div id="cmpbox" class="hidden">${range('cmp-pos', 'Split position', 5, 95, 50)}</div>
      <div class="flex flex-wrap items-end gap-3">${select('fmt', 'Download as', [['image/png', 'PNG (HD)'], ['image/jpeg', 'JPG (HD)']])}<button id="dl" type="button" class="${BTN}">Download photo</button></div>
      <p class="text-xs text-slate-500">Use a plain, evenly lit photo facing the camera. Always check your country's current passport photo rules.</p></div>
      <div><div class="relative mx-auto w-full max-w-[320px] overflow-hidden rounded-xl shadow-lg"><canvas id="cv" class="block w-full cursor-grab" style="touch-action:none"></canvas>
        <canvas id="cv2" class="pointer-events-none absolute inset-0 hidden w-full"></canvas>
        <div id="guide" class="pointer-events-none absolute inset-0"><div style="position:absolute;left:24%;right:24%;top:10%;bottom:30%;border:2px dashed rgba(255,255,255,.9);border-radius:50%;box-shadow:0 0 0 1px rgba(0,0,0,.3)"></div></div></div>
        <p class="mt-2 text-center text-xs text-slate-500">Drag the photo, use the pan sliders, or scroll to zoom.</p></div></div>
      <div class="mt-8 border-t pt-6" style="border-color:var(--border)"><h2 class="text-xl font-bold">Print sheet</h2>
        <div class="mt-3 flex flex-wrap items-end gap-x-4 gap-y-3">${select('paper', 'Paper', [['4x6', '4 × 6 inch: 8 photos (35 × 45 mm)'], ['a4', 'A4 sheet: 30 photos (35 × 45 mm)']])}
          <label class="flex h-[42px] items-center gap-2 text-sm font-semibold"><input id="cut" type="checkbox" class="h-5 w-5"> Cutting border</label>
          <label class="flex h-[42px] items-center gap-2 text-sm font-semibold"><input id="marks" type="checkbox" checked class="h-5 w-5"> Crop marks</label>
          <button id="print" type="button" class="${BTN}">Print sheet</button><button id="sdl" type="button" class="${BTN2}">Download sheet</button></div>
        <p id="count" class="mt-2 text-sm text-slate-500"></p><div class="mt-3 overflow-hidden rounded-2xl bg-white shadow"><canvas id="sheet" class="mx-auto block max-h-[30rem] max-w-full"></canvas></div></div>`;

    const cv = q('#cv'), ctx = cv.getContext('2d', { willReadFrequently: true });

    /** Where the photo sits in the frame. Shared by the real render and the "before" half of the split view. */
    function geom() {
      const { w, h } = st.size, src = st.cut || st.img, sw = src.naturalWidth || src.width, sh = src.naturalHeight || src.height;
      const sc = Math.max(w / sw, h / sh) * st.zoom, dw = sw * sc, dh = sh * sc, mx = (dw - w) / 2, my = (dh - h) / 2;
      return { w, h, dw, dh, mx, my, dx: (w - dw) / 2 + st.px * mx, dy: (h - dh) / 2 + st.py * my };
    }
    function computeCut() {
      if (!st.img || !st.remove) { st.cut = null; return; }
      const c = toCanvas(st.img, 1200), cx = c.getContext('2d', { willReadFrequently: true }), d = cx.getImageData(0, 0, c.width, c.height);
      removeBg(d, c.width, c.height, sampleCorners(d.data, c.width, c.height), st.tol, st.soft);
      cx.putImageData(d, 0, 0); st.cut = c;
    }
    function render() {
      const { w, h } = st.size;
      cv.width = w; cv.height = h;
      ctx.fillStyle = st.bg; ctx.fillRect(0, 0, w, h);
      if (!st.img) {
        ctx.fillStyle = 'rgba(0,0,0,.35)'; ctx.font = `${Math.round(w / 16)}px sans-serif`; ctx.textAlign = 'center'; ctx.fillText('Upload a photo', w / 2, h / 2);
        drawSheet(); drawCompare(); return;
      }
      const g = geom(), src = st.cut || st.img;
      const tmp = Object.assign(document.createElement('canvas'), { width: w, height: h }), tc = tmp.getContext('2d', { willReadFrequently: true });
      tc.imageSmoothingQuality = 'high'; tc.drawImage(src, g.dx, g.dy, g.dw, g.dh);
      if (st.bright || st.contrast) { // adjust the subject only, never the studio background
        const id = tc.getImageData(0, 0, w, h), p = id.data, b = 1 + st.bright / 100, c = 1 + st.contrast / 50;
        for (let i = 0; i < p.length; i += 4) for (let k = 0; k < 3; k++) p[i + k] = clamp(((p[i + k] * b) - 128) * c + 128, 0, 255);
        tc.putImageData(id, 0, 0);
      }
      ctx.drawImage(tmp, 0, 0);
      drawSheet(); drawCompare();
    }
    /** Before/After overlay. It is a separate canvas, so downloads and the print sheet never contain the divider. */
    function drawCompare() {
      const o = q('#cv2');
      o.classList.toggle('hidden', !st.compare || !st.img);
      if (!st.compare || !st.img) return;
      const { w, h } = st.size, c2 = o.getContext('2d'), x = Math.round(w * st.split / 100), g = geom();
      o.width = w; o.height = h;
      c2.drawImage(cv, 0, 0);
      c2.save(); c2.beginPath(); c2.rect(0, 0, x, h); c2.clip(); c2.imageSmoothingQuality = 'high'; c2.drawImage(st.img, g.dx, g.dy, g.dw, g.dh); c2.restore();
      c2.fillStyle = '#fff'; c2.fillRect(x - 1.5, 0, 3, h);
      c2.beginPath(); c2.arc(x, h / 2, w / 28, 0, Math.PI * 2); c2.fillStyle = '#fff'; c2.fill();
      const label = (t, lx) => { c2.font = `bold ${Math.round(w / 26)}px sans-serif`; const tw = c2.measureText(t).width + w / 20; c2.fillStyle = 'rgba(0,0,0,.6)'; c2.fillRect(lx, w / 40, tw, w / 14); c2.fillStyle = '#fff'; c2.textAlign = 'left'; c2.fillText(t, lx + w / 40, w / 40 + w / 18); };
      label('BEFORE', 8); label('AFTER', w - c2.measureText('AFTER').width - w / 20 - 8);
    }
    const drawSheetNow = () => {
      const sheet = q('#sheet'), L = sheetLayout(q('#paper').value, st.size.w, st.size.h), sx = sheet.getContext('2d');
      sheet.width = L.W; sheet.height = L.H; sx.fillStyle = '#fff'; sx.fillRect(0, 0, L.W, L.H);
      sx.strokeStyle = '#333'; sx.lineWidth = 2;
      for (let r = 0; r < L.rows; r++) for (let c = 0; c < L.cols; c++) {
        const x = L.x0 + c * (L.pw + L.gap), y = L.y0 + r * (L.ph + L.gap), x2 = x + L.pw, y2 = y + L.ph;
        sx.drawImage(cv, x, y, L.pw, L.ph);
        if (q('#cut').checked) { sx.strokeStyle = '#8a8a8a'; sx.strokeRect(x - 1, y - 1, L.pw + 2, L.ph + 2); sx.strokeStyle = '#333'; }
        if (q('#marks').checked) { // short L-shaped marks just outside each corner, inside the 12 px gap
          sx.beginPath();
          [[x, y, -1, -1], [x2, y, 1, -1], [x, y2, -1, 1], [x2, y2, 1, 1]].forEach(([cx, cy, sxn, syn]) => {
            sx.moveTo(cx + sxn * 3, cy); sx.lineTo(cx + sxn * 11, cy); sx.moveTo(cx, cy + syn * 3); sx.lineTo(cx, cy + syn * 11);
          });
          sx.stroke();
        }
      }
      q('#count').textContent = L.count ? `${L.count} photos fit on this sheet (${L.cols} × ${L.rows}).` : 'This photo size does not fit on the chosen paper.';
    };
    const drawSheet = debounce(drawSheetNow, 80);
    const recompute = debounce(() => { computeCut(); render(); }, 150);
    const syncPan = () => { [['panx', st.px], ['pany', st.py]].forEach(([id, v]) => { q('#' + id).value = Math.round(v * 100); q('#' + id + '-v').textContent = Math.round(v * 100); }); };

    onFile(q('#file'), (img, f) => { st.img = img; st.px = st.py = 0; syncPan(); q('#drop-text').textContent = `${f.name}: drag to reposition, or upload another`; computeCut(); render(); });
    q('#size').addEventListener('change', (e) => { st.size = SIZES[e.target.value]; st.px = st.py = 0; syncPan(); render(); });
    bindRange('zoom', (v) => { st.zoom = v / 100; render(); });
    bindRange('panx', (v) => { st.px = v / 100; render(); });
    bindRange('pany', (v) => { st.py = v / 100; render(); });
    bindRange('tol', (v) => { st.tol = v; recompute(); });
    bindRange('soft', (v) => { st.soft = v; recompute(); });
    bindRange('bright', (v) => { st.bright = v; render(); });
    bindRange('contrast', (v) => { st.contrast = v; render(); });
    bindRange('cmp-pos', (v) => { st.split = v; drawCompare(); });
    q('#sw').addEventListener('click', (e) => { const b = e.target.closest('[data-c]'); if (b) { st.bg = b.dataset.c; render(); } });
    q('#custom').addEventListener('input', (e) => { st.bg = e.target.value; render(); });
    q('#remove').addEventListener('change', (e) => { st.remove = e.target.checked; q('#tolbox').classList.toggle('hidden', !st.remove); computeCut(); render(); });
    q('#guide-on').addEventListener('change', (e) => q('#guide').classList.toggle('hidden', !e.target.checked));
    q('#cmp').addEventListener('change', (e) => { st.compare = e.target.checked; q('#cmpbox').classList.toggle('hidden', !st.compare); drawCompare(); });
    q('#paper').addEventListener('change', drawSheetNow); q('#cut').addEventListener('change', drawSheetNow); q('#marks').addEventListener('change', drawSheetNow);

    // Drag to reposition (mouse, touch, pen) + wheel zoom
    let drag = null;
    cv.addEventListener('pointerdown', (e) => { if (!st.img) return; drag = { x: e.clientX, y: e.clientY, px: st.px, py: st.py }; cv.setPointerCapture(e.pointerId); cv.style.cursor = 'grabbing'; });
    cv.addEventListener('pointermove', (e) => {
      if (!drag) return;
      const g = geom(), k = cv.width / cv.getBoundingClientRect().width;
      if (g.mx > 0) st.px = clamp(drag.px + (e.clientX - drag.x) * k / g.mx, -1, 1);
      if (g.my > 0) st.py = clamp(drag.py + (e.clientY - drag.y) * k / g.my, -1, 1);
      syncPan(); render();
    });
    const end = () => { drag = null; cv.style.cursor = 'grab'; };
    cv.addEventListener('pointerup', end); cv.addEventListener('pointercancel', end);
    cv.addEventListener('wheel', (e) => {
      if (!st.img) return;
      e.preventDefault(); st.zoom = clamp(st.zoom * (e.deltaY < 0 ? 1.05 : 0.95), 1, 4);
      q('#zoom').value = Math.round(st.zoom * 100); q('#zoom-v').textContent = Math.round(st.zoom * 100); render();
    }, { passive: false });

    q('#dl').addEventListener('click', async () => {
      if (!st.img) return toast('Upload a photo first.', true);
      const type = q('#fmt').value;
      saveBlob(await canvasBlob(cv, type, 0.95), `passport-photo-${q('#size').value}.${type === 'image/png' ? 'png' : 'jpg'}`);
    });
    q('#sdl').addEventListener('click', async () => {
      if (!st.img) return toast('Upload a photo first.', true);
      drawSheetNow(); saveBlob(await canvasBlob(q('#sheet'), 'image/png'), `passport-sheet-${q('#paper').value}.png`);
    });
    // Direct print: show only the sheet image on paper, at its true physical size.
    q('#print').addEventListener('click', () => {
      if (!st.img) return toast('Upload a photo first.', true);
      drawSheetNow();
      const sheet = q('#sheet'), wmm = (sheet.width / 300 * 25.4).toFixed(2) + 'mm', hmm = (sheet.height / 300 * 25.4).toFixed(2) + 'mm';
      const old = document.getElementById('print-area'); if (old) old.remove();
      const area = Object.assign(document.createElement('div'), { id: 'print-area' }), img = new Image();
      let style = document.getElementById('print-style');
      if (!style) { style = Object.assign(document.createElement('style'), { id: 'print-style' }); document.head.append(style); }
      style.textContent = `@page{size:${wmm} ${hmm};margin:0}@media screen{#print-area{display:none}}@media print{body>*:not(#print-area){display:none!important}html,body{margin:0;background:#fff}#print-area{display:block}#print-area img{display:block;width:${wmm};height:${hmm}}}`;
      img.onload = () => { area.append(img); document.body.append(area); window.addEventListener('afterprint', () => area.remove(), { once: true }); window.print(); };
      img.src = sheet.toDataURL('image/png');
    });
    render();
  };

  // ================================================================== 4. mount
  const engine = root.dataset.engine;
  if (TOOLS[engine]) TOOLS[engine]();
  else root.textContent = 'This tool is not available.';
})();
