'use strict';
{
const $ = id => document.getElementById(id);
// Everything shown goes in as text, never as markup.
const h = (tag, set = {}, ...inside) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(set)) k.startsWith('on') ? e.addEventListener(k.slice(2), v) : k in e && k !== 'list' ? e[k] = v : e.setAttribute(k, v);
  e.append(...inside.filter(q => q !== null && q !== undefined && q !== false));
  return e;
};
const clock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const COLOURS = ['#ffb92e', '#ff7f5c', '#7fd6ff', '#9be57d', '#ff9ad5', '#c9a2ff', '#5fe0c4', '#ffe98a'];

let oopsTimer;
const oops = text => { $('oops').textContent = text; $('oops').hidden = false; clearTimeout(oopsTimer); oopsTimer = setTimeout(() => $('oops').hidden = true, 6000); };
const call = async (path, send) => {
  let r, got;
  try {
    r = await fetch(path, send ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(send)} : {});
    got = await r.json();
  } catch { oops('The tool has stopped. Start it again with: ./hum web'); throw new Error('down'); }
  if (!r.ok) { oops(got.error); throw new Error(got.error); }
  return got;
};
const quietly = work => (...a) => Promise.resolve(work(...a)).catch(() => {});

// --- library ---
let entries = [], kind = 'song';
const KINDS = [['song', 'Songs'], ['idea', 'Ideas'], ['theme', 'Themes'], ['voice', 'Voices'], ['star', 'Starred'], ['', 'All']];
let picked = '', forSong = null;  // the project on the shelf: a name, '' for all music, '-' for what is in none
try { picked = localStorage.getItem('project') || ''; } catch {}
const inProject = () => picked && picked !== '-' ? picked : '';
const projects = () => entries.filter(e => e.kind === 'project').sort((a, b) => a.title.localeCompare(b.title));
const choose = name => { picked = name; try { localStorage.setItem('project', name); } catch {} $('newproject').hidden = true; forSong = null; drawShelf(); aboutWhat(); };
const askProject = song => { forSong = song; $('newproject').hidden = false; $('projectname').value = ''; $('projectname').focus(); drawShelf(); };
const drawProjects = () => {
  const all = projects(), option = (value, text, selected) => h('option', {value, selected}, text);
  if (picked && picked !== '-' && !all.some(p => p.name === picked)) picked = '';
  $('project').replaceChildren(option('', 'All music', !picked), ...all.map(p => option(p.name, p.title, p.name === picked)), option('-', 'In no project', picked === '-'), option('+', 'New project…', false));
  const title = all.find(p => p.name === inProject())?.title;
  $('goesinto').textContent = title ? `It goes into ${title}.` : 'It goes into no project. Pick one below first if it belongs to one.';
  const s = now.song, mine = s?.entry ? Object.keys(s.projects || {}) : [];
  $('moveto').hidden = !s?.entry;
  $('moveto').replaceChildren(option('', 'No project', !mine.length), ...(mine.length > 1 ? [option('=', mine.map(n => all.find(p => p.name === n)?.title || n).join(' and '), true)] : []), ...all.map(p => option(p.name, p.title, mine.length === 1 && mine[0] === p.name)), option('+', 'New project…', false));
};
const moveSong = quietly(async (entry, to) => {
  await call('/api/change', {name: entry, do: 'project', project: to});
  if (now.song?.entry === entry) now.song.projects = to ? {[to]: ''} : {};
  await loadShelf(); aboutWhat();
});
$('project').onchange = e => { if (e.target.value === '+') askProject(null); else choose(e.target.value); };
$('moveto').onchange = e => { const s = now.song, to = e.target.value; if (to === '+') askProject(s.entry); else if (to !== '=') moveSong(s.entry, to); };
$('newproject').onsubmit = quietly(async e => {
  e.preventDefault(); const song = forSong, made = await call('/api/project', {title: $('projectname').value, type: $('projecttype').value});
  entries = await call('/api/library'); choose(made.name); if (song) moveSong(song, made.name);
});
$('projectname').onkeydown = e => { if (e.key === 'Escape') { $('newproject').hidden = true; forSong = null; } };
const drawShelf = () => {
  drawProjects();
  $('kinds').replaceChildren(...KINDS.map(([k, name]) => h('button', {'aria-pressed': k === kind, onclick: () => { kind = k; drawShelf(); }}, name)));
  const words = $('search').value.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = entries.filter(e => e.kind !== 'project' && (!picked || (picked === '-' ? !e.projects.length : e.projects.some(p => p[0] === picked))) && (words.length || !kind || (kind === 'star' ? e.star : e.kind === kind)) && words.every(w => JSON.stringify([e.title, e.tags, e.key, e.stage, e.character, e.projects]).toLowerCase().includes(w)));
  $('entries').replaceChildren(...shown.map(e => h('li', {}, h('button', {'aria-current': now.song?.entry === e.name, disabled: !e.plays, onclick: () => open(`lib:${e.name}:0`, {play: false})},
    (e.star ? '★ ' : '') + e.title, h('small', {}, [words.length || !kind || kind === 'star' ? e.kind : null, e.stage, e.key, e.seconds && clock(e.seconds)].filter(Boolean).join(', ') || (e.plays ? '' : 'nothing to play yet'))))));
  if (!shown.length) $('entries').append(h('li', {className: 'soft'}, words.length ? 'Nothing found.' : 'Nothing here yet.'));
};
const loadShelf = quietly(async () => { entries = await call('/api/library'); drawShelf(); aboutWhat(); });
$('search').addEventListener('input', drawShelf);

