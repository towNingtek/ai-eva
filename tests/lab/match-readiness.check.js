// #238 媒合準備度瀏覽器契約：選好 A 先看資料夠不夠（五項 ✅／⚠／？）。
// MVP 1.5 紅框 1、2（#294、#295，yillkid 2026-12-14）：拿掉「先直接媒合」；需要／能提供沒寫或負責人不齊全 →
// 開始鈕停用並說明原因；只是不夠具體 → 可以開始。「回答幾個問題」一次一題（最多 5 題）＋問要不要補進計畫理念。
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
// 與 app/apps/match_analysis/embed_route.py 相同的規則：只有 mode=match&v=live-match 才補 match-task.js。
const inject = html => html.includes('match-task.js') ? html
  : html.replace(/<\/body>(?![\s\S]*<\/body>)/, '<script src="./match-task.js?v=live-match"></script></body>');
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


const ids = ['low-a', 'full-a', 'p-b', 'p-c', 'p-d'];
const names = {'low-a': '資料少的 A', 'full-a': '資料齊的 A', 'p-b': '對象 B', 'p-c': '對象 C', 'p-d': '對象 D'};
const projects = ids.map(uuid => ({uuid, name: names[uuid]}));
const LABEL = {offer: '你能提供什麼', need: '你需要什麼', scale: '規模與時間', collab: '想怎麼合作', issue: '想解決的議題與服務對象'};
const STATE = {ok: '足夠', vague: '不夠具體', missing: '還沒寫'};
const ICON = {ok: '✅', vague: '⚠', missing: '？'};
const item = (key, state) => ({key, state, label: LABEL[key], icon: ICON[state], state_text: STATE[state]});
const texts = {hint: '資料不夠也可以直接媒合；補完推薦會更準', complete: '資料完整，可以開始', ask: '回答幾個問題（約 2 分鐘）',
  skip: '先直接媒合', other: '其他（自己寫）', stop: '先停在這', consent: '要不要補進計畫理念（不會改原本寫的）'};
// 與 app/matching/readiness.build 產生的形狀相同
// LOW：需要「不夠具體」→ 不擋（gate 通過）
const LOW = {a: 'low-a', state: 'ready', complete: false, texts, gate: {blocked: false, reasons: []},
  items: [item('offer', 'ok'), item('need', 'vague'), item('scale', 'missing'), item('collab', 'missing'), item('issue', 'missing')],
  questions: [
    {key: 'need', text: '你最需要對方幫忙的是哪一種？', options: ['資金或資源', '專業人才', '行銷與通路', '場地'], write_label: '你需要什麼'},
    {key: 'scale', text: '這個計畫大概的規模與時間？', options: ['小型試辦（3 個月內）', '一年期計畫', '長期經營（一年以上）'], write_label: '規模與時間'},
    {key: 'collab', text: '你想怎麼跟對方合作？', options: ['共同辦活動', '資源互換', '長期夥伴關係', '一起爭取計畫']},
  ]};
const FULL = {a: 'full-a', state: 'ready', complete: true, texts, questions: [], gate: {blocked: false, reasons: []},
  items: ['offer', 'need', 'scale', 'collab', 'issue'].map(k => item(k, 'ok'))};
// NONEED：需要「還沒寫」→ 擋（#294 K1）
const NONEED = {...LOW, gate: {blocked: true, reasons: ['need_missing']},
  items: [item('offer', 'ok'), item('need', 'missing'), item('scale', 'missing'), item('collab', 'missing'), item('issue', 'missing')]};
// OWNER：負責人帳號不齊全 → 擋（#294 K4）
const OWNER = {...FULL, complete: false, gate: {blocked: true, reasons: ['owner'], owner_issues: ['no_email']}};

