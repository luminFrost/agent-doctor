// 의견: 틀림 표시와 보내기 화면. 무엇을 담는지는 app/feedback.js가 정하고, 화면은 고른 번호만 돌려준다
let FB = { ready: false, why: {}, marks: [], auto: [] };
let fbPics = [];                 // 줄여서 다시 그린 사진(JPEG). 찍은 곳 같은 숨은 정보는 이때 빠진다
const fbOff = new Set();         // 체크를 끈 것
let fbSending = false;
const FB_TEXT = 'fb-text', FB_MAX = 3, FB_SIDE = 1600, FB_SIZE = 1.05e6;
const fbMark = (key) => FB.marks.find((x) => x.key === key);
const fbName = { wrong: '틀림으로 표시', mismatch: '앞뒤가 안 맞음', error: '오류' };
const fbTake = (v) => { if (v && Array.isArray(v.marks) && Array.isArray(v.auto) && v.why) FB = v; };
const fbIn = (key) => { const m = fbMark(key); return `<button class="btn g" data-fb-open="1" aria-expanded="false">${m ? `틀림: ${esc(m.why)}` : '틀림'}</button>`; };
const fbBtn = (key) => `<span class="fbw" data-fb="${esc(key)}">${fbIn(key)}</span>`;
const fbOpen = () => go('feedback');

let fbFirst = true;
async function fbLoad(quiet) {
  if (fbFirst) { fbFirst = false; document.querySelector('#fb-text').value = String(keepGet(FB_TEXT, '') || ''); }      // 쓰다 만 의견
  fbTake(await window.api.feedbackView().catch(() => null));
  const n = FB.marks.length;
  document.querySelector('#nav-fb').hidden = !n;
  document.querySelector('#nav-fb').textContent = nf(n);
  if (!quiet || document.querySelector('#feedback').classList.contains('on')) fbDraw();
}
function fbDraw() {
  const xs = [...FB.marks, ...FB.auto];
  document.querySelector('#fb-h').textContent = xs.length ? `함께 보낼 진단 내용 ${nf(xs.filter((x) => !fbOff.has(x.id)).length)}건` : '함께 보낼 진단 내용';
  document.querySelector('#fb-items').innerHTML = xs.map((x) => `<div class="fb-i"><label><input type="checkbox" data-id="${esc(x.id)}"${fbOff.has(x.id) ? '' : ' checked'}> <b>${fbName[x.kind] || ''}: ${esc(x.title)}</b></label>${x.why ? `<div>까닭: ${esc(x.why)}</div>` : ''}${x.lines.map((l) => `<div>${esc(l)}</div>`).join('')}${x.key ? `<button class="btn g" data-drop="${esc(x.key)}">표시 삭제</button>` : ''}</div>`).join('')
    || '<div class="fb-i">담긴 것이 없습니다. 앱이 스스로 찾은 오류나 어긋난 값이 없습니다. 틀린 결과가 있으면 <b>검사 결과</b>나 <b>시간 분석</b>에서 <b>틀림</b>을 누르세요.</div>';
  document.querySelector('#fb-pics').innerHTML = fbPics.map((p, i) => `<span class="fb-p"><img src="data:image/jpeg;base64,${p}" alt="사진 ${i + 1}"><button data-pic="${i}" aria-label="사진 ${i + 1} 빼기">×</button></span>`).join('') + (fbPics.length < FB_MAX ? '<button class="fb-add" id="fb-add">+ 사진 추가</button>' : '');
  fbLock();
}
function fbLock() {
  const any = document.querySelector('#fb-text').value.trim() || fbPics.length || [...FB.marks, ...FB.auto].some((x) => !fbOff.has(x.id));
  document.querySelector('#fb-send').disabled = fbSending || !FB.ready || !any;
  document.querySelector('#fb-send').textContent = fbSending ? '보내는 중' : '보내기';
  if (!FB.ready) fbSay('이 버전에는 의견을 받는 곳이 아직 없습니다.');
}
const fbSay = (t, cls) => { const m = document.querySelector('#fb-msg'); m.textContent = t; m.className = t ? `st ${cls || ''}` : ''; };

