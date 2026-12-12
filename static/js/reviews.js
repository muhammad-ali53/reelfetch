/* AliTools - reviews.js: star rating + comment form under tool pages and articles.
 * Markup comes from templates/_comments.html. Uses window.AliTools.post from app.js. */
(() => {
  'use strict';
  const root = document.getElementById('reviews');
  if (!root) return;
  const form = root.querySelector('#review-form'), list = root.querySelector('#review-list');
  const msg = root.querySelector('#review-msg'), summary = root.querySelector('#reviews-summary');
  const stars = [...root.querySelectorAll('[data-star]')];
  let rating = 0;

  const say = (text, ok) => { msg.textContent = text; msg.className = `form-msg ${text ? (ok ? 'ok' : 'err') : ''}`; msg.style.margin = '0'; };
  function paintStars(n) {
    stars.forEach((s) => { const on = +s.dataset.star <= n; s.classList.toggle('on', on); s.setAttribute('aria-checked', String(+s.dataset.star === rating)); });
  }
  stars.forEach((s) => {
    s.addEventListener('click', () => { rating = +s.dataset.star; paintStars(rating); });
    s.addEventListener('mouseenter', () => paintStars(+s.dataset.star));
    s.addEventListener('focus', () => paintStars(+s.dataset.star));
  });
  root.querySelector('#stars').addEventListener('mouseleave', () => paintStars(rating));

  /** Builds one review card with textContent only, so visitor text can never inject HTML. */
  function card(c) {
    const li = document.createElement('li'); li.className = 'glass-card p-4';
    const head = document.createElement('div'); head.className = 'flex flex-wrap items-center gap-x-3 gap-y-1';
    const name = Object.assign(document.createElement('span'), { className: 'font-semibold', textContent: c.author_name });
    const stars5 = Object.assign(document.createElement('span'), { className: 'text-amber-400', textContent: '★'.repeat(c.rating) });
    const rest = Object.assign(document.createElement('span'), { className: 'opacity-25', textContent: '★'.repeat(5 - c.rating) });
    stars5.append(rest);
    const date = Object.assign(document.createElement('span'), { className: 'text-xs text-slate-500', textContent: c.date });
    head.append(name, stars5, date);
    const p = Object.assign(document.createElement('p'), { className: 'mt-1.5 whitespace-pre-line text-sm text-slate-700 dark:text-slate-300', textContent: c.comment_text });
    li.append(head, p);
    return li;
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(form));
    if (!rating) return say('Please choose a star rating.', false);
    if ((v.author_name || '').trim().length < 2) return say('Please enter your name.', false);
    if ((v.comment_text || '').trim().length < 10) return say('Write at least 10 characters.', false);
    const btn = form.querySelector('button[type="submit"]');
    btn.disabled = true; btn.textContent = 'Posting…';
    try {
      const res = await window.AliTools.post('/api/comments', { page_slug: root.dataset.slug, rating, ...v });
      if (res.comment) {
        list.prepend(card(res.comment));
        summary.textContent = '';
        summary.append(Object.assign(document.createElement('span'), { className: 'text-amber-400', textContent: '★' }),
          ` ${res.avg} · ${res.count} review${res.count === 1 ? '' : 's'}`);
      }
      form.querySelector('[name="comment_text"]').value = '';
      rating = 0; paintStars(0);
      say('Thanks! Your review is live.', true);
    } catch (err) { say(err.message, false); }
    finally { btn.disabled = false; btn.textContent = 'Post review'; }
  });
})();
