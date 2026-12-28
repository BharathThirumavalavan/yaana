const WIDE_ENOUGH = 660;
// "before" holds the answer each memory had when it was marked wrong here, so that Undo is exact and the card stays in its place
const now = { state: null, map: null, chats: null, busy: false, path: [], page: 0, result: null, before: new Map(), folds: new Map(), shown: new Map() };
const CARDS_AT_ONCE = 24;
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

const TYPES = [['want', 'What you ask for'], ['debug', 'How you find faults'], ['view', 'How you like to see things'], ['understanding', 'How to explain things to you']];

function whereTrue(row) {
  const project = now.state.projects[row.home] ?? 'one project';
  return { global: 'True in every project', trial: `True in every project, on trial: seen on one day outside ${project}`, project: `Only in ${project}` }[row.scope];
}

function howSure(row) {
  if (row.past) return `Something newer took its place. Last on ${row.last}.`;
  const days = row.used || row.days >= now.state.days_needed ? count(row.days, 'day', 'days') : `${row.days} of ${now.state.days_needed} days`;
  const seen = `seen on ${days}, last on ${row.last}`;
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
  const kind = row.project ? capital(row.kind) : whereTrue(row);
  const details = [row.word && row.text, limits, row.answer !== 'wrong' && [kind, howSure(row)].filter(Boolean).join('. '), row.answer === 'wrong' && 'You marked this wrong. It is not used.'];
  const made = card(`${place}-${row.id}`, row.word ? `“${row.word}”` : row.text, details, marks(row, place), row.answer === 'wrong' ? 'gone' : '');
  if (place !== 'picked') made.classList.add('fact');
  return made;
}

function fold(label, name, content, open = false) {
  return make('details', { open: now.folds.get(name) ?? open, ontoggle: (event) => now.folds.set(name, event.currentTarget.open) }, make('summary', { textContent: label }), content);
}

// "name" remembers how many cards were asked for, so that painting again keeps them
function cards(rows, name, place = 'list') {
  const shown = now.shown.get(name) ?? CARDS_AT_ONCE;
  const box = make('div', { className: 'cards' }, ...rows.slice(0, shown).map((row) => memoryCard(row, place)));
  const left = rows.length - shown;
  if (left > 0) {
    box.append(button(`Show ${Math.min(left, CARDS_AT_ONCE)} more of ${numbered(left)}`, () => {
      now.shown.set(name, shown + CARDS_AT_ONCE);
      const longer = cards(rows, name, place);
      box.replaceWith(longer);
      longer.children[shown].querySelector('button')?.focus();
    }, 'secondary', { className: 'eg-btn eg-btn--secondary more' }));
  }
  return box;
}

// what is used comes first. The rest is folded away, and nothing in it asks for anything
function sorted(rows, name) {
  const removed = rows.filter((row) => row.answer === 'wrong' && !now.before.has(row.id));
  const learning = rows.filter((row) => row.answer !== 'wrong' && !row.used && !row.past);
  const earlier = rows.filter((row) => row.past);
  const folded = new Set([...removed, ...learning, ...earlier]);
  const main = rows.filter((row) => !folded.has(row)).reverse();
  return [main.length && cards(main, name),
    learning.length && fold(`Still learning (${learning.length})`, `${name}:learning`, make('div', {},
      make('p', { className: 'lead', textContent: 'Your assistant is not told these yet. Something becomes a fact once it showed on enough different days in one project. You do not have to do anything.' }), cards(learning, `${name}:learning`))),
    earlier.length && fold(`Earlier, since replaced (${earlier.length})`, `${name}:earlier`, cards(earlier, `${name}:earlier`)),
    removed.length && fold(`Marked wrong (${removed.length})`, `${name}:wrong`, cards(removed, `${name}:wrong`))].filter(Boolean);
}

function group(rows, name, none) { return [!rows.some((row) => row.used) && make('p', { className: 'lead', textContent: none }), ...sorted(rows, name)].filter(Boolean); }