async function fbShrink(file) {
  const url = await new Promise((r, no) => { const f = new FileReader(); f.onload = () => r(f.result); f.onerror = no; f.readAsDataURL(file); });
  const im = await new Promise((r, no) => { const i = new Image(); i.onload = () => r(i); i.onerror = () => no(new Error('못 엶')); i.src = url; });
  for (const [side, q] of [[FB_SIDE, 0.85], [FB_SIDE, 0.6], [1100, 0.6], [800, 0.5]]) {
    const k = Math.min(1, side / Math.max(im.width, im.height));
    const c = document.createElement('canvas'); c.width = Math.max(1, Math.round(im.width * k)); c.height = Math.max(1, Math.round(im.height * k));
    const x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height); x.drawImage(im, 0, 0, c.width, c.height);
    const b = c.toDataURL('image/jpeg', q).split(',')[1];
    if (b.length <= FB_SIZE) return b;
  }
  throw new Error('너무 큼');
}
async function fbAdd(files) {
  let bad = 0, over = 0;
  for (const f of files) {
    if (fbPics.length >= FB_MAX) { over += 1; continue; }
    try { const b = await fbShrink(f); if (fbPics.length < FB_MAX) fbPics.push(b); else over += 1; } catch { bad += 1; }
  }
  fbSay([bad && `사진 ${nf(bad)}장을 열지 못했습니다. PNG나 JPEG로 바꿔 넣어 주세요.`, over && `사진은 ${FB_MAX}장까지입니다.`].filter(Boolean).join(' '), bad ? 'bad' : '');
  fbDraw();
}
async function fbSend() {
  if (fbSending) return;
  const box = document.querySelector('#fb-text'), text = box.value, pics = fbPics.slice();
  const ids = [...FB.marks, ...FB.auto].filter((x) => !fbOff.has(x.id)).map((x) => x.id);
  fbSending = true; fbSay(''); fbLock();
  const r = await window.api.feedbackSend({ text, ids, pictures: pics }).catch(() => ({ ok: false, error: '보내지 못했습니다' }));
  fbSending = false;
  if (!r || !r.ok) { fbLock(); fbSay(`보내지 못했습니다: ${(r && r.error) || ''}. 쓴 내용은 그대로 있습니다. 잠시 뒤 다시 눌러 주세요.`, 'bad'); return; }
  if (box.value === text) { box.value = ''; keepSet(FB_TEXT, ''); }
  fbPics = fbPics.filter((p) => !pics.includes(p));
  fbTake(r.view); fbDraw(); await fbLoad(true);
  if (S) { renderRows(); renderGains(); }
  fbSay(`보냈습니다. 고맙습니다.${r.pictures < pics.length ? ` 사진 ${nf(pics.length - r.pictures)}장은 올라가지 않았습니다.` : ''}`, 'good');
}

document.addEventListener('click', async (e) => {
  const w = e.target.closest('.fbw');
  if (!w) return;
  const key = w.dataset.fb;
  if (e.target.closest('[data-fb-open]')) {
    if (w.querySelector('.fb-why')) { w.innerHTML = fbIn(key); return; }
    const m = fbMark(key);
    w.innerHTML = `${fbIn(key).replace('aria-expanded="false"', 'aria-expanded="true"')}<span class="fb-why">무엇이 틀렸나요? ${Object.entries(FB.why).map(([k, t]) => `<button data-why="${k}"${m && m.why === t ? ' class="on"' : ''}>${esc(t)}</button>`).join('')}${m ? '<button data-why="">표시 삭제</button>' : ''}</span>`;
    return;
  }
  const b = e.target.closest('[data-why]');
  if (b) {
    const r = await window.api.feedbackMark(key, b.dataset.why || null).catch(() => null);
    if (!r || !r.ok) { toast((r && r.error) || '표시하지 못했습니다'); return; }
    fbTake(r.view); await fbLoad(true);
    w.innerHTML = fbIn(key) + (b.dataset.why ? '<span class="fb-why">의견에 담았습니다. 아직 보내지 않았습니다. <button data-fb-go="1">의견 보기</button></span>' : '');
    return;
  }
  if (e.target.closest('[data-fb-go]')) fbOpen();
});
{
  const scr = document.querySelector('#feedback'), box = document.querySelector('#fb-text'), file = document.querySelector('#fb-file');
  box.addEventListener('input', () => { keepSet(FB_TEXT, box.value); fbLock(); });
  scr.addEventListener('change', (e) => { const id = e.target.dataset.id; if (!id) return; if (e.target.checked) fbOff.delete(id); else fbOff.add(id); document.querySelector('#fb-h').textContent = `함께 보낼 진단 내용 ${nf([...FB.marks, ...FB.auto].filter((x) => !fbOff.has(x.id)).length)}건`; fbLock(); });
  scr.addEventListener('click', async (e) => {
    if (e.target.id === 'fb-add') file.click();
    if (e.target.dataset.pic) { fbPics.splice(+e.target.dataset.pic, 1); fbDraw(); }
    if (e.target.dataset.drop) { const r = await window.api.feedbackMark(e.target.dataset.drop, null).catch(() => null); if (r && r.ok) { fbTake(r.view); await fbLoad(); if (S) { renderRows(); renderGains(); } } }
  });
  file.addEventListener('change', async () => { const xs = [...file.files]; file.value = ''; await fbAdd(xs); });
  scr.addEventListener('dragover', (e) => e.preventDefault());
  scr.addEventListener('drop', (e) => { e.preventDefault(); fbAdd([...e.dataTransfer.files]); });
  document.addEventListener('paste', (e) => { if (!scr.classList.contains('on')) return; const xs = [...((e.clipboardData || {}).files || [])]; if (xs.length) { e.preventDefault(); fbAdd(xs); } });
  document.querySelector('#fb-send').addEventListener('click', fbSend);
}
