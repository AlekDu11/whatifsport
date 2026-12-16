// «Спитай» as a chat (/spytai/): Gemini keeps the conversation and decides what to look up; every number comes from our
// database through window.wisEngine (src/ask.js) and is checked before the text is shown. If the AI is unavailable or its
// daily quota is spent, the question goes straight to our engine («швидкий режим») — the page never breaks.
(function () {
  var box = document.getElementById('chat');
  if (!box || !window.wisEngine) return;
  var log = box.querySelector('.chat-log'), form = box.querySelector('form'), input = form.querySelector('textarea');
  var contents = [], busy = false, model = null;
  var DAY_LIMIT = 40;                                  // AI answers per browser per day; past it — the fast mode

  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var md = function (s) { return esc(s).replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/\n{2,}/g, '</p><p>').replace(/\n/g, '<br>'); };
  function bubble(cls, html) {
    var d = document.createElement('div');
    d.className = 'msg ' + cls;
    d.innerHTML = html;
    log.appendChild(d);
    d.scrollIntoView({ block: 'end', behavior: 'smooth' });
    return d;
  }
  function used() {
    try { var k = 'wis_chat_' + new Date().toISOString().slice(0, 10); return [k, +(localStorage.getItem(k) || 0)]; } catch (e) { return [null, 0]; }
  }
  function count() { var u = used(); try { if (u[0]) localStorage.setItem(u[0], u[1] + 1); } catch (e) { /* private mode */ } }

  // numbers the AI may say: those in our results and in the user's own messages
  function nums(s) { return (String(s).match(/\d+(?:[.,]\d+)?/g) || []).map(function (x) { return x.replace(',', '.'); }); }
  function honest(text, sources) {
    var ok = {};
    sources.forEach(function (s) { nums(s).forEach(function (n) { ok[n] = 1; }); });
    return nums(text).every(function (n) { return ok[n]; });
  }
  function dataCards(results, open) {
    return results.map(function (r, i) {
      return '<details class="msg-data"' + (open ? ' open' : '') + '><summary>Дані з бази: «' + esc(r.q) + '»</summary><div class="ans">' + r.html + '</div></details>';
    }).join('');
  }

  function fast(text, wait, why) {
    return window.wisEngine.query(text).then(function (r) {
      wait.remove();
      bubble('bot', (why ? '<p class="note">' + why + '</p>' : '') + '<div class="ans">' + r.html + '</div>');
      contents.push({ role: 'model', parts: [{ text: 'Показав користувачу результат пошуку в базі за запитом «' + text + '».' }] });
    });
  }

  function send(text) {
    text = (text || '').trim();
    if (!text || busy) return;
    busy = true;
    input.value = '';
    var ex = box.querySelector('.chat-ex'); if (ex) ex.hidden = true;
    bubble('me', '<p>' + esc(text) + '</p>');
    var wait = bubble('bot wait', '<p class="note">Шукаю в базі…</p>');
    contents.push({ role: 'user', parts: [{ text: text }] });
    var results = [], userTexts = contents.filter(function (c) { return c.role === 'user'; }).map(function (c) { return (c.parts[0] || {}).text || ''; });
    var finish = function () { busy = false; input.focus(); };
    if (used()[1] >= DAY_LIMIT) { fast(text, wait, 'Ліміт розмов з ШІ на сьогодні вичерпано — відповідаю у швидкому режимі (просто з бази).').then(finish); return; }

    var round = 0;
    (function step() {
      if (++round > 5) { wait.remove(); bubble('bot', '<p>Ось що знайшлося в базі:</p>' + dataCards(results, true)); return finish(); }
      fetch('/api/chat/', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ contents: contents, model: model }) })
        .then(function (r) { return r.json(); })
        .then(function (j) {
          if (!j || !j.content) {
            contents.pop();
            return fast(text, wait, j && j.quota ? 'ШІ зараз перевантажений — відповідаю у швидкому режимі (просто з бази).' : '').then(finish);
          }
          model = j.model || model;
          contents.push(j.content);
          var calls = j.content.parts.filter(function (p) { return p.functionCall; });
          if (calls.length) {
            wait.innerHTML = '<p class="note">Рахую: ' + calls.map(function (c) { return '«' + esc((c.functionCall.args || {}).query || '') + '»'; }).join(', ') + '…</p>';
            return Promise.all(calls.map(function (c) {
              var q = String((c.functionCall.args || {}).query || '');
              return window.wisEngine.query(q).then(function (r) { results.push({ q: q, html: r.html, text: r.text }); return { functionResponse: { name: 'search_stats', response: { result: r.text } } }; });
            })).then(function (parts) { contents.push({ role: 'user', parts: parts }); step(); });
          }
          var say = j.content.parts.map(function (p) { return p.text || ''; }).join('').trim();
          wait.remove();
          count();
          if (!say) { bubble('bot', results.length ? dataCards(results) : '<p>Не знайшов, що відповісти. Спробуйте інакше.</p>'); return finish(); }
          if (!honest(say, results.map(function (r) { return r.text; }).concat(userTexts))) {
            // a number we cannot back with our data: show the data, not the text
            bubble('bot', '<p>Ось що є в базі на це питання:</p>' + dataCards(results, true) + (results.length ? '' : '<p>Нічого не знайшов — спробуйте назвати клуб і роки.</p>'));
            return finish();
          }
          bubble('bot', '<p>' + md(say) + '</p>' + dataCards(results));
          finish();
        })
        .catch(function () { contents.pop(); fast(text, wait, '').then(finish); });
    })();
  }

  form.addEventListener('submit', function (ev) { ev.preventDefault(); send(input.value); });
  input.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' && !ev.shiftKey) { ev.preventDefault(); send(input.value); } });
  box.querySelectorAll('.chat-ex button').forEach(function (b) { b.addEventListener('click', function () { send(b.textContent); }); });
  var q = new URLSearchParams(location.search).get('q');
  if (q) send(q.slice(0, 300));
})();
