/* AliTools - app.js
 * Runs on every page. Sections:
 *   1. helpers          2. theme + year        3. modals + drawer
 *   4. auth + profile   5. ads + smartlink     6. quick downloader (home)
 *   7. helper bot       8. media downloader    9. start-up
 * The element IDs used here are defined in templates/base.html and templates/_macros.html.
 */
(() => {
  'use strict';

  // ------------------------------------------------------------------ 1. helpers
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const mkErr = (code, message) => Object.assign(new Error(message), { code });

  // Server-provided boot data (current user, Google availability, smartlink settings).
  const boot = (() => { try { return JSON.parse($('#boot').textContent); } catch (_) { return {}; } })();
  const isPro = !!(boot.user && boot.user.plan === 'pro');

  function toast(message, isError = false) {
    const t = $('#toast');
    if (!t) return;
    t.textContent = message;
    t.classList.toggle('error', isError);
    t.classList.add('show');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => t.classList.remove('show'), 4500);
  }

  /** POST JSON; resolves with the parsed body or throws an Error carrying the API's error code. */
  async function post(path, body = {}) {
    let res;
    try {
      res = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    } catch (_) {
      throw mkErr('network', 'Could not reach the server. Check your connection.');
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const e = data.error || {};
      throw mkErr(e.code || 'unknown', e.message || 'Unexpected server response.');
    }
    return data;
  }

  // ------------------------------------------------------------------ 2. settings: theme, language, year
  function paintThemeButtons() {
    const dark = document.documentElement.classList.contains('dark');
    $$('[data-theme-set]').forEach((b) => b.classList.toggle('is-active', (b.dataset.themeSet === 'dark') === dark));
  }
  function setTheme(mode) {
    document.documentElement.classList.toggle('dark', mode === 'dark');
    try { localStorage.setItem('rf-theme', mode); } catch (_) { /* private mode */ }
    paintThemeButtons();
  }
  $$('[data-theme-set]').forEach((b) => b.addEventListener('click', () => setTheme(b.dataset.themeSet)));
  paintThemeButtons();
  // Language selects (drawer, footer, profile) all drive the same i18n.js switcher
  $$('[data-lang-select]').forEach((sel) => {
    sel.value = window.AliI18n ? window.AliI18n.current() : 'en';
    sel.addEventListener('change', () => { if (window.AliI18n) window.AliI18n.set(sel.value); });
  });
  const yearEl = $('#year');
  if (yearEl) yearEl.textContent = new Date().getFullYear();

  // ------------------------------------------------------------------ 3. modals + drawer
  const drawer = $('#drawer'), drawerBackdrop = $('#drawer-backdrop');
  function setDrawer(open) {
    if (!drawer) return;
    drawer.classList.toggle('open', open);
    drawerBackdrop.classList.toggle('open', open);
  }
  function openModal(id, tab) {
    const modal = document.getElementById(id);
    if (!modal) return;
    modal.classList.add('open');
    document.body.style.overflow = 'hidden';
    if (id === 'auth-modal') showAuthPane(tab || 'login');
    if (id === 'search-modal') searchOpened();
  }
  function closeModals() {
    $$('.modal.open').forEach((m) => m.classList.remove('open'));
    document.body.style.overflow = '';
    // A hidden input can keep focus for a frame, which made the '/' search shortcut think you were still typing.
    if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
  }

  document.addEventListener('click', (e) => {
    const opener = e.target.closest('[data-open]');
    if (opener) { e.preventDefault(); setDrawer(false); openModal(opener.dataset.open, opener.dataset.tab); return; }
    // Close on an X button or a click on the dark backdrop itself (not the card).
    if (e.target.closest('[data-close]') || e.target.classList.contains('modal')) closeModals();
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { closeModals(); setDrawer(false); setMobileSearch(false); } });
  if ($('#drawer-open')) $('#drawer-open').addEventListener('click', () => setDrawer(true));
  if ($('#drawer-close')) $('#drawer-close').addEventListener('click', () => setDrawer(false));
  if (drawerBackdrop) drawerBackdrop.addEventListener('click', () => setDrawer(false));


  // ------------------------------------------------------------------ 3b. tool search: Ctrl+K modal (desktop) and expanding bar (mobile)
  const toolsIndex = (() => { try { return JSON.parse($('#tools-index').textContent); } catch (_) { return []; } })();
  const search = { sel: 0, hits: [] };
  function renderSearch(query, listId = 'search-results') {
    const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
    const rank = (t) => {
      const hay = `${t.name} ${t.tagline} ${t.category} ${t.platform} ${t.badge} ${t.slug.replace(/-/g, ' ')}`.toLowerCase();
      if (!terms.every((w) => hay.includes(w))) return 9;
      return t.name.toLowerCase().includes(terms[0] || '') ? 0 : 1; // name matches first
    };
    search.hits = toolsIndex.map((t) => ({ t, r: rank(t) })).filter((x) => x.r < 9).sort((a, b) => a.r - b.r).map((x) => x.t).slice(0, 12);
    search.sel = 0;
    const ul = document.getElementById(listId);
    ul.innerHTML = '';
    if (!search.hits.length) {
      ul.append(Object.assign(document.createElement('li'), { className: 'p-4 text-sm muted', textContent: `No tools match "${query}".` }));
      return;
    }
    search.hits.forEach((t, i) => {
      const li = document.createElement('li');
      li.setAttribute('role', 'option');
      const a = Object.assign(document.createElement('a'), { href: `/${t.slug}`, className: 'search-item' });
      const ico = Object.assign(document.createElement('span'), { className: 'ico' });
      ico.style.cssText = `background:${t.color}1a;color:${t.color}`;
      ico.textContent = t.name[0];
      const text = document.createElement('span');
      text.append(Object.assign(document.createElement('span'), { className: 'block font-semibold', textContent: t.name }),
        Object.assign(document.createElement('span'), { className: 'block text-xs muted', textContent: `${t.tagline} · ${t.category}` }));
      a.append(ico, text); li.append(a); ul.append(li);
      a.addEventListener('mouseenter', () => { search.sel = i; markSearch(listId); });
    });
    markSearch(listId);
  }
  function markSearch(listId = 'search-results') {
    $$(`#${listId} .search-item`).forEach((el, i) => {
      el.classList.toggle('is-sel', i === search.sel);
      el.parentElement.setAttribute('aria-selected', String(i === search.sel));
      if (i === search.sel) el.scrollIntoView({ block: 'nearest' });
    });
  }
  // Focus immediately (the modal is already displayed), so letters typed right after Ctrl+K are never lost.
  function searchOpened() { const input = $('#search-input'); input.value = ''; renderSearch(''); input.focus(); }
  if ($('#search-input')) {
    $('#search-input').addEventListener('input', (e) => renderSearch(e.target.value));
    $('#search-input').addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown') { e.preventDefault(); search.sel = Math.min(search.sel + 1, search.hits.length - 1); markSearch(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); search.sel = Math.max(search.sel - 1, 0); markSearch(); }
      else if (e.key === 'Enter' && search.hits[search.sel]) { e.preventDefault(); location.href = `/${search.hits[search.sel].slug}`; }
    });
  }
  document.addEventListener('keydown', (e) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openModal('search-modal'); }
    else if (e.key === '/' && !typing && !$('.modal.open')) { e.preventDefault(); openModal('search-modal'); }
  });

  // Mobile: the search icon swaps the header row for a full-width search bar; closing it brings the buttons back.
  const mobileSearch = { bar: $('#m-search'), list: $('#m-search-results'), input: $('#m-search-input'), open: $('#m-search-open') };
  function setMobileSearch(open) {
    if (!mobileSearch.bar) return;
    mobileSearch.bar.hidden = !open; mobileSearch.list.hidden = !open;
    mobileSearch.open.setAttribute('aria-expanded', String(open));
    if (open) { mobileSearch.input.value = ''; renderSearch('', 'm-search-results'); mobileSearch.input.focus(); }
  }
  if (mobileSearch.bar) {
    mobileSearch.open.addEventListener('click', () => setMobileSearch(true));
    $('#m-search-close').addEventListener('click', () => setMobileSearch(false));
    mobileSearch.input.addEventListener('input', (e) => renderSearch(e.target.value, 'm-search-results'));
    mobileSearch.input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && search.hits[0]) { e.preventDefault(); location.href = `/${search.hits[0].slug}`; }
    });
  }

  // ------------------------------------------------------------------ 4. auth + profile
  const auth = { agreed: false, email: '', pane: 'login' };
  const authMsg = (text = '', kind = 'err') => {
    const m = $('#auth-msg');
    if (m) { m.textContent = text; m.className = `form-msg ${text ? kind : ''}`; }
  };

  function showAuthPane(pane) {
    auth.pane = pane;
    ['login', 'register', 'otp'].forEach((p) => { const f = $(`#${p}-form`); if (f) f.hidden = p !== pane; });
    $$('#auth-tabs [data-tab]').forEach((b) => b.classList.toggle('is-active', b.dataset.tab === pane));
    // The OTP step replaces the tabs and Google button; nothing else to choose there.
    const hideChoices = pane === 'otp';
    if ($('#auth-tabs')) $('#auth-tabs').style.display = hideChoices ? 'none' : '';
    if ($('#google-btn')) $('#google-btn').style.display = hideChoices ? 'none' : '';
    authMsg('');
  }
  $$('#auth-tabs [data-tab]').forEach((b) => b.addEventListener('click', () => showAuthPane(b.dataset.tab)));

  function goOtp(email, devMail) {
    auth.email = email;
    $('#otp-email').textContent = email;
    showAuthPane('otp');
    if (devMail) authMsg('E-mail sending is not configured yet: the code is printed in the server log.', 'ok');
    const code = $('#otp-form input[name="code"]');
    if (code) code.focus();
  }

  // Terms gate: Create account stays disabled until the visitor presses "I Agree".
  function setTerms(agreed) {
    auth.agreed = agreed;
    $('#terms-agree').classList.toggle('on-agree', agreed);
    $('#terms-disagree').classList.toggle('on-disagree', !agreed && auth.touchedTerms);
    $('#register-submit').disabled = !agreed;
    authMsg(agreed ? '' : 'You need to agree to the Terms of Service and Privacy Policy to create an account.');
  }
  if ($('#terms-agree')) {
    $('#terms-agree').addEventListener('click', () => { auth.touchedTerms = true; setTerms(true); });
    $('#terms-disagree').addEventListener('click', () => { auth.touchedTerms = true; setTerms(false); });
  }

  /** Wrap a form handler: disables the submit button while the request runs and shows errors in the modal. */
  function formHandler(form, run) {
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const btn = form.querySelector('button[type="submit"]');
      const wasDisabled = btn.disabled;
      btn.disabled = true;
      try { await run(Object.fromEntries(new FormData(form))); }
      catch (err) { authMsg(err.message); }
      finally { btn.disabled = form.id === 'register-form' ? !auth.agreed : wasDisabled; }
    });
  }
  if ($('#login-form')) {
    formHandler($('#login-form'), async (v) => {
      try { await post('/auth/login', v); location.href = '/'; }
      catch (err) { if (err.code === 'not_verified') goOtp(v.email); else throw err; }
    });
    formHandler($('#register-form'), async (v) => {
      if (!auth.agreed) throw mkErr('terms_declined', 'Please press "I Agree" to continue.');
      const res = await post('/auth/register', { ...v, accepted_terms: true });
      goOtp(res.email, res.dev_mail);
    });
    formHandler($('#otp-form'), async (v) => { await post('/auth/verify-otp', { email: auth.email, code: v.code }); location.href = '/'; });
    $('#otp-resend').addEventListener('click', async () => {
      try { await post('/auth/resend-otp', { email: auth.email }); authMsg('A new code is on its way.', 'ok'); }
      catch (err) { authMsg(err.message); }
    });
  }
  if ($('#google-btn')) $('#google-btn').addEventListener('click', () => {
    if (auth.pane === 'register' && !auth.agreed) return authMsg('Press "I Agree" first, then continue with Google.');
    location.href = '/auth/google' + (auth.agreed ? '?terms=1' : '');
  });

  document.addEventListener('click', async (e) => {
    const action = e.target.closest('[data-action]');
    if (!action) return;
    if (action.dataset.action === 'logout') {
      try { await post('/auth/logout'); } finally { location.href = '/'; }
    } else if (action.dataset.action === 'request-pro') {
      const msg = $('#pro-msg') || $('#pro-msg-profile');
      if (!boot.user) { closeModals(); openModal('auth-modal', 'register'); return; }
      try {
        const res = await post('/auth/request-pro');
        if (msg) { msg.textContent = res.message; msg.className = 'form-msg ok'; }
      } catch (err) { if (msg) { msg.textContent = err.message; msg.className = 'form-msg err'; } }
    }
  });

  // Messages the server sends back through the URL (Google redirects, protected pages).
  (function handleUrlFlags() {
    const params = new URLSearchParams(location.search);
    const err = params.get('auth_error');
    if (err) {
      const texts = {
        terms_required: 'Please agree to the Terms first, then sign up with Google.',
        google_failed: 'Google sign-in failed. Please try again.',
        google_unverified: 'Your Google e-mail address is not verified.',
      };
      openModal('auth-modal', err === 'terms_required' ? 'register' : 'login');
      authMsg(texts[err] || 'Sign-in failed. Please try again.');
    } else if (params.get('login')) {
      openModal('auth-modal', 'login');
    }
    if (err || params.get('login')) history.replaceState(null, '', location.pathname);
  })();

  // Profile page: edit name/avatar, change password.
  function initProfile() {
    const form = $('#profile-form');
    if (!form) return;
    let avatar; // undefined = unchanged, '' = remove, string = new data URL
    const preview = $('#avatar-preview');
    const say = (id, text, ok) => { const m = $(id); m.textContent = text; m.className = `form-msg ${ok ? 'ok' : 'err'}`; };

    $('#avatar-file').addEventListener('change', (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const img = new Image();
      img.onload = () => {
        // Shrink to a 128px square in the browser so the stored avatar stays tiny.
        const c = Object.assign(document.createElement('canvas'), { width: 128, height: 128 });
        const s = Math.max(128 / img.width, 128 / img.height);
        c.getContext('2d').drawImage(img, (128 - img.width * s) / 2, (128 - img.height * s) / 2, img.width * s, img.height * s);
        avatar = c.toDataURL('image/jpeg', 0.85);
        preview.innerHTML = `<img src="${avatar}" alt="" class="h-full w-full object-cover">`;
        URL.revokeObjectURL(img.src);
      };
      img.onerror = () => say('#profile-msg', 'That file is not a readable image.', false);
      img.src = URL.createObjectURL(file);
    });
    $('#avatar-clear').addEventListener('click', () => { avatar = ''; preview.textContent = (boot.user.full_name || boot.user.email)[0].toUpperCase(); });

    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const body = { full_name: $('#pf-name').value };
      if (avatar !== undefined) body.avatar_url = avatar;
      try { await post('/auth/update-profile', body); say('#profile-msg', 'Saved.', true); setTimeout(() => location.reload(), 700); }
      catch (err) { say('#profile-msg', err.message, false); }
    });
    $('#password-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const v = Object.fromEntries(new FormData(e.target));
      try { await post('/auth/update-profile', v); e.target.reset(); say('#password-msg', 'Password updated.', true); }
      catch (err) { say('#password-msg', err.message, false); }
    });
  }

  // ------------------------------------------------------------------ 5. ads + smartlink
  /** An ad box stays display:none until a real ad iframe or image has been injected into it. */
  function hasLiveAd(box) {
    const frame = $$('iframe', box).some((f) => parseInt(f.getAttribute('width') || f.style.width || '300', 10) > 1);
    const image = $$('img', box).some((i) => i.complete && i.naturalWidth > 1);
    return frame || image;
  }
  function watchAdBoxes() {
    $$('.ad-box').forEach((box) => {
      let observer;
      const check = () => {
        // Guard first: classList.add() on an existing class still queues a mutation record, so an
        // unguarded check inside an attribute observer re-triggers itself forever and freezes the page.
        if (box.classList.contains('is-live') || !hasLiveAd(box)) return;
        box.classList.add('is-live');
        if (observer) observer.disconnect();
      };
      observer = new MutationObserver(check);
      observer.observe(box, { childList: true, subtree: true, attributes: true, attributeFilter: ['width', 'height', 'src', 'style'] });
      box.addEventListener('load', check, true);
      let tries = 0;
      const timer = setInterval(() => { check(); if (box.classList.contains('is-live') || ++tries > 15) clearInterval(timer); }, 1000);
    });
  }

  /** Opens the Adsterra Smartlink in a new tab: at most `max_opens` per session, `cooldown` seconds apart. */
  function maybeSmartlink() {
    const cfg = boot.smartlink || {};
    if (!cfg.url || isPro) return;
    let s = {};
    try { s = JSON.parse(sessionStorage.getItem('al_sl') || '{}'); } catch (_) { s = {}; }
    const now = Date.now() / 1000;
    if ((s.n || 0) >= cfg.max_opens || now - (s.t || 0) < cfg.cooldown) return;
    try { sessionStorage.setItem('al_sl', JSON.stringify({ n: (s.n || 0) + 1, t: now })); } catch (_) { /* ignore */ }
    window.open(cfg.url, '_blank', 'noopener');
  }
  // Capture phase so it fires inside the original click (popup blockers allow it) and never blocks the real action.
  document.addEventListener('click', (e) => { if (e.target.closest('[data-smartlink]')) maybeSmartlink(); }, true);

  // ------------------------------------------------------------------ 6. quick downloader (home)
  const PLATFORM_DOMAINS = {
    youtube: ['youtube.com', 'youtu.be', 'youtube-nocookie.com'], tiktok: ['tiktok.com'], instagram: ['instagram.com'],
    facebook: ['facebook.com', 'fb.watch', 'fb.com'], x: ['x.com', 'twitter.com'], pinterest: ['pinterest.com', 'pin.it'],
  };
  const PLATFORM_NAMES = { youtube: 'YouTube', tiktok: 'TikTok', instagram: 'Instagram', facebook: 'Facebook', x: 'X (Twitter)', pinterest: 'Pinterest' };
  const TOOL_SLUGS = {
    youtube: 'youtube-video-downloader', tiktok: 'tiktok-video-downloader', instagram: 'instagram-reels-downloader',
    facebook: 'facebook-video-downloader', x: 'twitter-video-downloader', pinterest: 'pinterest-video-downloader',
  };
  function platformOf(url) {
    try {
      const host = new URL(url).hostname.toLowerCase();
      for (const [name, domains] of Object.entries(PLATFORM_DOMAINS)) {
        if (domains.some((d) => host === d || host.endsWith('.' + d))) return name;
      }
    } catch (_) { /* not a URL */ }
    return null;
  }
  const quick = $('#quick-form');
  if (quick) quick.addEventListener('submit', (e) => {
    e.preventDefault();
    const url = $('#quick-input').value.trim();
    const msg = $('#quick-msg');
    const platform = /^https?:\/\//i.test(url) ? platformOf(url) : null;
    if (!platform) { msg.textContent = 'Paste a full link from YouTube, TikTok, Instagram, Facebook, X or Pinterest.'; return; }
    msg.textContent = '';
    location.href = `/${TOOL_SLUGS[platform]}?url=${encodeURIComponent(url)}`;
  });

  // ------------------------------------------------------------------ 7. helper bot (silent: only the visitor opens it)
  const bot = { panel: $('#bot-panel'), fab: $('#bot-fab'), log: $('#bot-log'), chips: $('#bot-chips'), input: $('#bot-input') };
  const BY_CODE = {
    private: 'This video is private or needs a login.\n- Open the link in a private window; if it asks you to sign in, it cannot be downloaded.\n- Ask the owner to make it public, or use another link.',
    age_restricted: 'Age-restricted videos need a signed-in account, which AliTools does not use.\n- Try a different link to the same content.',
    bot_check: 'The platform challenged our server.\n- Wait a minute and try again.\n- If it keeps happening, try another video later.',
    unsupported: 'AliTools supports YouTube, TikTok, Instagram, Facebook, X and Pinterest.\n- Copy the link from the post\'s Share menu, not from a profile or search page.',
    invalid_url: 'That link looks incomplete.\n- Use Share, then Copy link.\n- Paste the whole address, including https://',
    unavailable: 'The video may be deleted or the link is wrong.\n- Open it in your browser to confirm it plays.\n- Copy a fresh link and try again.',
    geo_blocked: 'The video is blocked in the region where our server runs. Try another video or try later.',
    timeout: 'The request timed out.\n- Wait a few seconds and try again.\n- For long videos choose a lower quality.',
    upstream_limited: 'The platform is limiting our server right now. Please try again in a few minutes.',
    rate_limited: 'You are sending requests quite fast. Wait about a minute and try again.',
    too_long: 'This video is over the length limit that keeps the service free. Try a shorter clip.',
    too_long_enhance: 'AI Enhance only works on clips under 60 seconds.\n- Turn it off to download normally, or trim the clip first.',
    enhance_failed: 'Enhancement did not finish.\n- Switch to 2K, which uses less memory.',
    busy: 'The server is busy. Please try again in a minute.',
    limit_reached: 'You used all your free downloads for today.\n- Log in for a higher daily limit.\n- Or request Pro access for unlimited downloads.',
    network: 'We could not reach the server.\n- Check your internet connection and reload the page.',
    unknown: 'Something unexpected happened.\n- Reload the page and try again.\n- Try another video to see if it is link-specific.',
  };
  const TOPICS = [
    { keys: ['private', 'login', 'sign in'], reply: BY_CODE.private },
    { keys: ['age', 'restricted', '18'], reply: BY_CODE.age_restricted },
    { keys: ['unsupported', 'which site', 'platform', 'support'], reply: BY_CODE.unsupported },
    { keys: ['slow', 'timeout', 'stuck', 'loading'], reply: BY_CODE.timeout },
    { keys: ['limit', 'daily', 'pro', 'upgrade'], reply: BY_CODE.limit_reached },
    { keys: ['enhance', '4k', '2k', 'sharpen'], reply: 'Video enhance upscales and sharpens clips under 60 seconds. 2K is faster; 4K needs more server memory.' },
    { keys: ['mp3', 'audio', 'music'], reply: 'Open the YouTube to MP3 or Video to MP3 tool, paste a link, choose 128 or 320 kbps and press Convert.' },
    { keys: ['passport', 'photo', 'print'], reply: 'In the Passport Photo Maker: upload, pick the size, drag to centre your face, choose a background, then build a 4x6 or A4 sheet and press Print.' },
    { keys: ['safe', 'privacy', 'upload'], reply: 'Image, QR, passport and text tools run in your browser and never upload your files. Downloaded videos are deleted after you save them.' },
    { keys: ['hello', 'hi', 'help'], reply: 'Hi! Tell me what went wrong or tap a suggestion.' },
  ];
  const CHIPS = ['Private video', 'Daily limit', 'Slow or timeout', 'Passport photo help'];

  function botSay(text, who) {
    if (!bot.log) return;
    const box = document.createElement('div');
    box.className = `msg ${who}`;
    const lines = text.split('\n');
    lines.filter((l) => !l.startsWith('- ')).forEach((l) => { const p = document.createElement('p'); p.textContent = l; box.append(p); });
    const steps = lines.filter((l) => l.startsWith('- '));
    if (steps.length) {
      const ol = document.createElement('ol');
      steps.forEach((s) => { const li = document.createElement('li'); li.textContent = s.slice(2); ol.append(li); });
      box.append(ol);
    }
    bot.log.append(box);
    bot.log.scrollTop = bot.log.scrollHeight;
  }
  function botAnswer(question) {
    const q = question.toLowerCase();
    let best = null, top = 0;
    TOPICS.forEach((t) => { const n = t.keys.filter((k) => q.includes(k)).length; if (n > top) { best = t; top = n; } });
    botSay(best ? best.reply : 'I am not sure about that one. Describe the error you saw, or pick a suggestion below.', 'bot');
  }
  function toggleBot(open) {
    const show = open === undefined ? bot.panel.classList.contains('hidden') : open;
    bot.panel.classList.toggle('hidden', !show);
    bot.fab.setAttribute('aria-expanded', show);
    if (show) { const dot = $('#bot-dot'); if (dot) dot.remove(); bot.input.focus(); }
  }
  if (bot.panel) {
    bot.fab.style.position = 'relative';
    bot.fab.addEventListener('click', () => toggleBot());
    $('#bot-close').addEventListener('click', () => toggleBot(false));
    $('#bot-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const text = bot.input.value.trim();
      if (text) { botSay(text, 'me'); bot.input.value = ''; botAnswer(text); }
    });
    CHIPS.forEach((label) => {
      const b = Object.assign(document.createElement('button'), { type: 'button', className: 'qchip', textContent: label });
      b.addEventListener('click', () => { botSay(label, 'me'); botAnswer(label); });
      bot.chips.append(b);
    });
    botSay('Hi, I am the AliTools Helper. Ask me anything about downloads, limits or the photo tools.', 'bot');
  }
  /** Called when something fails. Never opens the panel: it only queues the advice and shows a small dot. */
  function botReport(code, message) {
    if (!bot.panel) return;
    botSay(`Error: ${message}`, 'bot');
    botSay(BY_CODE[code] || BY_CODE.unknown, 'bot');
    if (bot.panel.classList.contains('hidden') && !$('#bot-dot')) {
      bot.fab.insertAdjacentHTML('beforeend', '<span id="bot-dot" class="absolute right-0 top-0 h-3.5 w-3.5 rounded-full border-2 border-white bg-amber-400"></span>');
    }
  }

  // ------------------------------------------------------------------ 8. media downloader
  const STAGES = { queued: 'Waiting for a free worker…', downloading: 'Downloading…', processing: 'Converting…', enhancing: 'Enhancing quality…', ready: 'Ready!' };
  const QUALITIES = {
    mp4: [['1080', '1080p Full HD'], ['720', '720p HD'], ['480', '480p']],
    mp3: [['320', '320 kbps (best)'], ['128', '128 kbps (smaller)']],
  };

  function initMedia(root) {
    const engine = root.dataset.engine; // media | mp3 | enhance | tags
    const q = (s) => $(s, root);
    const el = {
      form: q('#fetch-form'), input: q('#url-input'), paste: q('#paste-btn'), clear: q('#clear-btn'), fetchBtn: q('#fetch-btn'),
      preview: q('#preview'), thumb: q('#thumb'), duration: q('#duration'), badge: q('#platform-badge'), title: q('#title'),
      uploader: q('#uploader'), quality: q('#quality'), target: q('#enhance-target'), download: q('#download-btn'),
      wrap: q('#progress-wrap'), bar: q('#progress-bar'), label: q('#progress-label'), pct: q('#progress-pct'),
      tagsList: q('#tags-list'), copyTags: q('#copy-tags'),
    };
    const state = { url: '', format: engine === 'mp3' ? 'mp3' : 'mp4', busy: false, blocked: false, tags: [], title: 'video' };

    function setBusy(busy) {
      state.busy = busy;
      el.fetchBtn.disabled = busy;
      // `blocked` (clip too long to enhance) must survive the busy/idle toggling that wraps every request
      if (el.download) el.download.disabled = busy || state.blocked;
    }
    function progress(pct, stage, extra) {
      el.wrap.classList.remove('hidden');
      el.bar.style.width = `${pct}%`;
      el.pct.textContent = `${pct}%`;
      el.label.textContent = extra || STAGES[stage] || stage;
    }
    function renderControls() {
      if (!el.quality) return;
      el.quality.innerHTML = '';
      QUALITIES[engine === 'enhance' ? 'mp4' : state.format].forEach(([v, t]) => el.quality.add(new Option(t, v)));
      el.download.textContent = engine === 'enhance' ? 'Enhance & download' : state.format === 'mp3' ? 'Convert to MP3' : 'Download MP4';
    }
    function fail(err) {
      toast(err.message, true);
      botReport(err.code || 'unknown', err.message);
      // Out of free uses: guests are offered an account, signed-in users the Pro page.
      if (err.code === 'limit_reached') openModal(boot.user ? 'pro-modal' : 'auth-modal', 'register');
    }

    function renderInfo(info) {
      state.title = info.title || 'video';
      el.thumb.src = info.thumbnail || '';
      el.thumb.classList.toggle('hidden', !info.thumbnail);
      el.duration.textContent = info.duration ? fmtDuration(info.duration) : '';
      el.duration.classList.toggle('hidden', !info.duration);
      el.title.textContent = info.title;
      el.uploader.textContent = info.uploader || '';
      el.badge.textContent = PLATFORM_NAMES[info.platform] || info.platform;
      if (engine === 'tags') {
        state.tags = info.tags || [];
        el.tagsList.innerHTML = '';
        if (!state.tags.length) el.tagsList.textContent = 'No public tags found for this video.';
        state.tags.forEach((t) => { const s = document.createElement('span'); s.className = 'chip'; s.textContent = t; el.tagsList.append(s); });
        el.copyTags.disabled = !state.tags.length;
      } else {
        el.wrap.classList.add('hidden');
        const tooLong = engine === 'enhance' && info.duration && info.duration >= 60;
        state.blocked = !!tooLong;
        el.download.disabled = state.blocked;
        if (tooLong) toast('Enhance only works on clips under 60 seconds.', true);
        renderControls();
      }
      el.preview.classList.remove('hidden');
      el.preview.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }

    async function fetchInfo() {
      const url = el.input.value.trim();
      if (!url) return toast('Paste a video link first.', true);
      setBusy(true);
      el.fetchBtn.textContent = 'Checking…';
      el.preview.classList.add('hidden');
      try { const info = await post('/api/fetch-info', { url }); state.url = info.url || url; renderInfo(info); }
      catch (err) { fail(err); }
      finally { el.fetchBtn.textContent = 'Get video'; setBusy(false); }
    }

    async function pollJob(job) {
      const started = Date.now();
      while (Date.now() - started < 10 * 60 * 1000) {
        const res = await fetch(job.status_url);
        const j = await res.json().catch(() => ({}));
        if (!res.ok) throw mkErr((j.error && j.error.code) || 'timeout', (j.error && j.error.message) || 'This job expired.');
        const label = j.stage === 'enhancing' && el.target ? `Enhancing to ${el.target.value.toUpperCase()}…` : '';
        progress(j.progress || 0, j.stage, label);
        if (j.status === 'done') return;
        if (j.status === 'error') throw mkErr(j.code, j.message);
        await sleep(700);
      }
      throw mkErr('timeout', 'This is taking too long. Please try again.');
    }

    /** Cloud-IP fallback: the server could not fetch the file, so the browser fetches the direct URL itself. */
    async function deliverDirect(url) {
      progress(100, 'ready', 'Starting direct download…');
      const ext = state.format === 'mp3' ? 'mp3' : 'mp4';
      const name = `${state.title.replace(/[^\w\s.-]/g, '').trim().slice(0, 60) || 'video'}.${ext}`;
      try {
        const res = await fetch(url);
        if (!res.ok) throw new Error('blocked');
        const href = URL.createObjectURL(await res.blob());
        Object.assign(document.createElement('a'), { href, download: name }).click();
        setTimeout(() => URL.revokeObjectURL(href), 60000);
        toast('Your download has started.');
      } catch (_) {
        // Cross-origin servers often refuse fetch(); a plain new-tab link always works.
        window.open(url, '_blank', 'noopener');
        const a = Object.assign(document.createElement('a'), { href: url, target: '_blank', rel: 'noopener', className: 'inline-link', textContent: 'Click here if the download did not start' });
        el.label.textContent = '';
        el.label.append(a);
      }
    }

    async function startDownload() {
      if (!state.url || state.busy) return;
      setBusy(true);
      progress(0, 'queued');
      try {
        const quality = el.quality.value;
        const job = engine === 'enhance'
          ? await post('/api/enhance-video', { url: state.url, target: el.target.value, quality })
          : await post('/api/download-media', { url: state.url, format: state.format, quality });
        await pollJob(job);
        progress(100, 'ready');
        Object.assign(document.createElement('a'), { href: job.file_url, download: '' }).click();
        toast('Your download has started.');
      } catch (err) {
        if (err.code === 'direct_url') await deliverDirect(err.message);
        else { el.wrap.classList.add('hidden'); fail(err); }
      } finally { setBusy(false); }
    }

    el.form.addEventListener('submit', (e) => { e.preventDefault(); fetchInfo(); });
    if (el.download) el.download.addEventListener('click', startDownload);
    el.input.addEventListener('input', () => el.clear.classList.toggle('hidden', !el.input.value));
    el.clear.addEventListener('click', () => { el.input.value = ''; el.clear.classList.add('hidden'); el.preview.classList.add('hidden'); el.input.focus(); });
    el.paste.addEventListener('click', async () => {
      try {
        el.input.value = (await navigator.clipboard.readText()).trim();
        el.clear.classList.toggle('hidden', !el.input.value);
        if (/^https?:\/\//i.test(el.input.value)) fetchInfo();
      } catch (_) { toast('Clipboard access was blocked. Paste the link manually (Ctrl/Cmd + V).', true); el.input.focus(); }
    });
    $$('[data-format]', root).forEach((btn) => btn.addEventListener('click', () => {
      state.format = btn.dataset.format;
      $$('[data-format]', root).forEach((b) => b.classList.toggle('is-active', b === btn));
      renderControls();
    }));
    if (el.copyTags) el.copyTags.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(state.tags.join(', ')); toast('Tags copied.'); } catch (_) { toast('Could not copy. Select the tags manually.', true); }
    });

    // Links coming from the home page quick bar arrive as ?url=...
    const preset = new URLSearchParams(location.search).get('url');
    if (preset) { el.input.value = preset; el.clear.classList.remove('hidden'); fetchInfo(); }
  }

  function fmtDuration(sec) {
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = Math.floor(sec % 60);
    return (h ? `${h}:${String(m).padStart(2, '0')}` : `${m}`) + `:${String(s).padStart(2, '0')}`;
  }

  // ------------------------------------------------------------------ 9. start-up
  window.AliTools = { toast, openModal, closeModals, post };
  window.AliBot = { reportError: botReport };
  watchAdBoxes();
  initProfile();
  const mediaRoot = $('#media-tool');
  if (mediaRoot) initMedia(mediaRoot);
})();
