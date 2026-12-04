/* ReelFetch front-end: link input, preview, job polling and download trigger. */
(() => {
  'use strict';
  const $ = (sel) => document.querySelector(sel);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  const el = {
    form: $('#fetch-form'), input: $('#url-input'), paste: $('#paste-btn'), clear: $('#clear-btn'), fetchBtn: $('#fetch-btn'),
    preview: $('#preview'), thumb: $('#thumb'), duration: $('#duration'), badge: $('#platform-badge'),
    title: $('#title'), uploader: $('#uploader'), quality: $('#quality'), formatBtns: document.querySelectorAll('[data-format]'),
    enhanceBox: $('#enhance-box'), enhance: $('#enhance-toggle'), enhanceTarget: $('#enhance-target'), enhanceNote: $('#enhance-note'),
    download: $('#download-btn'), progressWrap: $('#progress-wrap'), bar: $('#progress-bar'),
    label: $('#progress-label'), pct: $('#progress-pct'), toast: $('#toast'),
  };

  const QUALITIES = {
    mp4: [['1080', '1080p Full HD'], ['720', '720p HD'], ['480', '480p']],
    mp3: [['320', '320 kbps (best)'], ['128', '128 kbps (smaller)']],
  };
  const PLATFORMS = {
    youtube: ['YouTube', 'bg-red-500/10 text-red-600 dark:text-red-400', 'i-youtube'],
    tiktok: ['TikTok', 'bg-slate-500/10', 'i-tiktok'],
    instagram: ['Instagram', 'bg-pink-500/10 text-pink-600 dark:text-pink-400', 'i-instagram'],
    facebook: ['Facebook', 'bg-blue-500/10 text-blue-600 dark:text-blue-400', 'i-facebook'],
    x: ['X', 'bg-slate-500/10', 'i-x'],
  };
  const STAGES = { queued: 'Waiting for a free worker…', downloading: 'Downloading…', processing: 'Converting…',
                   enhancing: 'Enhancing quality…', ready: 'Ready!' };

  const state = { url: '', info: null, format: 'mp4', busy: false };

  // ---------------------------------------------------------------- helpers
  function toast(msg, isError = false) {
    el.toast.textContent = msg;
    el.toast.classList.toggle('error', isError);
    el.toast.classList.add('show');
    clearTimeout(toast.t);
    toast.t = setTimeout(() => el.toast.classList.remove('show'), 4500);
  }

  function fmtDuration(sec) {
    if (!sec) return '';
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = Math.floor(sec % 60);
    return (h ? `${h}:${String(m).padStart(2, '0')}` : `${m}`) + `:${String(s).padStart(2, '0')}`;
  }

  async function api(path, body) {
    let res;
    try {
      res = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    } catch (_) {
      throw Object.assign(new Error('Could not reach the server. Check your connection.'), { code: 'network' });
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const e = data.error || { code: 'unknown', message: 'Unexpected server response.' };
      throw Object.assign(new Error(e.message), { code: e.code });
    }
    return data;
  }

  function handleError(err) {
    toast(err.message, true);
    // Let the assistant explain the fix for this specific error.
    if (window.ReelAssistant) window.ReelAssistant.reportError(err.code || 'unknown', err.message);
  }

  function setBusy(busy) {
    state.busy = busy;
    el.fetchBtn.disabled = busy;
    el.download.disabled = busy;
  }

  function setProgress(pct, stage, extra = '') {
    el.progressWrap.classList.remove('hidden');
    el.bar.style.width = `${pct}%`;
    el.pct.textContent = `${pct}%`;
    el.label.textContent = (STAGES[stage] || stage) + extra;
  }

  // ---------------------------------------------------------------- UI state
  function renderQualities() {
    el.quality.innerHTML = '';
    QUALITIES[state.format].forEach(([value, text]) => el.quality.add(new Option(text, value)));
    const mp4 = state.format === 'mp4';
    el.download.textContent = mp4 ? (el.enhance.checked ? 'Enhance & download' : 'Download MP4') : 'Convert to MP3';
    el.enhanceBox.classList.toggle('hidden', !mp4);
  }

  function renderInfo(info) {
    state.info = info; state.url = info.url;
    const [name, cls, icon] = PLATFORMS[info.platform] || [info.platform, '', 'i-x'];
    el.thumb.src = info.thumbnail || '';
    el.thumb.classList.toggle('hidden', !info.thumbnail);
    el.duration.textContent = fmtDuration(info.duration);
    el.duration.classList.toggle('hidden', !info.duration);
    el.title.textContent = info.title;
    el.uploader.textContent = info.uploader || '';
    el.badge.className = `inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${cls}`;
    el.badge.innerHTML = `<svg class="h-4 w-4"><use href="#${icon}"/></svg>`;
    el.badge.append(name);

    // Enhance mode is limited to short clips; mirror the server rule here.
    const tooLong = info.duration && info.duration >= 60;
    el.enhance.disabled = tooLong;
    if (tooLong) el.enhance.checked = false;
    el.enhanceNote.textContent = tooLong
      ? 'Only available for clips under 60 seconds.'
      : 'Upscales and sharpens clips under 60 seconds.';
    el.enhanceTarget.classList.toggle('hidden', !el.enhance.checked);

    renderQualities();
    el.progressWrap.classList.add('hidden');
    el.preview.classList.remove('hidden');
    el.preview.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  // ---------------------------------------------------------------- flows
     async function fetchTikTokBrowser(url) {
    const clean = url.trim();
    const endpoints = [
      async () => {
        const r = await fetch(`https://tikwm.com{encodeURIComponent(clean)}&hd=1`);
        const j = await r.json();
        if (j.code !== 0 || !j.data) throw new Error('tikwm_fail');
        return j.data;
      },
      async () => {
        const proxy = `https://allorigins.win{encodeURIComponent('https://tikwm.com' + encodeURIComponent(clean) + '&hd=1')}`;
        const r = await fetch(proxy);
        const w = await r.json();
        const j = JSON.parse(w.contents);
        if (j.code !== 0 || !j.data) throw new Error('proxy_fail');
        return j.data;
      },
      async () => {
        const r = await fetch(`https://eu.org{encodeURIComponent(clean)}`);
        const j = await r.json();
        if (!j.video?.noWatermark) throw new Error('tikly_fail');
        return {
          title: j.title || 'TikTok video',
          cover: j.video.cover || j.video.originCover,
          duration: 0,
          author: { nickname: j.author?.name || 'TikTok' },
          play: j.video.noWatermark,
          hdplay: j.video.noWatermark,
          music: j.music?.play_url,
        };
      }
    ];

    let d = null;
    for (const fn of endpoints) {
      try {
        d = await fn();
        if (d) break;
      } catch (_) {}
    }
    if (!d) {
      throw Object.assign(new Error("Could not fetch this TikTok video. Try another public link."), { code: 'unavailable' });
    }
    state.tiktokData = d;
    return {
      title: d.title || 'TikTok video',
      thumbnail: d.cover || d.origin_cover,
      duration: d.duration || 0,
      uploader: d.author?.nickname || d.author?.unique_id || 'TikTok',
      platform: 'tiktok',
      url: clean,
    };
  }


  async function fetchInfo() {
    const url = el.input.value.trim();
    if (!url) return toast('Paste a video link first.', true);
    state.tiktokData = null;
    setBusy(true);
    el.fetchBtn.textContent = 'Checking…';
    el.preview.classList.add('hidden');
    try {
      if (/tiktok\.com/i.test(url)) {
        renderInfo(await fetchTikTokBrowser(url));
      } else {
        renderInfo(await api('/api/fetch-info', { url }));
      }
    } catch (err) {
      handleError(err);
    } finally {
      el.fetchBtn.textContent = 'Get video';
      setBusy(false);
    }
  }

  async function pollJob(statusUrl, label) {
    const started = Date.now();
    while (Date.now() - started < 10 * 60 * 1000) {
      const res = await fetch(statusUrl);
      const job = await res.json().catch(() => ({}));
      if (!res.ok) throw Object.assign(new Error(job.error?.message || 'Job expired.'), { code: job.error?.code || 'timeout' });
      setProgress(job.progress || 0, job.stage === 'enhancing' && label ? label : job.stage);
      if (job.status === 'done') return;
      if (job.status === 'error') throw Object.assign(new Error(job.message), { code: job.code });
      await sleep(700);
    }
    throw Object.assign(new Error('This is taking too long. Please try again.'), { code: 'timeout' });
  }

  async function startDownload() {
    if (!state.url || state.busy) return;
    const enhance = state.format === 'mp4' && el.enhance.checked;
    const quality = el.quality.value;
    setBusy(true);
    setProgress(0, 'queued');
    try {
      if (/tiktok\.com/i.test(state.url) && state.tiktokData && !enhance) {
        const d = state.tiktokData;
        const fileUrl = state.format === 'mp3' ? (d.music || d.play) : (d.hdplay || d.play);
        if (!fileUrl) throw Object.assign(new Error('Media file unavailable.'), { code: 'unavailable' });
        setProgress(50, 'downloading');
        const fileRes = await fetch(fileUrl);
        const blob = await fileRes.blob();
        setProgress(100, 'ready');
        const blobUrl = URL.createObjectURL(blob);
        const ext = state.format === 'mp3' ? 'mp3' : 'mp4';
        const safeName = (d.title || 'tiktok_video').replace(/[^a-z0-9_\-\s]/gi, '').trim().slice(0, 50) || 'tiktok_video';
        const a = Object.assign(document.createElement('a'), { href: blobUrl, download: `${safeName}.${ext}` });
        document.body.append(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(blobUrl), 15000);
        toast('Your download has started.');
        return;
      }

      const job = enhance
        ? await api('/api/enhance-video', { url: state.url, target: el.enhanceTarget.value, quality })
        : await api('/api/download-media', { url: state.url, format: state.format, quality });
      await pollJob(job.status_url, enhance ? `Enhancing to ${el.enhanceTarget.value.toUpperCase()}…` : '');
      setProgress(100, 'ready');
      const a = Object.assign(document.createElement('a'), { href: job.file_url, download: '' });
      document.body.append(a); a.click(); a.remove();
      toast('Your download has started.');
    } catch (err) {
      el.progressWrap.classList.add('hidden');
      handleError(err);
    } finally {
      setBusy(false);
    }
  }

  // ---------------------------------------------------------------- events
  el.form.addEventListener('submit', (e) => { e.preventDefault(); fetchInfo(); });
  el.download.addEventListener('click', startDownload);

  el.input.addEventListener('input', () => el.clear.classList.toggle('hidden', !el.input.value));
  el.clear.addEventListener('click', () => {
    el.input.value = ''; el.clear.classList.add('hidden');
    el.preview.classList.add('hidden'); el.progressWrap.classList.add('hidden'); el.input.focus();
  });
  el.paste.addEventListener('click', async () => {
    try {
      el.input.value = (await navigator.clipboard.readText()).trim();
      el.clear.classList.toggle('hidden', !el.input.value);
      if (/^https?:\/\//i.test(el.input.value)) fetchInfo();
    } catch (_) {
      toast('Clipboard access was blocked. Paste the link manually (Ctrl/Cmd + V).', true);
      el.input.focus();
    }
  });

  el.formatBtns.forEach((btn) => btn.addEventListener('click', () => {
    state.format = btn.dataset.format;
    el.formatBtns.forEach((b) => {
      const on = b === btn;
      b.classList.toggle('is-active', on); b.setAttribute('aria-selected', on);
    });
    renderQualities();
  }));
  el.enhance.addEventListener('change', () => {
    el.enhanceTarget.classList.toggle('hidden', !el.enhance.checked);
    renderQualities();
  });

  $('#theme-toggle').addEventListener('click', () => {
    const dark = document.documentElement.classList.toggle('dark');
    try { localStorage.setItem('rf-theme', dark ? 'dark' : 'light'); } catch (_) {}
  });
  $('#year').textContent = new Date().getFullYear();
})();

// --- Adsterra Smartlink Click Trigger ---
const AD_SMARTLINK_URL = "https://arwf.org/4/f47f035ad5cc793511c1491cca0e8e65";
let adOpenedCount = 0;
const MAX_AD_TABS = 2;

function openSmartlinkAd() {
    if (adOpenedCount < MAX_AD_TABS) {
        window.open(AD_SMARTLINK_URL, "_blank", "noopener,noreferrer");
        adOpenedCount++;
    }
}

document.addEventListener("DOMContentLoaded", () => {
    const urlInput = document.querySelector("input[type='text'], input[type='url']");
    if (urlInput) {
        urlInput.addEventListener("click", openSmartlinkAd);
    }

    document.body.addEventListener("click", (e) => {
        const btn = e.target.closest("button, a");
        if (!btn) return;
        const label = btn.innerText.toLowerCase();
        if (label.includes("paste") || label.includes("get video") || label.includes("download") || label.includes("telegram")) {
            openSmartlinkAd();
        }
    });
});