// --- the song on the stage ---
const sound = new Audio();
sound.preload = 'auto';
const now = {song: null, muted: new Set(), from: null, to: null, section: null, loop: false, want: 0};
const source = () => `/audio?ref=${encodeURIComponent(now.song.ref)}&mute=${[...now.muted].join(',')}`;
const load = (at, play) => {  // the same moment in another version, or with other tracks silent
  const turn = ++now.want;
  sound.src = source();
  $('play').textContent = play ? 'Getting ready…' : 'Play';
  sound.addEventListener('loadedmetadata', () => { if (turn === now.want) { sound.currentTime = Math.min(at, Math.max(0, sound.duration - .2)); if (play) sound.play().catch(() => face()); } }, {once: true});
};
const face = () => { $('play').textContent = sound.paused ? 'Play' : 'Stop'; };
sound.addEventListener('playing', face); sound.addEventListener('pause', face); sound.addEventListener('ended', face);
sound.addEventListener('error', () => { if (now.song) oops('That song would not play.'); face(); });

const open = quietly(async (ref, {play = false, at = 0, keep = false} = {}) => {
  const song = await call(`/api/song?ref=${encodeURIComponent(ref)}`);
  song.voices = song.voices.filter(v => v.notes.length);
  now.song = song;
  if (!keep) { now.muted.clear(); before = null; mark(null, null); } else if (now.section !== null) pick(Math.min(now.section, song.sections.length - 1), false);
  $('play').disabled = false; $('tip').hidden = true; $('head').hidden = false;
  drawStage(); drawShelf(); drawAbout(); drawCards();
  load(at, play);
});
const drawStage = () => {
  const s = now.song; if (!s) return;
  $('title').textContent = s.title;
  $('facts').textContent = [s.stage, s.key, `${Math.round(s.bpm)} BPM`, clock(s.seconds)].filter(Boolean).join(', ');
  $('star').hidden = !s.entry; $('star').textContent = s.star ? '★' : '☆';
  $('copy').hidden = !s.entry; $('title').title = s.entry ? 'Double-click to rename' : '';
  $('version').hidden = !(s.versions?.length > 1);
  $('version').replaceChildren(...(s.versions || []).map(v => h('option', {value: v.n, selected: v.n === s.version}, `Version ${v.n}: ${v.file}`)));
  $('voices').replaceChildren(...s.voices.map((v, i) => {
    const b = h('button', {className: now.muted.has(v.voice) ? 'off' : '', title: v.sounds.join(', '), 'aria-pressed': now.muted.has(v.voice), onclick: () => mute(v.voice), ondblclick: () => alone(v.voice)}, (v.sounds[0] || '').split(': ')[0]);
    b.style.setProperty('--c', COLOURS[(v.voice - 1) % COLOURS.length]); b.removeAttribute('aria-pressed'); return b;
  }));
  drawStrip(); paint(); aboutWhat();
};
let muteTimer;
const remix = () => { drawStage(); clearTimeout(muteTimer); muteTimer = setTimeout(() => load(sound.currentTime, !sound.paused), 260); };
const mute = v => { now.muted.has(v) ? now.muted.delete(v) : now.muted.add(v); remix(); };
const alone = v => { const all = now.song.voices.map(q => q.voice), only = now.muted.size === all.length - 1 && !now.muted.has(v); now.muted = new Set(only ? [] : all.filter(q => q !== v)); remix(); };

const TOP = 20;
const paint = () => {
  const c = $('notes'), s = now.song, w = c.clientWidth, high = c.clientHeight, r = devicePixelRatio || 1;
  c.width = w * r; c.height = high * r;
  const g = c.getContext('2d'); g.scale(r, r);
  if (!s) return;
  const x = t => t / s.seconds * w, lane = (high - TOP) / s.voices.length;
  g.font = '12px system-ui'; g.textBaseline = 'middle';
  s.parts.forEach(p => { g.fillStyle = '#ffffff14'; g.fillRect(x(p.at), TOP, 1, high); });
  let last = -99;
  s.moods.forEach(m => { const at = x(m.at); g.fillStyle = '#ffffff40'; g.fillRect(at, 0, 1, high); if (at > last) { g.fillStyle = '#e7cfea'; g.fillText(m.mood, at + 4, 9); last = at + g.measureText(m.mood).width + 10; } });
  s.voices.forEach((v, i) => {
    const y = TOP + i * lane;
    g.fillStyle = '#ffffff0d'; if (i % 2) g.fillRect(0, y, w, lane);
    if (!v.notes.length) return;
    const pitches = v.notes.map(n => n[2]), low = Math.min(...pitches), span = Math.max(6, Math.max(...pitches) - low), thick = Math.max(2.5, Math.min(6, lane / 8));
    for (const [at, long, p, , loud] of v.notes) {
      g.globalAlpha = now.muted.has(v.voice) ? .18 : .45 + .55 * loud / 64; g.fillStyle = COLOURS[(v.voice - 1) % COLOURS.length];
      g.fillRect(x(at), y + 4 + (1 - (p - low) / span) * (lane - 8 - thick), Math.max(1.5, x(long) - .6), thick);
    }
    g.globalAlpha = 1;
  });
};
new ResizeObserver(() => { paint(); showMark(); }).observe($('paper'));

