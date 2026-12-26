const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const VIEW = document.body.dataset.view;
const IS_ADMIN = VIEW === 'admin';
const IS_OPERATOR = VIEW === 'operator';
const localDate = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
const state = { programs: [], catalogs: { programs: [], spots: [], mentions: [] }, users: [], auditEntries: [], selectedBreakId: null, selectedMentionId: null, selectedSponsorId: null, date: localDate(), refreshing: false };

const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
const timePart = (value) => value ? String(value).slice(11, 16) : '—';
const timePartSeconds = (value) => value ? String(value).slice(11, 19) : '—';

function toast(message, type = 'success') {
  const node = document.createElement('div');
  node.className = `toast ${type === 'error' ? 'error' : ''}`;
  node.textContent = message;
  $('#toastRegion').appendChild(node);
  setTimeout(() => node.remove(), 3800);
}

async function api(url, options = {}) {
  const response = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) throw new Error(data.error || `Error ${response.status}`);
  return data;
}

function programStatus(program) {
  if (program.actual_end) return ['done', 'FINALIZADO'];
  if (program.actual_start) return ['live', 'EN CURSO'];
  return ['pending', 'PENDIENTE'];
}
function breakStatus(item) {
  return item.actual_start ? ['done', 'REGISTRADO'] : ['pending', 'PENDIENTE'];
}
function durationLabel(seconds) {
  const n = Number(seconds || 0);
  return n ? `${n} s` : '—';
}
function getProgram(id) {
  return state.programs.find(item => item.id === Number(id));
}
function getBreak(id) {
  return state.programs.flatMap(p => p.breaks || []).find(item => item.id === Number(id));
}
function getSpot(id) {
  return state.programs.flatMap(p => p.breaks || []).flatMap(b => b.spots || []).find(item => item.id === Number(id));
}
function getMention(id) {
  return state.programs.flatMap(p => p.mentions || []).find(item => item.id === Number(id));
}

function getSponsorId(id) { return state.programs.flatMap(p => p.sponsor_ids || []).find(item => item.id === Number(id)); }
function sponsorCard(item) {
  const selected = state.selectedSponsorId === item.id;
  return '<div class="sponsor-id-card ' + (selected ? 'selected' : '') + '" ' + (IS_OPERATOR ? 'data-sponsor-card="' + item.id + '" tabindex="0" role="button"' : '') + '><div class="sponsor-id-main"><b class="sponsor-id-kind">' + escapeHtml(item.kind) + '</b><strong>' + escapeHtml(item.name) + '</strong><span class="mention-time">HORA DESEADA: ' + escapeHtml(item.scheduled_time) + '</span>' + (item.description ? '<p>' + escapeHtml(item.description) + '</p>' : '') + '<span class="' + (item.actual_time ? 'break-enter-time' : 'break-enter-pending') + '">' + (item.actual_time ? 'ENTER: ' + escapeHtml(timePartSeconds(item.actual_time)) : 'ENTER: PENDIENTE') + '</span></div><div class="mention-actions">' + (IS_ADMIN ? '<button class="mini-button" data-action="edit-sponsor-id" data-id="' + item.id + '">Editar</button><button class="text-action" data-action="remove-sponsor-id" data-id="' + item.id + '">Eliminar</button>' : (!item.actual_time ? '<button class="mini-button record" data-action="record-sponsor-id" data-id="' + item.id + '">Registrar ' + escapeHtml(item.kind) + ' · ENTER</button>' : '<span class="state-pill done">REGISTRADO</span>')) + '</div></div>';
}
function render() {
  const programs = state.programs;
  const breaks = programs.flatMap(p => p.breaks || []);
  const spots = breaks.flatMap(b => b.spots || []);
  const registeredBreaks = breaks.filter(b => b.actual_start).length;
  $('#programCount').textContent = programs.length;
  $('#breakCount').textContent = breaks.length;
  $('#spotCount').textContent = spots.length;
  $('#recordedBreakCount').textContent = registeredBreaks;
  const started = programs.filter(p => p.actual_start).length;
  const finished = programs.filter(p => p.actual_end).length;
  const dayStatus = !programs.length ? 'SIN DATOS' : finished === programs.length ? 'COMPLETA' : started ? 'EN OPERACIÓN' : 'PROGRAMADA';
  $('#dayStatus').textContent = dayStatus;
  $('#dayStatusDetail').textContent = !programs.length
    ? (IS_ADMIN ? 'Agrega la programación para comenzar' : 'Esperando programación del administrador')
    : `${started} iniciados · ${finished} finalizados`;

  $('#emptyGuidance').hidden = programs.length > 0;
  $('#scheduleList').style.display = programs.length ? 'flex' : 'none';
  if (!programs.length) {
    $('#scheduleList').innerHTML = '';
    return;
  }

  $('#scheduleList').innerHTML = programs.map((p, index) => {
    const [statusClass, statusText] = programStatus(p);
    const sponsorItems = p.sponsor_ids || [];
    const sponsorStartHtml = sponsorItems.filter(x => x.placement === 'program_start').map(sponsorCard).join('');
    const sponsorEndHtml = sponsorItems.filter(x => x.placement === 'program_end').map(sponsorCard).join('');
    const breakHtml = (p.breaks || []).map((b, bIndex) => {
      const [bClass, bText] = breakStatus(b);
      const isSelected = state.selectedBreakId === b.id;
      const spotHtml = (b.spots || []).map((s, sIndex) => `
        <div class="spot-row spot-color-${escapeHtml(s.color || 'default')}">
          <span class="spot-name" title="${escapeHtml(s.name)}">${escapeHtml(s.name)}</span>
          <span class="spot-client">${escapeHtml(s.client || '—')} · ${escapeHtml(s.client_type || 'Local')}</span>
          <span class="spot-flags">${s.content_rating ? `<b class="spot-rating">Clasificación ${escapeHtml(s.content_rating)}</b>` : ''}${s.requires_curtain ? '<b class="spot-curtain">⚠ REQUIERE CORTINILLA · CANAL 12 NO SE HACE RESPONSABLE</b>' : ''}</span>
          <span class="spot-actions">
            <span class="spot-duration">${durationLabel(s.duration_sec)}</span>
            ${IS_ADMIN ? `<button class="text-action spot-move" data-action="move-spot-up" data-id="${s.id}" data-break-id="${b.id}" aria-label="Mover ${escapeHtml(s.name)} arriba" title="Mover arriba" ${sIndex === 0 ? 'disabled' : ''}>↑</button><button class="text-action spot-move" data-action="move-spot-down" data-id="${s.id}" data-break-id="${b.id}" aria-label="Mover ${escapeHtml(s.name)} abajo" title="Mover abajo" ${sIndex === b.spots.length - 1 ? 'disabled' : ''}>↓</button><button class="text-action" data-action="edit-spot" data-id="${s.id}">Editar</button><button class="text-action" data-action="delete-spot" data-id="${s.id}" title="Eliminar spot">Eliminar</button>` : ''}
          </span>
        </div>`).join('');

      const enterTime = b.actual_start
        ? `<span class="break-enter-time" title="Hora exacta en que se presionó ENTER">ENTER: ${escapeHtml(timePartSeconds(b.actual_start))}</span>`
        : `<span class="break-enter-pending" title="Este corte todavía no tiene registro de entrada">ENTER: PENDIENTE</span>`;

      const breakTools = IS_ADMIN
        ? `<span class="state-pill ${bClass}">${bText}</span>
           ${enterTime}
           <button class="mini-button" data-action="edit-break" data-id="${b.id}">Editar corte</button>
           <button class="mini-button" data-action="add-spot" data-id="${b.id}">＋ Spot</button>
           <button class="text-action" data-action="delete-break" data-id="${b.id}" title="Eliminar corte">Eliminar</button>`
        : `<span class="state-pill ${bClass}">${bText}</span>
           ${b.actual_start ? enterTime : `<button class="mini-button record" data-action="record-break" data-id="${b.id}">Registrar corte · ENTER</button>`}`;

      const sponsorBreakHtml = sponsorItems.filter(x => x.break_id === b.id).map(sponsorCard).join('');
      const mentionsHtml = (p.mentions || []).filter(m => m.after_break_id === b.id).map(m => `
        <div class="mention-card ${state.selectedMentionId === m.id ? 'selected' : ''}" ${IS_OPERATOR ? `data-mention-card="${m.id}" tabindex="0" role="button" aria-label="Seleccionar mención ${escapeHtml(m.name)}"` : ''}>
          <div class="mention-main"><span class="mention-tag">MENCIÓN</span><strong>${escapeHtml(m.name)}</strong><span class="mention-time">HORA DESEADA: ${escapeHtml(m.scheduled_time)}</span>
            ${m.description ? `<p>${escapeHtml(m.description)}</p>` : ''}
            <span class="${m.actual_time ? 'break-enter-time' : 'break-enter-pending'}">${m.actual_time ? `ENTER: ${escapeHtml(timePartSeconds(m.actual_time))}` : 'ENTER: PENDIENTE'}</span>
          </div>
          <div class="mention-actions">${IS_ADMIN ? `<button class="mini-button" data-action="edit-mention" data-id="${m.id}">Editar</button><button class="text-action" data-action="delete-mention" data-id="${m.id}">Eliminar</button>` : (!m.actual_time ? `<button class="mini-button record" data-action="record-mention" data-id="${m.id}">Registrar mención · ENTER</button>` : '<span class="state-pill done">REGISTRADA</span>')}</div>
        </div>`).join('');

      return `
        <div class="break-card ${isSelected ? 'selected' : ''}" ${IS_OPERATOR ? `data-break-card="${b.id}" tabindex="0" role="button" aria-label="Seleccionar ${escapeHtml(b.name)}"` : ''}>
          <div class="break-top">
            <div class="break-ident"><span class="break-index">CORTE ${bIndex + 1}</span><span class="break-name">${escapeHtml(b.name)}</span><span class="break-time">HORA DE ENTRADA: ${escapeHtml(b.scheduled_time)}</span></div>
            <div class="break-tools">${breakTools}</div>
          </div>
          <div class="spots-list">${spotHtml || '<div class="spot-row"><span class="spot-name">Sin spots asignados a este corte.</span><span></span><span></span></div>'}</div>
          ${IS_ADMIN ? `<button class="add-spot" data-action="add-spot" data-id="${b.id}">＋ Agregar spot a este corte</button><button class="add-mention" data-action="add-mention" data-id="${p.id}" data-break-id="${b.id}">＋ Mención después de este corte</button><button class="add-mention" data-action="add-sponsor-id" data-id="${p.id}" data-break-id="${b.id}" data-placement="after_break">＋ PRESENTA después del corte</button><button class="add-mention" data-action="add-sponsor-id" data-id="${p.id}" data-break-id="${b.id}" data-placement="after_break_end">＋ PRESENTÓ al cierre del corte</button>` : ''}
          ${mentionsHtml}${sponsorBreakHtml}
        </div>`;
    }).join('');

    const allBreaksRecorded = (p.breaks || []).every(item => Boolean(item.actual_start)) && (p.mentions || []).every(item => Boolean(item.actual_time)) && sponsorItems.every(item => Boolean(item.actual_time));
    const programActions = IS_ADMIN
      ? `<button class="mini-button" data-action="edit-program" data-id="${p.id}">Editar programa</button><button class="mini-button" data-action="add-break" data-id="${p.id}">＋ Corte</button><button class="mini-button" data-action="add-sponsor-id" data-id="${p.id}" data-placement="program_start">＋ PRESENTA al inicio</button><button class="mini-button" data-action="add-sponsor-id" data-id="${p.id}" data-placement="program_end">＋ PRESENTÓ al final</button>`
      : `${!p.actual_start ? `<button class="mini-button record" data-action="program-start" data-id="${p.id}">Registrar entrada</button>` : ''}${p.actual_start && !p.actual_end && allBreaksRecorded ? `<button class="mini-button record program-finish" data-action="program-end" data-id="${p.id}">FIN DEL PROGRAMA · ENTER</button>` : ''}`;

    return `
      <article class="program-card">
        <div class="program-header">
          <div class="time-block"><strong>${escapeHtml(p.scheduled_start)} – ${escapeHtml(p.scheduled_end)}</strong><small>HORARIO PROGRAMADO</small></div>
          <div class="program-main"><div class="program-title">${escapeHtml(p.title)}</div><div class="program-flags">${p.program_type ? `<b class="program-type">${escapeHtml(p.program_type)}</b>` : ''}${p.program_content_rating ? `<b class="program-rating">CLASIFICACIÓN ${escapeHtml(p.program_content_rating)}</b>` : ''}${p.program_requires_curtain ? '<b class="program-curtain">⚠ REQUIERE CORTINILLA · CANAL 12 NO SE HACE RESPONSABLE</b>' : ''}</div><div class="program-meta"><span class="state-pill ${statusClass}">${statusText}</span><span>Inicio real: <b class="${p.actual_start ? 'actual-time' : ''}">${escapeHtml(timePart(p.actual_start))}</b></span><span>Fin real: <b class="${p.actual_end ? 'actual-time' : ''}">${escapeHtml(timePart(p.actual_end))}</b></span></div></div>
          <div class="program-actions">${programActions}</div>
        </div>
        ${sponsorStartHtml}${breakHtml ? `<div class="breaks-wrap">${breakHtml}</div>` : `<div class="breaks-wrap"><div class="break-card"><span class="spot-name">${IS_ADMIN ? 'Este programa aún no tiene cortes.' : 'Este programa no tiene cortes asignados.'}</span></div></div>`}
        ${sponsorEndHtml}${IS_ADMIN ? `<div class="program-footer"><button class="delete-program" data-action="delete-program" data-id="${p.id}">Eliminar programa</button></div>` : ''}
      </article>`;
  }).join('');
}

