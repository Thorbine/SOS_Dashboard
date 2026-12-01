'use strict';

/* Modul Formulare: die Druckvorlagen (PDF) aus dem Datenordner als Kacheln. Öffnen, im Ordner zeigen, ersetzen.
   Hilfsfunktionen und Dialoge kommen aus web/shell.js. Ohne App zeigt die Vorschau Beispielkacheln. */

const FM = { root: null, arrange: false, entries: [], tiles: {}, drag: -1 };
const FM_DEMO = ['Kundenbestellung', 'Reklamation', 'Rücklage', 'Lieferschein', 'Retourenformular'].map((name) => ({
  datei: name + '.pdf', name, format: name === 'Lieferschein' || name === 'Retourenformular' ? 'A4 hoch' : 'A4 quer', bild: '../assets/formulare/vorschau/' + name.replace('ü', 'ue') + '.png', text: '',
}));

function fmCall(name, ...args) {
  if (api) return api['formulare_' + name](...args);
  if (name === 'liste') return Promise.resolve({ ok: true, formulare: FM_DEMO, eintraege: FM.entries.length ? FM.entries : FM_DEMO.map((f) => ({ typ: 'datei', datei: f.datei })), ordner: '(Datenordner)/formulare' });
  return Promise.resolve({ ok: true, demo: true });
}

async function fmAction(promise, okText) {
  const res = await apiCall(promise);
  if (res.ok && res.demo) toast('In der Vorschau passiert hier nichts.');
  else if (res.ok && okText) toast(okText);
  return res;
}

function fmTile(f) {
  return h('div', { class: 'ftile' },
    f.bild ? h('img', { src: f.bild, alt: f.name }) : h('div', { class: 'noimg' }, 'Keine Vorschau'),
    h('h4', {}, f.name),
    h('p', {}, f.format + (f.text ? ' · ' + f.text : '')),
    FM.arrange ? null : h('div', { class: 'fbtns' },
      h('button', { class: 'btn primary', onclick: async () => { const r = await fmAction(fmCall('oeffnen', f.datei)); if (r.ok && r.kopie) toast('Kopie zum Ausfüllen geöffnet. Sie liegt in formulare/ausgefuellt/.', 5000); } }, 'Öffnen / Drucken'),
      h('button', { class: 'btn', onclick: () => fmAction(fmCall('im_ordner_zeigen', f.datei)) }, 'Im Ordner zeigen'),
      h('button', { class: 'btn', onclick: async () => { const r = await fmAction(fmCall('ersetzen', f.datei), 'Ersetzt. Die alte Datei liegt in formulare/_alt/.'); if (r.ok && !r.demo) fmRender(); } }, 'Ersetzen')));
}

function fmSave() {
  return fmAction(fmCall('reihenfolge_speichern', FM.entries));
}

function fmMove(to) {
  const from = FM.drag;
  FM.drag = -1;
  if (from < 0 || from === to) return;
  const [moved] = FM.entries.splice(from, 1);
  FM.entries.splice(from < to ? to - 1 : to, 0, moved);
  fmSave();
  fmDraw();
}

function fmDraggable(el, i) {
  if (!FM.arrange) return el;
  el.draggable = true;
  el.classList.add('arrange');
  el.addEventListener('dragstart', (e) => { FM.drag = i; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(i)); setTimeout(() => el.classList.add('dragging'), 0); });
  el.addEventListener('dragend', () => { FM.drag = -1; el.classList.remove('dragging'); });
  el.addEventListener('dragover', (e) => { if (FM.drag >= 0 && FM.drag !== i) { e.preventDefault(); el.classList.add('drag-over'); } });
  el.addEventListener('dragleave', (e) => { if (!el.contains(e.relatedTarget)) el.classList.remove('drag-over'); });
  el.addEventListener('drop', (e) => { e.preventDefault(); fmMove(i); });
  return el;
}