const showMark = () => {
  const s = now.song, on = s && now.from !== null;
  $('marked').hidden = $('tools').hidden = !on;
  $('chosen').textContent = on ? `${now.section !== null ? `${s.sections[now.section]?.name}, ` : ''}${clock(now.from)} to ${clock(now.to)}` : '';
  const whole = now.section !== null, mine = !!s?.entry;
  $('rename').hidden = !whole || !mine; $('split').hidden = !whole || !mine; $('join').hidden = !whole || !mine || now.section === 0; $('makesection').hidden = whole || !mine;
  $('undo').hidden = !before;
  if (on) { const w = $('paper').clientWidth / s.seconds; $('marked').style.left = `${now.from * w}px`; $('marked').style.width = `${(now.to - now.from) * w}px`; }
};
const mark = (a, b, section = null) => {
  now.from = a; now.to = b; now.section = section;
  if (a === null) { now.loop = false; $('loop').setAttribute('aria-pressed', false); }
  [...$('strip').children].forEach((q, i) => q.tagName === 'BUTTON' && q.setAttribute('aria-pressed', i === section));
  showMark(); aboutWhat();
};

// Sections: names of the player's own, apart from the moods. What is changed here goes to the library as one list.
let before = null, saving = 0;
const place = t => now.song.rows.reduce((a, b) => Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a);  // the nearest beat
const pick = (i, jump = true) => { const q = now.song.sections[i]; if (!q) return; mark(q.at, q.end, i); if (jump) sound.currentTime = q.at; };
const drawStrip = () => {
  const s = now.song;
  if ($('strip').querySelector('input')) return;  // a name is being typed
  $('strip').replaceChildren(...s.sections.map((q, i) => {
    const moods = [...new Set(s.moods.filter((m, k) => m.at < q.end - .01 && (s.moods[k + 1]?.at ?? s.seconds) > q.at + .01).map(m => m.mood))].join(', ');
    const b = h('button', {title: `${q.name}, ${clock(q.at)} to ${clock(q.end)}${moods ? `. Mood: ${moods}` : ''}`, 'aria-pressed': now.section === i, onclick: () => pick(i), ondblclick: () => rename(i)}, q.name);
    b.style.left = `${q.at / s.seconds * 100}%`; b.style.width = `calc(${(q.end - q.at) / s.seconds * 100}% - 2px)`;
    return b;
  }));
};
const saveSections = quietly(async (list, chosen = null) => {  // list: [[position, row, name]]
  const s = now.song, was = s.sections[0]?.named ? s.sections.map(q => [q.position, q.row, q.name]) : [];
  before = {entry: s.entry, list: was};
  if (list.length) {  // shown at once; the library follows
    const when = (p, r) => s.sections.find(q => q.position === p && q.row === r)?.at ?? s.rows.find(q => q[1] === p && q[3] === r)?.[0];
    const fresh = list.map(([position, row, name]) => ({position, row, name, named: true, at: when(position, row)})).sort((a, b) => a.at - b.at);
    fresh.forEach((q, i) => q.end = fresh[i + 1]?.at ?? s.seconds);
    s.sections = fresh; drawStrip();
    const i = chosen ? fresh.findIndex(q => q.position === chosen[0] && q.row === chosen[1]) : -1;
    i >= 0 ? pick(i, false) : mark(null, null);
  } else mark(null, null);
  saving++;
  try { await call('/api/change', {name: s.entry, ref: s.ref, do: 'sections', sections: list}); } finally { saving--; refresh(); }
});
const listed = () => now.song.sections.map(q => [q.position, q.row, q.name]);
const rename = i => {
  const s = now.song, q = s.sections[i], b = $('strip').children[i];
  if (!s.entry) return oops('Keep this idea first, then you can name its sections.');
  if (!b || b.tagName !== 'BUTTON') return;
  pick(i, false);
  const name = h('input', {value: q.name, maxLength: 40, 'aria-label': 'Name of this section'}); let done = false;
  name.style.left = `min(${q.at / s.seconds * 100}%, calc(100% - 170px))`; name.style.width = b.style.width;
  const end = keep => {
    if (done) return; done = true;
    const text = name.value.trim(); name.replaceWith(b);
    if (keep && text && text !== q.name) { const list = listed(); list[i][2] = text; saveSections(list, list[i]); }
  };
  name.onkeydown = e => { if (e.key === 'Enter') end(true); if (e.key === 'Escape') end(false); };
  name.onblur = () => end(true);
  b.replaceWith(name); name.focus(); name.select();
};
$('rename').onclick = () => rename(now.section);
$('split').onclick = async () => {
  const q = now.song.sections[now.section], [, position, , row] = place(sound.currentTime);
  if (sound.currentTime <= q.at || sound.currentTime >= q.end || listed().some(k => k[0] === position && k[1] === row)) return oops('Click inside this section where you want to cut it, then split.');
  const list = listed(), fresh = [position, row, `${q.name} 2`]; list.push(fresh);
  saveSections(list, fresh); rename(now.section ?? -1);
};
$('join').onclick = () => { const list = listed(), i = now.section; list.splice(i, 1); saveSections(list, list[i - 1]); };
$('makesection').onclick = async () => {
  const s = now.song, a = place(now.from), b = place(now.to), list = listed(), same = (k, p) => k[0] === p[1] && k[1] === p[3];
  if (a === b) return oops('Mark a bit more than that.');
  const last = s.seconds - now.to < .4, within = s.sections.filter(q => q.at <= b[0] + .01).pop();
  const keep = list.filter((k, i) => same(k, a) ? false : s.sections[i].at < a[0] || s.sections[i].at > b[0] - .01), fresh = [a[1], a[3], 'New section'];
  keep.push(fresh); if (!last && !keep.some(k => same(k, b))) keep.push([b[1], b[3], within.at < a[0] ? `${within.name} (rest)` : within.name]);
  saveSections(keep, fresh);
  if (now.section !== null) rename(now.section);
};
$('undo').onclick = async () => { const back = before; if (!back || back.entry !== now.song?.entry) return; const done = saveSections(back.list); before = null; showMark(); await done; before = null; showMark(); };
const over = () => {
  const s = now.song, a = now.section === null ? place(now.from) : null, b = now.section === null ? place(now.to) : null, q = now.section === null ? null : s.sections[now.section], next = q && s.sections[now.section + 1];
  return {ref: s.ref, name: q ? q.name : `${clock(now.from)} to ${clock(now.to)}`, mute: [...now.muted], from: q ? [q.position, q.row] : [a[1], a[3]], to: q ? (next ? [next.position, next.row] : null) : s.seconds - now.to < .4 ? null : [b[1], b[3]]};
};
$('over').onclick = quietly(async () => { const ask = over(); sound.pause(); $('over').disabled = true; try { nood = await call('/api/noodle', {do: 'open', over: {...ask, source: nood.source}}); shape = ''; show('noodle', true); } finally { $('over').disabled = false; } });
let drag = null;
const when = e => { const r = $('paper').getBoundingClientRect(); return Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * now.song.seconds; };
$('paper').addEventListener('pointerdown', e => { if (!now.song) return; drag = {x: e.clientX, t: when(e), far: false}; $('paper').setPointerCapture(e.pointerId); });
$('paper').addEventListener('pointermove', e => { if (!drag) return; drag.far ||= Math.abs(e.clientX - drag.x) > 5; if (drag.far) mark(Math.min(drag.t, when(e)), Math.max(drag.t, when(e))); });
$('paper').addEventListener('pointerup', () => { if (!drag) return; sound.currentTime = drag.far ? now.from : drag.t; if (!drag.far && now.from !== null && (drag.t < now.from || drag.t > now.to)) mark(null, null); drag = null; });
$('paper').addEventListener('pointercancel', () => drag = null);
$('loop').onclick = () => { now.loop = !now.loop; $('loop').setAttribute('aria-pressed', now.loop); if (now.loop) { sound.currentTime = now.from; sound.play(); } };
$('unmark').onclick = () => mark(null, null);
const toggle = () => { if (!now.song) return; sound.paused ? sound.play().catch(() => {}) : sound.pause(); };
$('play').onclick = toggle;
$('version').onchange = e => open(`lib:${now.song.entry}:${e.target.value}`, {play: !sound.paused, at: sound.currentTime, keep: true});
const nameSong = () => {
  const s = now.song, box = $('newtitle'); if (!s?.entry || !box.hidden) return;
  box.value = s.title; box.hidden = false; $('title').hidden = true; box.focus(); box.select();
  const end = keep => {
    if (box.hidden) return; box.hidden = true; $('title').hidden = false;
    const text = box.value.trim(); if (!keep || !text || text === s.title) return;
    s.title = text; if (now.song === s) drawStage();
    quietly(() => call('/api/change', {name: s.entry, do: 'rename', text}))();
  };
  box.onkeydown = e => { if (e.key === 'Enter') end(true); if (e.key === 'Escape') end(false); };
  box.onblur = () => end(true);
};
$('title').ondblclick = nameSong;
const copySong = quietly(async () => {
  const s = now.song; if (!s?.entry) return oops('Pick a song from the library first.');
  sound.pause(); document.body.inert = true; $('title').textContent = 'Making a copy…';  // nothing may land on the first one meanwhile
  let done = false;
  try { const made = await call('/api/change', {name: s.entry, ref: s.ref, do: 'copy', project: inProject()}); show('about'); await open(`lib:${made.name}:0`); done = now.song?.entry === made.name; }
  finally { document.body.inert = false; drawStage(); }
  if (done) nameSong();
});
$('copy').onclick = copySong;
const ways = on => { $('ways').hidden = !on; $('new').setAttribute('aria-expanded', on); $('waycopy').disabled = !now.song?.entry; };
$('new').onclick = () => ways($('ways').hidden);
$('ways').onclick = e => {
  const way = e.target.closest('button')?.dataset.way; if (!way) return; ways(false);
  if (way === 'copy') copySong(); else { show(way); if (way === 'ideas') $('words').focus(); }
};
$('star').onclick = quietly(async () => { await call('/api/change', {name: now.song.entry, do: 'star'}); now.song.star = !now.song.star; drawStage(); });
const tick = () => {
  if (now.song) {
    if (now.loop && !sound.paused && (sound.currentTime >= now.to || sound.currentTime < now.from - .3)) sound.currentTime = now.from;
    $('head').style.transform = `translateX(${sound.currentTime / now.song.seconds * $('paper').clientWidth}px)`;
    $('clock').textContent = `${clock(sound.currentTime)} of ${clock(now.song.seconds)}`;
  }
  requestAnimationFrame(tick);
};

