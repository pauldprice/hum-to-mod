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
const drawShelf = () => {
  $('kinds').replaceChildren(...KINDS.map(([k, name]) => h('button', {'aria-pressed': k === kind, onclick: () => { kind = k; drawShelf(); }}, name)));
  const words = $('search').value.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = entries.filter(e => (words.length || !kind || (kind === 'star' ? e.star : e.kind === kind)) && words.every(w => JSON.stringify([e.title, e.tags, e.key, e.stage, e.character, e.projects]).toLowerCase().includes(w)));
  $('entries').replaceChildren(...shown.map(e => h('li', {}, h('button', {'aria-current': now.song?.entry === e.name, disabled: !e.plays, onclick: () => open(`lib:${e.name}:0`, {play: false})},
    (e.star ? '★ ' : '') + e.title, h('small', {}, [words.length || !kind || kind === 'star' ? e.kind : null, e.stage, e.key, e.seconds && clock(e.seconds)].filter(Boolean).join(', ') || (e.plays ? '' : 'nothing to play yet'))))));
  if (!shown.length) $('entries').append(h('li', {className: 'soft'}, words.length ? 'Nothing found.' : 'Nothing here yet.'));
};
const loadShelf = quietly(async () => { entries = await call('/api/library'); drawShelf(); });
$('search').addEventListener('input', drawShelf);

// --- the song on the stage ---
const sound = new Audio();
sound.preload = 'auto';
const now = {song: null, muted: new Set(), from: null, to: null, loop: false, want: 0};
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
  if (!keep) { now.muted.clear(); mark(null, null); }
  $('play').disabled = false; $('tip').hidden = true; $('head').hidden = false;
  drawStage(); drawShelf(); drawAbout(); drawCards();
  load(at, play);
});
const drawStage = () => {
  const s = now.song; if (!s) return;
  $('title').textContent = s.title;
  $('facts').textContent = [s.stage, s.key, `${Math.round(s.bpm)} BPM`, clock(s.seconds)].filter(Boolean).join(', ');
  $('star').hidden = !s.entry; $('star').textContent = s.star ? '★' : '☆';
  $('version').hidden = !(s.versions?.length > 1);
  $('version').replaceChildren(...(s.versions || []).map(v => h('option', {value: v.n, selected: v.n === s.version}, `Version ${v.n}: ${v.file}`)));
  $('voices').replaceChildren(...s.voices.map((v, i) => {
    const b = h('button', {className: now.muted.has(v.voice) ? 'off' : '', title: v.sounds.join(', '), 'aria-pressed': now.muted.has(v.voice), onclick: () => mute(v.voice), ondblclick: () => alone(v.voice)}, (v.sounds[0] || '').split(': ')[0]);
    b.style.setProperty('--c', COLOURS[(v.voice - 1) % COLOURS.length]); b.removeAttribute('aria-pressed'); return b;
  }));
  paint(); aboutWhat();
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
  $('marked').hidden = $('loop').hidden = $('unmark').hidden = !on;
  if (on) { const w = $('paper').clientWidth / s.seconds; $('marked').style.left = `${now.from * w}px`; $('marked').style.width = `${(now.to - now.from) * w}px`; }
};
const mark = (a, b) => { now.from = a; now.to = b; if (a === null) { now.loop = false; $('loop').setAttribute('aria-pressed', false); } showMark(); aboutWhat(); };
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
const show = name => {
  tab = name; document.body.dataset.tab = name;
  for (const b of $('tabs').children) { const on = b.dataset.tab === name; b.setAttribute('aria-selected', on); $(b.dataset.tab).hidden = !on; }
  if (name === 'ideas') loadIdeas(); if (name === 'noodle') loadNoodle();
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
  if (now.song !== was) return;
  if (s.file !== was.file) open(was.ref, {play: !sound.paused, at: sound.currentTime, keep: true});
  else { s.voices = was.voices; now.song = s; drawStage(); drawAbout(); }
});

