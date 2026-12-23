#!/usr/bin/env python3
"""Проверка браузера Kindle для читалки немецких книг.

Запуск на Mac mini:  python3 kindle-check.py
Kindle и Mac mini должны быть в одной домашней сети Wi-Fi.
Программа печатает адрес для Kindle и пишет ответы в kindle-result.json рядом с собой.
Остановить: Ctrl+C. Сторонние библиотеки не нужны.
"""
import json
import socket
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8781
RESULT = Path(__file__).resolve().with_name("kindle-result.json")

# Страница написана на старом JavaScript (ES5): она должна работать и в слабом браузере.
PAGE = r"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Проверка Kindle</title>
<style>
body{margin:0;padding:14px;font:20px/1.45 Georgia,serif;color:#000;background:#fff}
h1{font-size:26px;margin:0 0 8px}h2{font-size:22px;margin:26px 0 6px}
p{margin:6px 0}button{font:inherit;padding:10px 16px;margin:6px 6px 6px 0;border:2px solid #000;background:#fff;color:#000}
.box{border:2px solid #000;padding:12px;margin:8px 0}
.w{padding:2px 0}.on{background:#000;color:#fff}
#pager{height:260px;overflow:hidden;border:2px solid #000;padding:0}
#flow{height:260px;-webkit-column-gap:0;column-gap:0}
#flow p{margin:0;padding:8px 14px}
.res{font-weight:bold}#sum{word-wrap:break-word;word-break:break-all}
</style></head><body>
<h1>Проверка браузера Kindle</h1>
<p>Выполните шесть шагов сверху вниз. Ответы сами сохраняются на Mac mini.</p>
<p>Связь с Mac mini: <span class="res" id="net">проверяется</span></p>

<h2>1. Нажмите на слово Ungeziefer</h2>
<div class="box" id="words">Als Gregor Samsa eines Morgens aus unruhigen Träumen erwachte, fand er sich in seinem Bett zu einem ungeheueren Ungeziefer verwandelt.</div>
<p class="res" id="r1">Ждём нажатия</p>

<h2>2. Отметьте фразу</h2>
<p>Удерживайте палец на слове ниже, затем растяните выделение на несколько слов. Если не получается, нажмите кнопку.</p>
<div class="box" id="phrase">Es war kein Traum. Sein Zimmer lag ruhig zwischen den vier wohlbekannten Wänden.</div>
<button id="b2">Не получается</button>
<p class="res" id="r2">Ждём выделения</p>

<h2>3. Полистайте страницы</h2>
<p>Нажмите «Дальше» пять раз.</p>
<div id="pager"><div id="flow"></div></div>
<button id="prev">Назад</button><button id="next">Дальше</button>
<p class="res" id="r3">Страница 1</p>

<h2>4. Оцените текст</h2>
<p>Прочтите строку: ä ö ü ß Ä Ö Ü »Was ist?« «Что это?» ё Ё й.</p>
<button class="q" data-k="glyphs" data-v="да">Все буквы видны</button><button class="q" data-k="glyphs" data-v="нет">Есть пустые места</button>
<p class="res" id="r4">Ждём ответа</p>

<h2>5. Память после перезагрузки</h2>
<p>Нажмите кнопку. Страница откроется заново, вернитесь к этому шагу.</p>
<button id="b5">Перезагрузить страницу</button>
<p class="res" id="r5">Ждём перезагрузки</p>

<h2>6. Работа без сети</h2>
<p>Включите на Kindle режим полёта и вернитесь на эту страницу. Нажмите «Проверить без сети». Затем выключите режим полёта и нажмите «Отправить ответы».</p>
<button id="b6">Проверить без сети</button><button id="send">Отправить ответы</button>
<p class="res" id="r6">Ждём проверки</p>

<h2>Итог</h2>
<p>Если связь не вернулась, сфотографируйте этот текст.</p>
<div class="box" id="sum"></div>

<script>
var KEY='kindle-check',R={};
function $(i){return document.getElementById(i)}
function text(i,t){$(i).firstChild?$(i).firstChild.nodeValue=t:$(i).appendChild(document.createTextNode(t))}
function has(f){try{return !!f()}catch(e){return false}}
function syntax(code){try{new Function(code);return true}catch(e){return false}}
function store(){try{localStorage.setItem(KEY,JSON.stringify(R));return true}catch(e){return false}}
function summary(){var o=[],k;for(k in R)o.push(k+': '+(typeof R[k]==='object'?JSON.stringify(R[k]):R[k]));text('sum',o.join('; '))}
function send(cb){
  var x=new XMLHttpRequest();
  x.onreadystatechange=function(){if(x.readyState===4){var ok=x.status===200;text('net',ok?'есть':'нет');if(cb)cb(ok)}};
  x.open('POST','/result',true);x.timeout=8000;x.setRequestHeader('Content-Type','application/json');
  try{x.send(JSON.stringify(R))}catch(e){text('net','нет');if(cb)cb(false)}
}
function put(k,v){R[k]=v;store();summary();send()}

/* ответы прошлой загрузки: по ним видно, хранит ли браузер данные */
var old=null;try{old=JSON.parse(localStorage.getItem(KEY)||'null')}catch(e){}
if(old)R=old;
if(location.search.indexOf('reload=')>0){
  R.storageAfterReload=!!old;R.cookieAfterReload=document.cookie.indexOf('kc=1')>=0;
  text('r5',(old?'Память сохранилась':'Память не сохранилась')+', '+(R.cookieAfterReload?'вход сохранится':'вход не сохранится'));
}
if(old){if(R.tap)text('r1','Уже сделано');if('selection' in R)text('r2','Уже сделано');if(R.paging)text('r3','Уже сделано');if(R.glyphs)text('r4','Уже сделано')}
R.userAgent=navigator.userAgent;
R.screen={w:window.innerWidth,h:window.innerHeight,sw:screen.width,sh:screen.height,dpr:window.devicePixelRatio||1};
var st=document.documentElement.style,a=document.createElement('audio');
R.can={
  touch:'ontouchstart' in window,pointer:'onpointerdown' in window,
  storage:store(),cookies:navigator.cookieEnabled===true,
  fetch:'fetch' in window,promise:'Promise' in window,indexedDB:has(function(){return window.indexedDB}),
  serviceWorker:'serviceWorker' in navigator,
  letConst:syntax('let a=1;const b=a'),arrows:syntax('var f=(a)=>a'),asyncAwait:syntax('async function f(){await 1}'),
  optionalChaining:syntax('var a={};a?.b'),
  columns:'columnWidth' in st||'webkitColumnWidth' in st,flex:'flex' in st||'webkitFlex' in st,grid:'gridTemplateColumns' in st,
  cssVars:has(function(){return CSS.supports('color','var(--a)')}),
  caretFromPoint:!!(document.caretRangeFromPoint||document.caretPositionFromPoint),
  selection:has(function(){return window.getSelection}),
  mp3:a.canPlayType?a.canPlayType('audio/mpeg'):'',m4b:a.canPlayType?a.canPlayType('audio/mp4'):''
};
document.cookie='kc=1; max-age=31536000; path=/';

/* 1. слово под пальцем: через точку нажатия, запасной путь через отдельные элементы */
function wordAt(e){
  var r=null,p;
  if(document.caretRangeFromPoint)r=document.caretRangeFromPoint(e.clientX,e.clientY);
  else if(document.caretPositionFromPoint){p=document.caretPositionFromPoint(e.clientX,e.clientY);if(p)r={startContainer:p.offsetNode,startOffset:p.offset}}
  if(!r||r.startContainer.nodeType!==3)return '';
  var t=r.startContainer.nodeValue,s=r.startOffset,f=s,re=/[A-Za-zÄÖÜäöüß]/;
  while(s>0&&re.test(t.charAt(s-1)))s--;while(f<t.length&&re.test(t.charAt(f)))f++;
  return t.slice(s,f);
}
var parts=$('words').firstChild.nodeValue.split(' '),i,sp;
$('words').innerHTML='';
for(i=0;i<parts.length;i++){sp=document.createElement('span');sp.className='w';sp.appendChild(document.createTextNode(parts[i]));$('words').appendChild(sp);$('words').appendChild(document.createTextNode(' '))}
$('words').onclick=function(e){
  var byPoint=wordAt(e),t=e.target,bySpan=t.className.indexOf('w')===0?t.firstChild.nodeValue:'',n=$('words').children,j;
  for(j=0;j<n.length;j++)n[j].className='w';
  if(bySpan)t.className='w on';
  text('r1','По точке: '+(byPoint||'ничего')+'. По элементу: '+(bySpan||'ничего')+'.');
  put('tap',{point:byPoint,span:bySpan});
};

/* 2. выделение фразы */
var selTimer;
document.addEventListener('selectionchange',function(){
  clearTimeout(selTimer);selTimer=setTimeout(function(){
    var s=String(window.getSelection());if(s.length<3)return;
    text('r2','Отмечено: '+s);put('selection',s);
  },700);
});
$('b2').onclick=function(){text('r2','Записано: выделить фразу не получается');put('selection',false)};

/* 3. листание колонками и время ответа */
var flow='',page=0,pages=1,turns=[];
for(i=1;i<=24;i++)flow+='<p>'+i+'. Es war kein Traum. Это был не сон. Sein Zimmer lag ruhig zwischen den vier Wänden. Комната тихо лежала в четырёх стенах.</p>';
$('flow').innerHTML=flow;
function layout(){var w=$('pager').clientWidth;$('flow').style.webkitColumnWidth=w+'px';$('flow').style.columnWidth=w+'px';pages=Math.max(1,Math.round($('flow').scrollWidth/w))}
function turn(d){
  var t=new Date().getTime();page=Math.max(0,Math.min(pages-1,page+d));
  $('pager').scrollLeft=page*$('pager').clientWidth;
  setTimeout(function(){
    turns.push(new Date().getTime()-t);
    text('r3','Страница '+(page+1)+' из '+pages);
    if(turns.length>=5)put('paging',{pages:pages,scrolled:$('pager').scrollLeft>0,ms:turns.slice(-5)});
  },0);
}
layout();$('next').onclick=function(){turn(1)};$('prev').onclick=function(){turn(-1)};

/* 4. буквы */
var q=document.querySelectorAll('.q');
for(i=0;i<q.length;i++)q[i].onclick=function(){text('r4','Записано: '+this.firstChild.nodeValue.toLowerCase());put(this.getAttribute('data-k'),this.getAttribute('data-v'))};

/* 5. перезагрузка */
$('b5').onclick=function(){store();location.href='/?reload='+new Date().getTime()+'#b5'};

/* 6. без сети страница должна остаться живой, а ответы уйти позже */
$('b6').onclick=function(){
  text('r6','Проверяем связь');
  send(function(ok){
    R.offline=ok?'сеть была включена':{pageAlive:true,stored:store()};store();summary();
    text('r6',ok?'Сеть ещё включена. Включите режим полёта и повторите.':'Страница работает без сети. Выключите режим полёта и отправьте ответы.');
  });
};
$('send').onclick=function(){send(function(ok){text('r6',ok?'Ответы на Mac mini. Проверка закончена.':'Связи нет. Подождите минуту и нажмите ещё раз.')})};

summary();send();
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, body=b"", ctype="text/plain; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] == "/":
            print(time.strftime("%H:%M:%S"), "страницу открыло устройство", self.client_address[0], flush=True)
            return self.reply(200, PAGE.encode(), "text/html; charset=utf-8")
        self.reply(404)

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if self.path != "/result" or not 0 < size <= 100_000:
            return self.reply(400)
        try:
            data = json.loads(self.rfile.read(size))
        except ValueError:
            return self.reply(400)
        RESULT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        steps = [k for k in ("tap", "selection", "paging", "glyphs", "storageAfterReload", "offline") if k in data]
        print(time.strftime("%H:%M:%S"), f"ответы сохранены, выполнено шагов: {len(steps)} из 6", flush=True)
        self.reply(200, b"ok")


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.168.0.1", 9))  # пакет не уходит, система только выбирает адрес
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


if __name__ == "__main__":
    try:
        server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    except OSError as error:
        sys.exit(f"Порт {PORT} занят ({error}). Запустите с другим номером: python3 kindle-check.py 8791")
    print(f"Откройте в браузере Kindle: http://{lan_ip()}:{PORT}\nОтветы: {RESULT}\nОстановить: Ctrl+C", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