// --- tabs ---
let tab = 'about';
const show = (name, fresh = false) => {
  tab = name; document.body.dataset.tab = name;
  for (const b of $('tabs').children) { const on = b.dataset.tab === name; b.setAttribute('aria-selected', on); $(b.dataset.tab).hidden = !on; }
  if (name === 'ideas') loadIdeas(); if (name === 'noodle') fresh ? drawNoodle() : loadNoodle();
  aboutWhat();
};
$('tabs').onclick = e => e.target.dataset.tab && show(e.target.dataset.tab);
const drawAbout = () => {
  const s = now.song, out = [];
  $('noteform').hidden = !s?.entry;
  if (!s) out.push(h('p', {className: 'soft'}, 'Notes and versions of the song show up here.'));
  if (s?.notes) out.push(h('h3', {}, 'Notes'), h('p', {}, s.notes.replaceAll('**', '')));
  if (s?.versions?.length) out.push(h('h3', {}, 'Versions, newest first'), ...[...s.versions].reverse().map(v => h('p', {}, h('button', {className: 'quiet', 'aria-pressed': v.n === s.version, onclick: () => open(`lib:${s.entry}:${v.n}`, {play: true, at: sound.currentTime, keep: true})}, `Version ${v.n}`), ` ${v.note || v.file} `, h('small', {}, v.added || ''))));
  $('history').replaceChildren(...out);
};
$('noteform').onsubmit = quietly(async e => {
  e.preventDefault(); const text = $('note').value.trim(); if (!text) return;
  await call('/api/change', {name: now.song.entry, do: 'note', text, where: now.from !== null ? `${clock(now.from)} to ${clock(now.to)}` : ''});
  $('note').value = ''; refresh();
});
const refresh = quietly(async () => {  // the song changed in the library: show its news, and leave the sound alone unless it has a new version
  if (!now.song?.entry) return;
  const was = now.song, s = await call(`/api/song?ref=${encodeURIComponent(was.ref)}`);
  if (now.song !== was || saving) return;  // newer changes are on their way
  if (s.file !== was.file) open(was.ref, {play: !sound.paused, at: sound.currentTime, keep: true});
  else { s.voices = was.voices; now.song = s; drawStage(); if (now.section !== null) pick(Math.min(now.section, s.sections.length - 1), false); drawAbout(); }
});

