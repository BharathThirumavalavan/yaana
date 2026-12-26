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

// rows are {id, title, detail, learning}
function list(label, rows, onPick) {
  return make('ul', { className: 'eg-list', 'aria-label': label }, ...rows.map((row) => make('li', {},
    make('button', { type: 'button', className: 'eg-row', onclick: () => onPick(row.id) },
      make('span', { className: 'eg-row__main' }, make('span', { className: 'eg-row__title', textContent: row.title }), make('span', { className: 'eg-row__detail', textContent: row.detail })),
      row.learning && make('span', { className: 'eg-chip', textContent: 'Learning' })))));
}

// nodes have x and y from 0 to 100, and links are pairs of ids
function neuralMap(box, { nodes, links }, picked, onPick) {
  const [width, height] = [box.clientWidth, box.clientHeight];
  const at = Object.fromEntries(nodes.map((node) => [node.id, [(node.x / 100) * width, (node.y / 100) * height]]));
  const near = new Set(links.filter((link) => link.includes(picked)).flat());
  const curve = ([a, b], [c, d]) => `M${a} ${b}C${(a + c) / 2} ${b} ${(a + c) / 2} ${d} ${c} ${d}`;
  const lines = links.map(([one, other]) => ({ on: one === picked || other === picked, d: other === picked ? curve(at[other], at[one]) : curve(at[one], at[other]) }))
    .sort((one, other) => one.on - other.on);
  const gaze = (id) => {
    if (!at[picked] || id === picked) return [0, 0];
    const [x, y] = [at[picked][0] - at[id][0], at[picked][1] - at[id][1]];
    return [x / Math.hypot(x, y), y / Math.hypot(x, y)];
  };
  box.replaceChildren(draw('svg', { width, height, 'aria-hidden': true }, ...lines.flatMap(({ on, d }) => [
    draw('path', { class: on ? 'eg-map__link on' : 'eg-map__link', d }), on && draw('path', { class: 'eg-map__pulse', d, pathLength: 100 })]).filter(Boolean)),
  ...nodes.map((node) => {
    const size = node.size + 26;
    const learning = node.kind === 'new' ? ', still learning' : '';
    const element = make('button', {
      type: 'button', className: `eg-node eg-node--${node.kind}${node.id === picked ? ' is-selected' : ''}`, 'data-key': `node:${node.id}`, 'aria-pressed': node.id === picked,
      'aria-label': `${node.label}${learning}, ${node.connections} ${node.connections === 1 ? 'connection' : 'connections'}`, onclick: () => onPick(node.id),
    }, make('i', {}, eye(Math.round(size * 0.62), !at[picked] || node.id === picked || near.has(node.id), gaze(node.id))), make('span', { textContent: node.label }));
    element.style.left = `${node.x}%`;
    element.style.top = `${node.y}%`;
    element.style.setProperty('--d', `${size}px`);
    return element;
  }));
}
