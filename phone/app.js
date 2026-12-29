// The phone app's page. It asks the helper for its status every few seconds while it's on screen, keeps nothing,
// and wipes itself whenever it goes to the background.
'use strict';
const $ = id => document.getElementById(id);
const EVERY = 4000, LATE = 8000;
const installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
let timer = 0, round = 0, failed = 0, key = null, synced = false, busy = false, note = '';
let list = null, drawn = '', open = -1, sending = false, choices = null, editing = -1, saidT = 0, page = null;
let resAt = 0, resBusy = false, controls = null, layout = null, layoutBusy = false, toastT = 0;

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function cover(title, text) {
  $('main').hidden = true;
  for (const id of ['form', 'hand']) if ($(id).open) $(id).close();
  plan = null; planDrawn = ''; planOpen = -1; $('note').value = '';
  for (const id of ['todo-list', 'todo-menus', 'todo-why', 'todo-at']) $(id).replaceChildren();
  $('res').replaceChildren(); $('res-at').textContent = ''; resAt = 0;
  list = null; drawn = ''; open = -1; say('');
  controls = null; $('controls').replaceChildren(); toast('');
  for (const id of ['mode', 'age', 'cur-title', 'cur-count', 'cur-eta', 'list-note', 'gems', 'gems-today']) $(id).textContent = '';
  for (const id of ['tasks', 'events', 'warnings']) $(id).replaceChildren();
  $('cover-title').textContent = title;
  $('cover-text').textContent = text;
  $('reopen').hidden = $('reopen-no').hidden = true;
  $('cover').hidden = false;
}

// ---------------------------------------------------------------- closed with the pink button (waiting.py)
let reallyOpen = false, opening = 0;
function closed(c, now) {
  if (c.opening || Date.now() - opening < 60000) return cover('Opening the helper…', 'This takes a minute. The game opens a little later.');
  cover(c.until ? 'Closed until ' + new Date(c.until * 1000).toLocaleDateString([], { month: 'long', day: 'numeric' }) : 'Closed by Kaitlin',
    (c.until ? "It doesn't open by itself before then." : `Since ${when(c.since, now)}.`) + `\nThe computer was last used ${ago(now - c.used)}.` +
    (reallyOpen ? '\n\nThis also opens the game. Is Kaitlin done with the computer?' : ''));
  $('reopen').hidden = false;
  $('reopen-no').hidden = !reallyOpen;
  $('reopen').textContent = reallyOpen ? 'Yes, open it' : 'Open the helper';
  $('reopen').className = reallyOpen ? 'sure' : '';
}
$('reopen').onclick = async () => {
  if (!reallyOpen) { reallyOpen = true; load(); return; }
  reallyOpen = false;
  $('reopen').disabled = true;
  try { const r = await ask('/open', {}); if (r.ok) opening = Date.now(); } catch { /* the next look tells */ }
  $('reopen').disabled = false;
  load();
};
$('reopen-no').onclick = () => { reallyOpen = false; load(); };