(async () => {
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const browser = await chromium.launch();
  let checks = 0;
  const ok = (cond, msg) => { assert.ok(cond, msg); checks++; console.log('ok', msg); };
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(`http://127.0.0.1:${server.address().port}`);
    await page.evaluate(() => {
      window.events = [];
      window.addEventListener('message', e => { if (e.data?.tangle) events.push(e.data.tangle); });
    });
    const call = args => page.evaluate(args => window.dispatchEvent(new CustomEvent('chainlit-call-fn', {detail: {name: 'tangle_workspace', args}})), args);
    const push = (matchTask, update = true) => call({mode: 'match', v: 'live-match', matchTask, ...(update ? {update: true} : {})});
    const evs = action => page.evaluate(action => events.filter(e => e.action === action), action);
    const waitAction = (action, n = 1) => page.waitForFunction(([a, n]) => events.filter(e => e.action === a).length >= n, [action, n]);
    const base = {task_id: 'task-r', projects: [], a: null, targets: [], min_targets: 2, max_targets: 4, progress: [], result: null, error: null};
    const sel = extra => ({...base, status: 'select', projects, initiable: ['low-a', 'full-a'], gated: true, ...extra});

    await push({...base, status: 'loading'}, false);
    const panel = page.frameLocator('#tangle-ws iframe');
    await panel.locator('[data-match-task]').waitFor();
    await waitAction('get');

    // 1. 選好 A 的當下就向伺服器要準備度
    await push(sel());
    await panel.locator('[data-match-a]').selectOption('low-a');
    await page.waitForFunction(() => events.some(e => e.action === 'readiness' && e.a === 'low-a'));
    const rq = (await evs('readiness')).find(e => e.a === 'low-a');
    assert.deepEqual(rq, {kind: 'match_task', action: 'readiness', task_id: 'task-r', a: 'low-a'});
    ok(true, 'picking A sends a readiness request for that A');

    // 2. 資料少的 A（需要不夠具體）：五項 + 「回答幾個問題」；沒有「先直接媒合」；不擋開始
    await push(sel({readiness: LOW}));
    const box = panel.locator('[data-match-readiness]');
    await box.locator('[data-match-ready]').first().waitFor();
    const rows = await box.locator('[data-match-ready]').evaluateAll(ls => ls.map(l => [l.dataset.matchReady, l.dataset.state, l.textContent]));
    ok(rows.map(r => r[0]).join() === 'offer,need,scale,collab,issue', `five readiness items (${rows.map(r => r[0])})`);
    ok(rows.every(([k, st, t]) => t.includes(LABEL[k]) && t.includes(ICON[st]) && t.includes(STATE[st])),
      `each item shows icon + label + state (${rows.map(r => r[2]).join(' / ')})`);
    ok((await box.locator('[data-match-ready-ask]').textContent()).includes('回答幾個問題（約 2 分鐘）'), 'button: answer a few questions');
    ok(await box.locator('[data-match-ready-skip]').count() === 0, '「先直接媒合」 is gone (#294)');
    ok(await panel.locator('[data-match-a]').inputValue() === 'low-a', 'A selection kept across the readiness push');
    const start = panel.locator('[data-match-start]');
    for (const t of ['p-b', 'p-c']) await panel.locator(`[data-match-target="${t}"]`).check();
    ok(!(await start.isDisabled()), 'vague data does not block: start is enabled with 2 targets');
    await start.click();
    await waitAction('select');
    assert.deepEqual((await evs('select'))[0], {kind: 'match_task', action: 'select', task_id: 'task-r', a: 'low-a', targets: ['p-b', 'p-c']});
    ok(true, 'start sends select when the gate passes');

    // 3. 需要「還沒寫」→ 開始鈕停用＋說明（#294 K1）；負責人不齊全 → 停用＋說明（K4）
    await push({...sel({readiness: NONEED}), task_id: 'task-g1'});
    await panel.locator('[data-match-a]').selectOption('low-a');
    await box.locator('[data-match-gate]').waitFor();
    for (const t of ['p-b', 'p-c']) await panel.locator(`[data-match-target="${t}"]`).check();
    ok(await panel.locator('[data-match-start]').isDisabled(), 'missing need: start is disabled even with 2 targets');
    ok((await box.locator('[data-match-gate]').textContent()).includes('先回答小雞的問題並同意補進計畫理念'), 'missing need: says to answer and add to the plan first');
    ok(await box.locator('[data-match-ready-ask]').isVisible(), 'missing need: the questions are offered');
    await push({...sel({readiness: OWNER}), task_id: 'task-g2'});
    await panel.locator('[data-match-a]').selectOption('full-a');
    await box.locator('[data-match-gate]').waitFor();
    for (const t of ['p-b', 'p-c']) await panel.locator(`[data-match-target="${t}"]`).check();
    ok(await panel.locator('[data-match-start]').isDisabled(), 'owner incomplete: start is disabled');
    ok((await box.locator('[data-match-gate]').textContent()).includes('負責人帳號不齊全'), 'owner incomplete: explains why');
    // 按了開始但被伺服器拒絕（錯誤訊息）→ 勾選要保留
    await push({...sel({readiness: LOW}), task_id: 'task-g6'});
    await panel.locator('[data-match-a]').selectOption('low-a');
    for (const t of ['p-b', 'p-c']) await panel.locator(`[data-match-target="${t}"]`).check();
    await panel.locator('[data-match-start]').click();
    await waitAction('select', 2);
    await push({...sel({readiness: LOW, error: '你的專案還沒寫「需要什麼」'}), task_id: 'task-g6'});
    await panel.locator('.mt-error').waitFor();
    ok(await panel.locator('[data-match-target="p-b"]').isChecked() && await panel.locator('[data-match-target="p-c"]').isChecked(),
      'after the server rejects start, the ticked targets are kept');
    // 先勾好對象、被擋 → 補答並寫回後準備度更新為通過 → 開始鈕要變成可以按（不必重新勾選）
    await push({...sel({readiness: NONEED}), task_id: 'task-g5'});
    await panel.locator('[data-match-a]').selectOption('low-a');
    await box.locator('[data-match-gate]').waitFor();
    for (const t of ['p-b', 'p-c']) await panel.locator(`[data-match-target="${t}"]`).check();
    ok(await panel.locator('[data-match-start]').isDisabled(), 'before writeback: start disabled');
    await push({...sel({readiness: {...LOW, rechecked: true}}), task_id: 'task-g5'});
    await box.locator('[data-match-ready-msg]').waitFor();
    ok(!(await panel.locator('[data-match-start]').isDisabled()), 'after the re-check passes: start becomes enabled with the ticked targets');
    // 被擋時答完或「先停在這」→ 仍可再按「回答幾個問題」，且不出現「下一步：勾選對象」
    await push({...sel({readiness: NONEED}), task_id: 'task-g4'});
    await panel.locator('[data-match-a]').selectOption('low-a');
    await box.locator('[data-match-ready-ask]').click();
    await box.locator('[data-match-ready-stop]').click();
    ok(await box.locator('[data-match-ready-ask]').isVisible(), 'still blocked after stopping: the questions can be reopened');
    ok(await box.locator('[data-match-ready-next]').count() === 0, 'still blocked: no misleading "next step: pick targets"');
    // 準備度還沒回來（檢查中）→ 也不能開始
    await push({...sel({readiness: {a: 'full-a', state: 'checking'}}), task_id: 'task-g3'});
    await panel.locator('[data-match-a]').selectOption('full-a');
    for (const t of ['p-b', 'p-c']) await panel.locator(`[data-match-target="${t}"]`).check();
    ok(await panel.locator('[data-match-start]').isDisabled(), 'while checking readiness: start is disabled');

    // 4. 「回答幾個問題」：第 1 題 + 選項 → 點選項 → 問要不要補進計畫理念
    await push({...sel({readiness: LOW}), task_id: 'task-r2'});
    await panel.locator('[data-match-a]').selectOption('low-a');
    await box.locator('[data-match-ready-ask]').waitFor();
    await box.locator('[data-match-ready-ask]').click();
    const q = box.locator('[data-match-ready-question]');
    await q.waitFor();
    ok((await q.textContent()) === LOW.questions[0].text, 'question 1 is shown (one at a time)');
    ok((await box.locator('[data-match-ready-step]').textContent()).includes('1'), 'step indicator shows question 1');
    const opts = await box.locator('[data-match-ready-opt]').allTextContents();
    ok(opts.length >= 2 && opts.length <= 4 && opts.join() === LOW.questions[0].options.join(), `2–4 option buttons (${opts})`);
    ok((await box.locator('[data-match-ready-other]').textContent()).includes('其他（自己寫）'), 'option: other (write your own)');
    ok(await box.locator('[data-match-ready-stop]').isVisible(), '「先停在這」 is available');
    ok(await panel.locator('[data-match-start]').count() === 1 && await panel.locator('[data-match-target="p-b"]').isEnabled(),
      'targets and start stay available while answering');
    const answers = (await evs('ready_answer')).length;
    await box.locator('[data-match-ready-opt="1"]').click();
    await box.locator('[data-match-ready-consent]').waitFor();
    ok((await box.locator('[data-match-ready-consent]').textContent()).includes('附加到你的計畫理念'), 'clicking an option asks to append to the plan philosophy');
    ok((await box.locator('[data-match-ready-consent]').textContent()).includes('會寫進專案的計畫理念欄位'), 'consent says plainly it writes into the project field');
    ok((await box.locator('[data-match-ready-preview-text]').textContent()) === `你需要什麼：${LOW.questions[0].options[1]}`,
      'preview shows the exact text that will be appended, before consenting');
    ok((await box.locator('[data-match-ready-preview]').textContent()).includes('來源標註'), 'preview mentions the source line the site adds');
    ok((await evs('ready_answer')).length === answers, 'nothing is written before consent');
    // 不同意 → 不寫回，進到第 2 題
    await box.locator('[data-match-ready-no]').click();
    await q.waitFor();
    ok((await q.textContent()) === LOW.questions[1].text, 'declining moves on to question 2');
    ok((await evs('ready_answer')).filter(e => e.consent === true).length === 0, 'declining sends no consented writeback');
    // 同意 → 送出（伺服器才寫回）
    await box.locator('[data-match-ready-opt="0"]').click();
    await box.locator('[data-match-ready-yes]').click();
    await page.waitForFunction(() => events.some(e => e.action === 'ready_answer' && e.consent === true));
    const sent = (await evs('ready_answer')).filter(e => e.consent === true);
    assert.deepEqual(sent[0], {kind: 'match_task', action: 'ready_answer', task_id: 'task-r2', a: 'low-a', key: 'scale',
      answer: LOW.questions[1].options[0], consent: true});
    ok(true, 'consent sends ready_answer with the picked answer');
    ok((await q.textContent()) === LOW.questions[2].text, 'question 3 follows');
    await box.locator('[data-match-ready-stop]').click();
    ok(await box.locator('[data-match-ready-question]').count() === 0, '「先停在這」 ends the questions');
    ok(await panel.locator('[data-match-start]').count() === 1, 'start button still there after stopping');
    // 補進去之後要看得到結果與下一步（之前按完什麼都沒說，使用者不知道該做什麼）
    await box.locator('[data-match-ready-saved="saving"]').waitFor();
    ok((await box.locator('[data-match-ready-saved="saving"]').textContent()).includes('正在補進'), 'shows 正在補進 until the server answers');
    ok((await box.locator('[data-match-ready-next]').textContent()).includes('勾選 2–4 個比較對象'), 'next step points to ticking targets');
    await push({...sel({readiness: {...LOW, saved: {scale: 'ok'}, saved_text: {scale: '規模與時間：小型試辦（3 個月內）'},
      undo: {scale: {note: 'n', supplement: 's'}}, page: 'https://cms.example/backend/cms_plan_info/low-a'}}), task_id: 'task-r2'});
    await box.locator('[data-match-ready-saved="ok"]').waitFor();
    ok((await box.locator('[data-match-ready-saved-list] li > span').allTextContents()).join() === '規模與時間：小型試辦（3 個月內）',
      'after saving, lists exactly what was appended');
    const pageLink = box.locator('[data-match-ready-page]');
    ok(await pageLink.getAttribute('href') === 'https://cms.example/backend/cms_plan_info/low-a' && await pageLink.getAttribute('target') === '_blank',
      'link to the project page opens in a new tab');
    // 撤回：只有最新一則有按鈕；按下送 ready_undo、顯示撤回中；伺服器回覆後顯示結果
    const undoBtn = box.locator('[data-match-ready-undo="scale"]');
    ok(await undoBtn.count() === 1, 'the saved line has an undo button');
    await undoBtn.click();
    await page.waitForFunction(() => events.some(e => e.action === 'ready_undo' && e.key === 'scale'));
    ok(true, 'undo sends ready_undo for that answer');
    ok((await box.locator('[data-match-ready-undo="scale"]').textContent()).includes('撤回中'), 'button shows 撤回中 while waiting');
    await push({...sel({readiness: {...LOW, saved: {}, saved_text: {}, undo: {}, undone: {scale: 'ok'}, rechecking: true,
      page: 'https://cms.example/backend/cms_plan_info/low-a'}}), task_id: 'task-r2'});
    await box.locator('[data-match-ready-undone="ok"]').waitFor();
    ok((await box.locator('[data-match-ready-undone="ok"]').textContent()).includes('已撤回'), 'undone → says it was undone');
    ok(await box.locator('[data-match-ready-saved-list]').count() === 0, 'undone line disappears from the saved list');
    ok(await box.locator('[data-match-ready-saved="saving"]').count() === 0, 'no stale 正在補進 after undoing');
    ok((await box.locator('[data-match-ready-rechecking]').textContent()).includes('重新檢查'), 'shows re-checking after a change');
    await push({...sel({readiness: {...LOW, items: [item('offer', 'ok'), item('need', 'vague'), item('scale', 'ok'), item('collab', 'missing')],
      saved: {scale: 'ok'}, saved_text: {scale: '規模與時間：小型試辦（3 個月內）'}, undo: {scale: {note: 'n', supplement: 's'}},
      undone: {scale: 'not_last'}, rechecking: false}}), task_id: 'task-r2'});
    await box.locator('[data-match-ready-undone="not_last"]').waitFor();
    ok((await box.locator('[data-match-ready-undone="not_last"]').textContent()).includes('撤不回'), 'refused undo says why');
    ok(!(await box.locator('[data-match-ready-undo="scale"]').textContent()).includes('撤回中'), 'button is usable again after a refused undo');
    ok(await box.locator('[data-match-ready="scale"][data-state="ok"]').count() === 1, 'items reflect the re-checked state (規模與時間 → 足夠)');
    ok(await box.locator('[data-match-ready-rechecking]').count() === 0, 're-checking notice gone when done');
    ok((await box.locator('[data-match-ready-saved="ok"]').textContent()).includes('已附加到計畫理念（1 則'), 'server ok → 已附加到計畫理念（1 則）');
    ok(await box.locator('[data-match-ready-saved="saving"]').count() === 0, 'saving line disappears once saved');
    ok(await box.locator('[data-match-ready-next]').count() === 1, 'next step still shown after saving');
    await push({...sel({readiness: {...LOW, saved: {scale: 'error'}, page: 'javascript:alert(1)'}}), task_id: 'task-r2'});
    await box.locator('[data-match-ready-saved="error"]').waitFor();
    ok(await box.locator('[data-match-ready-page], [data-match-ready-saved-list]').count() === 0, 'no list or link when nothing was saved; non-https links are ignored');
    ok((await box.locator('[data-match-ready-saved="error"]').textContent()).includes('沒補進去'), 'server error → says it was not added');

    // 4b. 四項的依據：先前補問寫進去的要標「來自先前的補問」；自己寫的不標；還沒寫的沒有依據
    await push({...sel({readiness: {...LOW, items: [
      {...item('offer', 'ok'), basis: {quote: '每月辦 2 場食農課程', source: 'philosophy'}},
      {...item('need', 'ok'), basis: {quote: '你需要什麼：資金或資源', source: 'supplement'}},
      item('scale', 'missing'), item('collab', 'missing')]}}), task_id: 'task-r4'});
    await panel.locator('[data-match-a]').selectOption('low-a');
    await box.locator('[data-match-ready-basis]').first().waitFor();
    const needLi = box.locator('[data-match-ready="need"]');
    ok(await needLi.locator('[data-match-ready-from-supplement]').count() === 1, 'supplement-based item is tagged 來自先前的補問');
    ok((await needLi.textContent()).includes('依據：「你需要什麼：資金或資源」'), 'shows the quoted basis');
    const offerLi = box.locator('[data-match-ready="offer"]');
    ok(await offerLi.locator('[data-match-ready-from-supplement]').count() === 0 && (await offerLi.textContent()).includes('每月辦 2 場'),
      'own-text item shows its basis without the supplement tag');
    ok(await box.locator('[data-match-ready="scale"] [data-match-ready-basis]').count() === 0, 'missing item has no basis');

    // 5. 資料完整的 A：只一行「可以開始」
    await push({...sel({readiness: FULL}), task_id: 'task-r3'});
    await panel.locator('[data-match-a]').selectOption('full-a');
    await box.locator('[data-match-ready-complete]').waitFor();
    const lines = await box.evaluate(b => [...b.children].filter(c => !c.hidden).map(c => c.textContent));
    ok(lines.length === 1 && lines[0].includes('可以開始'), `complete data shows exactly one line (${lines})`);
    ok(await box.locator('[data-match-ready], [data-match-ready-ask], [data-match-ready-skip]').count() === 0,
      'complete data shows no item list or buttons');

    ok(errors.length === 0, `no page errors (${errors.join('; ')})`);
    console.log(`${checks} checks`);
    console.log('PASS');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(error => { console.error(error); process.exit(1); });
