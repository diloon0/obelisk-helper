// The phone app's page. It asks the helper for its status every few seconds while it's on screen, keeps nothing,
// and wipes itself whenever it goes to the background.
'use strict';
const $ = id => document.getElementById(id);
const EVERY = 4000, LATE = 8000;
const installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
let timer = 0, round = 0, failed = 0, key = null, synced = false, busy = false, note = '';

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function cover(title, text) {
  $('main').hidden = true;
  for (const id of ['mode', 'age', 'cur-title', 'cur-count', 'cur-eta', 'list-note', 'gems', 'gems-today']) $(id).textContent = '';
  for (const id of ['tasks', 'events', 'warnings']) $(id).replaceChildren();
  $('cover-title').textContent = title;
  $('cover-text').textContent = text;
  $('cover').hidden = false;
}

async function ask(path, body) {
  const stop = new AbortController(), t = setTimeout(() => stop.abort(), LATE);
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

  const f = s.farm, cur = f.tasks.find(t => t.now);
  $('current').hidden = !cur;
  if (cur) {
    const known = cur.value !== undefined, part = Math.round(1000 * (cur.part || 0)) / 10;
    $('cur-title').textContent = cur.title;
    $('bar').hidden = cur.part === undefined;
    $('bar').firstElementChild.style.width = part + '%';
    $('bar').setAttribute('aria-valuenow', part);
    $('cur-count').textContent = known ? `${cur.value} now, ${cur.left} to go` + (cur.part === undefined ? '' : ` (${part}%)`) :
      f.status.replace(/^Task \d+ of \d+: /, '').replace(/^./, c => c.toUpperCase());
    $('cur-eta').textContent = s.mode === 'running' && !s.frozen ? f.eta : '';
  }
  $('list-note').textContent = !f.tasks.length ? 'The list is empty.' : !f.on ? 'The list is switched off.' :
    f.finished ? 'Finished. The last task keeps going.' : f.repeat ? 'Starts over from the top when it’s finished.' : '';
  $('list-note').hidden = !$('list-note').textContent;
  $('tasks').replaceChildren(...f.tasks.map((t, i) => {
    const li = el('li', t.now ? 'now' : t.mark ? 'over ' + t.mark : '');
    li.append(el('span', 'n', i + 1), el('span', '', t.title), el('span', 'm', t.now && !f.finished ? 'now' : MARKS[t.mark] || ''));
    return li;
  }));

  const g = s.gems;
  $('gems').textContent = g.now === null ? 'not read yet' : g.now.toLocaleString();
  $('gems-today').textContent = g.today === null ? '' : (g.today < 0 ? '−' : '+') + Math.abs(g.today).toLocaleString() + ' today';

  $('events').replaceChildren(...(s.events.length ? s.events.slice(0, 25).map(e => {
    const li = el('li');
    li.append(el('time', '', when(e.t, s.now)), el('span', '', e.text.replace(/^Farming: /, '').replace(/^./, c => c.toUpperCase())));
    return li;
  }) : [el('li', '', 'Nothing yet.')]));

  $('cover').hidden = true;
  $('main').hidden = false;
}

async function load() {
  clearTimeout(timer);
  if (document.hidden) return;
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
    else if (s.starting) cover('Obelisk Helper', 'The helper is starting…');
    else { show(s); pushes(); }
  }
  timer = setTimeout(load, EVERY);
}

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
