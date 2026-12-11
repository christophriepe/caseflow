// Generic Questionnaire renderer. Turns any Questionnaire item into touch-friendly controls.
// Used by the phone wizard (one top-level group per step) and the desktop editor (all groups on one page).
// Answers are stored by answer key (see lib/questionnaire.js): the linkId, or inside entry i of a
// repeating group "linkId~i". `sfx` is the entry an item is rendered in ("" outside repeating groups).

import { h, clear, confirmDialog } from '../../lib/dom.js';
import { t } from '../../lib/i18n.js';
import { EXT, extValue, itemControl, unitOf, isEnabled, indexQuestionnaire, sameValue, itemText, codingDisplay, plainCoding, setFormLanguage, answerOptions, fhirDateTimeToLocal, localToFhirDateTime, isRepeatingGroup, entryCount, entryHasAnswers, removeEntry, migrateAnswers } from '../../lib/questionnaire.js';

export function createRenderer(questionnaire, answers, onChange, { readOnly = false } = {}) {
  const index = indexQuestionnaire(questionnaire);
  setFormLanguage(questionnaire);
  migrateAnswers(answers, index); // drafts saved before repeating groups were supported
  let conditional = []; // { item, el, sfx } of items with enableWhen (or under one)
  const entries = new Map(); // linkId + sfx of a repeating group -> number of entries shown

  function set(key, arr) {
    if (arr && arr.length) answers[key] = arr;
    else delete answers[key];
    refresh();
    onChange?.(key);
  }

  function refresh() {
    for (const { item, el, sfx } of conditional) el.hidden = !isEnabled(item, answers, index, sfx);
  }

  function renderItems(items, depth = 0, sfx = '') {
    return (items || []).map((it) => renderItem(it, depth, sfx)).filter(Boolean);
  }

  function renderItem(item, depth, sfx = '') {
    if (item.type === 'display') return null;
    let el;
    if (isRepeatingGroup(item)) {
      el = repeatingGroup(item, depth, sfx);
    } else if (item.type === 'group') {
      const kids = (item.item || []).filter((c) => c.type !== 'display');
      const inline = kids.length > 1 && kids.every((c) => (c.type === 'integer' || c.type === 'decimal') && !isSlider(c));
      el = h('section', { class: `group depth-${depth}${inline ? ' group-inline' : ''}` },
        depth > 0 && h('h3', { class: 'group-title' }, itemText(item)),
        h('div', { class: 'group-body' }, renderItems(item.item, depth + 1, sfx)));
    } else {
      el = field(item, sfx);
      const nested = (item.item || []).filter((c) => c.type !== 'display');
      if (nested.length) el.append(h('div', { class: 'nested' }, renderItems(nested, depth + 1, sfx)));
    }
    if (item.enableWhen?.length) { conditional.push({ item, el, sfx }); el.classList.add('conditional'); }
    return el;
  }

  // A repeating group: one numbered box per entry, "+ add" below, "Remove" on each entry when there
  // are several. Removing an entry with answers asks first; the entries after it move up.
  function repeatingGroup(item, depth, sfx) {
    const gk = item.linkId + sfx;
    if (!entries.has(gk)) entries.set(gk, entryCount(item, answers, index, sfx));
    const label = itemText(item);
    const list = h('div', { class: 'entries' });

    function paint() {
      // Forget what the old entries rendered: their conditional items, and the entry counts of
      // repeating groups inside them (counted again from the answers).
      conditional = conditional.filter((c) => !list.contains(c.el));
      const inner = index.inside.get(item.linkId);
      for (const k of [...entries.keys()]) if (inner.has(k.split('~')[0]) && k.startsWith(k.split('~')[0] + sfx + '~')) entries.delete(k);
      const n = entries.get(gk);
      clear(list, Array.from({ length: n }, (_, i) => h('div', { class: 'entry', dataset: { entry: String(i + 1) } },
        h('div', { class: 'entry-head' },
          h('span', { class: 'entry-title' }, t('form.entry', { g: label, n: i + 1 })),
          !readOnly && n > 1 && h('button', { type: 'button', class: 'link-btn entry-remove',
            'aria-label': t('form.removeTitle', { g: label, n: i + 1 }), onclick: () => remove(i) }, t('form.removeEntry'))),
        renderItems(item.item, depth + 1, `${sfx}~${i}`))));
      refresh();
    }

    async function remove(i) {
      if (entryHasAnswers(answers, item, index, sfx, i) && !(await confirmDialog({
        title: t('form.removeTitle', { g: label, n: i + 1 }), body: t('form.removeBody'), confirm: t('form.removeEntry'), danger: true }))) return;
      removeEntry(answers, item, index, sfx, i);
      entries.set(gk, entries.get(gk) - 1);
      paint();
      onChange?.(gk);
    }

    paint();
    return h('section', { class: `group repeating depth-${depth}`, dataset: { linkId: item.linkId } },
      list,
      !readOnly && h('button', { type: 'button', class: 'btn btn-sm entry-add', onclick: () => {
        entries.set(gk, entries.get(gk) + 1);
        paint();
        list.lastElementChild?.querySelector('input, textarea, select, .entry-head ~ * button')?.focus();
      } }, t('form.addEntry', { g: label })));
  }

  function field(item, sfx = '') {
    const key = item.linkId + sfx;
    const id = `f-${key}`;
    const control = makeControl(item, id, key);
    // Button groups (yes/no, chips) are labelled via aria-labelledby, since <label for> only works on form controls.
    const group = control.matches('[role]') ? control : control.querySelector('[role]');
    group?.setAttribute('aria-labelledby', `l-${key}`);
    return h('div', { class: `field type-${item.type}${isSlider(item) ? ' is-slider' : ''}`, dataset: { linkId: item.linkId, key } },
      h('label', { class: 'field-label', for: group ? null : id, id: `l-${key}` },
        itemText(item),
        item.required && h('span', { class: 'req', title: t('form.required') }, ' *')),
      control);
  }

  const isSlider = (item) => itemControl(item) === 'slider';

  function makeControl(item, id, k) {
    const cur = answers[k] || [];
    switch (item.type) {
      case 'boolean': return booleanControl(item, id, cur, k);
      case 'choice':
      case 'open-choice': return choiceControl(item, id, cur, k);
      case 'integer':
      case 'decimal': return isSlider(item) ? sliderControl(item, id, cur, k) : numberControl(item, id, cur, k);
      case 'date': return h('input', { id, type: 'date', class: 'input', value: cur[0]?.valueDate || '', disabled: readOnly,
        onchange: (e) => set(k, e.target.value ? [{ valueDate: e.target.value }] : []) });
      // FHIR dateTime with time needs seconds and a time zone; the input gives local "YYYY-MM-DDTHH:MM"
      case 'dateTime': return h('input', { id, type: 'datetime-local', class: 'input', value: fhirDateTimeToLocal(cur[0]?.valueDateTime), disabled: readOnly,
        onchange: (e) => set(k, e.target.value ? [{ valueDateTime: localToFhirDateTime(e.target.value) }] : []) });
      case 'time': return h('input', { id, type: 'time', class: 'input', value: (cur[0]?.valueTime || '').slice(0, 5), disabled: readOnly,
        onchange: (e) => set(k, e.target.value ? [{ valueTime: `${e.target.value}:00` }] : []) });
      case 'text': return h('textarea', { id, class: 'input', rows: 3, value: cur[0]?.valueString || '', disabled: readOnly,
        oninput: (e) => set(k, e.target.value.trim() ? [{ valueString: e.target.value }] : []) });
      default: return h('input', { id, type: 'text', class: 'input', value: cur[0]?.valueString || '', autocomplete: 'off', disabled: readOnly,
        oninput: (e) => set(k, e.target.value.trim() ? [{ valueString: e.target.value }] : []) });
    }
  }

  // Yes / No as a segmented control. Tapping the active option again clears it (= not asked / unknown).
  function booleanControl(item, id, cur, k) {
    const wrap = h('div', { class: 'seg', id, role: 'group' });
    const paint = () => {
      const v = answers[k]?.[0]?.valueBoolean;
      wrap.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(String(v) === b.dataset.v)));
    };
    for (const [label, v] of [[t('form.yes'), true], [t('form.no'), false]]) {
      wrap.append(h('button', { type: 'button', class: 'seg-btn', dataset: { v: String(v) }, disabled: readOnly,
        onclick: () => {
          const now = answers[k]?.[0]?.valueBoolean;
          set(k, now === v ? [] : [{ valueBoolean: v }]);
          paint();
        } }, label));
    }
    paint();
    return wrap;
  }

  // Choice: chips (single or multi). Long lists fall back to a <select>. open-choice adds a free-text "other".
  function choiceControl(item, id, cur, k) {
    const opts = answerOptions(item, questionnaire).map((o) => ({
      value: o.valueCoding ? plainCoding(o.valueCoding) : o.valueString,
      key: o.valueCoding ? 'valueCoding' : 'valueString',
      label: o.valueCoding ? codingDisplay(o.valueCoding) : o.valueString,
      exclusive: !!extValue(o, EXT.optionExclusive),
    }));
    const multi = !!item.repeats;
    if (!multi && isSlider(item) && opts.length > 1) return ordinalSlider(item, id, opts, k);
    const coded = () => (answers[k] || []).filter((a) => !(item.type === 'open-choice' && a.valueString != null && !opts.some((o) => o.value === a.valueString)));
    const other = () => (answers[k] || []).find((a) => item.type === 'open-choice' && a.valueString != null && !opts.some((o) => o.value === a.valueString));

    if (!multi && opts.length > 7 && item.type === 'choice') {
      const sel = h('select', { id, class: 'input', disabled: readOnly,
        onchange: (e) => { const o = opts[+e.target.value]; set(k, o ? [{ [o.key]: o.value }] : []); } },
        h('option', { value: '' }, '–'),
        opts.map((o, i) => h('option', { value: i, selected: cur.some((a) => sameValue(a[o.key], o.value)) }, o.label)));
      return sel;
    }

    let otherInput = null;
    const wrap = h('div', { class: 'chips', id, role: multi ? 'group' : 'radiogroup' });
    const paint = () => wrap.querySelectorAll('.chip').forEach((b, i) =>
      b.setAttribute('aria-pressed', String(coded().some((a) => sameValue(a[opts[i].key], opts[i].value)))));
    opts.forEach((o) => wrap.append(h('button', { type: 'button', class: 'chip', disabled: readOnly,
      onclick: () => {
        const isOn = coded().some((a) => sameValue(a[o.key], o.value));
        let next;
        if (!multi) next = isOn ? [] : [{ [o.key]: o.value }];
        else if (isOn) next = coded().filter((a) => !sameValue(a[o.key], o.value));
        else if (o.exclusive) next = [{ [o.key]: o.value }];
        else next = [...coded().filter((a) => !opts.some((x) => x.exclusive && sameValue(a[x.key], x.value))), { [o.key]: o.value }];
        // An exclusive option stands alone, so it also clears the free-text "other"
        const oth = o.exclusive && !isOn ? null : other();
        if (!oth && otherInput) otherInput.value = '';
        set(k, oth && (multi || !next.length) ? [...next, oth] : next);
        paint();
      } }, o.label)));
    paint();

    if (item.type === 'open-choice') {
      const isExclusive = (a) => opts.some((x) => x.exclusive && sameValue(a[x.key], x.value));
      otherInput = h('input', { type: 'text', class: 'input chip-other', placeholder: t('form.other'), value: other()?.valueString || '', disabled: readOnly,
        oninput: (e) => {
          const txt = e.target.value.trim();
          // Free text next to other options, but never next to an exclusive one (e.g. "normal")
          const base = multi ? (txt ? coded().filter((a) => !isExclusive(a)) : coded()) : txt ? [] : coded();
          set(k, txt ? [...base, { valueString: txt }] : base);
          paint();
        } });
      wrap.append(otherInput);
    }
    return wrap;
  }

  // Numbers: text input with numeric keyboard (accepts German decimal comma), unit suffix, soft range check.
  function numberControl(item, id, cur, k) {
    const unit = unitOf(item);
    const min = extValue(item, EXT.min), max = extValue(item, EXT.max);
    const key = item.type === 'integer' ? 'valueInteger' : 'valueDecimal';
    const warn = h('div', { class: 'field-warn', hidden: true });
    const input = h('input', { id, class: 'input', type: 'text', inputmode: item.type === 'integer' ? 'numeric' : 'decimal',
      autocomplete: 'off', disabled: readOnly, value: cur[0]?.[key] != null ? String(cur[0][key]).replace('.', ',') : '',
      oninput: (e) => {
        const raw = e.target.value.replace(',', '.').trim();
        const n = item.type === 'integer' ? parseInt(raw, 10) : parseFloat(raw);
        const bad = raw && (isNaN(n) || !/^-?\d*([.]\d*)?$/.test(raw));
        const out = !bad && raw && ((min != null && n < min) || (max != null && n > max));
        warn.hidden = !(bad || out);
        warn.textContent = bad ? t('form.nan') : t('form.range', { min, max });
        input.classList.toggle('invalid', !!(bad || out));
        set(k, raw && !bad ? [{ [key]: n }] : []);
      } });
    return h('div', null, h('div', { class: 'num' }, input, unit && h('span', { class: 'num-unit' }, unit.display || unit.code)), warn);
  }

  // Ordered single choice (e.g. care level 0–5) as a slider over its answer options.
  // Each stop stores the option's coding; ticks show the option's trailing number (or "–").
  function ordinalSlider(item, id, opts, k) {
    const idx = () => opts.findIndex((o) => (answers[k] || []).some((a) => sameValue(a[o.key], o.value)));
    const out = h('output', { class: 'slider-choice' });
    const paint = () => { const i = idx(); out.textContent = i < 0 ? '–' : opts[i].label; range.classList.toggle('untouched', i < 0); };
    const range = h('input', { id, type: 'range', min: 0, max: opts.length - 1, step: 1, value: Math.max(0, idx()), disabled: readOnly,
      'aria-valuetext': idx() < 0 ? '' : opts[idx()].label,
      oninput: (e) => { const o = opts[+e.target.value]; set(k, [{ [o.key]: o.value }]); range.setAttribute('aria-valuetext', o.label); paint(); } });
    const tick = (o, i) => (o.label.match(/(\d+)\s*$/) || [])[1] || (i === 0 ? '0' : '·'); // e.g. "No care level" → 0
    paint();
    return h('div', { class: 'slider slider-ordinal' },
      h('div', { class: 'slider-row' },
        h('div', { class: 'slider-track' }, range, h('div', { class: 'slider-ticks', 'aria-hidden': 'true' }, opts.map((o, i) => h('span', null, tick(o, i))))),
        !readOnly && h('button', { type: 'button', class: 'link-btn', onclick: () => { range.value = 0; set(k, []); paint(); } }, t('form.clear'))),
      out);
  }

  function sliderControl(item, id, cur, k) {
    const min = extValue(item, EXT.min) ?? 0, max = extValue(item, EXT.max) ?? 10;
    const step = extValue(item, EXT.sliderStep) ?? 1;
    const labelOf = (code) => { const d = (item.item || []).find((c) => c.type === 'display' && itemControl(c) === code); return d && itemText(d); };
    const key = item.type === 'integer' ? 'valueInteger' : 'valueDecimal';
    const v = cur[0]?.[key];
    const out = h('output', { class: 'slider-value' }, v ?? '–');
    const range = h('input', { id, type: 'range', min, max, step, value: v ?? min, disabled: readOnly,
      class: v == null ? 'untouched' : '',
      oninput: (e) => { range.classList.remove('untouched'); out.textContent = e.target.value; set(k, [{ [key]: Number(e.target.value) }]); } });
    return h('div', { class: 'slider' },
      h('div', { class: 'slider-row' }, range, out,
        !readOnly && h('button', { type: 'button', class: 'link-btn', onclick: () => { range.classList.add('untouched'); out.textContent = '–'; set(k, []); } }, t('form.clear'))),
      h('div', { class: 'slider-labels' }, h('span', null, `${min} ${labelOf('lower') || ''}`), h('span', null, `${max} ${labelOf('upper') || ''}`)));
  }

  return { renderItems, renderItem, refresh, index };
}