// --- ideas ---
let ideas = {ideas: [], sets: []};
const CHIPS = ['rainy', 'hopeful', 'spooky', 'happy', 'sad', 'angry', 'dreamy', 'country', 'rock', 'dance', 'waltz', 'slow', 'fast', '80s'];
$('chips').append(...CHIPS.map(w => h('button', {className: 'quiet', type: 'button', onclick: () => { $('words').value = [$('words').value.trim(), w].filter(Boolean).join(', '); }}, w)));
const loadIdeas = quietly(async set => { ideas = await call('/api/ideas' + (set ? `?set=${encodeURIComponent(set)}` : '')); drawCards(); });
const idea = quietly(async (n, what, more = {}) => {
  const got = await call('/api/idea', {set: ideas.set, n, do: what, project: inProject(), ...more});
  if (got.made) { show('about'); open(`lib:${got.made}:0`, {play: true}); } else { ideas = got; drawCards(); }
});
const drawCards = () => {
  $('make').disabled = ideas.making; $('make').textContent = ideas.making ? 'Writing…' : 'Write four';
  $('sets').hidden = !ideas.sets.length;
  $('sets').replaceChildren(...ideas.sets.map(s => h('option', {value: s.name, selected: s.name === ideas.set}, `${s.words || 'ideas'} (${s.name.slice(6, 8)}/${s.name.slice(4, 6)} ${s.name.slice(9, 11)}:${s.name.slice(11, 13)})`)));
  $('cards').replaceChildren(...ideas.ideas.map(i => {
    const on = now.song?.ref === i.ref, text = h('input', {placeholder: 'What do you think of it?', 'aria-label': `About idea ${i.n}`});
    return h('form', {className: 'card' + (on ? ' on' : ''), onsubmit: e => { e.preventDefault(); if (text.value.trim()) idea(i.n, 'comment', {text: text.value, where: on && sound.currentTime ? `at ${clock(sound.currentTime)}` : ''}); }},
      h('p', {}, h('b', {}, `${i.n}. `), i.text),
      h('div', {}, h('button', {type: 'button', onclick: () => open(i.ref, {play: true})}, 'Play'),
        h('button', {type: 'button', className: 'quiet', 'aria-pressed': i.like > 0, onclick: () => idea(i.n, 'like', {like: i.like > 0 ? 0 : 1})}, 'Like'),
        h('button', {type: 'button', className: 'quiet', 'aria-pressed': i.like < 0, onclick: () => idea(i.n, 'like', {like: i.like < 0 ? 0 : -1})}, 'Not for me')),
      h('div', {}, h('button', {type: 'button', className: 'quiet', disabled: !!i.kept, onclick: () => idea(i.n, 'keep')}, i.kept ? 'In your library' : 'Keep'),
        h('button', {type: 'button', className: 'quiet', onclick: e => { e.target.textContent = 'Writing…'; e.target.disabled = true; idea(i.n, 'whole').then(drawCards); }}, 'Make it a whole song')),
      ...i.said.map(q => h('p', {className: 'soft'}, `“${q}”`)), text);
  }));
  if (!ideas.ideas.length) $('cards').append(h('p', {className: 'soft'}, ideas.making ? '' : 'Type a few words, and I’ll write four short songs to choose from.'));
};
$('sets').onchange = e => loadIdeas(e.target.value);
$('ideaform').onsubmit = quietly(async e => { e.preventDefault(); await call('/api/ideas', {words: $('words').value, style: $('style').value}); ideas.making = true; drawCards(); });

