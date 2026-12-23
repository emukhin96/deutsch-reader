/* Страница чтения: листание, пары и место чтения. ES5 и XMLHttpRequest, потому что страницу открывает и Kindle.

   Глава загружена целиком. Страница показывает столько целых строк, сколько помещается на экран.
   following: на странице есть место чтения, поэтому переход вперёд двигает его. */
var Reader = (function () {
  var frame = $('frame'), clip = $('clip'), text = $('text'), data = frame.dataset;
  var kindle = document.documentElement.className.indexOf('kindle') >= 0;
  var book = +data.book, chapter = +data.chapter, chapters = +data.chapters, last = +data.last;
  var place = { sentence: +data.place, chapter: +data.placeChapter }, version = +data.version;
  var pages = [], starts = [], page = 0, following = false, selected = 0;
  var api = { ready: false, page: function () { return page; }, pages: function () { return pages.length; },
              first: function () { return first(page); }, pageOf: pageOf, turnTo: turnTo,
              show: function (n) { turnTo(pageOf(n)); }, check: check, checkTranslation: checkTranslation };

  function $(id) { return document.getElementById(id); }
  function each(list, f) { for (var i = 0; i < list.length; i++) f(list[i], i); }
  function setHidden(el, hidden) { if (hidden) el.setAttribute('hidden', ''); else el.removeAttribute('hidden'); }

  /* ---------------------------------------------------------------- страницы */

  function layout() {
    var origin = text.getBoundingClientRect().top, lines = [], bands = [], height = frame.clientHeight, start, end;
    clip.style.height = 'auto';
    starts = [];
    each(text.querySelectorAll('h2, p'), function (block) {
      var half = parseFloat(getComputedStyle(block).lineHeight) / 2;
      each(block.tagName === 'H2' ? [block] : block.querySelectorAll('[data-s], [data-pair]'), function (el) {
        var range = document.createRange();
        range.selectNodeContents(el);
        each(range.getClientRects(), function (r, i) {
          var middle = (r.top + r.bottom) / 2 - origin;
          if (!r.height) return;
          lines.push([middle - half, middle + half]);
          if (el.hasAttribute('data-s') && (!starts.length || starts[starts.length - 1].n !== +el.getAttribute('data-s')))
            starts.push({ n: +el.getAttribute('data-s'), y: middle });
        });
      });
    });
    lines.sort(function (a, b) { return a[0] - b[0]; });
    each(lines, function (line) {  /* строки двух колонок и строка со значком «?» срастаются в одну полосу */
      var band = bands[bands.length - 1];
      if (band && line[0] < band[1] - 3) band[1] = Math.max(band[1], line[1]);
      else bands.push([line[0], line[1]]);
    });
    pages = [];
    each(bands, function (band) {
      if (start === undefined) start = band[0];
      else if (band[1] - start > height) { pages.push([start, end]); start = band[0]; }
      end = band[1];
    });
    if (start !== undefined) pages.push([start, end]);
  }

  function pageOf(n) {
    var i, j;
    for (i = 0; i < starts.length; i++) if (starts[i].n === n)
      for (j = pages.length - 1; j > 0; j--) if (starts[i].y >= pages[j][0]) return j;
    return 0;
  }

  /* Первое предложение, которое начинается на странице. Если такого нет, то предложение, которое на ней продолжается. */
  function first(i) {
    var before = starts.length ? starts[0].n : 1, j;
    for (j = 0; j < starts.length; j++) {
      if (starts[j].y >= pages[i][1]) break;
      if (starts[j].y >= pages[i][0]) return starts[j].n;
      before = starts[j].n;
    }
    return before;
  }

  function hasPlace(i) { return place.chapter === chapter && (pageOf(place.sentence) === i || first(i) === place.sentence); }

  function turnTo(i) {
    page = Math.max(0, Math.min(pages.length - 1, i));
    text.style.top = -pages[page][0] + 'px';
    clip.style.height = pages[page][1] - pages[page][0] + 'px';
    unmark();
    following = hasPlace(page);
    refresh();
  }

  function refresh() {
    $('where').textContent = 'Глава ' + chapter + ', ' + Math.floor(100 * first(page) / last) + ' %';
    $('to-place').textContent = 'К месту чтения, глава ' + place.chapter;
    setHidden($('return'), following);
    setHidden($('where'), !following);
    $('prev').disabled = page === 0 && chapter === 1;
    $('next').disabled = page === pages.length - 1 && chapter === chapters;
  }

  function turn(step) {
    var was = following, target = page + step;
    if (target < 0 || target >= pages.length) {
      target = chapter + step;
      if (target >= 1 && target <= chapters) go('/books/' + book + '/chapters/' + target + (step < 0 ? '#last' : was ? '#next-' + place.sentence + '-' + version : '#first'));
      return;
    }
    turnTo(target);
    if (was && step > 0) follow();
  }

  function follow() {
    if (first(page) > place.sentence) setPlace(first(page), chapter);
    following = true;
    refresh();
  }

  function relayout() {
    if (!api.ready) return;
    var anchor = first(page), mark = selected, was = following, asking = !$('sheet').hasAttribute('hidden');
    layout();
    turnTo(was ? pageOf(place.sentence) : pageOf(anchor));
    if (mark) select(mark, true);
    setHidden($('sheet'), !asking);  /* поворот экрана и загрузка шрифта не закрывают вопрос */
  }

  /* ---------------------------------------------------------------- связь и место чтения */

  var KEY = 'place:' + book, pending = null, tried = 0, sending = false, waiting = [], offline = false, poll;

  function request(method, url, body, done) {
    var x = new XMLHttpRequest(), over = false;
    function finish(status) { if (!over) { over = true; done(status, x); } }
    x.open(method, url, true);
    x.timeout = 8000;
    x.onload = function () { finish(x.status); };
    x.onerror = x.ontimeout = x.onabort = function () { finish(0); };
    if (body) x.setRequestHeader('Content-Type', 'application/json');
    x.send(body ? JSON.stringify(body) : null);
  }

  function remember() {
    try {
      if (pending) localStorage.setItem(KEY, JSON.stringify(pending)); else localStorage.removeItem(KEY);
    } catch (e) { /* место отправится, пока открыта страница */ }
  }

  function setPlace(n, inChapter) {
    place = { sentence: n, chapter: inChapter };
    pending = { sentence: n, chapter: inChapter, base: version };
    remember();
    send();
  }

  /* Отправляет место чтения. done(true) вызывается, когда сервер принял последнее место. */
  function send(done) {
    if (done) waiting.push(done);
    if (sending) return;
    if (!pending) return settle(true);
    var sent = pending;
    sending = true;
    request('POST', '/books/' + book + '/place', { sentence: sent.sentence, base: sent.base }, function (status, x) {
      var answer = null;
      sending = false;
      try { answer = JSON.parse(x.responseText); } catch (e) { /* не ответ сервера читалки */ }
      if (status === 200 && !answer) { location.href = '/login'; return; }
      if (status === 404) {  /* книгу удалили на другом устройстве */
        pending = null;
        remember();
        settle(false);
        location.href = '/books/' + book;
        return;
      }
      if (status === 0 || status >= 500 || !answer) {
        tried = sent.sentence;
        goOffline();
        return settle(false);
      }
      goOnline();
      if (status === 409 && answer.sentence !== sent.sentence && answer.sentence !== tried) {
        conflict(answer);
        return settle(false);
      }
      if (status === 400) pending = null;
      else {
        version = answer.version;
        if (answer.sentence === pending.sentence) pending = null; else pending.base = version;
      }
      remember();
      if (pending) send(); else settle(true);
    });
  }

  function settle(ok) {
    var list = waiting;
    waiting = [];
    each(list, function (f) { f(ok); });
  }

  /* Уходит со страницы, только если сервер отвечает: иначе загруженная глава пропала бы. */
  function go(url) {
    function leave() { location.href = url; }
    if (pending) return send(function (ok) { if (ok) leave(); });
    request('GET', '/ping', null, function (status) {
      if (status === 204) leave(); else goOffline();
    });
  }

  function goOffline() {
    offline = true;
    $('offline').querySelector('span').textContent = 'Нет связи с Mac mini. ' + (pending ? 'Место чтения сохранено здесь.' : 'Открытая глава доступна.');
    setHidden($('offline'), false);
    setHidden($('title'), true);
    clearTimeout(poll);
    poll = setTimeout(check, 5000);
  }

  function goOnline() {
    offline = false;
    clearTimeout(poll);
    setHidden($('offline'), true);
    setHidden($('title'), false);
  }

  function check() {
    clearTimeout(poll);
    request('GET', '/ping', null, function (status) {
      if (status !== 204) return goOffline();
      goOnline();
      send();
    });
  }

  function conflict(other) {
    var ahead = other.sentence > pending.sentence, same = other.chapter === chapter;
    openSheet([
      node('h2', 'На ' + (other.device || 'другом устройстве') + (ahead ? ' вы ушли дальше' : ' другое место чтения')),
      node('p', other.chapter === pending.chapter ? 'Там другая страница этой же главы.' : 'Там глава ' + other.chapter + ', здесь глава ' + pending.chapter + '.'),
      button(same ? 'Перейти туда' : 'Перейти к главе ' + other.chapter, 'main', function () {
        pending = null;
        remember();
        version = other.version;
        place = { sentence: other.sentence, chapter: other.chapter };
        if (same) turnTo(pageOf(place.sentence)); else go('/books/' + book);
      }),
      button('Остаться здесь', '', function () {
        pending.base = version = other.version;
        remember();
        closeSheet();
        send();
      })
    ]);
  }

  /* Готовый перевод появляется на той же странице книги. */
  function checkTranslation() {
    request('GET', '/books/' + book + '/translation/state', null, function (status, x) {
      var state = null;
      try { state = JSON.parse(x.responseText).state; } catch (e) { /* нет связи, следующая проверка через 10 секунд */ }
      if (status === 200 && (state === 'готов' || state === 'ошибка') && !pending && !sending) {
        history.replaceState(null, '', location.pathname + '#s' + first(page));
        location.reload();
      } else setTimeout(checkTranslation, 10000);
    });
  }

  /* ---------------------------------------------------------------- пары */

  function pairOf(n) {
    var found = null;
    each(text.querySelectorAll('[data-pair]'), function (el) {
      if (+el.getAttribute('data-from') <= n && n <= +el.getAttribute('data-to')) found = el;
    });
    return found;
  }

  function unmark() {
    each(text.querySelectorAll('.sel'), function (el) { el.classList.remove('sel'); });
    selected = 0;
    closeSheet();
  }

  function select(n, quiet) {
    var pair = pairOf(n), from = n, to = n, i, el;
    unmark();
    selected = n;
    if (pair) {
      from = +pair.getAttribute('data-from');
      to = +pair.getAttribute('data-to');
      if (!pair.classList.contains('missing')) pair.classList.add('sel');
    }
    for (i = from; i <= to; i++) { el = $('s' + i); if (el) el.classList.add('sel'); }
    if (pair && !quiet) pairSheet(pair);
  }

  function pairSheet(pair) {
    var missing = pair.classList.contains('missing'), doubtful = pair.getAttribute('data-state') === 'сомнительная', parts = [], row, link;
    if (View.values.tr === 'hide' && !missing) parts.push(node('p', pair.firstChild.nodeValue, 'ru'));
    if (missing) parts.push(node('p', 'В переводе этого предложения нет.'));
    else if (doubtful) parts.push(node('p', 'Перевод может не совпадать с этим предложением.'));
    row = node('div', '', 'two');
    if (doubtful) row.appendChild(button('Всё верно', 'main', function () { confirmPair(pair); }));
    link = node('a', doubtful ? 'Исправить' : 'Исправить пару', 'button');
    link.href = '/pairs/' + pair.getAttribute('data-pair');
    row.appendChild(link);
    parts.push(row);
    openSheet(parts, $('s' + selected));
  }

  function confirmPair(pair) {
    request('POST', '/pairs/' + pair.getAttribute('data-pair') + '/confirm', {}, function (status) {
      if (status === 0) return goOffline();
      if (status !== 204 && status !== 409) return note('Не получилось подтвердить пару');
      var mark = pair.querySelector('.doubt');
      pair.setAttribute('data-state', 'точная');
      if (mark) mark.parentNode.removeChild(mark);
      relayout();
      note('Пара подтверждена');
    });
  }

  /* ---------------------------------------------------------------- панели и сообщения */

  var noteTimer;

  function node(tag, words, cls) {
    var el = document.createElement(tag);
    el.textContent = words;
    if (cls) el.className = cls;
    return el;
  }

  function button(words, cls, action) {
    var el = node('button', words, 'button ' + cls);
    el.onclick = action;
    return el;
  }

  function openSheet(parts, near) {
    var sheet = $('sheet'), content = $('sheet-body'), box = frame.getBoundingClientRect(), at = near && near.getClientRects()[0];
    content.innerHTML = '';
    each(parts, function (el) { content.appendChild(el); });
    /* Панель не закрывает отмеченное предложение: в нижней половине экрана она открывается сверху. */
    sheet.className = 'sheet' + (at && at.top > box.top + box.height / 2 ? ' above' : '');
    setHidden($('view'), true);
    setHidden(sheet, false);
  }

  function closeSheet() { setHidden($('sheet'), true); }

  function note(words, undo) {
    clearTimeout(noteTimer);
    $('note').querySelector('span').textContent = words;
    setHidden($('undo'), !undo);
    $('undo').onclick = function () { setHidden($('note'), true); undo(); };
    setHidden($('note'), false);
    noteTimer = setTimeout(function () { setHidden($('note'), true); }, 8000);
  }

  function lookPanel(open) {
    unmark();
    setHidden($('view'), !open);
    $('look').setAttribute('aria-expanded', String(open));
  }

  /* ---------------------------------------------------------------- действия читателя */

  $('prev').onclick = function () { turn(-1); };
  $('next').onclick = function () { turn(1); };
  $('look').onclick = function () { lookPanel($('view').hasAttribute('hidden')); };
  $('sheet-close').onclick = unmark;
  $('view-done').onclick = function () { lookPanel(false); };
  each(document.querySelectorAll('[data-view]'), function (el) {
    el.value = View.values[el.getAttribute('data-view')];
    el.onchange = function () {
      View.set(el.getAttribute('data-view'), el.value);
      relayout();
      whenFontsReady(relayout);
    };
  });

  $('to-place').onclick = function () {
    if (place.chapter === chapter) turnTo(pageOf(place.sentence)); else go('/books/' + book);
  };
  $('from-here').onclick = function () {
    var old = place;
    setPlace(selected || first(page), chapter);
    following = true;
    unmark();
    refresh();
    note('Теперь вы читаете отсюда', function () {
      setPlace(old.sentence, old.chapter);
      following = hasPlace(page);
      refresh();
    });
  };

  frame.onclick = function (e) {
    var el = e.target, box = frame.getBoundingClientRect(), x = (e.clientX - box.left) / box.width, n;
    if (kindle && (x < 0.15 || x > 0.85)) return turn(x < 0.5 ? -1 : 1);
    if (window.getSelection && String(window.getSelection())) return;
    while (el && el !== frame && !el.hasAttribute('data-s') && !el.hasAttribute('data-pair')) el = el.parentNode;
    n = el && el !== frame ? +(el.getAttribute('data-s') || el.getAttribute('data-from')) : 0;
    if (!n || n === selected) unmark(); else select(n);
  };

  var touch = null;
  frame.addEventListener('touchstart', function (e) {
    touch = e.changedTouches.length === 1 ? { x: e.changedTouches[0].clientX, y: e.changedTouches[0].clientY } : null;
  });
  frame.addEventListener('touchend', function (e) {
    if (!touch) return;
    var dx = e.changedTouches[0].clientX - touch.x, dy = e.changedTouches[0].clientY - touch.y;
    touch = null;
    if (Math.abs(dx) > 40 && Math.abs(dx) > 2 * Math.abs(dy)) { e.preventDefault(); turn(dx < 0 ? 1 : -1); }
  });

  document.onkeydown = function (e) {
    if (/^(SELECT|INPUT|BUTTON|A)$/.test(e.target.tagName) && e.key === ' ') return;
    if (e.target.tagName === 'SELECT') return;
    if (e.key === 'ArrowRight' || e.key === 'PageDown' || e.key === ' ') { e.preventDefault(); turn(1); }
    else if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); turn(-1); }
    else if (e.key === 'Escape') lookPanel(false);
  };

  document.addEventListener('click', function (e) {
    var el = e.target;
    while (el && el.tagName !== 'A') el = el.parentNode;
    if (!el || !el.href || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    /* Крестик в оглавлении возвращает на ту же страницу книги. */
    go(/\/contents$/.test(el.href) ? el.href + '?chapter=' + chapter + '&sentence=' + first(page) : el.href);
  });

  /* ---------------------------------------------------------------- открытие */

  function whenFontsReady(f) {
    if (!document.fonts || !document.fonts.ready) return setTimeout(f, 0);
    var done = false, once = function () { if (!done) { done = true; f(); } };
    document.fonts.ready.then(once);
    setTimeout(once, 3000);
  }

  function open() {
    var hash = location.hash, stored = null, n;
    try { stored = JSON.parse(localStorage.getItem(KEY)); } catch (e) { /* памяти нет, место хранит сервер */ }
    var next = /^#next-(\d+)-(\d+)$/.exec(hash);  /* место, с которого читатель ушёл в эту главу */
    if (next || hash === '#last' || hash === '#first') history.replaceState(null, '', location.pathname);
    layout();
    if (stored && stored.sentence) {
      pending = stored;
      place = { sentence: stored.sentence, chapter: stored.chapter };
    }
    if (hash === '#last') turnTo(pages.length - 1);
    else if ((n = /^#s(\d+)$/.exec(hash))) turnTo(pageOf(+n[1]));
    else turnTo(place.chapter === chapter && !next && hash !== '#first' ? pageOf(place.sentence) : 0);
    api.ready = true;
    if (next) {
      /* Если место успели сдвинуть с другого устройства, прежняя версия вызовет вопрос, где продолжать. */
      if (place.sentence !== +next[1]) {
        version = +next[2];
        place = { sentence: 0, chapter: chapter };
      }
      follow();
    } else if (pending) send(function (ok) {
      if (ok && place.chapter !== chapter && !hash) location.replace('/books/' + book);
    });
  }

  window.addEventListener('resize', relayout);
  window.addEventListener('online', function () { if (offline) check(); });
  window.addEventListener('pageshow', function (e) { if (e.persisted) location.reload(); });
  if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener('loadingdone', relayout);
  whenFontsReady(open);
  if ($('translation') && !$('translation').querySelector('a')) setTimeout(checkTranslation, 10000);
  return api;
})();