async function loadDay(silent = false) {
  if (state.refreshing) return;
  state.refreshing = true;
  try {
    const data = await api(`/api/day?date=${encodeURIComponent(state.date)}`);
    state.programs = data.programs;
    if (state.selectedBreakId && !state.programs.some(p => p.breaks.some(b => b.id === state.selectedBreakId))) {
      state.selectedBreakId = null;
    }
    render();
    if (!silent) $('#serverStatus').textContent = 'Conectado · sincronizado';
  } catch (error) {
    $('#serverStatus').textContent = 'Sin conexión';
    if (!silent) toast(error.message, 'error');
  } finally {
    state.refreshing = false;
  }
}

async function record(type, id) {
  if (!IS_OPERATOR) return;
  try {
    const result = await api('/api/record', {
      method: 'POST',
      body: JSON.stringify({ event_type: type, target_id: id }),
    });
    toast(`${result.message} ${timePartSeconds(result.recorded_at)}.`);
    await loadDay(true);
  } catch (error) {
    toast(error.message, 'error');
  }
}

function openDialog(id) {
  const dialog = document.getElementById(id);
  if (dialog) dialog.showModal();
}
function closeDialog(id) {
  const dialog = document.getElementById(id);
  if (dialog) dialog.close();
}
function fillForm(form, values) {
  Object.entries(values).forEach(([key, value]) => {
    if (form.elements[key]) form.elements[key].value = value ?? '';
  });
}

function renderSpotBreakTargets(programId, selectedBreakId) {
  const program = getProgram(programId);
  const container = $('#spotBreakTargets');
  if (!container || !program) return;
  const breaks = program.breaks || [];
  container.innerHTML = breaks.length ? breaks.map((br, index) => `
    <label class="spot-break-target">
      <input type="checkbox" name="target_break_ids" value="${br.id}" ${br.id === selectedBreakId ? 'checked' : ''}>
      <span><strong>Corte ${index + 1}: ${escapeHtml(br.name)}</strong><small>Hora deseada: ${escapeHtml(br.scheduled_time)}</small></span>
    </label>`).join('') : '<p class="form-help">Este programa todavía no tiene cortes.</p>';
}

function renderProgramBreakTimes(count, existingTimes = []) {
  const container = $('#programBreakTimes');
  if (!container) return;
  const safeCount = Math.max(0, Math.min(30, Number.parseInt(count, 10) || 0));
  container.innerHTML = Array.from({ length: safeCount }, (_, index) => {
    const value = existingTimes[index] || '';
    return `<label class="program-break-time-field">
      <span>Corte ${index + 1} · Hora deseada</span>
      <input type="time" name="break_time_${index + 1}" value="${escapeHtml(value)}" required>
    </label>`;
  }).join('');
}

