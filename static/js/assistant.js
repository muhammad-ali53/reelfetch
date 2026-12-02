/* ReelFetch Assistant: a small rule-based helper. No external AI calls, so it works offline from the server. */
(() => {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const panel = $('#chat-panel'), fab = $('#chat-fab'), log = $('#chat-log'), chips = $('#chat-chips'),
        form = $('#chat-form'), input = $('#chat-input'), dot = $('#chat-dot');

  // Each entry: troubleshooting text; lines starting with "- " become numbered steps.
  const BY_CODE = {
    private: 'This video is private or needs a login.\n- Open the link in a private/incognito window. If it asks you to sign in, ReelFetch can\'t reach it.\n- Ask the owner to make it public, or use a different link.',
    age_restricted: 'Age-restricted videos need a signed-in account, which ReelFetch doesn\'t use.\n- Check whether the creator posted an unrestricted version.\n- Try a different link to the same content.',
    login_required: 'This platform wants you to sign in first.\n- Make sure the post is public.\n- Instagram and Facebook private-account posts can\'t be downloaded.',
    bot_check: 'The platform temporarily challenged our server.\n- Wait a minute and try again.\n- If it keeps happening, try another video or come back later.',
    unsupported: 'ReelFetch supports YouTube, TikTok, Instagram, Facebook and X.\n- Copy the link from the Share menu of the post itself, not a profile or search page.\n- Make sure it starts with https://',
    invalid_url: 'That link doesn\'t look complete.\n- Use the Share button, then Copy link.\n- Paste the whole address, including https://',
    unavailable: 'The video may have been deleted or the link is incorrect.\n- Open the link in your browser to confirm it still plays.\n- Copy a fresh link and try again.',
    geo_blocked: 'The video is blocked in the region where our server runs. Try a different video or try again later.',
    timeout: 'The request timed out.\n- Wait a few seconds and press the button again.\n- For long videos pick a lower quality, or choose 2K instead of 4K for Enhance.',
    upstream_limited: 'The platform is limiting requests from our server right now. Please try again in a few minutes.',
    rate_limited: 'You\'re sending requests quite fast. Wait about a minute and try again.',
    too_long: 'This video is over our length limit to keep the service free. Try a shorter clip or audio-only MP3.',
    too_long_enhance: 'AI Enhance only runs on clips under 60 seconds, so the server stays stable.\n- Turn off Enhance to download normally.\n- Or trim the clip first.',
    enhance_failed: 'Enhancement didn\'t finish.\n- Switch to 2K, which uses less memory.\n- Or download without Enhance.',
    busy: 'The server is handling a lot of downloads. Please try again in a minute.',
    network: 'We couldn\'t reach the server.\n- Check your internet connection.\n- Reload the page and try again.',
    unknown: 'Something unexpected happened.\n- Reload the page and try again.\n- Try a different video to see if it\'s link-specific.',
  };

  // Free-text questions: first entry with the most matching keywords wins.
  const TOPICS = [
    { keys: ['private', 'login', 'sign in', 'account'], reply: BY_CODE.private },
    { keys: ['age', 'restricted', '18'], reply: BY_CODE.age_restricted },
    { keys: ['unsupported', 'support', 'which site', 'platform', 'work with', 'link not'], reply: BY_CODE.unsupported },
    { keys: ['slow', 'timeout', 'time out', 'stuck', 'loading', 'long'], reply: BY_CODE.timeout },
    { keys: ['enhance', '4k', '2k', 'sharpen', 'upscale'], reply: 'AI Enhance upscales and sharpens clips under 60 seconds.\n- Turn on the toggle after fetching a short video.\n- 2K is faster; 4K needs more server memory.\n- It improves clarity but can\'t invent detail the original never had.' },
    { keys: ['mp3', 'audio', 'music', 'song'], reply: 'To get audio only:\n- Paste the link and press Get video.\n- Choose Audio MP3, pick 128 or 320 kbps, then press Convert to MP3.' },
    { keys: ['watermark', 'tiktok'], reply: 'ReelFetch asks TikTok for the version without the watermark. If TikTok only exposes a watermarked file for a particular post, we can\'t remove it.' },
    { keys: ['instagram', 'reel', 'facebook'], reply: 'For Instagram and Facebook, the post must be public. Copy the link from the Share menu of the reel or video itself.' },
    { keys: ['safe', 'privacy', 'delete', 'keep', 'store'], reply: 'Files are deleted from the server right after your download finishes. We don\'t require an account. Details are in the Privacy Policy.' },
    { keys: ['quality', '1080', '720', '480', 'resolution'], reply: 'Pick 1080p, 720p or 480p in the Quality menu. We can only offer up to what the original upload provides.' },
    { keys: ['hello', 'hi', 'hey', 'help'], reply: 'Hi! Tell me what went wrong, or tap a suggestion below.' },
  ];
  const CHIPS = ['Private video', 'Age-restricted', 'Slow or timeout', 'Which sites work?', 'Enhance not working'];
  const FALLBACK = 'I\'m not sure about that one. Try describing the error message you saw, or pick a suggestion below.';

  function addMessage(text, who) {
    const box = document.createElement('div');
    box.className = `msg ${who}`;
    // Build DOM nodes (never innerHTML) so user text can't inject markup.
    const lines = text.split('\n');
    const steps = lines.filter((l) => l.startsWith('- '));
    lines.filter((l) => !l.startsWith('- ')).forEach((l) => {
      const p = document.createElement('p'); p.textContent = l; box.append(p);
    });
    if (steps.length) {
      const ol = document.createElement('ol');
      steps.forEach((s) => { const li = document.createElement('li'); li.textContent = s.slice(2); ol.append(li); });
      box.append(ol);
    }
    log.append(box);
    log.scrollTop = log.scrollHeight;
  }

  function answer(question) {
    const q = question.toLowerCase();
    let best = null, bestScore = 0;
    TOPICS.forEach((t) => {
      const score = t.keys.filter((k) => q.includes(k)).length;
      if (score > bestScore) { best = t; bestScore = score; }
    });
    addMessage(best ? best.reply : FALLBACK, 'bot');
  }

  function toggle(open) {
    const show = open ?? panel.classList.contains('hidden');
    panel.classList.toggle('hidden', !show);
    fab.setAttribute('aria-expanded', show);
    if (show) { dot.classList.add('hidden'); input.focus(); }
  }

  fab.addEventListener('click', () => toggle());
  $('#chat-close').addEventListener('click', () => toggle(false));
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    addMessage(text, 'me'); input.value = ''; answer(text);
  });
  CHIPS.forEach((label) => {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'qchip'; b.textContent = label;
    b.addEventListener('click', () => { addMessage(label, 'me'); answer(label); });
    chips.append(b);
  });

  addMessage('Hi, I\'m the ReelFetch Assistant. If a download fails I\'ll explain why and what to try next.', 'bot');

  // Called by app.js whenever the API returns an error.
  window.ReelAssistant = {
    reportError(code, message) {
      addMessage(`Error: ${message}`, 'bot');
      addMessage(BY_CODE[code] || BY_CODE.unknown, 'bot');
      if (panel.classList.contains('hidden')) toggle(true);
    },
  };
})();
