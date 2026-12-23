/* Настройки вида. Хранятся в браузере устройства и применяются до появления текста. ES5: страницу открывает и Kindle. */
var View = (function () {
  var root = document.documentElement, KEY = 'view';
  var values = { bg: 'w', ff: 'literata', fs: '17', lh: '1.5', pd: '16', tr: 'show' };
  var fonts = { literata: 'Literata', ptserif: '"PT Serif"', golos: '"Golos Text"' };
  var k, saved;
  try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { saved = {}; }
  for (k in values) if (typeof saved[k] === 'string') values[k] = saved[k];

  function apply() {
    root.setAttribute('data-bg', values.bg);
    root.setAttribute('data-tr', values.tr);
    root.style.setProperty('--ff', fonts[values.ff] || 'Literata');
    root.style.setProperty('--fs', parseFloat(values.fs) + 'px');
    root.style.setProperty('--line-height', Math.round(parseFloat(values.fs) * parseFloat(values.lh)) + 'px');
    root.style.setProperty('--pd', parseFloat(values.pd) + 'px');
  }
  apply();
  return {
    values: values,
    set: function (key, value) {
      values[key] = value;
      try { localStorage.setItem(KEY, JSON.stringify(values)); } catch (e) { /* вид сохранится до закрытия страницы */ }
      apply();
    }
  };
})();