// Searchable catalog pickers: the operator/admin selects a real catalog record,
// while the hidden input keeps the numeric catalog_id expected by Flask.
const pickerConfig = {
  program: {
    input: '#programCatalogSearch', hidden: '#programCatalogId', results: '#programCatalogResults',
    hint: '#programCatalogHint', wrapper: '#programPicker',
    items: () => state.catalogs.programs,
    label: item => item.title,
    search: item => item.title,
    empty: 'No se encontraron programas. Revisa el catálogo.'
  },
  spot: {
    input: '#spotCatalogSearch', hidden: '#spotCatalogId', results: '#spotCatalogResults',
    hint: '#spotCatalogHint', wrapper: '#spotPicker',
    items: () => state.catalogs.spots,
    label: item => `${item.name}${item.client ? ` · ${item.client}` : ''} · ${item.client_type || 'Local'} · ${Number(item.duration_sec || 0)} s`,
    search: item => `${item.name} ${item.client || ''} ${item.client_type || 'Local'} ${item.content_rating || ''} ${item.duration_sec || ''}`,
    empty: 'No se encontraron spots. Prueba con el nombre o cliente.'
  }
};

function normalizeSearch(value) {
  return String(value ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase().trim();
}

function pickerElements(type) {
  const config = pickerConfig[type];
  return {
    config,
    input: $(config.input),
    hidden: $(config.hidden),
    results: $(config.results),
    hint: $(config.hint),
    wrapper: $(config.wrapper)
  };
}

function closePicker(type) {
  const { input, results } = pickerElements(type);
  if (!input || !results) return;
  results.hidden = true;
  input.setAttribute('aria-expanded', 'false');
}

function renderPickerOptions(type, query = '') {
  const { config, input, results } = pickerElements(type);
  if (!input || !results) return;
  const q = normalizeSearch(query);
  const matches = config.items().filter(item => !q || normalizeSearch(config.search(item)).includes(q));
  const visible = matches.slice(0, 40);
  results.innerHTML = visible.length
    ? visible.map(item => `<button type="button" class="search-picker-option" role="option" aria-selected="false" data-picker-option="${type}" data-id="${item.id}"><span class="search-picker-option-main">${escapeHtml(config.label(item))}</span>${type === 'spot' && item.client ? `<small>${escapeHtml(item.client)} · ${Number(item.duration_sec || 0)} segundos</small>` : ''}</button>`).join('')
    : `<div class="search-picker-empty">${escapeHtml(config.items().length ? config.empty : 'Todavía no hay elementos en el catálogo.')}</div>`;
  results.hidden = false;
  input.setAttribute('aria-expanded', 'true');
  const options = $$('.search-picker-option', results);
  const selectedId = pickerElements(type).hidden?.value;
  const activeOption = options.find(option => selectedId && option.dataset.id === selectedId) || options[0];
  activeOption?.classList.add('active');
  if (activeOption) activeOption.setAttribute('aria-selected', 'true');
}

function setCatalogPickerValue(type, id) {
  const { config, input, hidden, hint } = pickerElements(type);
  if (!input || !hidden || !hint) return;
  const item = config.items().find(entry => String(entry.id) === String(id));
  if (!item) {
    clearCatalogPicker(type);
    return;
  }
  input.value = config.label(item);
  hidden.value = String(item.id);
  input.setCustomValidity('');
  hint.innerHTML = `<span class="picker-check">✓</span> Seleccionado: <strong>${escapeHtml(config.label(item))}</strong>`;
  closePicker(type);
  if (type === 'program' && $('#programDialog')?.open && !$('#programForm')?.elements.item_id.value) {
    const times = Array.isArray(item.break_template) ? item.break_template : [];
    $('#programBreakCount').value = String(times.length);
    renderProgramBreakTimes(times.length, times);
    const updateChoice = $('#saveProgramBreakTemplate');
    if (updateChoice) {
      updateChoice.checked = times.length === 0;
      updateChoice.closest('label').hidden = times.length === 0;
    }
    const note = $('#programBreakTemplateNote');
    if (note) note.textContent = times.length
      ? 'Se cargó la plantilla habitual. Puedes ajustar estas horas para este día sin modificarla.'
      : 'Este programa aún no tiene plantilla; se guardará con los cortes de esta primera programación.';
  }
}

function clearCatalogPicker(type) {
  const { input, hidden, hint } = pickerElements(type);
  if (!input || !hidden || !hint) return;
  input.value = '';
  hidden.value = '';
  input.setCustomValidity('Selecciona un resultado del catálogo.');
  hint.textContent = type === 'program'
    ? 'Escribe para buscar y selecciona un resultado.'
    : 'Busca por nombre del comercial o cliente.';
  closePicker(type);
}

function populateCatalogPickers() {
  for (const type of Object.keys(pickerConfig)) {
    const { hidden } = pickerElements(type);
    if (hidden?.value) setCatalogPickerValue(type, hidden.value);
  }
}

function initCatalogPickers() {
  for (const type of Object.keys(pickerConfig)) {
    const { config, input, hidden, results, wrapper } = pickerElements(type);
    if (!input || !hidden || !results || !wrapper) continue;
    input.setCustomValidity('Selecciona un resultado del catálogo.');

    input.addEventListener('focus', () => {
      // If a selection exists, highlight the text so typing replaces it.
      if (hidden.value) input.select();
      renderPickerOptions(type, hidden.value ? '' : input.value);
    });

    input.addEventListener('input', () => {
      hidden.value = '';
      input.setCustomValidity('Selecciona un resultado del catálogo.');
      const hint = $(config.hint);
      hint.textContent = 'Elige uno de los resultados para confirmar la selección.';
      renderPickerOptions(type, input.value);
    });

    input.addEventListener('keydown', event => {
      const options = $$('.search-picker-option', results);
      const activeIndex = options.findIndex(option => option.classList.contains('active'));
      if (event.key === 'Escape') {
        closePicker(type);
        return;
      }
      if (event.key === 'ArrowDown' && !results.hidden && options.length) {
        event.preventDefault();
        const next = Math.min(activeIndex + 1, options.length - 1);
        options.forEach((option, index) => option.classList.toggle('active', index === next));
        options[next].scrollIntoView({ block: 'nearest' });
      } else if (event.key === 'ArrowUp' && !results.hidden && options.length) {
        event.preventDefault();
        const next = Math.max(activeIndex <= 0 ? 0 : activeIndex - 1, 0);
        options.forEach((option, index) => option.classList.toggle('active', index === next));
        options[next].scrollIntoView({ block: 'nearest' });
      } else if (event.key === 'Enter' && !results.hidden && options.length) {
        const chosen = options[activeIndex >= 0 ? activeIndex : 0];
        if (chosen) {
          event.preventDefault();
          setCatalogPickerValue(type, chosen.dataset.id);
        }
      }
    });

    // Keep focus in the search input while clicking a dropdown result.
    results.addEventListener('mousedown', event => {
      if (event.target.closest('[data-picker-option]')) event.preventDefault();
    });
    results.addEventListener('click', event => {
      const option = event.target.closest('[data-picker-option]');
      if (!option) return;
      setCatalogPickerValue(type, option.dataset.id);
    });
  }

  document.addEventListener('click', event => {
    for (const type of Object.keys(pickerConfig)) {
      const { wrapper } = pickerElements(type);
      if (wrapper && !wrapper.contains(event.target)) closePicker(type);
    }
  });
}

function renderCatalogs() {
  const programs = state.catalogs.programs;
  const spots = state.catalogs.spots;
  const mentions = state.catalogs.mentions || [];
  const sponsorIds = state.catalogs.sponsor_ids || [];
  const programQuery = normalizeSearch($('#programCatalogFilter')?.value || '');
  const spotQuery = normalizeSearch($('#spotCatalogFilter')?.value || '');
  const visiblePrograms = programs.filter(item => normalizeSearch(item.title).includes(programQuery));
  const visibleSpots = spots.filter(item => normalizeSearch(`${item.name} ${item.client || ''} ${item.client_type || 'Local'} ${item.content_rating || ''} ${item.duration_sec || ''}`).includes(spotQuery));
  const mentionQuery = normalizeSearch($('#mentionCatalogFilter')?.value || '');
  const visibleMentions = mentions.filter(item => normalizeSearch(`${item.name} ${item.description || ''}`).includes(mentionQuery));
  $('#programCatalogCount').textContent = programs.length;
  $('#spotCatalogCount').textContent = spots.length;
  $('#mentionCatalogCount').textContent = mentions.length;
  if ($('#sponsorIdCatalogCount')) $('#sponsorIdCatalogCount').textContent = sponsorIds.length;
  $('#programCatalogList').innerHTML = visiblePrograms.length ? visiblePrograms.map(item => `
    <div class="catalog-item"><span class="catalog-item-name"><b>${escapeHtml(item.title)}</b><small>Tipo: ${escapeHtml(item.program_type || 'Sin especificar')} · Clasificación: ${escapeHtml(item.content_rating || 'Sin definir')}${item.requires_curtain ? ' · ⚠ Requiere cortinilla' : ''}</small></span><span class="catalog-item-actions"><button type="button" class="text-action" data-catalog-action="edit-program" data-id="${item.id}">Editar</button><button type="button" class="text-action" data-catalog-action="delete-program" data-id="${item.id}">Archivar</button></span></div>`).join('') : `<div class="catalog-empty">${programs.length ? 'No hay programas que coincidan con la búsqueda.' : 'Todavía no hay programas guardados.'}</div>`;
  $('#spotCatalogList').innerHTML = visibleSpots.length ? visibleSpots.map(item => `
    <div class="catalog-item"><span class="catalog-item-name"><b>${escapeHtml(item.name)}</b><small>${escapeHtml(item.client || 'Sin cliente')} · ${escapeHtml(item.client_type || 'Local')} · ${Number(item.duration_sec || 0)} s · Clasificación: ${escapeHtml(item.content_rating || 'Sin definir')}${item.requires_curtain ? ' · ⚠ Cortinilla Canal 12' : ''}</small></span><span class="catalog-item-actions"><button type="button" class="text-action" data-catalog-action="edit-spot" data-id="${item.id}">Editar</button><button type="button" class="text-action" data-catalog-action="delete-spot" data-id="${item.id}">Archivar</button></span></div>`).join('') : `<div class="catalog-empty">${spots.length ? 'No hay spots que coincidan con la búsqueda.' : 'Todavía no hay spots guardados.'}</div>`;
  $('#mentionCatalogList').innerHTML = visibleMentions.length ? visibleMentions.map(item => `
    <div class="catalog-item"><span class="catalog-item-name"><b>${escapeHtml(item.name)}</b><small>${escapeHtml(item.description || 'Sin descripción')}</small></span><span class="catalog-item-actions"><button type="button" class="text-action" data-catalog-action="edit-mention" data-id="${item.id}">Editar</button><button type="button" class="text-action" data-catalog-action="delete-mention" data-id="${item.id}">Archivar</button></span></div>`).join('') : `<div class="catalog-empty">${mentions.length ? 'No hay menciones que coincidan con la búsqueda.' : 'Todavía no hay menciones guardadas.'}</div>`;
  if ($('#sponsorIdCatalogList')) $('#sponsorIdCatalogList').innerHTML = sponsorIds.length ? sponsorIds.map(item => '<div class="catalog-item"><span class="catalog-item-name"><b>' + escapeHtml(item.kind) + ' · ' + escapeHtml(item.name) + '</b><small>' + escapeHtml(item.description || 'Sin descripción') + '</small></span><span class="catalog-item-actions"><button type="button" class="text-action" data-sponsor-catalog-action="edit" data-id="' + item.id + '">Editar</button><button type="button" class="text-action" data-sponsor-catalog-action="archive" data-id="' + item.id + '">Archivar</button></span></div>').join('') : '<div class="catalog-empty">Todavía no hay PRESENTA/PRESENTÓ guardados.</div>';
  populateCatalogPickers();
}

async function loadCatalogs() {
  if (!IS_ADMIN) return;
  const data = await api('/api/catalogs');
  state.catalogs = { programs: data.programs || [], spots: data.spots || [], mentions: data.mentions || [], sponsor_ids: data.sponsor_ids || [] };
  renderCatalogs();
  const mentionSelect = $('#mentionCatalogSelect');
  if (mentionSelect) {
    const current = mentionSelect.value;
    mentionSelect.innerHTML = '<option value="">Selecciona una mención guardada…</option>' +
      state.catalogs.mentions.map(item => `<option value="${item.id}">${escapeHtml(item.name)}</option>`).join('');
    if (current && state.catalogs.mentions.some(item => String(item.id) === current)) mentionSelect.value = current;
  }
}

function resetCatalogForm(type) {
  const form = type === 'program' ? $('#programCatalogForm') : $('#spotCatalogForm');
  form.reset();
  form.elements.item_id.value = '';
  if (type === 'spot') form.elements.duration_sec.value = '20';
  $(`#${type}CatalogSubmit`).textContent = type === 'program' ? 'Agregar programa' : 'Agregar spot';
}

async function openCatalogManager() {
  if (!IS_ADMIN) return;
  try {
    await loadCatalogs();
    openDialog('catalogDialog');
  } catch (error) {
    toast(error.message, 'error');
  }
}


function auditActionLabel(action) {
  const labels = {
    create: 'Creó', update: 'Modificó', archive: 'Archivó', delete: 'Eliminó',
    record: 'Registró transmisión', login: 'Inició sesión', logout: 'Cerró sesión',
    bootstrap_create: 'Creó administrador inicial', bootstrap_reset: 'Restableció administrador inicial'
  };
  return labels[action] || action;
}

function auditEntityLabel(type) {
  const labels = {
    user: 'Usuario', program_catalog: 'Programa del catálogo', spot_catalog: 'Spot del catálogo',
    program: 'Programa de la continuidad', break: 'Corte comercial', spot: 'Spot del corte', mention: 'Mención de continuidad', mention_catalog: 'Mención del catálogo', sponsor_id: 'PRESENTA / PRESENTÓ', sponsor_id_catalog: 'Catálogo PRESENTA / PRESENTÓ', session: 'Sesión'
  };
  return labels[type] || type;
}

function auditDateLabel(value) {
  if (!value) return '—';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString('es-MX', { dateStyle: 'short', timeStyle: 'medium' });
}

function auditFieldLabel(field) {
  const labels = {
    username: 'Usuario', display_name: 'Nombre', role: 'Rol', active: 'Cuenta activa',
    password_changed: 'Contraseña modificada', password_set: 'Contraseña configurada',
    title: 'Programa', name: 'Nombre', client: 'Cliente', duration_sec: 'Duración (segundos)',
    air_date: 'Fecha de transmisión', scheduled_start: 'Inicio programado',
    scheduled_end: 'Fin programado', scheduled_time: 'Horario deseado',
    actual_start: 'Hora real de entrada', actual_end: 'Hora real de salida',
    catalog_id: 'ID de catálogo', program_id: 'ID de programa', break_id: 'ID de corte',
    program_title: 'Programa relacionado', break_name: 'Corte relacionado',
    break_count: 'Cantidad de cortes', spot_count: 'Cantidad de spots'
  };
  return labels[field] || field;
}

function auditValueLabel(value) {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'boolean') return value ? 'Sí' : 'No';
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

function auditDetails(entry) {
  const before = entry.before_json || null;
  const after = entry.after_json || null;
  if (!before && !after) return 'Sin detalle adicional';
  const keys = [...new Set([
    ...Object.keys(before || {}),
    ...Object.keys(after || {})
  ])];
  const changed = keys.filter(key =>
    JSON.stringify(before?.[key]) !== JSON.stringify(after?.[key])
  );
  if (!changed.length) return 'Evento registrado';
  return changed.map(key => {
    const oldValue = before && Object.prototype.hasOwnProperty.call(before, key)
      ? auditValueLabel(before[key]) : '—';
    const newValue = after && Object.prototype.hasOwnProperty.call(after, key)
      ? auditValueLabel(after[key]) : '—';
    return `${auditFieldLabel(key)}: ${oldValue} → ${newValue}`;
  }).join('\n');
}

function renderAuditLog() {
  const list = $('#auditList');
  if (!list) return;
  const query = normalizeSearch($('#auditFilter')?.value || '');
  const entries = state.auditEntries.filter(entry => {
    if (!query) return true;
    const haystack = normalizeSearch([
      entry.actor_display_name, entry.actor_username, entry.actor_role,
      entry.action, entry.entity_type, entry.entity_label,
      auditDetails(entry)
    ].join(' '));
    return haystack.includes(query);
  });
  const count = $('#auditCount');
  if (count) count.textContent = `${entries.length} registro(s) mostrado(s) de ${state.auditEntries.length} cargado(s)`;
  if (!entries.length) {
    list.innerHTML = '<div class="loading-state">No hay cambios que coincidan con la búsqueda.</div>';
    return;
  }
  list.innerHTML = entries.map(entry => {
    const role = entry.actor_role === 'admin' ? 'Administrador' : entry.actor_role === 'operator' ? 'Operador' : 'Sistema';
    const details = auditDetails(entry);
    return `
      <article class="audit-row">
        <div class="audit-row-top">
          <div class="audit-actor">
            <strong>${escapeHtml(entry.actor_display_name || entry.actor_username || 'Sistema')}</strong>
            <span>@${escapeHtml(entry.actor_username || 'sistema')} · ${escapeHtml(role)}</span>
          </div>
          <time>${escapeHtml(auditDateLabel(entry.occurred_at))}</time>
        </div>
        <div class="audit-row-main">
          <span class="audit-action">${escapeHtml(auditActionLabel(entry.action))}</span>
          <strong>${escapeHtml(auditEntityLabel(entry.entity_type))}: ${escapeHtml(entry.entity_label || '—')}</strong>
          ${entry.entity_id ? `<small>ID ${escapeHtml(entry.entity_id)}</small>` : ''}
        </div>
        <details class="audit-details">
          <summary>Ver detalle del cambio</summary>
          <pre>${escapeHtml(details)}</pre>
          ${entry.ip_address ? `<small>IP de origen: ${escapeHtml(entry.ip_address)}</small>` : ''}
        </details>
      </article>`;
  }).join('');
}

async function loadAuditLog() {
  if (!IS_ADMIN) return;
  const list = $('#auditList');
  if (list) list.innerHTML = '<div class="loading-state">Consultando bitácora…</div>';
  const data = await api('/api/audit?limit=500');
  state.auditEntries = data.entries || [];
  renderAuditLog();
}

async function openAuditManager() {
  if (!IS_ADMIN) return;
  $('#auditFilter').value = '';
  openDialog('auditDialog');
  try {
    await loadAuditLog();
  } catch (error) {
    $('#auditList').innerHTML = `<div class="loading-state">${escapeHtml(error.message)}</div>`;
    toast(error.message, 'error');
  }
}

function resetUserForm() {
  const form = $('#userForm');
  form.reset();
  form.elements.item_id.value = '';
  form.elements.role.value = 'operator';
  form.elements.active.checked = true;
  form.elements.password.required = true;
  $('#userFormTitle').textContent = 'Crear usuario';
  $('#userPasswordHint').textContent = '(mínimo 10 caracteres)';
  $('#userSubmit').textContent = 'Crear usuario';
}

function renderUsers() {
  const users = state.users;
  $('#userCount').textContent = users.length;
  $('#usersList').innerHTML = users.length ? users.map(item => `
    <article class="user-row ${item.active ? '' : 'inactive'}">
      <div class="user-row-main">
        <strong>${escapeHtml(item.display_name)}</strong>
        <span>@${escapeHtml(item.username)} · ${item.role === 'admin' ? 'Administrador' : 'Operador'}</span>
        <small>${item.active ? 'Cuenta activa' : 'Cuenta desactivada'}${item.last_login_at ? ` · Último acceso: ${escapeHtml(String(item.last_login_at).replace('T', ' ').slice(0, 16))}` : ' · Sin acceso registrado'}</small>
      </div>
      <div class="user-row-actions">
        <button type="button" class="text-action" data-user-action="edit" data-id="${item.id}">Editar</button>
        <button type="button" class="text-action ${item.active ? 'danger-action' : ''}" data-user-action="toggle" data-id="${item.id}">${item.active ? 'Desactivar' : 'Reactivar'}</button>
      </div>
    </article>`).join('') : '<div class="catalog-empty">Todavía no hay cuentas registradas.</div>';
}

async function loadUsers() {
  if (!IS_ADMIN) return;
  const data = await api('/api/users');
  state.users = data.users || [];
  renderUsers();
}

async function openUsersManager() {
  if (!IS_ADMIN) return;
  try {
    resetUserForm();
    await loadUsers();
    openDialog('usersDialog');
  } catch (error) {
    toast(error.message, 'error');
  }
}


$('#airDate').value = state.date;
$('#airDate').addEventListener('change', () => {
  state.date = $('#airDate').value || localDate();
  state.selectedBreakId = null;
  if ($('#exportBtn')) $('#exportBtn').href = `/api/export.csv?date=${encodeURIComponent(state.date)}`;
  loadDay();
});
if ($('#exportBtn')) $('#exportBtn').href = `/api/export.csv?date=${encodeURIComponent(state.date)}`;

if (IS_OPERATOR) {
  $('#scheduleList').addEventListener('click', async (event) => {
    const actionButton = event.target.closest('[data-action]');
    if (actionButton) {
      const id = Number(actionButton.dataset.id);
      const action = actionButton.dataset.action;
      if (action === 'program-start') return record('program_start', id);
      if (action === 'program-end') return record('program_end', id);
      if (action === 'record-break') return record('break_start', id);
      if (action === 'record-mention') return record('mention_start', id);
      if (action === 'record-sponsor-id') return record('sponsor_id_start', id);
    }
    const sponsorCardEl = event.target.closest('[data-sponsor-card]');
    if (sponsorCardEl) { state.selectedSponsorId = Number(sponsorCardEl.dataset.sponsorCard); state.selectedBreakId = null; state.selectedMentionId = null; render(); return; }
    const mentionCard = event.target.closest('[data-mention-card]');
    if (mentionCard) {
      state.selectedMentionId = Number(mentionCard.dataset.mentionCard);
      state.selectedBreakId = null;
      render();
      return;
    }
    const card = event.target.closest('[data-break-card]');
    if (card) {
      state.selectedBreakId = Number(card.dataset.breakCard);
      state.selectedMentionId = null;
      render();
    }
  });

  $('#scheduleList').addEventListener('keydown', (event) => {
    if ((event.key === 'Enter' || event.key === ' ') && event.target.matches('[data-sponsor-card]')) { event.preventDefault(); state.selectedSponsorId = Number(event.target.dataset.sponsorCard); state.selectedBreakId = null; state.selectedMentionId = null; render(); return; }
    if ((event.key === 'Enter' || event.key === ' ') && event.target.matches('[data-mention-card]')) {
      event.preventDefault();
      state.selectedMentionId = Number(event.target.dataset.mentionCard);
      state.selectedBreakId = null;
      render();
      return;
    }
    if ((event.key === 'Enter' || event.key === ' ') && event.target.matches('[data-break-card]')) {
      const id = Number(event.target.dataset.breakCard);
      if (state.selectedBreakId !== id) {
        event.preventDefault();
        event.stopPropagation();
        state.selectedBreakId = id;
        render();
      }
    }
  });

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter' || event.repeat || event.ctrlKey || event.altKey || event.metaKey) return;
    if (document.querySelector('dialog[open]')) return;
    const tag = document.activeElement?.tagName?.toLowerCase();
    if (['input', 'textarea', 'select', 'button', 'a'].includes(tag) || document.activeElement?.isContentEditable) return;
    if (state.selectedSponsorId) { const item = getSponsorId(state.selectedSponsorId); if (item && !item.actual_time) { event.preventDefault(); record('sponsor_id_start', item.id); return; } }
    if (state.selectedMentionId) {
      const mention = getMention(state.selectedMentionId);
      if (mention && !mention.actual_time) {
        event.preventDefault();
        record('mention_start', mention.id);
        return;
      }
    }
    if (state.selectedBreakId) {
      const br = getBreak(state.selectedBreakId);
      if (br && !br.actual_start) {
        event.preventDefault();
        record('break_start', br.id);
        return;
      }
    }
    // Después de registrar cortes y menciones, el siguiente ENTER finaliza el programa.
    const selectedProgram = state.programs.find(program =>
      (program.breaks || []).some(item => item.id === state.selectedBreakId)
    );
    const eligible = [selectedProgram, ...state.programs].filter((program, index, list) =>
      program && list.findIndex(item => item?.id === program.id) === index &&
      program.actual_start && !program.actual_end &&
      (program.breaks || []).every(item => Boolean(item.actual_start)) &&
      (program.mentions || []).every(item => Boolean(item.actual_time)) && (program.sponsor_ids || []).every(item => Boolean(item.actual_time))
    );
    if (eligible.length) {
      event.preventDefault();
      record('program_end', eligible[0].id);
    }
  });
}

