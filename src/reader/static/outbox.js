/* Записи и закладки, сохранённые без сети. Ждут в памяти браузера и уходят с любой страницы читалки. ES5: страницу открывает и Kindle.
   Повторная отправка безопасна: сервер узнаёт запись по предложению и тексту. */
var Outbox = (function () {
  var URLS = { entry: '/words', bookmark: '/bookmarks' }, memory = {}, sending = false;

  function keys() {
    var found = {}, k, i;
    for (k in memory) found[k] = 1;
    try {
      for (i = 0; i < localStorage.length; i++) if (/^(entry|bookmark):/.test(localStorage.key(i))) found[localStorage.key(i)] = 1;
    } catch (e) { /* браузер не хранит данные, остаётся память страницы */ }
    return Object.keys(found).sort();
  }

  function read(key) {
    var stored = null;
    try { stored = localStorage.getItem(key); } catch (e) { /* остаётся память страницы */ }
    return stored || memory[key] || null;
  }

  function write(key, body) {
    var text = JSON.stringify(body);
    try { localStorage.setItem(key, text); delete memory[key]; } catch (e) { memory[key] = text; }
  }

  function remove(key) {
    delete memory[key];
    try { localStorage.removeItem(key); } catch (e) { /* ключа там нет */ }
  }

  function same(a, b) {
    return a.book === b.book && a.sentence === b.sentence && a.text === b.text && a.from === b.from && a.to === b.to && !a.whole === !b.whole;
  }

  function list(kind) {
    var found = [];
    keys().forEach(function (key) {
      if (key.indexOf(kind + ':') !== 0) return;
      try { found.push({ key: key, body: JSON.parse(read(key)) }); } catch (e) { remove(key); }
    });
    return found;
  }

  function find(kind, body) {
    return list(kind).filter(function (x) { return same(x.body, body); })[0] || null;
  }

  function add(kind, body) {
    var key;
    if (find(kind, body)) return false;
    key = kind + ':' + new Date().getTime() + '-' + Math.floor(Math.random() * 1e6);
    write(key, body);
    return true;
  }

  function send() {
    var waiting = keys();
    if (sending || !waiting.length) return;
    sending = true;
    (function next() {
      var key = waiting.shift(), text = key && read(key), x;
      if (!key) { sending = false; return; }
      if (!text) return next();
      x = new XMLHttpRequest();
      x.open('POST', URLS[key.split(':')[0]], true);
      x.timeout = 8000;
      x.setRequestHeader('Content-Type', 'application/json');
      x.onload = function () {
        var answer = null;
        try { answer = JSON.parse(x.responseText); } catch (e) { /* не ответ читалки */ }
        /* 404: книгу удалили, закладка больше никуда не ведёт. */
        if ((answer && x.status < 500) || x.status === 404) { if (read(key) === text) remove(key); next(); } else sending = false;
      };
      x.onerror = x.ontimeout = function () { sending = false; };
      x.send(text);
    })();
  }

  send();
  return { add: add, find: find, list: list, write: write, remove: remove, send: send };
})();
