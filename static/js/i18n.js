/* AliTools - i18n.js: automatic language detection and translation.
 *
 * How it works
 *  1. First visit: look at the browser's language list. A supported language wins (Urdu, Hindi, Arabic, Spanish,
 *     French, Portuguese, Turkish, Indonesian); if English comes first we stay in English. Only when the browser
 *     gives no usable signal do we fall back to the visitor's time zone (a stand-in for their country).
 *  2. For a non-English language the page is translated by Google's website translator. Google's own banner and
 *     widgets are hidden by CSS; we show one slim bar with a "switch to English" link instead.
 *  3. The choice is remembered. Choosing a language yourself (Settings, footer, or ?lang=xx in the URL) is final:
 *     automatic detection never overrides it.
 * Google's script is loaded only for non-English visitors. Nothing is loaded or sent for English.
 */
(() => {
  'use strict';

  const LANGS = { en: 'English', ur: 'اردو', hi: 'हिन्दी', ar: 'العربية', es: 'Español', fr: 'Français', pt: 'Português', tr: 'Türkçe', id: 'Bahasa Indonesia' };
  const RTL = new Set(['ar', 'ur']);
  // "Switch to English" written in each language, so the bar is understandable before the visitor reads anything else.
  const SWITCH_TEXT = {
    ur: 'انگریزی میں دیکھیں', hi: 'अंग्रेज़ी में देखें', ar: 'العرض بالإنجليزية', es: 'Ver en inglés',
    fr: 'Voir en anglais', pt: 'Ver em inglês', tr: 'İngilizce göster', id: 'Lihat dalam bahasa Inggris',
  };
  // Time zone -> language, used only when the browser language list says nothing useful.
  const TZ_LANG = {
    'Asia/Karachi': 'ur', 'Asia/Kolkata': 'hi', 'Asia/Calcutta': 'hi', 'Asia/Riyadh': 'ar', 'Asia/Dubai': 'ar', 'Asia/Baghdad': 'ar',
    'Africa/Cairo': 'ar', 'Africa/Casablanca': 'ar', 'Europe/Madrid': 'es', 'America/Mexico_City': 'es', 'America/Bogota': 'es',
    'America/Argentina/Buenos_Aires': 'es', 'Europe/Paris': 'fr', 'Africa/Algiers': 'fr', 'Europe/Lisbon': 'pt',
    'America/Sao_Paulo': 'pt', 'Europe/Istanbul': 'tr', 'Asia/Jakarta': 'id',
  };
  const KEY = 'al_lang', MANUAL = 'al_lang_manual';

  const store = {
    get(k) { try { return localStorage.getItem(k); } catch (_) { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (_) { /* private mode */ } },
  };
  const isSupported = (code) => Object.prototype.hasOwnProperty.call(LANGS, code);

  /** Best guess for a first-time visitor. */
  function detect() {
    for (const tag of navigator.languages || [navigator.language || 'en']) {
      const code = String(tag).toLowerCase().split('-')[0];
      if (code === 'en') return 'en';            // English is listed first: respect it
      if (isSupported(code)) return code;
    }
    let tz = '';
    try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone; } catch (_) { /* old browser */ }
    return TZ_LANG[tz] || 'en';
  }

  /** Language in force right now: explicit ?lang= wins, then the saved choice, then detection. */
  function resolve() {
    const fromUrl = (new URLSearchParams(location.search).get('lang') || '').toLowerCase();
    if (isSupported(fromUrl)) { store.set(KEY, fromUrl); store.set(MANUAL, '1'); return fromUrl; }
    const saved = store.get(KEY);
    if (saved && isSupported(saved)) return saved;
    const guess = detect();
    store.set(KEY, guess);
    return guess;
  }

  // ---- Google Translate cookie (format: /source/target)
  function setCookie(value) {
    const base = `googtrans=${value}; path=/`;
    document.cookie = base;
    if (location.hostname.includes('.')) document.cookie = `${base}; domain=.${location.hostname}`;
  }
  function clearCookie() {
    const past = 'googtrans=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
    document.cookie = past;
    if (location.hostname.includes('.')) document.cookie = `${past}; domain=.${location.hostname}`;
  }

  function loadGoogle() {
    window.alitoolsTranslateInit = () => {
      /* global google */
      new google.translate.TranslateElement({
        pageLanguage: 'en', autoDisplay: false,
        includedLanguages: Object.keys(LANGS).filter((c) => c !== 'en').join(','),
      }, 'google_translate_element');
    };
    const s = document.createElement('script');
    s.src = 'https://translate.google.com/translate_a/element.js?cb=alitoolsTranslateInit';
    s.async = true;
    document.head.append(s);
    // Google injects a top banner and shifts <body> down; keep removing both.
    new MutationObserver(() => {
      document.querySelectorAll('.goog-te-banner-frame, iframe.skiptranslate').forEach((el) => el.remove());
      if (document.body.style.top) document.body.style.top = '0px';
    }).observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ['style'] });
  }

  function showBar(lang) {
    if (document.getElementById('lang-bar')) return;
    const bar = document.createElement('div');
    bar.id = 'lang-bar'; bar.className = 'lang-bar notranslate'; bar.setAttribute('translate', 'no');
    const label = Object.assign(document.createElement('span'), { textContent: `🌐 ${LANGS[lang]}` });
    const btn = Object.assign(document.createElement('button'), { type: 'button', textContent: `${SWITCH_TEXT[lang]} · English` });
    btn.addEventListener('click', () => set('en'));
    bar.append(label, btn);
    document.body.prepend(bar);
  }

  function current() { return resolve(); }

  /** Visitor picked a language: remember it as a manual choice and reload so the page starts clean. */
  function set(lang) {
    if (!isSupported(lang)) return;
    store.set(KEY, lang); store.set(MANUAL, '1');
    if (lang === 'en') clearCookie(); else setCookie(`/en/${lang}`);
    const url = new URL(location.href);
    url.searchParams.delete('lang');
    location.replace(url.toString());
  }

  function apply(lang) {
    const html = document.documentElement;
    html.lang = lang;
    html.dir = RTL.has(lang) ? 'rtl' : 'ltr';
    if (lang === 'en') { clearCookie(); return; }
    setCookie(`/en/${lang}`);
    showBar(lang);
    loadGoogle();
  }

  const lang = resolve();
  window.AliI18n = { current, set, languages: LANGS };
  if (document.body) apply(lang); else document.addEventListener('DOMContentLoaded', () => apply(lang));
})();