// --- noodle ---
let nood = {open: false, earlier: []}, shape = '', typing = true;
const noodle = quietly(async (what, more = {}) => { sound.pause(); const s = await call('/api/noodle', {do: what, ...(what === 'keep' ? {project: inProject()} : {}), ...more}); if (s.kept) { const back = nood.jam, i = now.section; nood = s; drawNoodle(); show('about'); await open(`lib:${s.kept}:0`, {play: true, at: back && now.from !== null ? now.from : 0}); if (back && i !== null) pick(i); } else { nood = s; drawNoodle(); } });
const loadNoodle = quietly(async () => { nood = await call('/api/noodle'); drawNoodle(); });
const SOURCES = [['keys', 'Keyboard'], ['guitar', 'Guitar'], ['voice', 'Voice']];
const drawNoodle = () => {
  if (tab !== 'noodle') return;
  const live = nood.mode === 'recording', quick = JSON.stringify({...nood, seconds: 0, heard: 0, level: 0, down: 0, jam: nood.jam && {...nood.jam, round: 0, through: 0}});
  if (quick !== shape || !$('noodle').firstChild) {
    if (document.activeElement?.closest('#noodle')?.contains(document.activeElement) && document.activeElement.tagName === 'INPUT' && nood.open) { /* keep what is being typed */ }
    const typed = $('keepname')?.value || '', chosen = $('where')?.value, kept = $('as')?.value;
    shape = quick; $('noodle').replaceChildren(...build());
    if ($('keepname')) $('keepname').value = typed;
    if ($('as') && kept) $('as').value = kept;
    if ($('where') && chosen !== undefined) $('where').value = chosen;
    roll();
  }
  if ($('heard')) $('heard').textContent = `${clock(nood.seconds || 0)}` + (nood.source === 'keys' ? `, ${nood.heard} notes` : '');
  if ($('rounds') && nood.jam) { const j = nood.jam; $('rounds').style.setProperty('--w', `${j.round < 0 ? 0 : (j.through || 0) * 100}%`); $('roundname').textContent = j.round < 0 ? 'Get ready…' : `Round ${j.round + 1}`; }
  if ($('meter')) $('meter').firstChild.style.width = `${Math.min(100, (nood.level || 0) * 140)}%`;
  if ($('down')) $('down').textContent = nood.down?.length ? `${nood.down.length} key${nood.down.length > 1 ? 's' : ''} down` : '';
};
const build = () => {
  const s = nood, b = (text, what, more, set = {}) => h('button', {className: 'quiet', onclick: () => noodle(what, more), ...set}, text);
  if (!s.open) return [h('h3', {}, 'Play it over and over. I’ll work out what you meant.'), h('p', {className: 'soft'}, 'No click, no bars, and mistakes are fine. About eight times round works best.'),
    h('div', {className: 'row'}, h('button', {id: 'rec', style: 'margin-top:14px', onclick: () => noodle('open')}, 'Let’s noodle')),
    s.earlier?.length ? h('div', {className: 'row'}, h('span', {className: 'soft'}, 'Or go on with an earlier one:'), ...s.earlier.slice(0, 5).map(q => b(q.when, 'open', {again: q.take}))) : null].filter(Boolean);
  if (s.thinking) return [h('h3', {}, s.thinking), h('p', {className: 'soft'}, 'This takes a few seconds.')];
  if (s.mode === 'recording') return [s.jam ? h('h3', {id: 'roundname'}, 'Get ready…') : h('h3', {}, 'I’m listening'), s.jam ? h('div', {id: 'rounds'}, h('i')) : null, h('div', {className: 'row'}, h('button', {id: 'rec', className: 'live', onclick: () => noodle('stop')}, 'Done, work it out'), h('output', {id: 'heard'}), s.source !== 'keys' ? h('div', {id: 'meter'}, h('i')) : null, h('span', {id: 'down', className: 'soft'}), b('Throw this away', 'drop')),
    h('p', {className: 'soft'}, s.jam ? 'It goes round and round. Try the same idea a few times, and I’ll keep what you meant. SPACE stops.' : 'Start over whenever you like. SPACE stops.')].filter(Boolean);
  const t = s.tune, out = [s.jam ? h('h3', {}, `Over “${s.jam.section}” of ${s.jam.title}`) : null, h('div', {className: 'row'}, h('button', {id: 'rec', onclick: () => noodle('record')}, t ? 'Play it some more' : 'Start recording'),
    ...SOURCES.map(([k, name]) => b(name, 'source', {source: k}, {'aria-pressed': s.source === k})),
    h('select', {'aria-label': 'Sound', onchange: e => noodle('sound', {name: e.target.value})}, ...s.sounds.map(q => h('option', {selected: q === s.sound}, q))), b('Close', 'close')),
    h('p', {className: 'soft'}, s.source === 'keys' ? (s.midi ? `Hearing ${s.midi}. ` : 'No MIDI keyboard plugged in. ') + 'The computer’s own keys play too: Z to M is the low octave, Q to U the high one.' : 'Close to the mic, one note at a time. Use headphones.')];
  if (s.message) out.push(h('p', {}, s.message));
  if (t) {
    const unsure = Object.values(t.spots).filter(q => q.unsure).length, name = h('input', {id: 'keepname', placeholder: 'Give it a name'});
    out.push(s.jam ? h('div', {className: 'row', style: 'margin-top:12px'}, ...s.jam.tunes.map((q, i) => b(q, 'which', {which: i}, {'aria-pressed': i === t.which}))) : h('h3', {style: 'margin-top:12px'}, `You went round about ${t.times} time${t.times === 1 ? '' : 's'}.`), h('p', {className: 'soft', style: 'margin-bottom:10px'}, unsure ? `${unsure} spot${unsure > 1 ? 's' : ''} I’m not sure of, drawn in red. Click one to choose what you meant.` : 'I’m fairly sure of all of it.'),
      h('canvas', {id: 'roll', onclick: pickSpot}),
      t.spot !== null && t.spots[t.spot] ? h('div', {className: 'row ways'}, h('span', {}, `Beat ${t.spots[t.spot].beat}:`), ...t.spots[t.spot].ways.map((w, i) => b(w, 'pick', {spot: t.spot, way: i}, {'aria-pressed': i === t.spots[t.spot].pick}))) : null,
      h('div', {className: 'row'}, s.mode === 'listening' ? b('Stop', 'stop') : h('button', {onclick: () => noodle('hear')}, 'Hear it tidied'), b('Hear it as I played it', 'own'), ...(s.jam ? [] : [b('Slower', 'bpm', {bpm: t.bpm - 4}), h('output', {}, `${t.bpm} BPM`), b('Faster', 'bpm', {bpm: t.bpm + 4})]),
        t.slows ? b(t.straight ? 'Put my slowing down back' : 'Keep the tempo even', 'straight') : null, t.of > 1 && !s.jam ? b(`Another tune (${t.which + 1} of ${t.of})`, 'other') : null),
      s.jam ? keepJam(s) : h('form', {onsubmit: e => { e.preventDefault(); noodle('keep', {title: name.value}); }}, name, h('button', {}, 'Keep it')));
  }
  return out.filter(Boolean);
};
const keepJam = s => {  // where the part goes: on a free track, or in place of one
  const mine = now.song && now.song.ref === s.jam.ref, names = mine ? now.song.voices : [];
  const where = h('select', {id: 'where', 'aria-label': 'Where it goes'}, s.jam.free ? h('option', {value: ''}, 'On a free track') : h('option', {value: ''}, 'Choose a track to replace'), ...names.map(v => h('option', {value: v.voice, selected: now.muted.has(v.voice) && now.muted.size === 1}, `Instead of ${v.sounds[0].split(': ')[0]} (track ${v.voice})`)),
    now.muted.size > 1 && mine ? h('option', {value: [...now.muted].join(','), selected: true}, 'Instead of all the muted tracks') : null);
  const as = h('select', {id: 'as', 'aria-label': 'Save it as'}, h('option', {value: ''}, 'In this song, as a new version'), s.jam.ref?.startsWith('lib:') ? h('option', {value: 'copy'}, 'In a copy, as a new song') : null);
  return h('form', {onsubmit: e => { e.preventDefault(); if (!s.jam.free && !where.value) return oops('Every track is busy in this section. Choose which one your part should replace.'); noodle('keep', {copy: as.value === 'copy', replace: where.value ? where.value.split(',').map(Number) : []}); }}, where, as, h('button', {}, 'Put it in the song'));
};
const roll = () => {
  const c = $('roll'), t = nood.tune; if (!c || !t) return;
  const w = c.clientWidth, high = c.clientHeight, r = devicePixelRatio || 1; c.width = w * r; c.height = high * r;
  const g = c.getContext('2d'); g.scale(r, r);
  const low = Math.min(...t.notes.map(n => n[2])) - 1, span = Math.max(8, Math.max(...t.notes.map(n => n[2])) - low + 1);
  for (let q = 0; q < t.rows; q += t.bar) { g.fillStyle = '#ffffff22'; g.fillRect(q / t.rows * w, 0, 1, high); }
  for (const [a, b, p, unsure, spot] of t.notes) { g.fillStyle = unsure ? '#ff5b45' : spot === t.spot ? '#fff' : '#ffb92e'; g.fillRect(a / t.rows * w, high - (p - low + 1) / (span + 1) * high, Math.max(3, (b - a) / t.rows * w - 1.5), Math.max(4, high / (span + 1) - 1)); }
};
const pickSpot = e => {
  const t = nood.tune, row = e.offsetX / e.target.clientWidth * t.rows, near = t.notes.filter(n => t.spots[n[4]]).sort((a, b) => Math.abs(a[0] - row) - Math.abs(b[0] - row))[0];
  if (!near) return oops('You always played the same there, so there is nothing else to choose.');
  t.spot = near[4]; shape = ''; drawNoodle();
};

