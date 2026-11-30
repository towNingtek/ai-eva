// 過場（yillkid 2026-11-30，方案 C）：判斷中行星與提示、比對中提示、完成時連線依序畫出並顯示「完成」；
// 接回已完成的任務不重播；比較表在星圖上的對象顯示「在星圖中定位」。沿用 match-progress 的模擬後端。
// （以下說明沿用自 #232）：真實 overlay ＋ embed 頁，模擬後端每 1 秒推一次進度、共 12 秒。
// 桌機與手機（390×844）每 0.5 秒截圖：每個 2 秒區間畫面都要有變化；判斷中星球看得到、顆數隨進度增加；
// 步驟列在第一屏；沒有「更新進度」鈕；建議卡出現後第一張卡在視窗內。最後檢查 30 秒沒新進度的小字。
// 自己伺服 repo；Playwright 由 NODE_PATH 提供（找不到時退回 /tmp/pw/node_modules）。最後一行 PASS。
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');
let chromium;
try { ({chromium} = require('playwright')); } catch {
  try { ({chromium} = require('/tmp/pw/node_modules/playwright')); } catch {
    console.error('Playwright not found. Set NODE_PATH to a node_modules that has playwright.'); process.exit(2);
  }
}
const root = path.resolve(__dirname, '../..');
// 與 app/apps/match_analysis/embed_route.py 相同：live-match 才補 match-task.js 與 match-cards.js。
const inject = html => html.replace(/<\/body>(?![\s\S]*<\/body>)/,
  '<script src="./match-task.js?v=live-match"></script><script src="../tangle/match-cards.js?v=live-match"></script></body>');
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://localhost');
  if (url.pathname === '/') {
    res.setHeader('Content-Type', 'text/html');
    return res.end('<!doctype html><body><div id="root"></div><script src="/public/tangle-lab-overlay.js"></script></body>');
  }
  try {
    const file = path.join(root, decodeURIComponent(url.pathname));
    let bytes = await fs.readFile(file);
    if (url.pathname === '/public/workspace/embed.html' && url.searchParams.get('mode') === 'match'
        && url.searchParams.get('v') === 'live-match') bytes = inject(bytes.toString('utf8'));
    res.setHeader('Content-Type', file.endsWith('.js') ? 'text/javascript' : file.endsWith('.html') ? 'text/html' : 'application/octet-stream');
    res.end(bytes);
  } catch { res.writeHead(404); res.end(); }
});

// ── 模擬後端（與 task.py 的 _run／preview 同形）────────────────────────
const KEYS = {B1:'空間與場域',B2:'產品與生產',B3:'服務與體驗',B4:'內容與品牌',B5:'人才與專業',B6:'社群與關係',B7:'市場與通路',B8:'治理與平台'};
const ids = ['p-a', 'p-b', 'p-c', 'p-d', 'p-e'];
const names = {'p-a':'大庄社區','p-b':'農產合作社','p-c':'青年團隊','p-d':'導覽協會','p-e':'漁村工作室'};
const roles = {'p-a': {B2:'need', B4:'offer', B7:'need'}, 'p-b': {B2:'offer', B7:'offer'}, 'p-c': {B4:'need', B6:'offer'},
  'p-d': {B7:'need', B8:'offer'}, 'p-e': {B3:'offer'}};
const side = (pid, lit = true) => ({pid, name: names[pid], match: Object.fromEntries(Object.keys(KEYS).map(k =>
  [k, {role: lit && roles[pid][k] || 'none', evidence: lit && roles[pid][k] ? [`${names[pid]}：${KEYS[k]}`] : []}]))});
const projects = ids.map(uuid => ({uuid, name: names[uuid]}));
const targets = ids.slice(1);
const result = {demo: false, note: '本次真實判斷（測試資料）', keys: KEYS, a: 'p-a', not_evaluated: [], projects: ids.map(p => side(p)),
  pairs: targets.map(pb => ({pa: 'p-a', pb, pair: ['p-a', pb].sort().join('|'), status: 'EXPLORE', status_text: '可探索',
    relations: {}, counts: {complement: 1, third: 0, peer: 0}, next_question: null}))};
const cards = targets.map((t, i) => ({target: t, rank: i + 1, name: names[t],
  fields: {'為何推薦': `${names[t]}能補上通路`, '互補性': '高', '建議合作': '一起辦市集'}, '原文段落': [], '未評估': {}}));
const base = {task_id: 'task-232', projects, a: 'p-a', targets, min_targets: 2, max_targets: 4, result: null, error: null,
  cards: [], card_state: {}};