// --- ideas ---
let ideas = {ideas: [], sets: []};
const CHIPS = ['rainy', 'hopeful', 'spooky', 'happy', 'sad', 'angry', 'dreamy', 'country', 'rock', 'dance', 'waltz', 'slow', 'fast', '80s'];
$('chips').append(...CHIPS.map(w => h('button', {className: 'quiet', type: 'button', onclick: () => { $('words').value = [$('words').value.trim(), w].filter(Boolean).join(', '); }}, w)));
const loadIdeas = quietly(async set => { ideas = await call('/api/ideas' + (set ? `?set=${encodeURIComponent(set)}` : '')); drawCards(); });
const idea = quietly(async (n, what, more = {}) => {
  const got = await call('/api/idea', {set: ideas.set, n, do: what, ...more});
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
const noodle = quietly(async (what, more = {}) => { sound.pause(); const s = await call('/api/noodle', {do: what, ...more}); if (s.kept) { nood = s; drawNoodle(); show('about'); open(`lib:${s.kept}:0`, {play: true}); } else { nood = s; drawNoodle(); } });
const loadNoodle = quietly(async () => { nood = await call('/api/noodle'); drawNoodle(); });
const SOURCES = [['keys', 'Keyboard'], ['guitar', 'Guitar'], ['voice', 'Voice']];
const drawNoodle = () => {
  if (tab !== 'noodle') return;
  const live = nood.mode === 'recording', quick = JSON.stringify({...nood, seconds: 0, heard: 0, level: 0, down: 0});
  if (quick !== shape || !$('noodle').firstChild) {
    if (document.activeElement?.closest('#noodle')?.contains(document.activeElement) && document.activeElement.tagName === 'INPUT' && nood.open) { /* keep what is being typed */ }
    const typed = $('keepname')?.value || '';
    shape = quick; $('noodle').replaceChildren(...build());
    if ($('keepname')) $('keepname').value = typed;
    roll();
  }
  if ($('heard')) $('heard').textContent = `${clock(nood.seconds || 0)}` + (nood.source === 'keys' ? `, ${nood.heard} notes` : '');
  if ($('meter')) $('meter').firstChild.style.width = `${Math.min(100, (nood.level || 0) * 140)}%`;
  if ($('down')) $('down').textContent = nood.down?.length ? `${nood.down.length} key${nood.down.length > 1 ? 's' : ''} down` : '';
};
const build = () => {
  const s = nood, b = (text, what, more, set = {}) => h('button', {className: 'quiet', onclick: () => noodle(what, more), ...set}, text);
  if (!s.open) return [h('h3', {}, 'Play it over and over. I’ll work out what you meant.'), h('p', {className: 'soft'}, 'No click, no bars, and mistakes are fine. About eight times round works best.'),
    h('div', {className: 'row'}, h('button', {id: 'rec', style: 'margin-top:14px', onclick: () => noodle('open')}, 'Let’s noodle')),
    s.earlier?.length ? h('div', {className: 'row'}, h('span', {className: 'soft'}, 'Or go on with an earlier one:'), ...s.earlier.slice(0, 5).map(q => b(q.when, 'open', {again: q.take}))) : null].filter(Boolean);
  if (s.thinking) return [h('h3', {}, s.thinking), h('p', {className: 'soft'}, 'This takes a few seconds.')];
  if (s.mode === 'recording') return [h('h3', {}, 'I’m listening'), h('div', {className: 'row'}, h('button', {id: 'rec', className: 'live', onclick: () => noodle('stop')}, 'Done, work it out'), h('output', {id: 'heard'}), s.source !== 'keys' ? h('div', {id: 'meter'}, h('i')) : null, h('span', {id: 'down', className: 'soft'}), b('Throw this away', 'drop')),
    h('p', {className: 'soft'}, 'Start over whenever you like. SPACE stops.')];
  const t = s.tune, out = [h('div', {className: 'row'}, h('button', {id: 'rec', onclick: () => noodle('record')}, t ? 'Play it some more' : 'Start recording'),
    ...SOURCES.map(([k, name]) => b(name, 'source', {source: k}, {'aria-pressed': s.source === k})),
    h('select', {'aria-label': 'Sound', onchange: e => noodle('sound', {name: e.target.value})}, ...s.sounds.map(q => h('option', {selected: q === s.sound}, q))), b('Close', 'close')),
    h('p', {className: 'soft'}, s.source === 'keys' ? (s.midi ? `Hearing ${s.midi}. ` : 'No MIDI keyboard plugged in. ') + 'The computer’s own keys play too: Z to M is the low octave, Q to U the high one.' : 'Close to the mic, one note at a time. Use headphones.')];
  if (s.message) out.push(h('p', {}, s.message));
  if (t) {
    const unsure = Object.values(t.spots).filter(q => q.unsure).length, name = h('input', {id: 'keepname', placeholder: 'Give it a name'});
    out.push(h('h3', {style: 'margin-top:12px'}, `You went round about ${t.times} time${t.times === 1 ? '' : 's'}.`), h('p', {className: 'soft', style: 'margin-bottom:10px'}, unsure ? `${unsure} spot${unsure > 1 ? 's' : ''} I’m not sure of, drawn in red. Click one to choose what you meant.` : 'I’m fairly sure of all of it.'),
      h('canvas', {id: 'roll', onclick: pickSpot}),
      t.spot !== null && t.spots[t.spot] ? h('div', {className: 'row ways'}, h('span', {}, `Beat ${t.spots[t.spot].beat}:`), ...t.spots[t.spot].ways.map((w, i) => b(w, 'pick', {spot: t.spot, way: i}, {'aria-pressed': i === t.spots[t.spot].pick}))) : null,
      h('div', {className: 'row'}, s.mode === 'listening' ? b('Stop', 'stop') : h('button', {onclick: () => noodle('hear')}, 'Hear it tidied'), b('Hear it as I played it', 'own'), b('Slower', 'bpm', {bpm: t.bpm - 4}), h('output', {}, `${t.bpm} BPM`), b('Faster', 'bpm', {bpm: t.bpm + 4}),
        t.slows ? b(t.straight ? 'Put my slowing down back' : 'Keep the tempo even', 'straight') : null, t.of > 1 ? b(`Another tune (${t.which + 1} of ${t.of})`, 'other') : null),
      h('form', {onsubmit: e => { e.preventDefault(); noodle('keep', {title: name.value}); }}, name, h('button', {}, 'Keep it')));
  }
  return out.filter(Boolean);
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
  } else if (tab === 'noodle' && nood.open && nood.source === 'keys' && e.key.length === 1 && !e.repeat) {
    const key = e.key.toLowerCase(); pressed.add(key); call('/api/noodle', {do: 'key', key, down: true, shift: e.shiftKey}).catch(() => {});
  }
});
addEventListener('keyup', e => { if (e.key === ' ' && !free(e)) e.preventDefault(); const key = e.key.toLowerCase(); if (pressed.delete(key)) call('/api/noodle', {do: 'key', key, down: false}).catch(() => {}); });
addEventListener('blur', () => { for (const key of pressed) call('/api/noodle', {do: 'key', key, down: false}).catch(() => {}); pressed.clear(); });

