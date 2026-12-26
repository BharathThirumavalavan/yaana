const WIDE_ENOUGH = 660;
// "before" holds the answer each memory had when it was marked wrong here, so that Undo is exact and the card stays in its place
const now = { state: null, map: null, chats: null, busy: false, picked: null, result: null, before: new Map(), folds: new Map() };
const host = watcher(88);

function say(news) { byId('news').textContent = news; }

function showProblems(problems) { byId('problems').replaceChildren(...problems.map((text) => alertBlock('danger', text))); }

async function send(path, body) {
  let answer;
  try {
    answer = await fetch(path, { method: body ? 'POST' : 'GET', headers: body && { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
  } catch {
    throw new Error('Yaana has stopped because it was not used. Open it again to go on.');
  }
  if (!answer.ok) throw new Error((await answer.json()).problem);
  return answer;
}

async function ask(path, body) { return (await send(path, body)).json(); }

async function attempt(action) {
  try {
    showProblems([]);
    await action();
  } catch (error) {
    showProblems([error.message]);
  }
}

function count(number, one, many) { return `${number} ${number === 1 ? one : many}`; }

function head(title, text, action) {
  return make('div', { className: 'head' }, make('div', {}, make('h2', { className: 'display-sm', textContent: title }), make('p', { textContent: text })), action);
}

function focusOn(key) {
  const same = [...document.querySelectorAll(`[data-key="${CSS.escape(key)}"]`)].find((element) => element.offsetParent);
  same?.focus();
}

// everything on the page is painted again from what Yaana has stored, then the keyboard goes back to where it was
function change(path, body, news, key) {
  return attempt(async () => {
    await ask(path, body);
    await refresh();
    focusOn(key);
    say(news);
  });
}

function capital(text) { return text[0].toUpperCase() + text.slice(1); }

function howSure(row) {
  if (row.past) return `Something newer took its place. Last on ${row.last}.`;
  const seen = `seen in ${count(row.chats, 'conversation', 'conversations')}, last on ${row.last}`;
  if (row.answer === 'right') return `You said this is right. ${capital(seen)}.`;
  if (row.answer === 'sometimes') return `Only sometimes true, you said. ${capital(seen)}.`;
  return `${row.confidence}% sure, ${seen}.`;
}

function card(id, title, details, buttons, look = '') {
  return make('article', { className: 'eg-card' }, make('p', { className: `title ${look}`, id, textContent: title }),
    ...details.filter(Boolean).map((text) => make('p', { className: 'about', textContent: text })), make('div', { className: 'row' }, ...buttons));
}

function marks(row, place) {
  const described = { 'aria-describedby': `${place}-${row.id}` };
  const mark = (label, answer, news, next) => button(label, () => {
    if (answer === 'wrong') now.before.set(row.id, row.answer);
    return change('answer', { ids: [row.id], answer }, news, `${row.id}:${next}`);
  }, 'secondary', { ...described, 'data-key': `${row.id}:${label}` });
  if (row.answer === 'wrong') return [mark('Undo', now.before.get(row.id) ?? null, 'Yaana has it back.', 'Wrong')];
  return [!row.used && !row.past && mark('Right', 'right', 'Saved. Your assistant uses it from now on.', 'Wrong'),
    mark('Wrong', 'wrong', 'Removed. Your assistant is not told this, and Yaana does not learn it again.', 'Undo')].filter(Boolean);
}

function memoryCard(row, place) {
  const limits = [row.when && `When: ${row.when}`, row.except && `Except: ${row.except}`].filter(Boolean).join('. ');
  const kind = row.project && capital(row.kind);
  const details = [row.word && row.text, limits, row.answer !== 'wrong' && [kind, howSure(row)].filter(Boolean).join('. '), row.answer === 'wrong' && 'You marked this wrong. It is not used.'];
  const made = card(`${place}-${row.id}`, row.word ? `“${row.word}”` : row.text, details, marks(row, place), row.answer === 'wrong' ? 'gone' : '');
  if (place !== 'picked') made.classList.add('fact');
  return made;
}

function fold(label, name, content, open = false) {
  return make('details', { open: now.folds.get(name) ?? open, ontoggle: (event) => now.folds.set(name, event.currentTarget.open) }, make('summary', { textContent: label }), content);
}

function cards(rows, place = 'list') { return make('div', { className: 'cards' }, ...rows.map((row) => memoryCard(row, place))); }

// what is used comes first. The rest is folded away, and nothing in it asks for anything
function sorted(rows, name) {
  const removed = rows.filter((row) => row.answer === 'wrong' && !now.before.has(row.id));
  const learning = rows.filter((row) => row.answer !== 'wrong' && !row.used && !row.past);
  const earlier = rows.filter((row) => row.past);
  const main = rows.filter((row) => ![...removed, ...learning, ...earlier].includes(row)).reverse();
  return [main.length && cards(main),
    learning.length && fold(`Still learning (${learning.length})`, `${name}:learning`, make('div', {},
      make('p', { className: 'lead', textContent: 'Your assistant is not told these yet. Yaana uses them once enough conversations agree, or drops them. You do not have to do anything.' }), cards(learning))),
    earlier.length && fold(`Earlier, since replaced (${earlier.length})`, `${name}:earlier`, cards(earlier)),
    removed.length && fold(`Marked wrong (${removed.length})`, `${name}:wrong`, cards(removed))].filter(Boolean);
}

function group(title, rows, name, none) {
  return [make('h3', { className: 'title-2', textContent: title }), !rows.some((row) => row.used) && make('p', { className: 'lead', textContent: none }), ...sorted(rows, name)].filter(Boolean);
}

function paintAbout(memories) {
  byId('about').replaceChildren(
    head('What Yaana knows about you', 'Your assistant is told these. Yaana learned them from your conversations and keeps them up to date. If one is not true, press Wrong.'),
    ...group('How you like to work', memories.filter((row) => row.kind === 'preference'), 'about', 'Nothing is sure enough to use yet.'),
    ...group('Your words', memories.filter((row) => row.word), 'words', 'No word of yours is clear enough yet. Yaana needs about four conversations that use it the same way.'));
}

function paintProjects({ memories, projects }) {
  const keys = [...new Set(memories.map((row) => row.project).filter(Boolean))];
  byId('projects').replaceChildren(
    head('What is decided, per project', keys.length ? 'Your assistant searches these facts while it works. A newer decision replaces the older one. If one is not true, press Wrong.'
      : 'Nothing here yet. Goals, limits and decisions you state in a conversation end up here, each as one short sentence.'),
    ...keys.flatMap((key) => group(projects[key] ?? key, memories.filter((row) => row.project === key), key, 'Nothing is sure enough to use yet.')));
}

async function copy(text, source) {
  try {
    await navigator.clipboard.writeText(text);
    say('Copied.');
  } catch {
    getSelection().selectAllChildren(source);
    say('The browser did not allow copying. The text is selected: press Ctrl+C or Command+C.');
  }
}

function paintTold({ told, attach }) {
  const words = make('pre', { id: 'told-text', textContent: told });
  const command = make('pre', { textContent: attach });
  byId('told').replaceChildren(...[
    head('What your assistant is told', told ? 'This is the exact text about you, word for word. Paste it into any chat website to use it there. Project facts are only given when your assistant searches for them.'
      : 'Nothing yet. Once Yaana is sure of something about you, the exact text appears here.', told && button('Copy as text', () => copy(told, words))),
    told && words,
    make('h3', { className: 'title-2', textContent: 'Attach Yaana to Claude Code' }),
    make('p', { className: 'lead', textContent: 'Copy this and run it once in a terminal. Yaana changes no settings by itself.' }),
    command, make('div', { className: 'row' }, button('Copy the command', () => copy(attach, command)))].filter(Boolean));
}

function readButtons() {
  const { chats } = now;
  if (now.busy) return button('Pause', () => attempt(async () => { await ask('stop', {}); say('Pausing after the current step. Nothing is lost.'); }), 'secondary', { 'data-key': 'stop' });
  return chats.unread > 0 && button('Read new conversations', read, 'primary', { disabled: !chats.ready, 'data-key': 'read' });
}

const dayOf = (moment) => new Date(moment).toLocaleDateString('en-GB', { day: 'numeric', month: 'long' });

function paintMapHead() {
  const { chats, state } = now;
  if (!chats) return byId('map-head').replaceWith(Object.assign(head('Yaana cannot open its memory', 'The message above says why. Nothing was changed.'), { id: 'map-head' }));
  const known = state.memories.filter((row) => row.used).length;
  const much = `your ${chats.unread} unread ${chats.unread === 1 ? 'conversation' : 'conversations'}, oldest first${chats.from ? ` from ${dayOf(chats.from)}` : ''},`;
  const reached = chats.up_to ? `Read up to ${dayOf(chats.up_to)}, ${chats.read} of ${chats.total}. ` : '';
  const text = !chats.chats ? 'No Claude Code conversations were found on this computer. Yaana learns from those.'
    : !chats.unread ? 'Every conversation has been read. Come back after some new ones.'
      : !chats.ready ? 'Claude Code was not found on this computer, so new conversations cannot be read.'
        : `${reached}Reading sends the text of ${much} to Claude, through your own Claude Code. It uses your Claude allowance.`;
  byId('map-head').replaceWith(Object.assign(head(known ? `Yaana knows ${count(known, 'thing', 'things')}` : 'Yaana is new here', text, readButtons()), { id: 'map-head' }));
}

async function read() {
  now.busy = true;
  now.result = null;
  now.picked = null;
  host.think(true);
  paintMapHead();
  focusOn('stop');
  const place = byId('reading');
  place.replaceChildren(progress('Reading. This can take a while.'));
  let result;
  await attempt(async () => {
    const answer = await send('read', {});
    result = await eachLine(answer.body, ([done, total, day]) => place.replaceChildren(progress(`${day ? `Read up to ${dayOf(day)}, ` : 'Read '}${done} of ${total}`, done, total)));
  });
  now.busy = false;
  host.think(false);
  now.result = result ?? { cut: true };
  await attempt(async () => {
    now.chats = await ask('reading');
    await refresh();
  });
  paintOutcome();
  if (!byId('map').hidden) place.focus({ preventScroll: true });
  say('Reading has ended.');
}

// painted from what is stored now, so an answer given anywhere shows here too
function paintOutcome() {
  if (now.busy) return;
  byId('reading').replaceChildren(...(now.result ? outcome(now.result) : []));
}

function outcome(result) {
  if (result.cut) return [alertBlock('warning', 'Reading ended early. What was learned so far is kept.')];
  const { learning = 0, questions = [] } = result;
  const learned = (result.learned ?? []).map(({ id }) => now.state.memories.find((row) => row.id === id)).filter(Boolean);
  const ended = result.stopped ? 'Paused. The next reading goes on from here. ' : result.chats ? `Read ${count(result.chats, 'conversation', 'conversations')}. ` : '';
  const nothing = !result.chats && !result.stopped && result.problem;
  return [nothing ? alertBlock('danger', result.problem) : alertBlock('success', `${ended}${learned.length ? `Learned ${count(learned.length, 'new thing', 'new things')}.` : 'Nothing new is sure enough to use.'}`),
    learned.length && cards(learned, 'learned'),
    learning > 0 && make('p', { className: 'about', textContent: `${count(learning, 'thing is', 'things are')} not sure enough yet. Later conversations settle that.` }),
    !nothing && result.problem && make('p', { className: 'about', textContent: `Note: ${result.problem}` }),
    questions.length && make('h3', { className: 'display-sm', textContent: questions.length === 1 ? 'One question, if you like' : 'Two questions, if you like' }),
    ...questions.map(questionCard)].filter(Boolean);
}

// a question may be ignored: later conversations answer it as well
function questionCard({ word, memories }, place) {
  const ids = memories.map((row) => row.id);
  const [first] = memories;
  const settle = (path, body, news) => () => attempt(async () => {
    await ask(path, body);
    now.result.questions = now.result.questions.filter((question) => question.memories[0].id !== first.id);
    await refresh();
    byId('reading').focus({ preventScroll: true });
    say(news);
  });
  const saved = 'Saved. Your assistant uses it from now on.';
  const wrong = settle('answer', { ids, answer: 'wrong' }, 'Saved. Yaana will not use it.');
  const title = `question-${place}`;
  const right = (row, label) => button(label, settle('answer', { ids: [row.id], answer: 'right' }, saved), 'secondary', { 'aria-describedby': title });
  const choices = word ? [...memories.map((row) => right(row, row.text)), button('None of these', wrong, 'secondary', { 'aria-describedby': title })]
    : [right(first, 'Yes'), !first.project && button('Only sometimes', settle('answer', { ids, answer: 'sometimes' }, saved), 'secondary', { 'aria-describedby': title }), button('No', wrong, 'secondary', { 'aria-describedby': title })].filter(Boolean);
  const skip = button('Skip', settle('skip', { ids }, 'Skipped. Later conversations settle it.'), 'ghost', { 'aria-describedby': title });
  const limits = [first.when && `When: ${first.when}`, first.except && `Except: ${first.except}`].filter(Boolean).join('. ');
  const made = card(title, word ? `What do you mean by “${word}”?` : `Is this true? ${first.text}`, [limits, `Seen in ${count(Math.max(...memories.map((row) => row.chats)), 'conversation', 'conversations')}.`], [...choices, skip]);
  if (word) made.querySelector('.row').classList.add('stacked');
  return made;
}

async function eachLine(body, onStep) {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let left = '';
  let result = null;
  for (let part = await reader.read(); !part.done; part = await reader.read()) {
    const lines = (left + part.value).split('\n');
    left = lines.pop();
    for (const line of lines.map((text) => JSON.parse(text))) {
      if (line.step) onStep(line.step);
      else result = line.result;
    }
  }
  return result;
}

async function pick(id, focusPanel = true) {
  now.picked = id;
  await attempt(paintMap);
  say('');
  const beside = byId('picked').offsetTop <= byId('picture').offsetTop;
  if (id && (focusPanel || !beside)) {
    byId('picked').focus({ preventScroll: true });
    if (!beside) byId('picked').scrollIntoView();
  } else focusOn(`node:${id}`);
}

function paintPicked() {
  const { picked, connections } = now.map;
  const own = now.state.memories.find((row) => row.id === now.picked);
  if (!own && !picked) {
    return byId('picked').replaceChildren(make('article', { className: 'eg-card' }, make('h3', { className: 'display-sm', textContent: 'Pick a memory' }),
      make('p', { textContent: 'Any one you like. It opens here, with everything it is connected to.' })));
  }
  const title = own ? memoryCard(own, 'picked') : make('article', { className: 'eg-card' }, make('h3', { className: 'display-sm', textContent: picked.label }), make('p', { className: 'about', textContent: picked.about }));
  byId('picked').replaceChildren(title, make('h3', { className: 'title', textContent: `Connected (${connections.length})` }),
    connections.length ? list('Connected memories', connections, (id) => pick(id)) : make('p', { className: 'about', textContent: 'Nothing yet. Memories connect when they share a project or a topic.' }));
}

function paintPicture() { neuralMap(byId('picture'), now.map, now.picked, (id) => pick(id === now.picked ? null : id, false)); }

async function paintMap() {
  if (byId('map').hidden) return;
  now.map = await ask('map', { picked: now.picked, narrow: byId('picture').clientWidth < WIDE_ENOUGH });
  const { nodes, all, is_start: isStart, picked } = now.map;
  document.querySelector('.workspace').hidden = byId('skip').hidden = !all;
  const shown = nodes.filter((node) => node.kind !== 'source').length;
  byId('map-note').replaceChildren(...[make('p', { textContent: isStart ? `Showing ${shown} of ${count(all, 'memory', 'memories')}, the newest in use first.` : `Showing what is around this: ${picked.label}` }),
    !isStart && button('Back to the start', () => pick(null, false))].filter(Boolean));
  if (!all) return;
  paintPicked();
  paintPicture();
}

async function refresh() {
  now.state = await ask('state');
  if (!now.state.problems.length) now.chats ??= await ask('reading');
  const { memories, problems, home } = now.state;
  showProblems(problems);
  byId('greeting').textContent = 'This is Yaana. It learns how you work from your conversations, by itself.';
  byId('home').textContent = home;
  paintMapHead();
  paintAbout(memories);
  paintProjects(now.state);
  paintTold(now.state);
  paintOutcome();
  await paintMap();
}

const tabs = [...document.querySelectorAll('[role=tab]')];

function openTab(tab) {
  for (const other of tabs) {
    other.setAttribute('aria-selected', other === tab);
    other.tabIndex = other === tab ? 0 : -1;
    byId(other.getAttribute('aria-controls')).hidden = other !== tab;
  }
  tab.focus();
  say('');
  now.before.clear();
  attempt(refresh);
}

tabs.forEach((tab, place) => {
  tab.addEventListener('click', () => openTab(tab));
  tab.addEventListener('keydown', (event) => {
    const next = { ArrowRight: place + 1, ArrowLeft: place - 1, Home: 0, End: tabs.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    openTab(tabs[(next + tabs.length) % tabs.length]);
  });
});
byId('host').prepend(host);
document.querySelector('.eg-dialog__eyes').append(eye(52, true, [0.15, -0.1]), eye(52, true, [0.15, -0.1]));
byId('erase').addEventListener('click', () => byId('confirm').showModal());
byId('keep').addEventListener('click', () => byId('confirm').close());
byId('erase-now').addEventListener('click', () => attempt(async () => {
  byId('confirm').close();
  await ask('erase', { confirmed: true });
  now.picked = null;
  now.chats = await ask('reading');
  now.result = null;
  await refresh();
  say('Everything is erased.');
}));
let width = 0;
new ResizeObserver(() => {
  const before = width;
  width = byId('picture').clientWidth;
  if (!now.map || !width || before === width) return;
  if ((before < WIDE_ENOUGH) === (width < WIDE_ENOUGH)) paintPicture();
  else attempt(paintMap);
}).observe(byId('picture'));
attempt(refresh);