function fmHeading(entry, i) {
  if (!FM.arrange) return h('h3', { class: 'fheading' }, entry.text || '');
  return fmDraggable(h('div', { class: 'fheading edit' },
    h('span', { class: 'fgrip', title: 'Ziehen zum Verschieben' }, '⠿'),
    h('input', { type: 'text', value: entry.text, placeholder: 'Überschrift', maxlength: 200, draggable: 'false',
      oninput: (e) => { entry.text = e.target.value; }, onchange: () => fmSave() }),
    h('button', { class: 'btn', title: 'Überschrift löschen', onclick: () => { FM.entries.splice(i, 1); fmSave(); fmDraw(); } }, '✕')), i);
}

function fmDraw() {
  if (!FM.root) return;
  const items = FM.entries.map((e, i) => (e.typ === 'ueberschrift' ? fmHeading(e, i) : (FM.tiles[e.datei] ? fmDraggable(fmTile(FM.tiles[e.datei]), i) : null)));
  const end = FM.arrange ? h('div', { class: 'fend' }, 'Hierher ziehen: ans Ende') : null;
  if (end) {
    end.addEventListener('dragover', (e) => { if (FM.drag >= 0) { e.preventDefault(); end.classList.add('drag-over'); } });
    end.addEventListener('dragleave', () => end.classList.remove('drag-over'));
    end.addEventListener('drop', (e) => { e.preventDefault(); fmMove(FM.entries.length); });
  }
  FM.root.querySelector('.tiles-big').replaceChildren(...items.filter(Boolean), ...(end ? [end] : []));
  const bar = FM.root.querySelector('.fbar');
  bar.replaceChildren(
    h('button', { class: 'btn' + (FM.arrange ? ' primary' : ''), onclick: () => { FM.arrange = !FM.arrange; fmDraw(); } }, FM.arrange ? 'Fertig' : 'Anordnen'),
    FM.arrange ? h('button', { class: 'btn', onclick: () => { FM.entries.unshift({ typ: 'ueberschrift', id: uid(), text: '' }); fmSave(); fmDraw(); const inp = FM.root.querySelector('.fheading input'); if (inp) inp.focus(); } }, 'Überschrift hinzufügen') : null,
    FM.arrange ? h('span', { class: 'muted' }, 'Kacheln und Überschriften per Ziehen verschieben. Neue Überschriften erscheinen ganz oben.') : null);
}

async function fmRender() {
  const res = await fmCall('liste');
  if (!FM.root) return;
  if (!res.ok) {
    FM.root.replaceChildren(h('div', { class: 'empty-start' }, h('div', { class: 'problem' }, h('h2', {}, 'Formulare nicht verfügbar'), h('p', {}, res.message || 'Der Datenordner ist nicht erreichbar.'))));
    return;
  }
  FM.entries = res.eintraege || res.formulare.map((f) => ({ typ: 'datei', datei: f.datei }));
  FM.tiles = Object.fromEntries(res.formulare.map((f) => [f.datei, f]));
  FM.root.replaceChildren(h('div', { class: 'forms' },
    h('div', { class: 'fbar' }),
    h('div', { class: 'hint-bar' }, '🖨 Beim Drucken ', h('b', {}, '100 % / „Tatsächliche Größe“'), ' wählen. Bei A4 quer mit zwei Formularen pro Blatt danach an der gestrichelten Linie schneiden.'),
    h('div', { class: 'tiles-big' }),
    h('div', { class: 'row' },
      h('button', { class: 'btn', onclick: () => fmAction(fmCall('ordner_oeffnen')) }, 'Ordner öffnen'),
      h('span', { class: 'muted' }, 'Neue Vorlagen erscheinen automatisch, sobald eine PDF in diesem Ordner liegt.')),
    res.formulare.length ? null : h('p', { class: 'muted' }, 'Im Ordner liegt keine PDF-Datei.')));
  fmDraw();
}

registerModule({ id: 'formulare', title: 'Formulare', mount(root) { FM.root = root; return fmRender(); }, show() { FM.arrange = false; if (FM.root) fmRender(); } });

registerSettingsSection({ id: 'formulare', title: 'Formulare', build() {
  return h('div', { class: 'row' }, h('button', { class: 'btn', onclick: () => fmAction(fmCall('ordner_oeffnen')) }, 'Ordner der Formulare öffnen'),
    h('span', { class: 'muted' }, 'Eine neue PDF in diesem Ordner erscheint im Modul Formulare als Kachel.'));
} });