// --- talking to Claude ---
const aboutNow = () => {
  const s = now.song, out = {view: {about: 'song'}[tab] || tab}; if (!s) return out;
  Object.assign(out, {ref: s.ref, title: s.title, file: s.file, muted: [...now.muted]});
  if (now.from !== null) {
    out.from = +now.from.toFixed(2); out.to = +now.to.toFixed(2);
    const near = t => s.rows.reduce((a, b) => Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a), a = near(now.from), b = near(now.to);
    out.rows = `position ${a[1]} (pattern ${a[2]}) row ${a[3]} to position ${b[1]} (pattern ${b[2]}) row ${b[3]}`;
  }
  return out;
};
const aboutWhat = () => { const a = aboutNow(); $('aboutwhat').textContent = a.title ? `About ${a.title}` + (a.from !== undefined ? `, ${clock(a.from)} to ${clock(a.to)}` : '') : ''; };
const addSaid = q => {
  const end = $('said').scrollHeight - $('said').scrollTop - $('said').clientHeight < 60, a = q.about;
  $('said').append(h('li', {className: q.who}, q.who === 'event' ? `You ${q.text}` : q.text, a?.title && a.from !== undefined ? h('small', {}, `${a.title}, ${clock(a.from)} to ${clock(a.to)}`) : null));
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
