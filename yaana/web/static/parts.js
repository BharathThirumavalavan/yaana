const byId = (id) => document.getElementById(id);

function make(tag, given = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(given)) {
    if (name.startsWith('on')) element.addEventListener(name.slice(2), value);
    else if (name in element) element[name] = value;
    else if (value !== undefined) element.setAttribute(name, value);
  }
  element.append(...children.filter(Boolean));
  return element;
}

function draw(tag, given = {}, ...children) {
  const element = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(given)) element.setAttribute(name, value);
  element.append(...children.filter(Boolean));
  return element;
}

// "look" is where the eye looks, as x and y from -1 to 1
function eye(size, open, look = [0, 0]) {
  const parts = open
    ? [draw('circle', { class: 'w', cx: 20, cy: 20, r: 20 }), draw('circle', { class: 'p', cx: 20 + look[0] * 9, cy: 20 + look[1] * 9, r: 9.5 })]
    : [draw('path', { d: 'M6 18c5 11 23 11 28 0' })];
  return draw('svg', { class: 'eg-eye', width: size, height: size, viewBox: '0 0 40 40', 'aria-hidden': true }, ...parts);
}

function watcher(size) {
  const lobes = [[38, 36, 24], [66, 28, 24], [90, 48, 24], [90, 76, 24], [64, 90, 24], [36, 84, 24], [26, 60, 22], [60, 60, 34]];
  const pupils = [43, 75].map((x) => draw('circle', { class: 'p', cx: x, cy: 55, r: 6.5 }));
  const host = make('span', { className: 'eg-watcher', 'aria-hidden': 'true' }, draw('svg', { viewBox: '0 0 120 120' },
    draw('g', { class: 'body' }, ...lobes.map(([cx, cy, r]) => draw('circle', { cx, cy, r }))),
    draw('path', { class: 'fold', d: 'M34 30q10 8 18-2t18 2t16-2' }),
    ...[43, 75].map((cx) => draw('circle', { class: 'w', cx, cy: 55, r: 13 })), ...pupils,
    draw('path', { class: 'lid', d: 'M49 77q10 8 20 0' })));
  host.style.width = host.style.height = `${size}px`;
  const lookAt = (x, y) => pupils.forEach((pupil) => pupil.setAttribute('transform', `translate(${x * 5.5} ${y * 5.5})`));
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  addEventListener('pointermove', (event) => {
    if (still.matches || host.classList.contains('is-thinking')) return;
    const box = host.getBoundingClientRect();
    const [x, y] = [event.clientX - box.left - box.width / 2, event.clientY - box.top - box.height / 2];
    const far = Math.max(80, Math.hypot(x, y));
    lookAt(x / far, y / far);
  });
  host.think = (busy) => { host.classList.toggle('is-thinking', busy); lookAt(...(busy ? [0.3, -0.85] : [0, 0])); };
  return host;
}

const wormY = (x) => 22 - Math.sin((x / 400) * Math.PI * 12) * 11;

function worm(from, to) {
  const points = Array.from({ length: 121 }, (_, i) => from + ((to - from) * i) / 120);
  return `M${points.map((x) => `${x.toFixed(1)} ${wormY(x).toFixed(1)}`).join('L')}`;
}

function progress(label, done, total) {
  const known = total > 0;
  const end = 14 + (known ? done / total : 0) * 372;
  const bar = { role: 'progressbar', 'aria-label': label, 'aria-valuemin': 0, 'aria-valuemax': total || 1, 'aria-valuenow': known ? done : undefined };
  return make('div', { className: 'eg-progress' }, make('div', { className: 'eg-progress__head' }, make('span', { textContent: label })),
    make('div', bar, draw('svg', { viewBox: '0 0 400 44', 'aria-hidden': true }, draw('path', { class: 'rest', d: worm(14, 386) }),
      known ? draw('path', { class: 'done', d: worm(14, end) }) : draw('path', { class: 'run', d: worm(14, 386), pathLength: 100 }),
      known && draw('g', { transform: `translate(${end} ${wormY(end)})` }, draw('circle', { class: 'w', r: 12 }), draw('circle', { class: 'p', cx: 4, r: 5.5 })))));
}