// 第 k 秒的快照：1–5 讀取、6–10 判斷、11 比對、12 完成＋建議卡
function at(k) {
  const progress = [], fetched = [], judged = [];
  for (let i = 1; i <= Math.min(k, 11); i++) {
    if (i <= 5) { fetched.push(ids[i - 1]); progress.push({uuid: ids[i - 1], name: names[ids[i - 1]], step: 'fetch'}); }
    else if (i <= 10) { judged.push(ids[i - 6]); progress.push({uuid: ids[i - 6], name: names[ids[i - 6]], step: 'judge'}); }
    else { progress.push({step: 'judged', count: 5}, {step: 'compare', count: 4}); }
  }
  if (k >= 12) return {...base, status: 'done', progress: [...progress, {step: 'cards', count: 4}], result, cards};
  const preview = fetched.length ? {demo: false, preview: true, keys: KEYS, a: 'p-a', pairs: [], total: 5,
    projects: fetched.map(p => ({...side(p, judged.includes(p)), judged: judged.includes(p)}))} : undefined;
  return {...base, status: 'running', progress, ...(preview ? {preview} : {})};
}


let browser;
(async () => {
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = `http://127.0.0.1:${server.address().port}`;
  browser = await chromium.launch();
  let checks = 0;
  const ok = (cond, msg) => { assert.ok(cond, msg); checks++; console.log('ok', msg); };
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
  const errors = []; page.on('pageerror', e => errors.push(e.message));
  await page.goto(origin);
  const push = (matchTask, update = true) => page.evaluate(args => window.dispatchEvent(new CustomEvent('chainlit-call-fn',
    {detail: {name: 'tangle_workspace', args}})), {mode: 'match', v: 'live-match', matchTask, ...(update ? {update: true} : {})});
  const panel = page.frameLocator('#tangle-ws iframe');
  const gal = async () => {
    for (let i = 0; i < 60; i++) {
      const el = await panel.locator('iframe[data-match-galaxy]').elementHandle({timeout: 300}).catch(() => null);
      const f = el && await el.contentFrame().catch(() => null);
      if (f && await f.evaluate(() => typeof P !== 'undefined' && !!document.getElementById('liveBanner') || document.documentElement.dataset.livePhase === 'done').catch(() => false)) return f;
      await page.waitForTimeout(150);
    }
    return null;
  };
  await push({...base, status: 'loading', progress: []}, false);
  await panel.locator('[data-match-task]').waitFor();

  // 1. 判斷中：讀到 5 案、判完 2 案 → 未判完的行星有「判斷中」光暈、上方提示寫進度
  await push(at(7));
  let g = await gal();
  ok(!!g, 'galaxy loads while judging');
  ok(await g.evaluate(() => document.documentElement.dataset.livePhase) === 'judging', 'phase = judging');
  const judging = await g.evaluate(() => document.querySelectorAll('[data-live-judging]').length);
  ok(judging >= 1, `unjudged planets show the judging halo (${judging})`);
  const b1 = await g.evaluate(() => document.getElementById('liveBanner')?.textContent || '');
  ok(b1.includes('正在判斷') && /（\d／\d）/.test(b1), `banner shows judging progress (${b1})`);

  // 2. 都判完、③④進行中 → 「正在比對互補」
  await push(at(11));
  await page.waitForTimeout(600);
  g = await gal();
  ok(await g.evaluate(() => document.documentElement.dataset.livePhase) === 'comparing', 'phase = comparing');
  ok((await g.evaluate(() => document.getElementById('liveBanner')?.textContent || '')).includes('比對互補'), 'banner says comparing');
  ok(await g.evaluate(() => document.querySelectorAll('[data-live-judging]').length) === 0, 'no judging halo once all are judged');
  ok(await g.evaluate(() => TRACKS.filter(t => !t.peer).length) === 0, 'no complementary links are drawn while still comparing');

  // 3. 完成 → 連線依序畫出，最後顯示「完成」
  await push(at(12));
  const src = await panel.locator('iframe[data-match-galaxy]').getAttribute('src').catch(() => '');
  for (let i = 0; i < 40 && !(await panel.locator('iframe[data-match-galaxy]').getAttribute('src')).includes('reveal=1'); i++) await page.waitForTimeout(100);
  ok((await panel.locator('iframe[data-match-galaxy]').getAttribute('src')).includes('reveal=1'), 'finishing a run asks the galaxy to play the reveal');
  g = await gal();
  const seen = new Set(); let maxRoutes = 0, sawPartial = false, final = '';
  for (let i = 0; i < 60; i++) {
    const st = await g.evaluate(() => ({n: window.LIVE_REVEAL ? LIVE_REVEAL.n : -1, total: BR.length,
      phase: document.getElementById('liveBanner')?.dataset.livePhase || 'gone', text: document.getElementById('liveBanner')?.textContent || ''})).catch(() => null);
    if (!st) break;
    seen.add(st.phase); if (st.n >= 0 && st.n < st.total) sawPartial = true; maxRoutes = st.total;
    if (st.phase === 'done') { final = st.text; break; }
    await page.waitForTimeout(150);
  }
  ok(seen.has('reveal'), 'reveal phase is shown');
  ok(sawPartial || maxRoutes === 0, 'links appear one by one (partial state observed)');
  ok(final.startsWith('完成'), `ends with 完成 (${final})`);
  // 結尾數字＝比較表（A 與各對象的 counts 加總），不是星圖上所有線
  const want = result.pairs.reduce((m, p) => ({c: m.c + p.counts.complement, t: m.t + p.counts.third, q: m.q + p.counts.peer}), {c: 0, t: 0, q: 0});
  ok(final.includes(`互補 ${want.c}`), `summary counts complements like the table (${final})`);
  ok(final.includes('有疑問可以在右邊問 Eva'), 'summary points to asking Eva on the right');

  // 聚焦後一定回得去：左上「← 回到總覽」、Esc、重設
  const focusOf = () => g.evaluate(() => focus);
  const focusOn = () => g.evaluate(() => { focus = P[1].id; syncMode(); draw(); });
  await focusOn();
  ok(await g.locator('#focusBack').isVisible(), 'focusing a planet shows ← 回到總覽');
  await g.locator('#focusBack').click();
  ok(await focusOf() === null && !(await g.locator('#focusBack').isVisible()), '← 回到總覽 returns to the overview and hides itself');
  await focusOn();
  await g.locator('body').press('Escape');
  ok(await focusOf() === null, 'Esc returns to the overview');
  // 鍵盤焦點在外層工作區時按 Esc（真實情況：剛按了比較表的「在星圖中定位」）
  await focusOn();
  await panel.locator('[data-match-show]').first().focus();
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);
  ok(await focusOf() === null, 'Esc pressed in the workspace also returns the galaxy to the overview');
  await focusOn();
  await g.locator('#zFit').click();
  ok(await focusOf() === null, 'reset (⛶) also returns to the overview');

  // 4. 比較表：在星圖上的對象顯示「在星圖中定位」，第 4 個沒畫上的才顯示「放進星圖」
  const labels = await panel.locator('[data-match-show]').allTextContents();
  ok(labels.filter(t => t === '在星圖中定位').length === 3 && labels.filter(t => t === '放進星圖').length === 1,
    `compare buttons match the galaxy right after finishing (${labels})`);

  // 4b. 問 Eva：送 ask_pair、按鈕旁提示答案在右邊、表格裡不再塞說明灰字
  await page.evaluate(() => { window.events = []; window.addEventListener('message', e => { if (e.data?.tangle) events.push(e.data.tangle); }); });
  const ask = panel.locator('[data-match-explain]').first();
  ok((await ask.textContent()) === '問 Eva', 'button is named 問 Eva');
  await ask.click();
  await page.waitForFunction(() => events.some(e => e.action === 'ask_pair' && e.pb));
  ok(true, '問 Eva sends ask_pair for that pair');
  ok((await panel.locator('[data-match-ask-sent]').first().textContent()).includes('Eva 在右邊回答'), 'hint says Eva answers on the right');
  ok(await panel.locator('[data-match-explanation]').count() === 0, 'no explanation text stuffed into the table');

  // 5. 接回已完成的任務（重新整理＝新頁面，第一個快照就是 done）→ 不重播
  const p2 = await browser.newPage({viewport: {width: 1440, height: 1000}});
  await p2.goto(origin);
  const push2 = (matchTask, update = true) => p2.evaluate(args => window.dispatchEvent(new CustomEvent('chainlit-call-fn',
    {detail: {name: 'tangle_workspace', args}})), {mode: 'match', v: 'live-match', matchTask, ...(update ? {update: true} : {})});
  const panel2 = p2.frameLocator('#tangle-ws iframe');
  await push2({...base, status: 'loading', progress: []}, false);
  await panel2.locator('[data-match-task]').waitFor();
  await push2(at(12));
  await panel2.locator('iframe[data-match-galaxy]').waitFor({state: 'attached'});
  ok(!(await panel2.locator('iframe[data-match-galaxy]').getAttribute('src')).includes('reveal=1'), 'resuming a finished task does not replay the reveal');
  await p2.close();

  ok(errors.length === 0, `no page errors (${errors.join('; ')})`);
  console.log(`${checks} checks`); console.log('PASS');
  await browser.close(); server.close();
})().catch(async e => { console.error(e); try { await browser?.close(); } catch {} server.close(); process.exit(1); });