if (IS_ADMIN) {
  $('#addProgramBtn').addEventListener('click', async () => {
    const form = $('#programForm');
    try { await loadCatalogs(); } catch (error) { return toast(error.message, 'error'); }
    form.reset();
    form.elements.item_id.value = '';
    clearCatalogPicker('program');
    form.elements.scheduled_start.value = '07:00';
    form.elements.scheduled_end.value = '08:00';
    $('#programBreakSetup').hidden = false;
    $('#programBreakCount').value = '0';
    renderProgramBreakTimes(0);
    $('#programDialogTitle').textContent = 'Agregar programa';
    openDialog('programDialog');
  });
  $('#emptyAddProgramBtn')?.addEventListener('click', () => $('#addProgramBtn').click());
  $$('[data-close]').forEach(button => button.addEventListener('click', () => closeDialog(button.dataset.close)));
  $('#catalogsBtn').addEventListener('click', openCatalogManager);
  $('#programCatalogFilter').addEventListener('input', renderCatalogs);
  $('#spotCatalogFilter').addEventListener('input', renderCatalogs);
  $('#usersBtn').addEventListener('click', openUsersManager);
  $('#auditBtn').addEventListener('click', openAuditManager);
  $('#auditReload').addEventListener('click', () => loadAuditLog().catch(error => toast(error.message, 'error')));
  $('#auditFilter').addEventListener('input', renderAuditLog);
  $('#userFormReset').addEventListener('click', resetUserForm);

  $('#userForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const itemId = form.elements.item_id.value;
    const password = form.elements.password.value;
    const payload = {
      username: form.elements.username.value.trim(),
      display_name: form.elements.display_name.value.trim(),
      role: form.elements.role.value,
      active: form.elements.active.checked,
      password,
    };
    if (!itemId && password.length < 10) {
      return toast('La contraseña debe tener al menos 10 caracteres.', 'error');
    }
    try {
      await api(itemId ? `/api/users/${itemId}` : '/api/users', {
        method: itemId ? 'PUT' : 'POST',
        body: JSON.stringify(payload),
      });
      resetUserForm();
      await loadUsers();
      toast(itemId ? 'Cuenta actualizada.' : 'Cuenta creada correctamente.');
    } catch (error) {
      toast(error.message, 'error');
    }
  });

  $('#usersList').addEventListener('click', async (event) => {
    const button = event.target.closest('[data-user-action]');
    if (!button) return;
    const user = state.users.find(item => item.id === Number(button.dataset.id));
    if (!user) return;

    if (button.dataset.userAction === 'edit') {
      const form = $('#userForm');
      fillForm(form, {
        item_id: user.id,
        username: user.username,
        display_name: user.display_name,
        role: user.role,
      });
      form.elements.active.checked = Boolean(user.active);
      form.elements.password.value = '';
      form.elements.password.required = false;
      $('#userFormTitle').textContent = `Editar cuenta: ${user.username}`;
      $('#userPasswordHint').textContent = '(deja vacío para conservarla)';
      $('#userSubmit').textContent = 'Guardar cambios';
      form.elements.username.focus();
      return;
    }

    const nextActive = !Boolean(user.active);
    const actionText = nextActive ? 'reactivar' : 'desactivar';
    if (!confirm(`¿Deseas ${actionText} la cuenta @${user.username}?`)) return;
    try {
      await api(`/api/users/${user.id}`, {
        method: 'PUT',
        body: JSON.stringify({
          username: user.username,
          display_name: user.display_name,
          role: user.role,
          active: nextActive,
          password: '',
        }),
      });
      await loadUsers();
      toast(nextActive ? 'Cuenta reactivada.' : 'Cuenta desactivada.');
    } catch (error) {
      toast(error.message, 'error');
    }
  });
  $$('[data-open-catalogs]').forEach(button => button.addEventListener('click', async () => {
    const currentDialog = button.closest('dialog');
    if (currentDialog?.open) currentDialog.close();
    await openCatalogManager();
  }));
  $$('[data-reset-catalog]').forEach(button => button.addEventListener('click', () => resetCatalogForm(button.dataset.resetCatalog)));

  $('#programCatalogForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const itemId = form.elements.item_id.value;
    const payload = { title: form.elements.title.value.trim(), program_type: form.elements.program_type.value, content_rating: form.elements.content_rating.value, requires_curtain: form.elements.requires_curtain.checked };
    try {
      await api(itemId ? `/api/catalog/programs/${itemId}` : '/api/catalog/programs', {
        method: itemId ? 'PUT' : 'POST', body: JSON.stringify(payload),
      });
      resetCatalogForm('program');
      await loadCatalogs();
      toast(itemId ? 'Programa del catálogo actualizado.' : 'Programa guardado en el catálogo.');
    } catch (error) { toast(error.message, 'error'); }
  });

  $('#spotCatalogForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const itemId = form.elements.item_id.value;
    const payload = {
      name: form.elements.name.value.trim(), client: form.elements.client.value.trim(),
      client_type: form.elements.client_type.value, duration_sec: form.elements.duration_sec.value,
      content_rating: form.elements.content_rating.value, requires_curtain: form.elements.requires_curtain.checked,
    };
    try {
      await api(itemId ? `/api/catalog/spots/${itemId}` : '/api/catalog/spots', {
        method: itemId ? 'PUT' : 'POST', body: JSON.stringify(payload),
      });
      resetCatalogForm('spot');
      await loadCatalogs();
      toast(itemId ? 'Spot del catálogo actualizado.' : 'Spot guardado en el catálogo.');
    } catch (error) { toast(error.message, 'error'); }
  });

  $('#programCatalogList').addEventListener('click', async (event) => {
    const button = event.target.closest('[data-catalog-action]');
    if (!button) return;
    const item = state.catalogs.programs.find(entry => entry.id === Number(button.dataset.id));
    if (!item) return;
    if (button.dataset.catalogAction === 'edit-program') {
      const form = $('#programCatalogForm');
      fillForm(form, { item_id: item.id, title: item.title, program_type: item.program_type || '', content_rating: item.content_rating || '' });
      form.elements.requires_curtain.checked = Boolean(item.requires_curtain);
      $('#programCatalogSubmit').textContent = 'Guardar cambios';
      form.elements.title.focus();
      return;
    }
    if (confirm(`¿Archivar “${item.title}”? No aparecerá en nuevas continuidades; los registros anteriores se conservan.`)) {
      try {
        await api(`/api/catalog/programs/${item.id}`, { method: 'DELETE' });
        await loadCatalogs();
        toast('Programa archivado.');
      } catch (error) { toast(error.message, 'error'); }
    }
  });

  $('#spotCatalogList').addEventListener('click', async (event) => {
    const button = event.target.closest('[data-catalog-action]');
    if (!button) return;
    const item = state.catalogs.spots.find(entry => entry.id === Number(button.dataset.id));
    if (!item) return;
    if (button.dataset.catalogAction === 'edit-spot') {
      const form = $('#spotCatalogForm');
      fillForm(form, { item_id: item.id, name: item.name, client: item.client, client_type: item.client_type || "Local", duration_sec: item.duration_sec, content_rating: item.content_rating || "" });
      form.elements.requires_curtain.checked = Boolean(item.requires_curtain);
      $('#spotCatalogSubmit').textContent = 'Guardar cambios';
      form.elements.name.focus();
      return;
    }
    if (confirm(`¿Archivar “${item.name}”? No aparecerá en nuevos cortes; los registros anteriores se conservan.`)) {
      try {
        await api(`/api/catalog/spots/${item.id}`, { method: 'DELETE' });
        await loadCatalogs();
        toast('Spot archivado.');
      } catch (error) { toast(error.message, 'error'); }
    }
  });

  $('#mentionCatalogSelect').addEventListener('change', event => {
    const item = state.catalogs.mentions.find(entry => entry.id === Number(event.target.value));
    $('#mentionCatalogDescription').textContent = item?.description || '';
  });

  $('#mentionCatalogForm').addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const itemId = form.elements.item_id.value;
    const payload = { name: form.elements.name.value.trim(), description: form.elements.description.value.trim() };
    try {
      await api(itemId ? `/api/catalog/mentions/${itemId}` : '/api/catalog/mentions', {
        method: itemId ? 'PUT' : 'POST', body: JSON.stringify(payload),
      });
      form.reset();
      form.elements.item_id.value = '';
      $('#mentionCatalogSubmit').textContent = 'Agregar mención';
      await loadCatalogs();
      toast(itemId ? 'Mención del catálogo actualizada.' : 'Mención guardada en el catálogo.');
    } catch (error) { toast(error.message, 'error'); }
  });

  $('#mentionCatalogList').addEventListener('click', async event => {
    const button = event.target.closest('[data-catalog-action]');
    if (!button) return;
    const item = state.catalogs.mentions.find(entry => entry.id === Number(button.dataset.id));
    if (!item) return;
    if (button.dataset.catalogAction === 'edit-mention') {
      const form = $('#mentionCatalogForm');
      fillForm(form, { item_id: item.id, name: item.name, description: item.description || '' });
      $('#mentionCatalogSubmit').textContent = 'Guardar cambios';
      form.elements.name.focus();
      return;
    }
    if (confirm(`¿Archivar “${item.name}”? Las menciones ya utilizadas en continuidades se conservarán.`)) {
      try {
        await api(`/api/catalog/mentions/${item.id}`, { method: 'DELETE' });
        await loadCatalogs();
        toast('Mención archivada.');
      } catch (error) { toast(error.message, 'error'); }
    }
  });

  $('#mentionCatalogFilter').addEventListener('input', renderCatalogs);
  $('#sponsorIdCatalogForm').addEventListener('submit', async event => {
    event.preventDefault(); const form = event.currentTarget; const itemId = form.elements.item_id.value;
    const payload = { kind: form.elements.kind.value, name: form.elements.name.value.trim(), description: form.elements.description.value.trim() };
    try { await api(itemId ? '/api/catalog/sponsor-ids/' + itemId : '/api/catalog/sponsor-ids', { method: itemId ? 'PUT' : 'POST', body: JSON.stringify(payload) });
      form.reset(); form.elements.item_id.value = ''; $('#sponsorIdCatalogSubmit').textContent = 'Agregar al catálogo'; await loadCatalogs(); toast(itemId ? 'Identificador actualizado.' : 'Identificador guardado en el catálogo.');
    } catch (error) { toast(error.message, 'error'); }
  });
  $('#sponsorIdCatalogList').addEventListener('click', async event => {
    const button = event.target.closest('[data-sponsor-catalog-action]'); if (!button) return;
    const item = (state.catalogs.sponsor_ids || []).find(x => x.id === Number(button.dataset.id)); if (!item) return;
    if (button.dataset.sponsorCatalogAction === 'edit') { const form = $('#sponsorIdCatalogForm'); fillForm(form, { item_id: item.id, kind: item.kind, name: item.name, description: item.description || '' }); $('#sponsorIdCatalogSubmit').textContent = 'Guardar cambios'; return; }
    if (confirm('¿Archivar ' + item.kind + ' · ' + item.name + '? Las apariciones ya programadas se conservarán.')) { try { await api('/api/catalog/sponsor-ids/' + item.id, { method: 'DELETE' }); await loadCatalogs(); toast('Identificador archivado.'); } catch (error) { toast(error.message, 'error'); } }
  });
  $('#sponsorIdSelect').addEventListener('change', event => { const item = (state.catalogs.sponsor_ids || []).find(x => x.id === Number(event.target.value)); $('#sponsorIdDescription').textContent = item?.description || ''; });
  $('#sponsorIdForm').addEventListener('submit', async event => {
    event.preventDefault(); const form = event.currentTarget; const itemId = form.elements.item_id.value;
    const payload = { program_id: form.elements.program_id.value, placement: form.elements.placement.value, break_id: form.elements.break_id.value, catalog_id: form.elements.catalog_id.value, scheduled_time: form.elements.scheduled_time.value };
    try { await api(itemId ? '/api/sponsor-ids/' + itemId : '/api/sponsor-ids', { method: itemId ? 'PUT' : 'POST', body: JSON.stringify(payload) }); closeDialog('sponsorIdDialog'); await loadDay(true); toast(itemId ? 'Identificador actualizado.' : 'PRESENTA/PRESENTÓ programado.'); } catch (error) { toast(error.message, 'error'); }
  });
  $('#scheduleList').addEventListener('click', async event => {
    const button = event.target.closest('[data-action]'); if (!button) return;
    const action = button.dataset.action; const id = Number(button.dataset.id);
    if (action === 'add-sponsor-id') {
      const form = $('#sponsorIdForm'); form.reset(); form.elements.item_id.value = ''; form.elements.program_id.value = String(id); form.elements.placement.value = button.dataset.placement; form.elements.break_id.value = button.dataset.breakId || '';
      const kind = button.dataset.placement === 'program_start' || button.dataset.placement === 'after_break' ? 'PRESENTA' : 'PRESENTÓ';
      const available = (state.catalogs.sponsor_ids || []).filter(x => x.kind === kind);
      $('#sponsorIdSelect').innerHTML = '<option value="">Selecciona ' + kind + '…</option>' + available.map(x => '<option value="' + x.id + '">' + escapeHtml(x.name) + '</option>').join('');
      $('#sponsorIdDialogTitle').textContent = 'Programar ' + kind; $('#sponsorIdDescription').textContent = available.length ? 'Selecciona un elemento del catálogo.' : 'Primero registra elementos en Catálogos → PRESENTA / PRESENTÓ.';
      if (!available.length) { toast('Primero agrega ' + kind + ' al catálogo.', 'error'); return; } openDialog('sponsorIdDialog'); return;
    }
    if (action === 'edit-sponsor-id') { const item = getSponsorId(id); if (!item) return; const form = $('#sponsorIdForm'); fillForm(form, { item_id: item.id, program_id: item.program_id, placement: item.placement, break_id: item.break_id || '', catalog_id: item.catalog_id, scheduled_time: item.scheduled_time }); const choices = (state.catalogs.sponsor_ids || []).filter(x => x.kind === item.kind); $('#sponsorIdSelect').innerHTML = choices.map(x => '<option value="' + x.id + '">' + escapeHtml(x.name) + '</option>').join(''); $('#sponsorIdSelect').value = String(item.catalog_id); $('#sponsorIdDialogTitle').textContent = 'Editar ' + item.kind; openDialog('sponsorIdDialog'); return; }
    if (action === 'remove-sponsor-id' && confirm('¿Eliminar este PRESENTA/PRESENTÓ de la continuidad?')) { try { await api('/api/sponsor-ids/' + id, { method: 'DELETE' }); await loadDay(true); toast('Identificador eliminado.'); } catch (error) { toast(error.message, 'error'); } }
  });

  $('#programBreakCount').addEventListener('input', event => {
    const count = Math.max(0, Math.min(30, Number.parseInt(event.target.value, 10) || 0));
    if (event.target.value !== '' && Number(event.target.value) > 30) event.target.value = '30';
    if (Number(event.target.value) < 0) event.target.value = '0';
    renderProgramBreakTimes(count);
  });

  $('#programForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const itemId = form.get('item_id');
    const breakCount = Math.max(0, Math.min(30, Number.parseInt($('#programBreakCount').value, 10) || 0));
    const breaks = Array.from({ length: breakCount }, (_, index) => ({
      scheduled_time: form.get(`break_time_${index + 1}`),
    }));
    const payload = {
      catalog_id: form.get('catalog_id'),
      scheduled_start: form.get('scheduled_start'),
      scheduled_end: form.get('scheduled_end'),
      air_date: state.date,
      breaks,
      save_break_template: $('#saveProgramBreakTemplate')?.checked || false,
    };
    try {
      await api(itemId ? `/api/programs/${itemId}` : '/api/programs', {
        method: itemId ? 'PUT' : 'POST', body: JSON.stringify(payload),
      });
      closeDialog('programDialog');
      toast(itemId ? 'Programa actualizado.' : `Programa agregado con ${breakCount} corte(s).`);
      await loadDay(true);
    } catch (error) { toast(error.message, 'error'); }
  });

  $('#mentionForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const itemId = form.elements.item_id.value;
    const payload = { program_id: form.elements.program_id.value, after_break_id: form.elements.after_break_id.value,
      catalog_id: form.elements.catalog_id.value, scheduled_time: form.elements.scheduled_time.value };
    try {
      await api(itemId ? `/api/mentions/${itemId}` : '/api/mentions', {
        method: itemId ? 'PUT' : 'POST', body: JSON.stringify(payload),
      });
      closeDialog('mentionDialog');
      toast(itemId ? 'Mención actualizada.' : 'Mención agregada a la continuidad.');
      await loadDay(true);
    } catch (error) { toast(error.message, 'error'); }
  });

  $('#breakForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const itemId = form.get('item_id');
    const payload = { program_id: form.get('program_id'), name: form.get('name'), scheduled_time: form.get('scheduled_time') };
    try {
      await api(itemId ? `/api/breaks/${itemId}` : '/api/breaks', {
        method: itemId ? 'PUT' : 'POST', body: JSON.stringify(payload),
      });
      closeDialog('breakDialog');
      toast(itemId ? 'Corte actualizado.' : 'Corte agregado al programa.');
      await loadDay(true);
    } catch (error) { toast(error.message, 'error'); }
  });

  $('#spotForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const itemId = form.get('item_id');
    const payload = {
      break_id: form.get('break_id'), catalog_id: form.get('catalog_id'),
      color: form.get('color') || 'default',
    };
    const selectedBreakIds = $$('#spotBreakTargets input[name="target_break_ids"]:checked').map(input => Number(input.value));
    try {
      if (itemId) {
        await api(`/api/spots/${itemId}`, { method: 'PUT', body: JSON.stringify(payload) });
      } else {
        if (!selectedBreakIds.length) return toast('Selecciona al menos un corte.', 'error');
        const programId = Number($('#spotTargetProgramId').value);
        await api(`/api/programs/${programId}/spots/bulk`, {
          method: 'POST',
          body: JSON.stringify({ catalog_id: payload.catalog_id, break_ids: selectedBreakIds, color: payload.color }),
        });
      }
      closeDialog('spotDialog');
      toast(itemId ? 'Spot actualizado.' : `Spot agregado a ${selectedBreakIds.length} corte(s).`);
      await loadDay(true);
    } catch (error) { toast(error.message, 'error'); }
  });

  $('#scheduleList').addEventListener('click', async (event) => {
    const actionButton = event.target.closest('[data-action]');
    if (!actionButton) return;
    const id = Number(actionButton.dataset.id);
    const action = actionButton.dataset.action;

    if (action === 'edit-program') {
      const item = getProgram(id);
      if (!item) return;
      const form = $('#programForm');
      try { await loadCatalogs(); } catch (error) { return toast(error.message, 'error'); }
      fillForm(form, { item_id: item.id, catalog_id: item.catalog_id, scheduled_start: item.scheduled_start, scheduled_end: item.scheduled_end });
      $('#programBreakSetup').hidden = true;
      setCatalogPickerValue('program', item.catalog_id);
      $('#programDialogTitle').textContent = 'Editar programa';
      openDialog('programDialog');
      return;
    }
    if (action === 'add-mention' || action === 'edit-mention') {
      const item = action === 'edit-mention' ? getMention(id) : null;
      try { await loadCatalogs(); } catch (error) { return toast(error.message, 'error'); }
      const form = $('#mentionForm');
      form.reset();
      fillForm(form, item
        ? { item_id: item.id, program_id: item.program_id, after_break_id: item.after_break_id, catalog_id: item.catalog_id, scheduled_time: item.scheduled_time }
        : { item_id: '', program_id: id, after_break_id: actionButton.dataset.breakId, catalog_id: '', scheduled_time: '' });
      $('#mentionCatalogSelect').value = item?.catalog_id ? String(item.catalog_id) : '';
      $('#mentionCatalogDescription').textContent = state.catalogs.mentions.find(entry => entry.id === Number($('#mentionCatalogSelect').value))?.description || '';
      $('#mentionDialogTitle').textContent = item ? 'Editar mención' : 'Agregar mención';
      openDialog('mentionDialog');
      return;
    }
    if (action === 'add-break' || action === 'edit-break') {
      const item = action === 'edit-break' ? getBreak(id) : null;
      const form = $('#breakForm');
      form.reset();
      fillForm(form, item
        ? { item_id: item.id, program_id: '', name: item.name, scheduled_time: item.scheduled_time }
        : { item_id: '', program_id: id, name: 'Corte comercial', scheduled_time: '' });
      $('#breakDialogTitle').textContent = item ? 'Editar corte' : 'Agregar corte';
      openDialog('breakDialog');
      return;
    }
    if (action === 'add-spot' || action === 'edit-spot') {
      const item = action === 'edit-spot' ? getSpot(id) : null;
      const form = $('#spotForm');
      try { await loadCatalogs(); } catch (error) { return toast(error.message, 'error'); }
      form.reset();
      fillForm(form, item
        ? { item_id: item.id, break_id: '', catalog_id: item.catalog_id, color: item.color || 'default' }
        : { item_id: '', break_id: id, catalog_id: '', color: 'default' });
      const targetBox = $('#spotBreakTargetsField');
      const multiHint = $('#spotMultiHint');
      if (item) {
        targetBox.hidden = true;
        multiHint.hidden = true;
        setCatalogPickerValue('spot', item.catalog_id);
      } else {
        clearCatalogPicker('spot');
        const parentProgram = state.programs.find(program => (program.breaks || []).some(br => br.id === id));
        if (!parentProgram) return toast('No se encontró el programa del corte.', 'error');
        form.elements.break_id.value = String(id);
        targetBox.hidden = false;
        multiHint.hidden = false;
        $('#spotTargetProgramId').value = String(parentProgram.id);
        renderSpotBreakTargets(parentProgram.id, id);
      }
      $('#spotDialogTitle').textContent = item ? 'Editar spot' : 'Agregar spot';
      openDialog('spotDialog');
      return;
    }
    if (action === 'move-spot-up' || action === 'move-spot-down') {
      const breakId = Number(actionButton.dataset.breakId);
      const parent = getBreak(breakId);
      if (!parent) return;
      const ordered = [...(parent.spots || [])];
      const index = ordered.findIndex(spot => spot.id === id);
      const targetIndex = index + (action === 'move-spot-up' ? -1 : 1);
      if (index < 0 || targetIndex < 0 || targetIndex >= ordered.length) return;
      [ordered[index], ordered[targetIndex]] = [ordered[targetIndex], ordered[index]];
      try {
        await api(`/api/breaks/${breakId}/spots/order`, {
          method: 'POST', body: JSON.stringify({ spot_ids: ordered.map(spot => spot.id) }),
        });
        await loadDay(true);
        toast('Posición del spot actualizada.');
      } catch (error) { toast(error.message, 'error'); }
      return;
    }

    if (action.startsWith('delete-')) {
      const type = action.slice(7);
      if (type === 'mention') {
        if (!confirm('¿Eliminar esta mención?')) return;
        try { await api(`/api/mentions/${id}`, { method: 'DELETE' }); toast('Mención eliminada.'); await loadDay(true); }
        catch (error) { toast(error.message, 'error'); }
        return;
      }
      const label = type === 'program' ? 'programa y sus cortes/spots' : type === 'break' ? 'corte y sus spots' : 'spot';
      if (!confirm(`¿Eliminar este ${label}? Esta acción no se puede deshacer.`)) return;
      try {
        const endpoint = type === 'program' ? 'programs' : type === 'break' ? 'breaks' : 'spots';
        await api(`/api/${endpoint}/${id}`, { method: 'DELETE' });
        toast('Elemento eliminado.');
        await loadDay(true);
      } catch (error) { toast(error.message, 'error'); }
    }
  });
}

async function checkServer() {
  try {
    await api('/api/status');
    $('#serverStatus').textContent = 'Conectado · sincronizado';
  } catch {
    $('#serverStatus').textContent = 'Sin conexión';
  }
}

if (IS_ADMIN) initCatalogPickers();
loadDay();
if (IS_ADMIN) loadCatalogs().catch(error => toast(error.message, 'error'));
checkServer();
setInterval(() => loadDay(true), 5000);
setInterval(checkServer, 15000);