// --- keys ---
const free = e => e.target.closest?.('input,textarea,select') || e.ctrlKey || e.metaKey || e.altKey;
const pressed = new Set();
addEventListener('keydown', e => {
  if (free(e)) return;
  if (e.key === ' ') {
    e.preventDefault(); if (e.repeat) return;
    if (tab === 'noodle' && nood.open && !nood.thinking) noodle(nood.mode === 'recording' ? 'stop' : 'record'); else if (tab !== 'noodle') toggle();
  } else if (tab !== 'noodle' && now.song && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
    e.preventDefault(); const n = now.song.sections.length, i = now.section ?? now.song.sections.findIndex(q => sound.currentTime < q.end); pick((i + (now.section === null ? 0 : e.key === 'ArrowRight' ? 1 : -1) + n) % n);
  } else if (tab === 'noodle' && nood.open && nood.source === 'keys' && e.key.length === 1 && !e.repeat) {
    const key = e.key.toLowerCase(); pressed.add(key); call('/api/noodle', {do: 'key', key, down: true, shift: e.shiftKey}).catch(() => {});
  }
});
addEventListener('keyup', e => { if (e.key === ' ' && !free(e)) e.preventDefault(); const key = e.key.toLowerCase(); if (pressed.delete(key)) call('/api/noodle', {do: 'key', key, down: false}).catch(() => {}); });
addEventListener('blur', () => { for (const key of pressed) call('/api/noodle', {do: 'key', key, down: false}).catch(() => {}); pressed.clear(); });

