/* Слова, разбор и закладки на странице чтения. ES5: страницу открывает и Kindle.

   Первое нажатие отмечает предложение, это делает reader.js. Нажатие на слово отмеченного предложения открывает его перевод.
   word: отмеченное слово или фраза { n, from, to }, числа считают буквы предложения.
   waiting: что выбирают нажатия: 'phrase' слова фразы, 'passage' последнее предложение отрывка.
   Выбор накапливается: новое нажатие уточняет его. Сбрасывают выбор только крестик и перелистывание.
   turn: номер открытой панели. Ответ сервера для закрытой панели не показывается. */
(function () {
  var ui = Reader.ui, $ = ui.$, node = ui.node, button = ui.button, hooks = Reader.hooks;
  var WORD = /[A-Za-z0-9À-ÖØ-öø-ÿŒœŠšŽžŸ]+(?:['’\-][A-Za-z0-9À-ÖØ-öø-ÿŒœŠšŽžŸ]+)*/g;
  var word = null, waiting = null, start = 0, passage = null, opened = null, turn = 0, busy = false, keep = false, last = null;
  var DEVICE = ui.kindle ? 'на Kindle' : 'на этом устройстве';

  function sentence(n) { return $('s' + n).textContent; }
  function url(n, name) { return '/books/' + ui.book + '/sentences/' + n + '/' + name; }

  /* answer пуст, если сервер не ответил. */
  function ask(method, address, body, done) {
    ui.request(method, address, body, function (status, x) {
      var answer = null;
      try { answer = JSON.parse(x.responseText); } catch (e) { /* не ответ читалки */ }
      if (status === 200 && !answer) { location.href = '/login'; return; }
      if (!answer) ui.goOffline();
      done(answer, status);
    });
  }

  /* Спрашивает сервер о готовности, пока открыта эта панель. */
  function poll(address, mine, done) {
    setTimeout(function () {
      if (mine !== turn) return;
      ui.request('GET', address, null, function (status, x) {
        var answer = null;
        if (mine !== turn) return;
        try { answer = JSON.parse(x.responseText); } catch (e) { /* связь пропала, спросим ещё раз */ }
        if (!answer || answer.state === 'готовится') poll(address, mine, done); else done(answer);
      });
    }, ui.kindle ? 2000 : 1000);
  }

  function german(tag, text, cls) {
    var el = node(tag, text, cls);
    el.lang = 'de';
    return el;
  }

  function link(text, href) {
    var el = node('a', text, 'button');
    el.href = href;
    return el;
  }

  function group(parts) {
    var el = node('div', '', 'actions');
    ui.each(parts, function (x) { el.appendChild(x); });
    return el;
  }

  function show(parts, near, cls) {
    busy = true;
    ui.openSheet(parts.slice(0, 1), near, cls, parts.slice(1));
    ui.refresh();
  }

  /* ---------------------------------------------------------------- слово и фраза */

  function range(n, from, to) {
    var r = document.createRange(), letters = $('s' + n).firstChild;
    r.setStart(letters, from);
    r.setEnd(letters, to);
    return r;
  }

  function wordsOf(n) {
    var text = sentence(n), all = [], found;
    WORD.lastIndex = 0;
    while ((found = WORD.exec(text))) all.push({ n: n, from: found.index, to: found.index + found[0].length });
    return all;
  }

  /* Слово под пальцем, а между словами ближайшее. reach: как далеко от слова ещё можно нажать. */
  function wordAt(n, x, y, reach) {
    var best = null, near = reach || 1e9;
    ui.each(wordsOf(n), function (w) {
      ui.each(range(n, w.from, w.to).getClientRects(), function (r) {
        var dx = Math.max(r.left - x, 0, x - r.right), dy = Math.max(r.top - y, 0, y - r.bottom), far = dx + 3 * dy;
        if (far < near) { near = far; best = w; }
      });
    });
    return best;
  }

  function wordText() { return sentence(word.n).slice(word.from, word.to); }

  function entry() {
    return { book: ui.book, sentence: word.n, text: wordText(), example: sentence(word.n), source: $('title').textContent + ', глава ' + ui.chapter };
  }

  /* Отмечает слово заново, не трогая открытую панель. */
  function paintWord() {
    var w = word;
    keep = true;
    ui.select(w.n);
    keep = false;
    word = w;
    ui.paintLines($('s' + w.n).parentNode, range(w.n, w.from, w.to).getClientRects(), 'word');
  }

  /* ---------------------------------------------------------------- сбор фразы */

  function isPhrase(w) { return /\s/.test(sentence(w.n).slice(w.from, w.to)); }

  /* Фраза после нажатия на слово next. Слово снаружи продолжает её, крайнее слово уходит, на среднем фраза заканчивается. */
  function changed(old, next) {
    var inside, w = { n: old.n, from: old.from, to: old.to };
    if (next.from < old.from) w.from = next.from;
    else if (next.to > old.to) w.to = next.to;
    else {
      inside = wordsOf(old.n).filter(function (x) { return x.from >= old.from && x.to <= old.to; });
      if (inside.length < 2) return w;
      if (next.from === old.from) w.from = inside[1].from;
      else if (next.to === old.to) w.to = inside[inside.length - 2].to;
      else w.to = next.to;
    }
    return w;
  }

  /* Перевод запрашивает кнопка, а не каждое нажатие: слов во фразе может быть сколько угодно. */
  function collect(w) {
    turn++;
    busy = false;
    word = w;
    paintWord();
    waiting = 'phrase';
    ui.setHidden($('sheet'), true);
    bar('Перевести', function () { openWord(word); });
  }

  function startPhrase() {
    last = null;
    collect(word);
    ui.note('Нажимайте на слова, чтобы добавить их. Повторное нажатие убирает крайнее слово', null, range(word.n, word.from, word.to));
  }

  function tapPhrase(n, x, y) {
    var next = !n || n === word.n ? wordAt(word.n, x, y, n ? 0 : 40) : null, now = new Date().getTime(), twice;
    if (!next) {
      if (n) ui.note('Фраза собирается внутри одного предложения', null, range(word.n, word.from, word.to));
      return;
    }
    twice = last && last.from === next.from && now - last.at < 500;  /* двойное нажатие не убирает слово, которое само добавило */
    last = { from: next.from, at: now };
    ui.setHidden($('note'), true);
    if (!twice) collect(changed(word, next));
  }

  function openWord(next) {
    var mine, waits;
    word = next;
    waiting = null;
    paintWord();
    mine = ++turn;
    waits = Outbox.find('entry', entry());
    if (waits) return showWaiting(waits);
    showWord({ state: 'готовится' });
    lookUp(mine);
  }

  function lookUp(mine) {
    ask('POST', url(word.n, 'lookup'), { text: wordText() }, function (answer) {
      if (mine !== turn) return;
      if (!answer) return showWord({ state: 'нет связи' });
      showWord(answer);
      if (answer.state === 'готовится') poll(url(word.n, 'lookup') + '?text=' + encodeURIComponent(wordText()), mine, showWord);
    });
  }

  function showWord(found) {
    var parts = [german('h2', found.headword || wordText())], actions = [];
    if (found.state === 'готовится') parts.push(node('p', 'Ищем перевод…', 'hint'));
    else if (found.state === 'нет связи') parts.push(node('p', 'Нет связи с Mac mini. Если сохранить сейчас, перевод появится, когда связь вернётся.'));
    else if (found.state === 'готов') {
      parts.push(node('p', found.here));
      if (found.meaning) parts.push(node('p', 'Другие значения: ' + found.meaning, 'hint'));
      if (found.note) parts.push(node('p', found.note, 'hint'));
    } else parts.push(node('p', 'Языковая модель не ответила. ' + (found.entry ? 'Слово сохранено, перевод появится позже.' : 'Если сохранить сейчас, перевод появится позже.')));
    if (found.entry) actions.push(link('Открыть в словарике', '/words/' + found.entry));
    else actions.push(button('Сохранить', 'main', function () { saveWord(found); }));
    if (found.state === 'ошибка') actions.push(button('Повторить', '', function () { showWord({ state: 'готовится', entry: found.entry }); lookUp(turn); }));
    else actions.push(button(isPhrase(word) ? 'Изменить фразу' : 'Выбрать фразу', '', startPhrase));
    parts.push(group(actions));
    show(parts, range(word.n, word.from, word.to));
  }

  function saveWord(found) {
    var mine = turn, body = entry();
    save(body, function (answer, status) {
      if (answer) ui.note(status === 201 ? 'Сохранено в словарик' : 'Уже в словарике');
      if (mine !== turn) return;
      if (!answer) return showWaiting(Outbox.find('entry', body));
      found.entry = answer.id;
      if (found.state === 'готовится') ask('GET', url(body.sentence, 'lookup') + '?text=' + encodeURIComponent(body.text), null, function (now) {
        if (mine === turn && now) showWord(now);  /* опрос продолжается и сам покажет перевод */
      }); else showWord(found);
    });
  }

  /* Сохраняет запись, а без сети оставляет её на устройстве. */
  function save(body, done) {
    ask('POST', '/words', body, function (answer, status) {
      if (answer && answer.error) return ui.note(answer.error);
      if (!answer) Outbox.add('entry', body);
      done(answer, status);
    });
  }

  /* Запись ждёт отправки. Её можно исправить и удалить ещё до того, как вернётся связь. */
  function showWaiting(item) {
    var field = document.createElement('input'), label = node('label', 'Свой перевод');
    field.value = item.body.ru || '';
    label.appendChild(field);
    show([german('h2', item.body.text), node('p', 'Сохранено ' + DEVICE + '. Перевод появится, когда вернётся связь.'), label, group([
      button('Сохранить перевод', 'main', function () {
        item.body.ru = field.value;
        Outbox.write(item.key, item.body);
        ui.unmark();
        ui.note('Перевод сохранён ' + DEVICE);
      }),
      button('Удалить', '', function () {
        Outbox.remove(item.key);
        ui.unmark();
        ui.note('Запись удалена');
      })])], word && range(word.n, word.from, word.to));
  }

  /* ---------------------------------------------------------------- предложение */

  $('pair-save').onclick = function () {
    var n = ui.selected(), pair = ui.pairOf(n), body = { book: ui.book, sentence: n, whole: true, text: sentence(n),
      ru: pair ? pair.textContent : '', source: $('title').textContent + ', глава ' + ui.chapter };
    ui.unmark();
    if (Outbox.find('entry', body)) return ui.note('Предложение уже сохранено ' + DEVICE);
    save(body, function (answer, status) {
      if (!answer) ui.note('Предложение сохранено ' + DEVICE + ' и отправится, когда вернётся связь');
      else if (status !== 201) ui.note('Предложение уже в словарике');
      else ui.note(answer.state === 'сохранена' ? 'Предложение и перевод в словарике' : 'Предложение в словарике, перевод появится позже');
    });
  };

  $('pair-analysis').onclick = function () { openAnalysis(ui.selected(), false); };

  function openAnalysis(n, again) {
    var mine = ++turn;
    showAnalysis(n, { state: 'готовится' });
    ask('POST', url(n, 'analysis'), { again: again }, function (answer) {
      if (mine !== turn) return;
      showAnalysis(n, answer || { state: 'нет связи' });
      if (answer && answer.state === 'готовится') poll(url(n, 'analysis'), mine, function (ready) { showAnalysis(n, ready); });
    });
  }

  function showAnalysis(n, found) {
    var parts = [german('p', sentence(n), 'de')];
    function part(title, words) {
      if (!words) return;
      parts.push(node('h3', title));
      parts.push(node('p', words));
    }
    if (found.state === 'готовится') {
      parts.push(node('p', 'Готовим разбор. Можно закрыть его и читать дальше.', 'hint'));
      return show(parts, $('s' + n));
    }
    if (found.state === 'нет связи') {
      parts.push(node('p', 'Нет связи с Mac mini. Разбор откроется, когда она вернётся.'));
      return show(parts, $('s' + n));
    }
    if (found.state === 'ошибка') {
      parts.push(node('p', 'Языковая модель не ответила.'));
      parts.push(button('Повторить разбор', 'main', function () { openAnalysis(n, true); }));
      return show(parts, $('s' + n));
    }
    part('Буквально', found.literal);
    ui.each(found.idioms, function (idiom) {
      parts.push(node('h3', 'Устойчивое выражение'));
      parts.push(german('p', idiom.de, 'strong'));
      parts.push(node('p', idiom.meaning + (idiom.literal ? '. Буквально: ' + idiom.literal : '')));
      parts.push(button('Сохранить выражение', 'small', function () { saveIdiom(n, idiom); }));
    });
    part('Порядок слов', found.word_order);
    part('Отличие перевода', found.differences);
    parts.push(button('Сделать разбор заново', 'again', function () { openAnalysis(n, true); }));
    show(parts, null, 'full');
  }

  function saveIdiom(n, idiom) {
    save({ book: ui.book, sentence: n, text: idiom.de, ru: idiom.meaning, note: idiom.literal ? 'Буквально: ' + idiom.literal : '', example: sentence(n),
      source: $('title').textContent + ', глава ' + ui.chapter }, function (answer, status) {
      ui.note(!answer ? 'Выражение сохранено ' + DEVICE + ' и отправится, когда вернётся связь' : status === 201 ? 'Выражение в словарике' : 'Выражение уже в словарике');
    });
  }

  /* ---------------------------------------------------------------- закладки */

  $('pair-more').onclick = function () {
    busy = true;
    $('more').className = ui.side($('s' + ui.selected()));
    ui.setHidden($('sheet'), true);
    ui.setHidden($('more'), false);
    ui.refresh();
  };

  function saveBookmark(from, to) {
    var body = { book: ui.book, from: from, to: to, chapter: ui.chapter, words: sentence(from).slice(0, 90) };
    ui.unmark();
    if (Outbox.find('bookmark', body)) return ui.note('Закладка уже сохранена ' + DEVICE);
    ask('POST', '/bookmarks', body, function (answer, status) {
      if (!answer && status === 404) return;
      if (!answer) Outbox.add('bookmark', body);
      ui.note(!answer ? 'Закладка сохранена ' + DEVICE + ' и отправится, когда вернётся связь' : status === 201 ? 'Отрывок в закладках' : 'Такая закладка уже есть');
    });
  }

  $('mark-save').onclick = function () { var n = ui.selected(); saveBookmark(n, n); };

  $('mark-passage').onclick = function () {
    var n = ui.selected();
    ui.unmark();
    start = n;
    waiting = 'passage';
    ui.markPassage(n, n);
    ui.note('Нажмите на последнее предложение отрывка. Страницы можно листать');
  };

  function bar(main, action, second, other) {
    $('passage-main').textContent = main;
    $('passage-main').onclick = action;
    $('passage-second').textContent = second || '';
    $('passage-second').onclick = other || null;
    ui.setHidden($('passage-second'), !second);
    ui.setHidden($('passage'), false);
    ui.refresh();
  }

  function choosePassage(from, to) {
    ui.markPassage(from, to);
    passage = { from: from, to: to };
    bar('Сохранить закладку', function () { saveBookmark(from, to); });
  }

  /* Открытая закладка: отрывок отмечен, место чтения не меняется. */
  function openBookmark(from, to) {
    var data = ui.frame.dataset, learned = data.markLearned === '1', id = data.mark;
    ui.markPassage(from, to);
    opened = { from: from, to: to };
    bar('К месту чтения', function () { ui.unmark(); ui.toPlace(); }, id && (learned ? 'Повторить снова' : 'Освоено'), function () {
      ui.request('POST', '/bookmarks/' + id, learned ? {} : { learned: 1 }, function (status) {
        if (status === 0 || status >= 500) { ui.goOffline(); return ui.note('Нет связи с Mac mini. Закладка не изменилась'); }
        data.markLearned = learned ? '0' : '1';
        ui.unmark();
        ui.note(learned ? 'Закладка снова ждёт повторения' : 'Закладка освоена');
      });
    });
  }

  /* Оглавление без сети не открывается. Закладки, которые ждут отправки, доступны прямо здесь. */
  hooks.offlineContents = function () {
    var mine = Outbox.list('bookmark').filter(function (x) { return x.body.book === ui.book; }), parts;
    if (!mine.length) return;
    ui.unmark();
    parts = [node('h2', 'Закладки ждут отправки')];
    ui.each(mine, function (item) {
      var here = item.body.chapter === ui.chapter;
      parts.push(german('p', item.body.words));
      if (!here) parts.push(node('p', 'Глава ' + item.body.chapter + ' откроется, когда вернётся связь', 'hint'));
      parts.push(group((here ? [button('Открыть', 'main', function () {
        ui.turnTo(ui.pageOf(item.body.from));
        openBookmark(item.body.from, item.body.to);
      })] : []).concat(button('Удалить', '', function () { Outbox.remove(item.key); ui.unmark(); ui.note('Закладка удалена'); }))));
    });
    show(parts);
  };

  /* ---------------------------------------------------------------- связь с reader.js */

  hooks.opened = openBookmark;
  hooks.busy = function () { return busy; };
  hooks.choosing = function () { return waiting === 'phrase'; };

  /* true: нажатие обработано здесь. */
  hooks.tap = function (el, x, y) {
    var n = el ? +el.getAttribute('data-s') : 0, next;
    if (waiting === 'phrase') {
      tapPhrase(n || (el ? -1 : 0), x, y);
      return true;
    }
    if (!el) return false;
    if (waiting === 'passage' || passage) {
      n = n || +el.getAttribute('data-from');
      choosePassage(Math.min(start, n), Math.max(start, n));
      waiting = null;
      return true;
    }
    if (!n || !ui.selected() || !el.classList.contains('sel')) return false;
    next = wordAt(n, x, y);
    if (!next) return false;
    if (word && word.n === n && isPhrase(word)) { last = null; collect(changed(word, next)); }
    else openWord(next);
    return true;
  };

  /* reader.js снял отметки: читатель закрыл панель, перелистнул страницу или отметил другое предложение. */
  hooks.closed = function () {
    if (keep) return;
    turn++;
    busy = false;
    word = passage = opened = null;
    if (waiting === 'phrase') waiting = null;
  };

  /* Возвращает отметку после новой раскладки: загрузились шрифты или повернулся экран. */
  hooks.redraw = function () {
    var w = word, p = passage, o = opened, mine = turn, wasBusy = busy, open = !$('sheet').hasAttribute('hidden'), wait = waiting;
    if (w && wait === 'phrase') return function () { collect(w); };
    if (w) return function () {
      word = w;
      paintWord();
      turn = mine;
      busy = wasBusy;
      waiting = wait;
      ui.setHidden($('sheet'), !open);
      ui.refresh();
    };
    if (p) return function () { choosePassage(p.from, p.to); };
    if (o) return function () { openBookmark(o.from, o.to); };
    return null;
  };

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') waiting = null;
  });
})();