function paintAbout({ memories }) {
  byId('about').replaceChildren(
    head('What Yaana knows about you', 'Your assistant is told these. Yaana learned them from your conversations and keeps them up to date. If one is not true, press Wrong.'),
    ...TYPES.flatMap(([kind, title]) => [make('h3', { className: 'title-2', textContent: title }),
      ...group(memories.filter((row) => row.kind === kind), `about:${kind}`, 'Nothing here is a fact yet.')]),
    make('h3', { className: 'title-2', textContent: 'Your words' }),
    ...group(memories.filter((row) => row.word), 'words', 'No word of yours is clear enough yet. Yaana needs about four conversations that use it the same way.'));
}

function paintProjects({ memories, projects }) {
  const facts = Object.groupBy(memories.filter((row) => row.project), (row) => row.project);
  const keys = Object.keys(facts).sort((one, other) => facts[other].length - facts[one].length);
  byId('projects').replaceChildren(
    head('What is decided, per project', keys.length ? 'Your assistant searches these facts while it works. A newer decision replaces the older one. If one is not true, press Wrong.'
      : 'Nothing here yet. Goals, limits and decisions you state in a conversation end up here, each as one short sentence.'),
    ...keys.map((key) => {
      const made = fold(`${projects[key] ?? key} (${numbered(facts[key].length)})`, `project:${key}`, make('div', {}, ...group(facts[key], key, 'Nothing is sure enough to use yet.')), keys.length === 1);
      made.classList.add('project');
      return made;
    }));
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

function paintTold({ told, told_in: toldIn, projects, attach }) {
  const words = make('pre', { id: 'told-text', textContent: told });
  const here = Object.entries(toldIn).map(([key, text]) => fold(projects[key], `told:${key}`, make('pre', { textContent: text })));
  const command = make('pre', { textContent: attach });
  byId('told').replaceChildren(...[
    head('What your assistant is told', told ? 'This is the exact text about you in every project, word for word. Paste it into any chat website to use it there. Goals, limits and decisions are only given when your assistant searches for them.'
      : 'Nothing is true in every project yet. The exact text appears here once something is.', told && button('Copy as text', () => copy(told, words))),
    told && words,
    here.length > 0 && make('h3', { className: 'title-2', textContent: 'Added in one project only' }),
    ...here,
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
    learned.length && cards(learned, 'learned', 'learned'),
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

// "key" is the button that was pressed: it stays in its place, so the keyboard stays on it
async function visit(path, page = 0, key = null) {
  [now.path, now.page] = [path, page];
  await attempt(paintMap);
  say('');
  if (key && !document.querySelector(`[data-key="${key}"]`)?.disabled) return focusOn(key);
  const panel = byId('picked');
  panel.focus({ preventScroll: true });
  if (!key && panel.offsetTop > byId('picture').offsetTop && now.map.here?.kind !== 'source') panel.scrollIntoView();
}

function paintSteps() {
  const { steps } = now.map;
  byId('steps').replaceChildren(...steps.map(({ label, path, page }, place) => {
    const last = place === steps.length - 1;
    return make('button', { type: 'button', className: `eg-chip${last ? ' is-selected' : ''}`, title: label, disabled: last, 'aria-current': last ? 'location' : undefined, onclick: () => visit(path, page) },
      make('span', { textContent: label }));
  }));
}

// the same two buttons turn the page in a group, and go from memory to memory in an open one
function paintPager() {
  const { beside, page, first, items, of, more } = now.map;
  const step = (label, key, path, to) => button(label, () => visit(path, to, key), 'secondary', { disabled: !path, 'data-key': key });
  if (beside) {
    return byId('pager').replaceChildren(make('p', { textContent: `Memory ${numbered(beside.place)} of ${numbered(beside.of)}` }),
      step('Previous', 'step:previous', beside.before), step('Next', 'step:next', beside.after));
  }
  const isMemory = now.map.here && now.map.here.kind !== 'source';
  if (isMemory || !of || (!page && !more)) return byId('pager').replaceChildren();
  byId('pager').replaceChildren(make('p', { textContent: `${numbered(first)} to ${numbered(first + items.length - 1)} of ${numbered(of)}` }),
    step('Previous', 'step:previous', page > 0 && now.path, page - 1), step('Next', 'step:next', more && now.path, page + 1));
}

function groupCard({ here, all, of, items }) {
  const card = (title, text) => make('article', { className: 'eg-card' }, make('h3', { className: 'display-sm', textContent: title }), make('p', { className: 'about', textContent: text }));
  if (!here) return card('Where shall we look?', `Yaana keeps ${numbered(all)} ${all === 1 ? 'memory' : 'memories'} here. Pick a place to visit, or search for a word.`);
  if (!of) return card(here.label, 'No memory has all of these words. Try fewer, or another word.');
  const order = items[0].kind === 'source' ? `Sorted into ${numbered(of)} topics, the biggest first. A memory can be in more than one.` : 'What is in use comes first, the newest at the top.';
  return card(here.label, `${detailOf(here)}. ${order}`);
}

function paintPicked() {
  const { items, first, of, more, page } = now.map;
  // a memory just marked wrong has left the map, but its card stays for Undo
  const own = now.state.memories.find((row) => row.id === now.path.at(-1));
  const isOpen = own && now.map.here?.id === own.id;
  byId('picked').replaceChildren(...[own ? memoryCard(own, 'picked') : groupCard(now.map),
    isOpen && make('h3', { className: 'title', textContent: of > items.length ? `Connected, ${first} to ${first + items.length - 1} of ${of}` : `Connected (${of})` }),
    list(isOpen ? 'Connected memories' : 'What is here', items, (item) => visit(item.path)),
    isOpen && (more || page > 0) && button(more ? 'More connected' : 'Back to the first ones', () => visit(now.path, more ? page + 1 : 0), 'secondary', { className: 'eg-btn eg-btn--secondary more' })].filter(Boolean));
}

function paintPicture() {
  const { here, items, all } = now.map;
  neuralMap(byId('picture'), here ?? { label: 'All memories', kind: 'source', size: 40, holds: all, past: false }, items, (item) => visit(item.path));
}

async function paintMap() {
  if (byId('map').hidden) return;
  now.map = await ask('map', { path: now.path, page: now.page, narrow: byId('picture').clientWidth < WIDE_ENOUGH });
  now.page = now.map.page;
  for (const part of [document.querySelector('.workspace'), byId('skip'), byId('finder'), byId('way')]) part.hidden = !now.map.all;
  if (!now.map.all) return;
  paintSteps();
  paintPager();
  paintPicked();
  paintPicture();
}

async function refresh() {
  now.state = await ask('state');
  if (!now.state.problems.length) now.chats ??= await ask('reading');
  const { problems, home } = now.state;
  showProblems(problems);
  byId('greeting').textContent = 'This is Yaana. It learns how you work from your conversations, by itself.';
  byId('home').textContent = home;
  paintMapHead();
  for (const [name, paint] of [['about', paintAbout], ['projects', paintProjects], ['told', paintTold]]) if (!byId(name).hidden) paint(now.state);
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
byId('closed').prepend(eye(16, false));
byId('finder').append(searchBar('Find a memory', (words) => visit(words ? [`search:${words}`] : [])));
document.querySelector('.eg-dialog__eyes').append(eye(52, true, [0.15, -0.1]), eye(52, true, [0.15, -0.1]));
byId('erase').addEventListener('click', () => byId('confirm').showModal());
byId('keep').addEventListener('click', () => byId('confirm').close());
byId('erase-now').addEventListener('click', () => attempt(async () => {
  byId('confirm').close();
  await ask('erase', { confirmed: true });
  [now.path, now.page] = [[], 0];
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
