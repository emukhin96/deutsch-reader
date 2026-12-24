/* Страница чтения: листание, пары и место чтения. ES5 и XMLHttpRequest, потому что страницу открывает и Kindle.

   Глава загружена целиком. Страница показывает столько целых пар, сколько помещается на экран.
   following: на странице есть место чтения, поэтому переход вперёд двигает его.
   asked: вопрос о месте после прыжка: 'open', 'closed' или null.
   Слова, разбор и закладки живут в words.js. Он получает эту страницу через Reader.ui, а сообщает о себе через Reader.hooks. */
var Reader = (function () {
  var frame = $('frame'), clip = $('clip'), text = $('text'), data = frame.dataset;
  var kindle = document.documentElement.className.indexOf('kindle') >= 0;
  var book = +data.book, chapter = +data.chapter, chapters = +data.chapters, last = +data.last;
  var place = { sentence: +data.place, chapter: +data.placeChapter }, version = +data.version;
  var pages = [], starts = [], page = 0, following = false, selected = 0, asked = null;
  var api = { ready: false, page: function () { return page; }, pages: function () { return pages.length; },
              first: function () { return first(page); }, pageOf: pageOf, turnTo: turnTo,
              show: function (n) { turnTo(pageOf(n)); }, check: check, checkTranslation: checkTranslation };
  var hooks = api.hooks = {};  /* tap, choosing, closed, redraw, opened, online, offlineContents */

  function hook(name, a, b, c) { return hooks[name] ? hooks[name](a, b, c) : undefined; }

  function $(id) { return document.getElementById(id); }
  function each(list, f) { for (var i = 0; i < list.length; i++) f(list[i], i); }
  function setHidden(el, hidden) { if (hidden) el.setAttribute('hidden', ''); else el.removeAttribute('hidden'); }

  /* ---------------------------------------------------------------- страницы */

  /* Пары, которые нельзя разрезать: joined[n] значит, что после предложения n страница кончаться не может. */
  function findJoined() {
    var joined = {};
    if (View.values.tr === 'hide') return joined;
    each(text.querySelectorAll('[data-pair]'), function (el) {
      for (var n = +el.getAttribute('data-from'); n < +el.getAttribute('data-to'); n++) joined[n] = true;
    });
    return joined;
  }

  /* Возвращает абзацы, которые прошлая раскладка разделила между страницами. */
  function mergeParagraphs() {
    each(text.querySelectorAll('.rest'), function (rest) {
      var whole = rest.previousElementSibling;
      each(['de', 'ru'], function (name) {
        var from = rest.querySelector('.' + name), to = whole.querySelector('.' + name);
        if (from && !to) whole.appendChild(from);
        else while (from && from.firstChild) to.appendChild(from.firstChild);
      });
      text.removeChild(rest);
    });
  }

  /* Делит абзац после предложения n. Русские предложения уходят вместе со своими немецкими. */
  function splitAfter(par, n) {
    var rest = par.cloneNode(false);
    rest.className = 'par rest';
    each(['de', 'ru'], function (name) {
      var from = par.querySelector('.' + name), to, el;
      if (!from) return;
      el = from.firstElementChild;
      while (el && +(el.getAttribute('data-s') || el.getAttribute('data-from')) <= n) el = el.nextElementSibling;
      if (!el) return;
      to = from.cloneNode(false);
      while (el) { var next = el.nextSibling; to.appendChild(el); el = next; }
      rest.appendChild(to);
      if (!from.firstElementChild) par.removeChild(from);
    });
    text.insertBefore(rest, par.nextSibling);
    return rest;
  }

  function half(p) { return parseFloat(getComputedStyle(p).lineHeight) / 2; }

  function lastLine(el, h) {
    var rects = el.getClientRects(), r = rects[rects.length - 1];
    return (r.top + r.bottom) / 2 + h;
  }

  /* Места, где абзац можно разделить, и высота части до каждого из них. */
  function cutsOf(par, joined) {
    var de = par.querySelector('.de'), ru = par.querySelector('.ru'), spans = de ? de.children : [], cuts = [], shown, box, dBox, rBox, dh, rh;
    if (spans.length < 2) return cuts;
    shown = ru && ru.offsetHeight > 0;
    box = par.getBoundingClientRect();
    dBox = de.getBoundingClientRect();
    dh = half(de);
    if (shown) { rBox = ru.getBoundingClientRect(); rh = half(ru); }
    each(spans, function (el, i) {
      var n = +el.getAttribute('data-s'), bottom, k, pair = null;
      if (i === spans.length - 1 || joined[n]) return;
      bottom = lastLine(el, dh);
      if (shown) for (k = 0; k < ru.children.length && +ru.children[k].getAttribute('data-from') <= n; k++)
        if (!ru.children[k].classList.contains('missing')) pair = ru.children[k];
      if (!pair) bottom -= box.top;
      else if (rBox.top >= dBox.bottom - 1) bottom += lastLine(pair, rh) - dBox.bottom - box.top;  /* русский под немецким */
      else bottom = Math.max(bottom, lastLine(pair, rh)) - box.top;
      cuts.push({ n: n, height: bottom });
    });
    return cuts;
  }

  /* Пара выше экрана занимает несколько страниц. Они режутся между строками. */
  function cutByLines(blocks, from, to, origin, height) {
    var lines = [], bands = [], start, end;
    each(blocks.slice(from, to + 1), function (block) {
      each(block.tagName === 'H2' ? [block] : block.children, function (p) {
        var h = half(p), range = document.createRange();
        range.selectNodeContents(p);
        each(range.getClientRects(), function (r) {
          var middle = (r.top + r.bottom) / 2 - origin;
          if (r.height && r.width) lines.push([middle - h, middle + h]);
        });
      });
    });
    lines.sort(function (a, b) { return a[0] - b[0]; });
    each(lines, function (line) {  /* строки двух колонок срастаются в одну полосу */
      var band = bands[bands.length - 1];
      if (band && line[0] < band[1] - 3) band[1] = Math.max(band[1], line[1]); else bands.push([line[0], line[1]]);
    });
    each(bands, function (band) {
      if (start === undefined) start = band[0];
      else if (band[1] - start > height) { pages.push([start, end]); start = band[0]; }
      end = band[1];
    });
    if (start !== undefined) pages.push([start, end]);
  }

  /* Собирает страницы из целых пар. Абзац, который не помещается, делится между парами. */
  function layout() {
    var height = frame.clientHeight, joined, origin, blocks = [], start = 0, end, top, cuts, i, last;
    clip.style.height = 'auto';
    $('marks').innerHTML = '';
    mergeParagraphs();
    joined = findJoined();
    origin = text.getBoundingClientRect().top;
    pages = [];
    each(text.children, function (el) { if (el.id !== 'marks') blocks.push(el); });

    function box(k) { return blocks[k].getBoundingClientRect(); }
    function split(k, n) { blocks.splice(k + 1, 0, splitAfter(blocks[k], n)); return k; }
    function endsPair(k) {  /* после заголовка и внутри пары страница не кончается */
      var spans = blocks[k].querySelectorAll('[data-s]');
      return spans.length > 0 && !joined[+spans[spans.length - 1].getAttribute('data-s')];
    }

    while (start < blocks.length) {
      top = box(start).top;
      for (last = start; last < blocks.length && box(last).bottom - top <= height + 0.5; last++);
      end = -1;
      if (last === blocks.length) end = last - 1;
      else {
        cuts = cutsOf(blocks[last], joined);
        for (i = cuts.length - 1; i >= 0 && end < 0; i--)
          if (cuts[i].height <= height - (box(last).top - top)) end = split(last, cuts[i].n);
        while (end < 0 && --last >= start) {
          if (endsPair(last)) end = last;
          else if ((cuts = cutsOf(blocks[last], joined)).length) end = split(last, cuts[cuts.length - 1].n);
        }
      }
      if (end >= 0) pages.push([top - origin, box(end).bottom - origin]);
      else {
        for (last = start; end < 0; last++) {
          if ((cuts = cutsOf(blocks[last], joined)).length) end = split(last, cuts[0].n);
          else if (last === blocks.length - 1 || endsPair(last)) end = last;
        }
        cutByLines(blocks, start, end, origin, height);
      }
      start = end + 1;
    }
    if (!pages.length) pages.push([0, 0]);

    starts = [];
    each(text.querySelectorAll('[data-s]'), function (el) {
      var r = el.getClientRects()[0];
      if (r) starts.push({ n: +el.getAttribute('data-s'), y: (r.top + r.bottom) / 2 - origin });
    });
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
    text.style.top = -Math.floor(pages[page][0]) + 'px';
    clip.style.height = Math.ceil(pages[page][1]) - Math.floor(pages[page][0]) + 'px';
    following = hasPlace(page);
    if (following) ask(null);
    unmark();
  }

  function refresh() {
    $('where').textContent = 'Глава ' + chapter + ', ' + Math.floor(100 * first(page) / last) + ' %';
    var pair = selected && pairOf(selected), passage = !$('passage').hasAttribute('hidden');
    var marked = !!selected && !passage && !hook('busy'), question = !marked && !passage && asked === 'open' && !following;
    if (pair) $('pair-fix').href = '/pairs/' + pair.getAttribute('data-pair');
    setHidden($('pair-fix'), !pair);
    setHidden($('pair-here'), following);
    setHidden($('pair-close'), !$('sheet').hasAttribute('hidden'));  /* у открытой панели свой крестик */
    $('pair').className = 'pill' + ($('sheet').hasAttribute('hidden') ? '' : ' bare');
    setHidden($('pair'), !marked);
    setHidden($('return'), !question);
    setHidden($('where'), marked || question || passage);
    $('prev').disabled = page === 0 && chapter === 1;
    $('next').disabled = page === pages.length - 1 && chapter === chapters;
  }

  /* Вопрос о месте помнит вкладка, поэтому он переживает переход в соседнюю главу. */
  function ask(value) {
    asked = value;
    try {
      if (value) sessionStorage.setItem('ask:' + book, value); else sessionStorage.removeItem('ask:' + book);
    } catch (e) { /* вопрос живёт до конца главы */ }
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
    var redraw = hook('redraw');  /* отметка слова или отрывка возвращается после новой раскладки */
    turnTo(was ? pageOf(place.sentence) : pageOf(anchor));
    if (redraw) redraw();
    else if (mark) select(mark);
    else setHidden($('sheet'), !asking);  /* поворот экрана и загрузка шрифта не закрывают вопрос */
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
  function go(url, failed) {
    function leave() { location.href = url; }
    function stay() { if (failed) failed(); }
    if (pending) return send(function (ok) { if (ok) leave(); else stay(); });
    request('GET', '/ping', null, function (status) {
      if (status === 204) leave(); else { goOffline(); stay(); }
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
    Outbox.send();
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
    unmark();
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
        history.replaceState(null, '', location.pathname + '#at-' + first(page));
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
    $('marks').innerHTML = '';
    selected = 0;
    closeSheet();
    setHidden($('more'), true);
    setHidden($('passage'), true);
    hook('closed');
    refresh();
  }

  /* Закрашивает строки отмеченных предложений одного абзаца. Полосы касаются друг друга, просветов нет. */
  function paint(spans) {
    var rects = [];
    if (!spans.length) return;
    each(spans, function (el) {
      el.classList.add('sel');
      each(el.getClientRects(), function (r) { rects.push(r); });
    });
    paintLines(spans[0].parentNode, rects, '');
  }

  function paintLines(p, rects, cls) {
    var box = p.getBoundingClientRect(), base = text.getBoundingClientRect(), lh = 2 * half(p), rows = [], first = true, out = cls ? 1 : 4;  // фон слова не заходит на соседние знаки
    each(rects, function (r) {
      var k = Math.floor(((r.top + r.bottom) / 2 - box.top) / lh), row = rows[k];
      if (!r.width) return;
      if (!row) rows[k] = [r.left, r.right];
      else { row[0] = Math.min(row[0], r.left); row[1] = Math.max(row[1], r.right); }
    });
    each(rows, function (row, k) {
      if (!row) return;
      var bar = document.createElement('i'), top = Math.round(box.top - base.top + k * lh);
      bar.style.top = top + 'px';
      bar.style.height = Math.round(box.top - base.top + (k + 1) * lh) - top + 'px';
      bar.style.left = Math.floor(row[0] - base.left) - out + 'px';
      bar.style.width = Math.ceil(row[1] - row[0]) + 2 * out + 1 + 'px';
      bar.className = cls + (first ? ' first' : '') + (k === rows.length - 1 ? ' last' : '');
      first = false;
      $('marks').appendChild(bar);
    });
  }

  function onPage(el) {
    var base = text.getBoundingClientRect().top, rects = el.getClientRects();
    return rects.length > 0 && rects[0].bottom - base > pages[page][0] && rects[0].top - base >= pages[page][0] - 3 &&
      rects[rects.length - 1].bottom - base <= pages[page][1] + 3;
  }

  function paintGerman(from, to) {
    var groups = [], i, el;
    for (i = from; i <= to; i++) {
      el = $('s' + i);
      if (!el) continue;
      if (groups.length && groups[groups.length - 1][0].parentNode === el.parentNode) groups[groups.length - 1].push(el);
      else groups.push([el]);
    }
    each(groups, paint);
  }

  /* Отмечает отрывок вместе с переводом. Пара на краю отрывка отмечается целиком: у её предложений общий перевод. */
  function markPassage(from, to) {
    unmark();
    each(text.querySelectorAll('[data-pair]'), function (el) {
      if (+el.getAttribute('data-from') <= to && +el.getAttribute('data-to') >= from && !el.classList.contains('missing')) paint([el]);
    });
    paintGerman(from, to);
  }

  function select(n) {
    var pair = pairOf(n), missing;
    unmark();
    selected = n;
    paintGerman(pair ? +pair.getAttribute('data-from') : n, pair ? +pair.getAttribute('data-to') : n);
    if (pair) {
      missing = pair.classList.contains('missing');
      if (!missing) paint([pair]);
      if (missing) openSheet([node('p', 'В переводе этого предложения нет.')], $('s' + n));
      else if (!onPage(pair)) openSheet([node('p', pair.textContent, 'ru')], $('s' + n));
    }
    refresh();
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

  /* Панель не закрывает отмеченное место: в нижней половине экрана она открывается сверху. */
  function side(near) {
    var box = frame.getBoundingClientRect(), at = near && near.getClientRects()[0];
    return 'sheet' + (at && at.top > box.top + box.height / 2 ? ' above' : '');
  }

  /* parts стоят на одной линии с крестиком, rest под ними во всю ширину. */
  function openSheet(parts, near, cls, rest) {
    var sheet = $('sheet');
    $('sheet-body').innerHTML = $('sheet-rest').innerHTML = '';
    each(parts, function (el) { $('sheet-body').appendChild(el); });
    each(rest || [], function (el) { $('sheet-rest').appendChild(el); });
    sheet.className = cls ? 'sheet ' + cls : side(near);
    sheet.scrollTop = 0;
    setHidden($('more'), true);
    setHidden($('view'), true);
    setHidden(sheet, false);
  }

  function closeSheet() { setHidden($('sheet'), true); }

  /* near: место в тексте, которое сообщение не должно закрыть. */
  function note(words, undo, near) {
    clearTimeout(noteTimer);
    $('note').querySelector('span').textContent = words;
    $('note').className = side(near).replace('sheet', 'note');
    setHidden($('undo'), !undo);
    $('undo').onclick = function () { setHidden($('note'), true); undo(); };
    setHidden($('note'), false);
    noteTimer = setTimeout(function () { setHidden($('note'), true); }, 8000);
  }

  function lookPanel(open) {
    unmark();
    showChoices(null);
    setHidden($('view'), !open);
    $('look').setAttribute('aria-expanded', String(open));
  }

  /* Варианты настройки открываются в той же панели вместо полей. Системный список не даёт сделать строки крупными.
     chosenAt: второе касание подряд не открывает поле, которое оказалось под пальцем. */
  var choosing = null, chosenAt = 0;
  function showChoices(field) {
    var from = choosing;
    choosing = field;
    if (from) setHidden($(from.id + '-list'), true);
    if (field) setHidden($(field.id + '-list'), false);
    setHidden($('fields'), !!field);
    $('view-title').textContent = field ? field.querySelector('small').textContent : 'Вид';
    $('view').scrollTop = 0;
    if (field) $(field.id + '-list').querySelector('.main').focus();
    else if (from) from.focus();
  }

  /* Крестик закрывает сначала варианты, затем панель. */
  function closeLook() { if (choosing) showChoices(null); else lookPanel(false); }

  /* ---------------------------------------------------------------- действия читателя */

  $('prev').onclick = function () { turn(-1); };
  $('next').onclick = function () { turn(1); };
  $('look').onclick = function () { lookPanel($('view').hasAttribute('hidden')); };
  $('sheet-close').onclick = $('pair-close').onclick = $('more-close').onclick = $('passage-close').onclick = unmark;
  $('return-close').onclick = function () { ask('closed'); refresh(); };
  $('view-done').onclick = closeLook;
  each(document.querySelectorAll('[data-view]'), function (field) {
    var id = field.getAttribute('data-view'), choices = $(field.id + '-list').querySelectorAll('button');
    function show() {
      each(choices, function (el) {
        var on = el.getAttribute('data-value') === View.values[id];
        el.className = on ? 'button main' : 'button';
        el.setAttribute('aria-pressed', String(on));
        if (on) field.querySelector('span').textContent = el.textContent;
      });
    }
    field.onclick = function () {
      if (Date.now() - chosenAt > 400) showChoices(field);
    };
    each(choices, function (el) {
      el.onclick = function () {
        View.set(id, el.getAttribute('data-value'));
        show();
        showChoices(null);
        chosenAt = Date.now();
        relayout();
        whenFontsReady(relayout);
      };
    });
    show();
  });

  $('to-place').onclick = function () {
    if (place.chapter === chapter) turnTo(pageOf(place.sentence)); else go('/books/' + book);
  };
  $('from-here').onclick = $('pair-here').onclick = function () {
    var old = place, before = asked;
    setPlace(selected || first(page), chapter);
    following = true;
    ask(null);
    unmark();
    note('Теперь вы читаете отсюда', function () {
      setPlace(old.sentence, old.chapter);
      following = hasPlace(page);
      ask(following ? null : before);
      refresh();
    });
  };

  frame.onclick = function (e) {
    var el = e.target, box = frame.getBoundingClientRect(), x = (e.clientX - box.left) / box.width, n;
    if (window.getSelection && String(window.getSelection())) return;
    while (el && el !== frame && !el.hasAttribute('data-s') && !el.hasAttribute('data-pair')) el = el.parentNode;
    /* Край листает, но слово отмеченного предложения у края тоже можно открыть. */
    if (kindle && !hook('choosing') && !(el && el !== frame && el.hasAttribute('data-s') && el.classList.contains('sel')) &&
        (x < 0.15 || x > 0.85)) return turn(x < 0.5 ? -1 : 1);
    n = el && el !== frame ? +(el.getAttribute('data-s') || el.getAttribute('data-from')) : 0;
    if ((n || hook('choosing')) && hook('tap', n ? el : null, e.clientX, e.clientY)) return;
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
    if (hook('choosing')) return;  /* случайное движение пальца не теряет фразу, листают стрелки */
    if (Math.abs(dx) > 40 && Math.abs(dx) > 2 * Math.abs(dy)) { e.preventDefault(); turn(dx < 0 ? 1 : -1); }
  });

  document.onkeydown = function (e) {
    if (/^(INPUT|BUTTON|A)$/.test(e.target.tagName) && e.key === ' ') return;
    if (e.key === 'ArrowRight' || e.key === 'PageDown' || e.key === ' ') { e.preventDefault(); turn(1); }
    else if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); turn(-1); }
    else if (e.key === 'Escape') closeLook();
  };

  document.addEventListener('click', function (e) {
    var el = e.target;
    while (el && el.tagName !== 'A') el = el.parentNode;
    if (!el || !el.href || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    /* Крестик в оглавлении возвращает на ту же страницу книги. */
    if (/\/contents$/.test(el.href)) go(el.href + '?chapter=' + chapter + '&sentence=' + first(page), hooks.offlineContents);
    else go(el.href);
  });

  /* ---------------------------------------------------------------- открытие */

  function whenFontsReady(f) {
    if (!document.fonts || !document.fonts.ready) return setTimeout(f, 0);
    var done = false, once = function () { if (!done) { done = true; f(); } };
    document.fonts.ready.then(once);
    setTimeout(once, 3000);
  }

  function open() {
    var hash = location.hash, stored = null, n, mark = +data.markFrom;
    try { stored = JSON.parse(localStorage.getItem(KEY)); } catch (e) { /* памяти нет, место хранит сервер */ }
    var next = /^#next-(\d+)-(\d+)$/.exec(hash);  /* место, с которого читатель ушёл в эту главу */
    if (next || hash === '#last' || hash === '#first' || hash === '#jump') history.replaceState(null, '', location.pathname);
    try { asked = sessionStorage.getItem('ask:' + book); } catch (e) { /* вопрос живёт до конца главы */ }
    layout();
    if (stored && stored.sentence) {
      pending = stored;
      place = { sentence: stored.sentence, chapter: stored.chapter };
    }
    if (mark) turnTo(pageOf(mark));
    else if (hash === '#last') turnTo(pages.length - 1);
    else if ((n = /^#at-(\d+)$/.exec(hash))) turnTo(pageOf(+n[1]));
    else turnTo(place.chapter === chapter && !next && hash !== '#first' && hash !== '#jump' ? pageOf(place.sentence) : 0);
    if (mark) hook('opened', mark, +data.markTo);
    api.ready = true;
    if (hash === '#jump' && !following) {
      if (place.sentence === 1) follow();  /* книга не начата, возвращаться некуда */
      else { ask('open'); refresh(); }
    }
    if (next) {
      /* Если место успели сдвинуть с другого устройства, прежняя версия вызовет вопрос, где продолжать. */
      if (place.sentence !== +next[1]) {
        version = +next[2];
        place = { sentence: 0, chapter: chapter };
      }
      follow();
    } else if (pending) send(function (ok) {
      if (ok && place.chapter !== chapter && !hash && !mark) location.replace('/books/' + book);
    });
  }

  /* Страницу двигает только turnTo: поиск в браузере и переход к адресу не сдвигают её край. */
  each([frame, clip], function (el) { el.addEventListener('scroll', function () { el.scrollTop = 0; }); });
  window.addEventListener('resize', relayout);
  window.addEventListener('online', function () { if (offline) check(); });
  window.addEventListener('pageshow', function (e) { if (e.persisted) location.reload(); });
  if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener('loadingdone', relayout);
  api.ui = { frame: frame, text: text, book: book, chapter: chapter, kindle: kindle, $: $, each: each, setHidden: setHidden, node: node, button: button,
             note: note, request: request, go: go, goOffline: goOffline, openSheet: openSheet, side: side, select: select, unmark: unmark, refresh: refresh,
             pairOf: pairOf, paintLines: paintLines, markPassage: markPassage, pageOf: pageOf, turnTo: turnTo,
             selected: function () { return selected; }, toPlace: function () { $('to-place').onclick(); } };
  whenFontsReady(open);
  if ($('translation') && !$('translation').querySelector('a')) setTimeout(checkTranslation, 10000);
  return api;
})();