// --- talking to Claude ---
const aboutNow = () => {
  const s = now.song, out = {view: {about: 'song'}[tab] || tab, project: inProject()}; if (!s) return out;
  if (s.entry && tab === 'about') out.project = Object.keys(s.projects || {}).join(', ');
  Object.assign(out, {ref: s.ref, title: s.title, file: s.file, muted: [...now.muted]});
  if (now.from !== null) {
    if (now.section !== null) out.section = s.sections[now.section].name;
    out.from = +now.from.toFixed(2); out.to = +now.to.toFixed(2);
    const near = t => s.rows.reduce((a, b) => Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a), a = near(now.from), b = near(now.to);
    out.rows = `position ${a[1]} (pattern ${a[2]}) row ${a[3]} to position ${b[1]} (pattern ${b[2]}) row ${b[3]}`;
  }
  return out;
};
const aboutWhat = () => { const a = aboutNow(); $('aboutwhat').textContent = a.title ? `About ${a.title}` + (a.section ? `, ${a.section}` : '') + (a.from !== undefined ? `, ${clock(a.from)} to ${clock(a.to)}` : '') : ''; if (a.project) $('aboutwhat').textContent += `${a.title ? ' · ' : 'For '}${a.project.split(', ').map(n => projects().find(p => p.name === n)?.title || n).join(', ')}`; };
const addSaid = q => {
  const end = $('said').scrollHeight - $('said').scrollTop - $('said').clientHeight < 60, a = q.about;
  $('said').append(h('li', {className: q.who}, q.who === 'event' ? `You ${q.text}` : q.text, a?.title && a.from !== undefined ? h('small', {}, `${a.title}, ${a.section ? `${a.section}, ` : ''}${clock(a.from)} to ${clock(a.to)}`) : null));
  if (end || q.who === 'player') $('said').scrollTop = 1e9;
};
const listening = on => { $('there').textContent = on ? 'Listening' : 'Not listening right now. Messages wait until Claude looks.'; };
const loadTalk = quietly(async () => { const t = await call('/api/talk'); $('said').replaceChildren(); t.talk.forEach(addSaid); listening(t.listening); $('said').scrollTop = 1e9; if (!t.talk.length) $('said').append(h('li', {className: 'event'}, 'Mark a bit of a song and say what you’d like changed.')); });
const send = quietly(async () => { const text = $('say').value.trim(); if (!text) return; await call('/api/say', {text, about: aboutNow()}); $('say').value = ''; });
$('sayform').onsubmit = e => { e.preventDefault(); send(); };
$('say').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });

// --- news from the tool ---
const news = new EventSource('/events');
const on = (kind, work) => news.addEventListener(kind, e => work(JSON.parse(e.data)));
let cut = false;
news.onopen = () => { if (cut) { cut = false; loadShelf(); loadTalk(); } };
news.onerror = () => { cut = true; $('there').textContent = 'The tool has stopped.'; };
on('library', () => { loadShelf(); refresh(); });
on('talk', addSaid);
on('listening', listening);
on('noodle', s => { nood = s; drawNoodle(); });
on('show', q => { show('about'); open(q.ref, {at: q.at || 0, play: !!q.play}); });
on('ideas', q => { ideas.making = false; if (q.error) { oops(q.error); drawCards(); } else loadIdeas(q.set); });

$('tip').hidden = false; $('tip').textContent = 'The notes of a song show up here.';
drawAbout(); loadShelf(); loadTalk(); requestAnimationFrame(tick);
addEventListener('beforeunload', () => { if (nood.mode === 'recording') navigator.sendBeacon('/api/noodle', new Blob([JSON.stringify({do: 'stop'})], {type: 'application/json'})); });
}
