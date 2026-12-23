/* Места чтения, которые ждут отправки, уходят с любой страницы. Место открытой книги отправляет reader.js. */
(function () {
  var frame = document.getElementById('frame'), open = frame ? frame.getAttribute('data-book') : '', keys = [], i;

  function send(key) {
    var book = key.slice(6), stored = localStorage.getItem(key), place, x = new XMLHttpRequest();
    if (book === open) return;
    try { place = JSON.parse(stored); } catch (e) { place = null; }
    if (!place) return;
    x.open('POST', '/books/' + book + '/place', true);
    x.setRequestHeader('Content-Type', 'application/json');
    x.onload = function () {
      var saved = null;
      try { saved = JSON.parse(x.responseText); } catch (e) { /* не ответ о месте чтения */ }
      /* 409 остаётся: где продолжать, читатель решит при открытии книги. */
      if (((x.status === 200 && saved) || x.status === 404) && localStorage.getItem(key) === stored) localStorage.removeItem(key);
    };
    x.send(JSON.stringify({ sentence: place.sentence, base: place.base }));
  }

  try {
    for (i = 0; i < localStorage.length; i++) if (localStorage.key(i).indexOf('place:') === 0) keys.push(localStorage.key(i));
    for (i = 0; i < keys.length; i++) send(keys[i]);
  } catch (e) { /* браузер не хранит данные */ }
})();
