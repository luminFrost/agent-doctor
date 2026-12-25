// 해결 계획 화면을 실제 브라우저(Electron)로 열어 체크박스를 눌렀을 때 위쪽 "내가 고른 것"이 바뀌는지 본다.
// 실행: npx electron tests/ui_check.cjs <fixplan.html>   (종료 코드 0 = 통과)
const { app, BrowserWindow } = require('electron');
app.whenReady().then(async () => {
  const w = new BrowserWindow({ show: false, width: 1200, height: 900 });
  await w.loadFile(process.argv[process.argv.length - 1]);
  const r = await w.webContents.executeJavaScript(`(function(){
    var q=function(id){var e=document.getElementById(id);return e?e.textContent:null};
    var b0={sel:q('sel-count'),lines:q('sel-lines'),save:q('sel-save'),list:(document.getElementById('todo')||{}).value};
    var boxes=[].slice.call(document.querySelectorAll('input.pick'));
    var hook=boxes.filter(function(x){return x.dataset.save>0})[0];
    var doc=boxes.filter(function(x){return x.dataset.lines>0})[0];
    if(hook)hook.click(); if(doc)doc.click();
    var b1={sel:q('sel-count'),lines:q('sel-lines'),save:q('sel-save'),list:(document.getElementById('todo')||{}).value};
    return JSON.stringify({n:boxes.length,b0:b0,b1:b1});
  })()`);
  const o = JSON.parse(r);
  const ok = o.n > 0 && o.b0.sel === '0' && o.b1.sel === '2' && o.b1.lines !== o.b0.lines && o.b1.save !== o.b0.save && (o.b1.list || '').split('\n').filter(Boolean).length >= 2;
  console.log(ok ? '통과' : '실패', JSON.stringify(o));
  app.exit(ok ? 0 : 1);
});