function button(label, onclick, look = 'secondary', given = {}) {
  return make('button', { type: 'button', className: `eg-btn eg-btn--${look}`, textContent: label, onclick, ...given });
}

function alertBlock(tone, text) { return make('div', { className: `eg-alert eg-alert--${tone}` }, make('p', { textContent: text })); }

const numbered = (number) => number.toLocaleString('en');

function detailOf(item) { return item.kind === 'source' ? [`${numbered(item.holds)} ${item.holds === 1 ? 'memory' : 'memories'}`, item.detail].filter(Boolean).join('. ') : item.detail; }

function list(label, items, onPick) {
  return make('ul', { className: 'eg-list', 'aria-label': label }, ...items.map((item) => make('li', {},
    make('button', { type: 'button', className: 'eg-row', onclick: () => onPick(item) },
      make('span', { className: 'eg-row__main' }, make('span', { className: 'eg-row__title', textContent: item.label }), make('span', { className: 'eg-row__detail', textContent: detailOf(item) })),
      (item.kind === 'new' || item.past) && make('span', { className: 'eg-chip', textContent: item.past ? 'Replaced' : 'Learning' })))));
}

function searchBar(label, onSearch) {
  const words = make('input', { className: 'eg-prompt__input', type: 'search', 'aria-label': label, placeholder: label, maxLength: 80, autocomplete: 'off' });
  const icon = draw('svg', { width: 20, height: 20, viewBox: '0 0 20 20', 'aria-hidden': true }, draw('circle', { cx: 9, cy: 9, r: 5.5 }), draw('path', { d: 'M13.2 13.2 17 17' }));
  return make('form', { className: 'eg-prompt', role: 'search', onsubmit: (event) => { event.preventDefault(); onSearch(words.value.trim()); } },
    words, make('button', { type: 'submit', className: 'eg-prompt__send', 'aria-label': 'Search' }, icon));
}

// one in the middle and the others in a ring around it, so that no line crosses a name
function neuralMap(box, middle, items, onPick) {
  const [width, height] = [box.clientWidth, box.clientHeight];
  const centre = [width / 2, height * 0.46];
  const [wide, high] = [width / 2 - 74, height * 0.46 - 44];
  const spots = items.map((item, place) => {
    const turn = (place / items.length) * 2 * Math.PI - Math.PI / 2;
    return { item, x: centre[0] + Math.cos(turn) * wide, y: centre[1] + Math.sin(turn) * high };
  });
  const curve = ({ x, y }) => `M${centre[0]} ${centre[1]}C${(centre[0] + x) / 2} ${centre[1]} ${(centre[0] + x) / 2} ${y} ${x} ${y}`;
  const node = (item, x, y, look, given) => {
    const size = item.size + 26;
    const element = make('button', { type: 'button', className: `eg-node eg-node--${item.kind}`, ...given },
      make('i', {}, eye(Math.round(size * 0.62), !item.past, look)), make('span', { textContent: item.label }), item.kind === 'source' && make('small', { textContent: numbered(item.holds) }));
    element.style.left = `${x}px`;
    element.style.top = `${y}px`;
    element.style.setProperty('--d', `${size}px`);
    return element;
  };
  const chosen = node(middle, ...centre, [0, 0], { disabled: true });
  chosen.classList.add('is-selected');
  box.replaceChildren(draw('svg', { width, height, 'aria-hidden': true }, ...spots.flatMap((spot) => [
    draw('path', { class: 'eg-map__link on', d: curve(spot) }), draw('path', { class: 'eg-map__pulse', d: curve(spot), pathLength: 100 })])),
  chosen, ...spots.map(({ item, x, y }) => {
    const far = Math.hypot(centre[0] - x, centre[1] - y);
    const state = item.past ? ', replaced' : item.kind === 'new' ? ', still learning' : '';
    return node(item, x, y, [(centre[0] - x) / far, (centre[1] - y) / far], { 'aria-label': `${item.label}${state}. ${detailOf(item)}`, onclick: () => onPick(item) });
  }));
}