async function ask(path, body, late = LATE) {
  const stop = new AbortController(), t = setTimeout(() => stop.abort(), late);
  try {
    const r = await fetch(path, body === undefined ? { cache: 'no-store', signal: stop.signal } :
      { method: 'POST', cache: 'no-store', signal: stop.signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error(r.status);
    return await r.json();
  } finally { clearTimeout(t); }
}

function when(t, now) {
  const d = new Date(t * 1000), clock = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  return d.toDateString() === new Date(now * 1000).toDateString() ? clock : d.toLocaleDateString([], { weekday: 'short' }) + ' ' + clock;
}

function ago(s) {
  return s < 10 ? 'just now' : s < 90 ? Math.round(s) + ' s ago' : s < 5400 ? Math.round(s / 60) + ' min ago' : Math.round(s / 3600) + ' h ago';
}

const MODES = { running: 'Running', paused: 'Paused', ingame: 'Waiting: the game is in use',
  stopped: 'Stopped: maybe a different save', lost: "Can't find the game" };
const MARKS = { done: '✓ done', skipped: 'skipped', stuck: 'stuck' };

function show(s) {
  $('mode').textContent = s.frozen ? 'Not responding' : MODES[s.mode] || s.status;
  $('mode').className = !s.frozen && s.mode === 'running' ? 'good' : '';
  $('age').textContent = 'updated ' + ago(s.now - s.beat);

  $('warnings').hidden = !s.warnings.length;
  $('warnings').replaceChildren(...s.warnings.map(w => el('p', '', '⚠ ' + w)));

  const f = s.farm, main = f.tasks.find(t => t.now), cur = f.tasks.find(t => t.meanwhile) || main;
  $('current').hidden = !cur;
  if (cur) {
    const known = cur.value !== undefined, part = Math.round(1000 * (cur.part || 0)) / 10;
    $('cur-title').textContent = cur.title;
    $('cur-why').hidden = !f.why;
    $('cur-why').textContent = f.why;
    $('bar').hidden = cur.part === undefined;
    $('bar').firstElementChild.style.width = part + '%';
    $('bar').setAttribute('aria-valuenow', part);
    $('cur-count').textContent = known ? `${cur.value} now, ${cur.left} to go` + (cur.part === undefined ? '' : ` (${part}%)`) :
      f.why && cur === main ? '' : f.status.replace(/^Task \d+ of \d+: /, '').replace(/^./, c => c.toUpperCase());
    $('cur-eta').textContent = s.mode === 'running' && !s.frozen ? f.eta : '';
  }
  $('list-note').textContent = !f.tasks.length ? 'The list is empty.' : !f.on ? 'The list is switched off.' :
    f.finished ? 'Finished. The last task keeps going.' : f.repeat ? 'Starts over from the top when it’s finished.' : '';
  $('list-note').hidden = !$('list-note').textContent;
  drawList(f);

  const g = s.gems;
  $('gems').textContent = g.now === null ? 'not read yet' : g.now.toLocaleString();
  $('gems-today').textContent = g.today === null ? '' : (g.today < 0 ? '−' : '+') + Math.abs(g.today).toLocaleString() + ' today';

  $('events').replaceChildren(...(s.events.length ? s.events.slice(0, 25).map(e => {
    const li = el('li');
    li.append(el('time', '', when(e.t, s.now)), el('span', '', e.text.replace(/^Farming: /, '').replace(/^./, c => c.toUpperCase())));
    return li;
  }) : [el('li', '', 'Nothing yet.')]));

  resources(s);
  drawControls(s.controls, s.now);
  if (!s.todo && screenNow === 'todo') screen('status');
  drawPlan(s.todo, s.now);
  $('cover').hidden = true;
  $('main').hidden = false;
}

// ---------------------------------------------------------------- the resources
const TABS = [['star', 'Stars'], ['bag', 'Chests, points and veins'], ['w1', 'World 1 ores and bars'], ['w2', 'World 2 ores and bars']];
const shown = new Set();                                // the groups you've opened

function full(t) { return t === null ? 'unclear' : /^\d+$/.test(t) ? Number(t).toLocaleString() : t; }

function table(rows, two) {
  const t = el('table');
  if (two) { const h = t.createTHead().insertRow(); for (const n of ['', 'Ore', 'Bar']) h.append(el('th', '', n)); }
  const b = t.createTBody();
  for (const [name, values] of Object.entries(rows)) {
    const r = b.insertRow(), th = el('th', '', name);
    th.scope = 'row';
    r.append(th, ...values.map(v => el('td', '', full(v))));
  }
  return t;
}

async function resources(s) {
  const r = s.res;
  $('res-read').disabled = r.asked;
  $('res-read').textContent = r.asked ? 'Reading…' : r.at ? 'Read them again' : 'Read them now';
  $('res-at').textContent = r.asked ? 'The helper reads them as soon as it has a moment.' : r.error ? r.error :
    r.at ? 'Read ' + ago(s.now - r.at) + ' (' + when(r.at, s.now) + ')' : 'The helper opens the game’s Resources window for about 2 seconds to read them.';
  $('res-at').className = r.error && !r.asked ? 'bad' : 'muted';
  if (!r.at || r.at === resAt || resBusy) return;
  resBusy = true;
  const d = await ask('/resources').catch(() => ({}));
  resBusy = false;
  if (!d.tabs || document.hidden || $('main').hidden) return;
  resAt = d.at;
  const top = el('p', 'big');
  const sup = (d.tabs.star || {})['Super Stars'];
  if (sup) top.append(el('span', '', 'Super Stars'), el('span', '', full(sup[0])));
  $('res').replaceChildren(top, ...TABS.filter(([k]) => d.tabs[k]).map(([k, name]) => {
    const g = el('details');
    g.open = shown.has(k);
    g.ontoggle = () => { if (g.isConnected) g.open ? shown.add(k) : shown.delete(k); };
    g.append(el('summary', '', name), table(d.tabs[k], k[0] === 'w'));
    return g;
  }));
}

$('res-read').onclick = async e => {
  e.target.disabled = true;
  e.target.textContent = 'Reading…';
  try { await ask('/resources', {}); } catch { $('res-at').textContent = 'Couldn’t reach the helper. Please try again.'; $('res-at').className = 'bad'; }
  setTimeout(load, 1200);
};

// ---------------------------------------------------------------- start / pause and the settings
const unfolded = new Set();

function toast(text, bad) {
  clearTimeout(toastT);
  $('toast').hidden = !text;
  $('toast').textContent = text;
  $('toast').className = bad ? 'bad' : '';
  if (text) toastT = setTimeout(() => toast(''), 6000);
}

async function control(d) {
  if (sending || !controls) return;
  sending = true;
  round++;
  clearTimeout(timer);
  $('main').inert = true;
  let r = {};
  try { r = await ask('/control', d, 12000); } catch { r.error = 'Couldn’t reach the helper. Look at the setting before you try again.'; }
  sending = false;
  $('main').inert = false;
  if (document.hidden) return;
  if (r.lockdown || !controls) { load(); return; }
  if (r.controls) controls = r.controls;
  putValues(true);                                      // also takes back what was refused
  toast(r.ok || r.error, !r.ok);
  timer = setTimeout(load, 700);
}

async function drawControls(c, now) {
  controls = c;
  $('run').textContent = c.running ? 'Pause the helper' : 'Start the helper';
  $('run').className = c.running ? 'quiet' : '';
  $('run').hidden = c.held;
  if (!layout && !layoutBusy) {
    layoutBusy = true;
    const l = await ask('/controls').catch(() => ({}));
    layoutBusy = false;
    if (l.sections) layout = l;
  }
  if (!layout || !controls || document.hidden || $('main').hidden) return;
  if (!$('controls').children.length) $('controls').replaceChildren(...layout.sections.map(section));
  putValues();
  const next = [['freebie', 'Next freebie: '], ['bombs', 'Next bombs: ']].filter(([k]) => c.next[k])
    .map(([k, text]) => text + (c.next[k] <= now ? 'as soon as it can' : when(c.next[k], now)));
  const line = $('controls').querySelector('.next');
  if (line) line.textContent = next.join(' · ');
}

function section(s) {
  const d = el('details');
  d.open = unfolded.has(s.title);
  d.ontoggle = () => { if (d.isConnected) d.open ? unfolded.add(s.title) : unfolded.delete(s.title); };
  d.append(el('summary', '', s.title), ...s.fields.map(field));
  if (s.note) d.append(el('p', 'muted', s.note));
  if (s.buttons.length) d.append(el('p', 'muted next'));
  for (const [k, name] of s.buttons) {
    const b = el('button', 'quiet', name);
    b.type = 'button';
    b.onclick = () => control({ do: k });
    d.append(b);
  }
  return d;
}

function field(f) {
  const row = el('label', 'switch'), i = el(f.kind === 'choice' ? 'select' : 'input');
  row.append(el('span', '', f.label), i);
  i.dataset.key = f.key;
  if (f.kind === 'choice') fill(i, f.choices);
  else i.type = f.kind === 'tick' ? 'checkbox' : 'text';
  if (f.kind === 'number') { i.inputMode = 'numeric'; i.autocomplete = 'off'; i.maxLength = 4; }
  i.onchange = () => {
    if (f.kind !== 'number') return control({ do: 'set', key: f.key, value: f.kind === 'tick' ? i.checked : i.value });
    const n = i.value.trim(), [lo, hi] = f.limits;
    if (/^\d+$/.test(n) && +n >= lo && +n <= hi) return control({ do: 'set', key: f.key, value: +n });
    putValues(true);
    toast(`That must be a whole number from ${lo} to ${hi}.`, true);
  };
  return row;
}

function putValues(all) {
  for (const i of $('controls').querySelectorAll('[data-key]')) {
    const v = controls.values[i.dataset.key];
    if (!all && i === document.activeElement && i.type !== 'checkbox') continue;        // you're typing in it
    if (i.type === 'checkbox') i.checked = v; else i.value = v;
  }
}

$('run').onclick = () => { if (controls) control({ do: controls.running ? 'pause' : 'start' }); };

async function load() {
  clearTimeout(timer);
  if (document.hidden || sending) return;
  const mine = ++round;
  let s = null;
  try { s = await ask('/status'); } catch { /* told below */ }
  if (mine !== round || document.hidden) return;
  if (!s) {
    if (++failed > 1 || $('main').hidden)
      cover("Can't reach the helper", 'Is Tailscale on on this phone?\nIf it is, the desktop is off or the helper is closed.');
  } else {
    failed = 0;
    if (s.lockdown) { key = null; cover("It's lockdown time", 'Nothing to see until it’s over.'); }
    else if (s.closed) closed(s.closed, s.now);
    else if (s.starting) cover('Obelisk Helper', 'The helper is starting…');
    else if (page && s.page !== page && !$('form').open && !$('hand').open && !/^(text|select-one)$/.test(document.activeElement.type)) { location.reload(); return; }      // a new version was installed
    else { page = page || s.page; opening = 0; reallyOpen = false; show(s); pushes(); }
  }
  timer = setTimeout(load, s && (s.res && s.res.asked || s.todo && s.todo.asked) ? 1000 : EVERY);
}

// ---------------------------------------------------------------- the farming list
function say(text, bad) {
  clearTimeout(saidT);
  $('said').hidden = !text;
  $('said').textContent = text;
  $('said').className = bad ? 'bad' : '';
  if (text && !sending) saidT = setTimeout(() => say(''), 9000);
}

function drawList(f) {
  list = f;
  if (f.rev !== drawn) open = -1;                       // another list than the one you were looking at
  const key = open + '/' + f.tasks.findIndex(t => t.meanwhile) + !!f.why;
  if (f.rev === drawn && key === $('tasks').dataset.key) return;
  drawn = f.rev;
  $('tasks').dataset.key = key;
  $('on').checked = f.on;
  $('repeat').checked = f.repeat;
  $('rewind').hidden = $('on').parentElement.hidden = $('repeat').parentElement.hidden = !f.tasks.length;
  $('tasks').replaceChildren(...f.tasks.map((t, i) => {
    const li = el('li', t.now ? 'now' : t.mark ? 'over ' + t.mark : ''), b = el('button', 'task');
    b.type = 'button';
    b.setAttribute('aria-expanded', i === open);
    b.append(el('span', 'n', i + 1), el('span', '', t.title), el('span', 'm', t.meanwhile ? 'meanwhile' : t.now && !f.finished ? f.why ? 'waiting' : 'now' : MARKS[t.mark] || ''));
    b.onclick = () => { open = open === i ? -1 : i; drawList(list); $('tasks').children[i].firstChild.focus({ preventScroll: true }); };
    li.append(b);
    if (i === open) li.append(actions(f, i));
    return li;
  }));
}

function sure(b, job) {                                 // for what can't be undone: a second tap
  const text = b.textContent;
  b.onclick = () => {
    if (b.classList.contains('sure')) { b.classList.remove('sure'); b.textContent = text; return job(); }
    b.classList.add('sure');
    b.textContent = 'Sure? Tap again';
    setTimeout(() => { b.classList.remove('sure'); b.textContent = text; }, 4000);
  };
}

function actions(f, i) {
  const box = el('div', 'acts'), last = f.tasks.length - 1, over = i < f.at, wait = i > f.at;
  const put = (text, job, twice) => {
    const b = el('button', '', text);
    b.type = 'button';
    if (twice) sure(b, job); else b.onclick = job;
    box.append(b);
  };
  const move = to => () => change({ do: 'move', i, to });
  if (i === f.at && f.on && !f.finished && (i < last || f.repeat)) put('Skip this task', () => change({ do: 'skip', i }));
  if (over && f.finished) put('Do it again', move('bottom'));
  else if (over || i > f.at + 1) put('Do it next', move('next'));
  if (wait && i > f.at + 1) put('Move up', move('up'));
  if (wait && i < last - 1) put('Move down', move('down'));
  if ((over && !f.finished) || (wait && i < last)) put('Move to the bottom', move('bottom'));
  if (!over && !(f.finished && i === f.at)) put('Change', () => openForm(i));
  if (i !== f.at || i < last || !last) put('Remove', () => change({ do: 'remove', i }), true);
  return box;
}

// Send a change. -> did it work? The helper may first have to finish a chore, so this can take a few seconds.
async function change(d, tell = say) {
  if (sending || !list) return false;
  sending = true;
  round++;                                              // an answer that's on its way is older than this
  clearTimeout(timer);
  $('main').inert = true;
  tell('Sending…');
  let r = {};
  try { r = await ask('/list', { ...d, rev: list.rev }, 25000); } catch { r.error = 'Couldn’t reach the helper. Look at the list before you try again.'; }
  sending = false;
  $('main').inert = false;
  if (r.lockdown || document.hidden || (!list && !r.farm)) { load(); return false; }
  if (r.farm) { open = -1; drawn = ''; drawList(r.farm); }
  $('on').checked = list.on;
  $('repeat').checked = list.repeat;
  if (r.ok) { tell(''); say(r.ok); } else tell(r.error, true);
  timer = setTimeout(load, 1500);
  return !!r.ok;
}

function fill(select, pairs, value) {
  select.replaceChildren(...pairs.map(([v, n]) => { const o = el('option', '', n); o.value = v; return o; }));
  if (pairs.some(([v]) => v === value)) select.value = value;
}

function kindChanged(t = {}) {
  const k = choices.kinds.find(x => x.id === $('f-kind').value);
  $('l-item').hidden = !k.items.length;
  $('l-floor').hidden = !k.floor;
  $('l-count').hidden = k.counts.length < 2;
  $('f-until').textContent = k.id === 'climb' ? 'Floor to climb to' : 'Until';
  $('f-goal').placeholder = k.id === 'climb' ? '1 to ' + choices.last_floor : 'like 500, 200m or 1.5b';
  fill($('f-item'), k.items.map(n => [n, n]), t.item);
  fill($('f-count'), k.counts, t.count);
}

function formSays(text, bad) {
  $('f-said').hidden = !text;
  $('f-said').textContent = text;
  $('f-said').className = bad ? 'bad' : 'muted';
}

async function openForm(i) {
  if (!choices) {
    const c = await ask('/choices').catch(() => ({}));
    if (!c.kinds) { say('Couldn’t reach the helper. Please try again.', true); return; }
    choices = c;
  }
  if (!list || document.hidden) return;
  const t = i < 0 ? { kind: 'star', bombing: 'none' } : list.tasks[i].task;
  editing = i;
  $('form-title').textContent = i < 0 ? 'Add a task' : 'Change the task';
  $('f-ok').textContent = i < 0 ? 'Add it' : 'Save';
  fill($('f-kind'), choices.kinds.map(k => [k.id, k.name]), t.kind);
  kindChanged(t);
  fill($('f-bombs'), choices.bombs, t.bombing === 'auto' ? 'auto:' + t.bomb : t.bombing);
  $('f-goal').value = t.goal || '';
  $('f-floor').value = t.floor || '';
  $('l-where').hidden = i >= 0 || !list.tasks.length || list.finished;
  formSays('');
  $('form').dataset.rev = list.rev;
  $('form').showModal();
}

$('f-kind').onchange = () => kindChanged();
$('f-no').onclick = () => $('form').close();
$('f-ok').onclick = async () => {
  if (!list || sending) return;
  const k = choices.kinds.find(x => x.id === $('f-kind').value), fl = $('f-floor').value.trim(), b = $('f-bombs').value.split(':');
  if (fl && k.floor && !/^\d{1,3}$/.test(fl)) return formSays('The floor must be a number.', true);
  if (editing >= 0 && list.rev !== $('form').dataset.rev) return formSays('The list changed in the meantime. Close this and have another look.', true);
  const task = { kind: k.id, item: k.items.length ? $('f-item').value : null, goal: $('f-goal').value.trim(), count: $('f-count').value,
    floor: fl && k.floor ? Number(fl) : null, bombing: b[0], bomb: b[1] || null };
  $('f-ok').disabled = true;
  const ok = await change(editing < 0 ? { do: 'add', task, where: $('l-where').hidden ? 'bottom' : $('f-where').value } : { do: 'change', i: editing, task }, formSays);
  $('f-ok').disabled = false;
  if (ok) $('form').close();
  else if ($('form').open && list) $('form').dataset.rev = editing < 0 ? list.rev : $('form').dataset.rev;
};
$('form').firstElementChild.onsubmit = e => { e.preventDefault(); $('f-ok').click(); };
$('add').onclick = () => openForm(-1);
$('on').onchange = e => change({ do: 'switch', on: e.target.checked });
$('repeat').onchange = e => change({ do: 'repeat', on: e.target.checked });
sure($('rewind'), () => change({ do: 'rewind' }));

// ---------------------------------------------------------------- the to-do list
let plan = null, planDrawn = '', planOpen = -1, screenNow = 'status', paid = null, handId = -1;
const planShown = new Set(['Stars']);                   // the menus you've unfolded
const num = n => n === null || n === undefined ? '?' : n.toLocaleString();

function screen(name) {
  screenNow = name;
  for (const n of ['status', 'todo']) {
    $('screen-' + n).hidden = n !== name;
    $('go-' + n).setAttribute('aria-pressed', n === name);
  }
  scrollTo(0, 0);
}
$('go-status').onclick = () => screen('status');
$('go-todo').onclick = () => screen('todo');

function button(text, cls, job, twice) {
  const b = el('button', cls, text);
  b.type = 'button';
  if (twice) sure(b, job); else b.onclick = job;
  return b;
}

function drawPlan(p, now) {
  plan = p;
  $('go-todo').hidden = !p;
  if (!p) return;
  $('todo-at').textContent = p.asked ? 'The helper reads them as soon as it has a moment.' : p.error || (p.at ? 'Read ' + ago(now - p.at) + ' (' + when(p.at, now) + ')' :
    'The helper opens the game’s Stargazing menu for about 10 seconds to read them.');
  $('todo-at').className = p.error && !p.asked ? 'bad' : 'muted';
  $('todo-read').disabled = p.asked;
  $('todo-read').textContent = p.asked ? 'Reading…' : p.at ? 'Read my levels again' : 'Read my levels';
  const look = JSON.stringify([p.items, p.menus, p.halt, p.strange, planOpen]);
  if (look === planDrawn) return;
  planDrawn = look;
  $('todo-halt').hidden = !p.halt;
  $('todo-why').textContent = p.halt && '⚠ Buying is stopped. ' + p.halt;
  $('todo-none').hidden = !!p.items.length;
  $('todo-list').replaceChildren(...p.items.map(planItem));
  $('todo-new').hidden = !p.strange;
  $('todo-new').textContent = p.strange === 1 ? 'There’s 1 new upgrade in the game that the helper can’t read yet. Ask Claude to teach it, or add it by hand.' :
    `There are ${p.strange} new upgrades in the game that the helper can’t read yet. Ask Claude to teach it, or add them by hand.`;
  $('todo-menus').replaceChildren(...p.menus.map(m => {
    const d = el('details');
    d.open = planShown.has(m.title);
    d.ontoggle = () => { if (d.isConnected) d.open ? planShown.add(m.title) : planShown.delete(m.title); };
    d.append(el('summary', '', m.title), ...m.rows.map(menuRow));
    return d;
  }));
}

function menuRow(r) {
  const row = el('div', 'up'), text = el('div'), on = plan.items.find(i => i.name === r.name), top = r.most !== null && r.level !== null && r.level >= r.most;
  text.append(el('b', '', r.name), el('span', 'muted', r.level === null ? 'level not read yet' : `level ${r.level} of ${r.most}`));
  if (r.next) text.append(el('span', 'muted', `next: ${num(r.next.price)} ${r.next.what}` + (r.next.have === null ? '' : `, you have ${num(r.next.have)}`)));
  const b = button(on ? '+1' : 'Add', 'quiet small', () => planDo({ do: 'add', name: r.name }));
  b.setAttribute('aria-label', on ? `${r.name}: one level more on the list` : `Add ${r.name} to the list`);
  b.disabled = r.level === null || top || !!on && on.to >= r.most;
  row.append(text, top ? el('span', 'good', '✓ full') : b);
  return row;
}

function planItem(i, n) {
  const li = el('li', i.done ? 'done' : ''), b = el('button', 'task'), text = el('span'), hand = i.title !== undefined;
  b.type = 'button';
  b.setAttribute('aria-expanded', i.id === planOpen);
  text.append(el('span', 'what', i.note || i.title || `${i.name} to level ${i.to}`));
  if (i.menu) text.append(el('span', 'muted', i.menu));
  if (i.name && i.level !== null && !i.done) text.append(el('span', 'muted', `now ${i.level}` + (i.buy ? ', the helper buys it' : ', you buy it')));
  for (const c of i.costs) {
    const enough = c.have !== null && c.have >= c.cost;
    text.append(el('span', enough ? 'good' : 'muted', `${num(c.cost)} ${c.what}: ` + (enough ? '✓ you have enough' : c.have === null ? 'not counted yet' : `${num(c.cost - c.have)} to go`)));
  }
  b.append(el('span', 'n', n + 1), text, el('span', 'm', i.done ? '✓ done' : i.due ? 'buying soon' : ''));
  b.onclick = () => { planOpen = planOpen === i.id ? -1 : i.id; drawAgain(); $('todo-list').children[n].firstChild.focus({ preventScroll: true }); };
  li.append(b);
  if (i.id !== planOpen) return li;
  const box = el('div', 'acts'), last = plan.items.length - 1, put = (t, d, twice) => box.append(button(t, '', () => planDo({ ...d, id: i.id }), twice));
  if (i.name && i.level !== null && !i.done) {
    const step = el('div', 'step'), less = button('−', '', () => planDo({ do: 'to', id: i.id, to: i.to - 1 })), more = button('+', '', () => planDo({ do: 'to', id: i.id, to: i.to + 1 }));
    less.disabled = i.to <= i.level + 1; less.setAttribute('aria-label', 'One level less');
    more.disabled = i.to >= i.most; more.setAttribute('aria-label', 'One level more');
    step.append(less, el('span', '', `to level ${i.to} of ${i.most}`), more);
    box.append(step);
    const row = el('label', 'switch'), tick = el('input');
    tick.type = 'checkbox'; tick.checked = i.buy;
    tick.onchange = () => planDo({ do: 'buy', id: i.id, on: tick.checked });
    row.append(el('span', '', 'Buy it for me'), tick);
    box.append(row);
  }
  if (i.costs.some(c => c.farm && !(c.have !== null && c.have >= c.cost))) { put('Farm it next', { do: 'farm', where: 'next' }); put('Farm it last', { do: 'farm', where: 'bottom' }); }
  if (n > 1) put('Move to the top', { do: 'top' });
  if (n > 0) put('Move up', { do: 'up' });
  if (n < last) put('Move down', { do: 'down' });
  if (hand) box.append(button('Change', '', () => openHand(i)));
  put(hand ? 'Bought or not needed: remove' : 'Remove', { do: 'remove' }, true);
  li.append(box);
  return li;
}

function drawAgain() { if (plan) { planDrawn = ''; drawPlan(plan, Date.now() / 1000); } }

// Send a change. -> did it work?
async function planDo(d, tell = toast) {
  if (sending || !plan) return false;
  sending = true;
  round++;
  clearTimeout(timer);
  $('main').inert = true;
  tell('Sending…');
  let r = {};
  try { r = await ask('/todo', d, 25000); } catch { r.error = 'Couldn’t reach the helper. Look at the list before you try again.'; }
  sending = false;
  $('main').inert = false;
  if (r.lockdown || document.hidden || !plan) { load(); return false; }
  if (r.todo) plan = r.todo;
  drawAgain();                                          // also takes back what was refused
  if (r.ok) { tell(''); toast(r.ok); } else tell(r.error, true);
  timer = setTimeout(load, 1200);
  return !!r.ok;
}

$('todo-read').onclick = () => planDo({ do: 'read' });
$('todo-go').onclick = () => planDo({ do: 'resume' });

function handSays(text, bad) {
  $('h-said').hidden = !text;
  $('h-said').textContent = text;
  $('h-said').className = bad ? 'bad' : 'muted';
}

function costRow(key, value) {
  const row = el('div', 'cost'), n = el('input'), s = el('select');
  n.value = value || ''; n.placeholder = 'like 5000 or 1.5b'; n.autocomplete = 'off'; n.setAttribute('aria-label', 'How much');
  s.setAttribute('aria-label', 'Of what');
  fill(s, paid, key || 'Space Veins');
  row.append(n, s);
  $('h-costs').append(row);
  $('h-more').hidden = $('h-costs').children.length >= 6;
}

async function openHand(i) {
  if (!paid) {
    const c = await ask('/paid').catch(() => ({}));
    if (!c.paid) { toast('Couldn’t reach the helper. Please try again.', true); return; }
    paid = c.paid;
  }
  if (!plan || document.hidden) return;
  handId = i ? i.id : -1;
  $('h-title').textContent = i ? 'Change the upgrade' : 'Add an upgrade';
  $('h-ok').textContent = i ? 'Save' : 'Add it';
  $('h-name').value = i ? i.title : '';
  $('h-menu').value = i ? i.menu : '';
  $('h-costs').replaceChildren();
  if (i) i.costs.forEach(c => costRow(c.key, c.cost)); else costRow();
  handSays('');
  $('hand').showModal();
}
$('todo-hand').onclick = () => openHand();
$('h-more').onclick = () => costRow();
$('h-no').onclick = () => $('hand').close();
$('h-ok').onclick = async () => {
  if (!plan || sending) return;
  const costs = [...$('h-costs').children].map(r => [r.lastChild.value, r.firstChild.value.trim()]).filter(([, v]) => v);
  const d = { title: $('h-name').value, menu: $('h-menu').value, costs };
  $('h-ok').disabled = true;
  const ok = await planDo(handId < 0 ? { do: 'add', ...d } : { do: 'edit', id: handId, ...d }, handSays);
  $('h-ok').disabled = false;
  if (ok) $('hand').close();
};
$('hand').firstElementChild.onsubmit = e => { e.preventDefault(); $('h-ok').click(); };
$('todo-note').onsubmit = async e => {
  e.preventDefault();
  if (await planDo({ do: 'add', note: $('note').value })) $('note').value = '';
};

// ---------------------------------------------------------------- notifications
async function pushes() {
  if (busy) return;
  const able = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  let sub = null;
  if (installed && able) {
    if (!key) key = (await ask('/key').catch(() => ({}))).key || null;      // ready before the tap: Safari wants the question right on it
    const reg = await navigator.serviceWorker.getRegistration();
    sub = reg && await reg.pushManager.getSubscription();
    if (sub && !synced) synced = await ask('/subscribe', sub.toJSON()).then(() => true, () => false);
  }
  const no = able && Notification.permission === 'denied';
  $('push').hidden = !installed || !able || no;
  $('push').textContent = sub ? 'Turn off notifications' : 'Turn on notifications';
  $('push').className = sub ? 'quiet' : '';
  $('push').dataset.on = sub ? '1' : '';
  $('test').hidden = !sub;
  $('push-text').textContent = note || (!installed ? 'To get notifications, tap the Share button, choose “Add to Home Screen”, and open the app from there.' :
    !able ? 'This phone can’t show notifications from this app. It needs iOS 16.4 or newer.' :
    no ? 'Notifications are blocked. Allow them in the iPhone’s Settings, under Notifications, Obelisk.' :
    sub ? 'On: when a task is completed, and when something is stopping the helper.' :
    'Off. They come only when a task is completed or something is stopping the helper.');
}

async function during(button, job) {
  busy = true;
  button.disabled = true;
  try { note = await job() || ''; } catch { note = 'That didn’t work. Please try again.'; }
  button.disabled = false;
  busy = false;
  await pushes();
  setTimeout(() => { note = ''; }, 6000);
}

$('push').onclick = e => during(e.target, async () => {
  const reg = await navigator.serviceWorker.getRegistration(), sub = await reg.pushManager.getSubscription();
  if (sub) {
    await ask('/unsubscribe', { endpoint: sub.endpoint }).catch(() => 0);
    await sub.unsubscribe();
    return;
  }
  if (!key) throw new Error('no key');
  const raw = Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
  const fresh = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: raw });
  try { await ask('/subscribe', fresh.toJSON()); synced = true; }
  catch (err) { await fresh.unsubscribe(); throw err; }
});
$('test').onclick = e => during(e.target, async () => { await ask('/test', {}); return 'Sent. It should show up in a few seconds.'; });

document.addEventListener('visibilitychange', () => {
  if (document.hidden) { round++; clearTimeout(timer); cover('Obelisk Helper', ''); }
  else { $('cover-text').textContent = 'Looking for the helper…'; load(); }
});
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => 0);
load();
