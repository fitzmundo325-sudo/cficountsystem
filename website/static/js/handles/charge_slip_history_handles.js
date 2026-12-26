let summaryBox = document.getElementById('cs-summary-view-container');
let sheetBox = document.getElementById('cs-spreadsheet-view-container');
let summaryBody = document.getElementById('cs-history-tbody');
let sheetBody = document.getElementById('cs-spreadsheet-tbody');
let tableHead = document.getElementById('cs-history-thead');
let searchInput = document.getElementById('cs-history-search');
let allStoresCheck = document.getElementById('chk-show-all-stores');
let paginationBox = document.getElementById('cs-history-pagination');
let countLabel = document.getElementById('cs-history-count-label');
let emptyBox = document.getElementById('cs-history-empty');
let exportBtn = document.getElementById('export-spreadsheet-csv-btn');
let btnSummary = document.getElementById('btn-view-summary');
let btnSpreadsheet = document.getElementById('btn-view-spreadsheet');
let addRowBtn = document.getElementById('btn-add-sheet-row');

let PER_PAGE = 20;
let EDITABLE_COLS = ['branch', 'date', 'payee', 'ref', 'item_name', 'qty', 'price', 'disc_pct', 'remarks'];
let INLINE_TYPES = { date: 'date', qty: 'number', price: 'number', disc_pct: 'number' };

let records = [];
let lookups = { store_id: null, store_name: '', can_manage: false, product_prices: {}, stores: [] };
let hasLookups = false;
let showAllStores = false;
let searchTimer = null;
let isStale = false;

function cloneTemplate(id) {
  return document.getElementById(id).content.firstElementChild.cloneNode(true);
}

function cellOf(row, name) {
  return row.querySelector('[data-cell="' + name + '"]');
}

function colOf(row, name) {
  return row.querySelector('td[data-col="' + name + '"]');
}

function peso(value) {
  return '₱' + Number(value || 0).toFixed(2);
}

function pesoGrouped(value) {
  return '₱' + Number(value || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function rowAmounts(qty, price, discount) {
  let total = (parseFloat(qty) || 0) * (parseFloat(price) || 0);
  let less = total * ((parseFloat(discount) || 0) / 100);
  return { total: total, less: less, net: total - less };
}

function validatorText(record) {
  return record.status === 'Validated' ? (record.validated_by_name || '—') : '—';
}

function validatorTitle(record) {
  if (record.status !== 'Validated') {
    return 'Click to Validate';
  }
  let when = record.validated_at_str ? ' on ' + record.validated_at_str : '';
  return 'Validated by ' + validatorText(record) + when + '. Double-click to revert to Pending.';
}

function sheetValues(record, item) {
  return {
    slip_id: record.id,
    item_id: item ? item.id : '',
    store_id: record.store_id,
    store_name: record.store_name,
    date: record.date,
    month: record.month,
    payee: record.customer_name,
    ref: record.control_no,
    item_name: item ? item.item_name : '',
    qty: item ? item.quantity : 0,
    price: item ? item.unit_cost : 0,
    disc_pct: record.discount_percent,
    remarks: item ? item.remarks : '',
    status: record.status,
    validated_by: validatorText(record),
    title: validatorTitle(record)
  };
}

function paintValidateButton(row) {
  let values = row.rowValues;
  let actionCell = colOf(row, 'action');
  actionCell.innerHTML = '';
  if (!values.slip_id) {
    return;
  }
  let button = cloneTemplate('tmpl-cs-validate-btn');
  let state = values.status === 'Validated'
    ? 'bg-slate-200 hover:bg-slate-300 text-slate-500 border-slate-300'
    : 'bg-emerald-600 hover:bg-emerald-700 text-white border-emerald-600';
  state.split(' ').forEach(function addClass(name) {
    button.classList.add(name);
  });
  button.title = values.title;
  actionCell.appendChild(button);
}

function fillSheetRow(row, values) {
  let amounts = rowAmounts(values.qty, values.price, values.disc_pct);
  row.rowValues = values;
  row.dataset.slipId = values.slip_id;
  row.classList.remove('editing');
  row.querySelectorAll('td[data-col]').forEach(function resetCell(cell) {
    cell.classList.remove('!p-0');
  });

  colOf(row, 'branch').textContent = values.store_name;
  colOf(row, 'month').textContent = values.month;
  colOf(row, 'date').textContent = values.date;
  colOf(row, 'payee').textContent = values.payee || '—';
  colOf(row, 'ref').textContent = values.ref;
  colOf(row, 'item_name').textContent = values.item_name || 'No items listed';
  colOf(row, 'qty').textContent = values.qty;
  colOf(row, 'price').textContent = peso(values.price);
  colOf(row, 'item_total').textContent = peso(amounts.total);
  colOf(row, 'disc_pct').textContent = Number(values.disc_pct || 0).toFixed(1) + '%';
  colOf(row, 'disc_val').textContent = peso(amounts.less);
  colOf(row, 'total_sales').textContent = peso(amounts.net);
  colOf(row, 'remarks').textContent = values.remarks || '—';
  colOf(row, 'validated_by').textContent = values.validated_by;
  paintValidateButton(row);
}

function renderSheet() {
  sheetBody.innerHTML = '';
  records.forEach(function addSlipRows(record) {
    let items = record.items.length ? record.items : [null];
    items.forEach(function addSheetRow(item) {
      let row = cloneTemplate('tmpl-cs-sheet-row');
      fillSheetRow(row, sheetValues(record, item));
      sheetBody.appendChild(row);
    });
  });
}

function setLink(link, url, enabled, title) {
  if (enabled) {
    link.href = url;
    return;
  }
  link.removeAttribute('href');
  link.title = title;
  link.classList.add('bg-slate-100', 'text-slate-300', 'cursor-not-allowed');
  link.classList.remove('bg-white', 'text-slate-600', 'text-amber-600');
}

function renderSummary() {
  summaryBody.innerHTML = '';
  records.forEach(function addSummaryRow(record) {
    let row = cloneTemplate('tmpl-cs-summary-row');
    let type = cellOf(row, 'type');
    let status = cellOf(row, 'status');
    let typeClass = record.charge_type === 'Spoilage' ? ['bg-amber-100', 'text-amber-800'] : ['bg-cyan-100', 'text-cyan-800'];
    let statusClass = record.status === 'Pending'
      ? ['bg-amber-100', 'text-amber-800', 'border-amber-200']
      : ['bg-emerald-100', 'text-emerald-800', 'border-emerald-200'];

    cellOf(row, 'store').textContent = record.store_name;
    cellOf(row, 'store').classList.toggle('hidden', !showAllStores);
    cellOf(row, 'date').textContent = record.date_label;
    cellOf(row, 'control_no').textContent = record.control_no;
    cellOf(row, 'name').textContent = record.customer_name || '—';
    type.textContent = record.charge_type;
    typeClass.forEach(function addTypeClass(name) {
      type.classList.add(name);
    });
    cellOf(row, 'items').textContent = record.items.length;
    cellOf(row, 'subtotal').textContent = peso(record.grand_total);
    cellOf(row, 'discount').textContent = record.discount_percent.toFixed(1) + '%';
    cellOf(row, 'net').textContent = pesoGrouped(record.net_total);
    status.textContent = record.status;
    statusClass.forEach(function addStatusClass(name) {
      status.classList.add(name);
    });
    cellOf(row, 'validated_by').textContent = validatorText(record);

    let otherStore = 'Another store. Use the Spreadsheet view.';
    setLink(cellOf(row, 'view'), CS_HISTORY_ROUTES.form + '?view_id=' + record.id, record.own_store, otherStore);
    setLink(cellOf(row, 'edit'), CS_HISTORY_ROUTES.form + '?edit_id=' + record.id,
      record.own_store && record.can_edit, record.own_store ? 'Locked' : otherStore);
    summaryBody.appendChild(row);
  });
}

function addPageButton(holder, label, page, active, disabled) {
  let button = cloneTemplate('tmpl-cs-page-btn');
  let classes = active ? ['bg-cyan-600', 'text-white', 'border-cyan-600'] : ['bg-white', 'text-slate-700'];
  if (disabled) {
    classes = ['bg-white', 'text-slate-400', 'opacity-40', 'cursor-not-allowed'];
  }
  classes.forEach(function addClass(name) {
    button.classList.add(name);
  });
  button.textContent = label;
  button.dataset.page = page;
  button.disabled = disabled;
  holder.appendChild(button);
}

function renderPagination(current, totalPages) {
  paginationBox.innerHTML = '';
  if (totalPages <= 1) {
    return;
  }
  let label = document.createElement('span');
  label.className = 'text-xs text-slate-500';
  label.textContent = 'Page ' + current + ' of ' + totalPages;
  let holder = document.createElement('div');
  holder.className = 'flex items-center gap-1';

  addPageButton(holder, '‹', current - 1, false, current === 1);
  let gap = false;
  for (let page = 1; page <= totalPages; page++) {
    if (page === 1 || page === totalPages || Math.abs(page - current) <= 2) {
      addPageButton(holder, page, page, page === current, false);
      gap = false;
    } else if (!gap) {
      let dots = document.createElement('span');
      dots.className = 'px-1 text-slate-400 text-xs';
      dots.textContent = '…';
      holder.appendChild(dots);
      gap = true;
    }
  }
  addPageButton(holder, '›', current + 1, false, current === totalPages);

  paginationBox.appendChild(label);
  paginationBox.appendChild(holder);
}

function applyLookups(data) {
  lookups = data;
  hasLookups = true;
  document.getElementById('header-store-name').textContent = data.store_name;
  document.getElementById('history-store-name').textContent = data.store_name;

  let list = document.getElementById('cs-product-datalist');
  list.innerHTML = '';
  data.product_names.forEach(function addOption(name) {
    let option = document.createElement('option');
    option.value = name;
    list.appendChild(option);
  });

  if (data.can_manage) {
    ['all-stores-wrap', 'view-toggle'].forEach(function reveal(id) {
      let element = document.getElementById(id);
      element.classList.remove('hidden');
      element.classList.add('inline-flex');
    });
    switchView(localStorage.getItem('csi_view_mode') || 'summary');
  }
}

function onHistoryLoaded(response) {
  let data = JSON.parse(response.responseText);
  if (data.type !== 'success') {
    toast.error(data.message);
    return;
  }
  if (data.search !== searchInput.value.trim()) {
    return;
  }
  if (data.store_name !== undefined) {
    applyLookups(data);
  }

  isStale = false;
  records = data.records;
  qBuilder.page = data.current_page;
  renderSummary();
  renderSheet();
  renderPagination(data.current_page, data.total_pages);

  document.querySelectorAll('th.cs-store-col').forEach(function toggleStore(cell) {
    cell.classList.toggle('hidden', !showAllStores);
  });

  let start = (data.current_page - 1) * PER_PAGE;
  countLabel.textContent = data.total_results
    ? (start + 1) + '–' + (start + records.length) + ' of ' + data.total_results
    : 'No results';
  emptyBox.textContent = data.search
    ? 'No Charge Slips match your search.'
    : 'No Charge Slips submitted yet for ' + lookups.store_name + '.';
  emptyBox.classList.toggle('hidden', data.total_results > 0);
}

function onHistoryError() {
  toast.error('Unable to load Charge Slip history.');
}

function queryParams() {
  let params = [{ name: 'all_stores', value: showAllStores ? '1' : '0' }];
  if (!hasLookups) {
    params.push({ name: 'with_lookups', value: '1' });
  }
  return params;
}

function loadHistory() {
  qBuilder.server_address = CS_HISTORY_ROUTES.data;
  qBuilder.row_limit = PER_PAGE;
  qBuilder.search = searchInput.value.trim();
  qBuilder.sendQuery(onHistoryLoaded, undefined, queryParams(), onHistoryError);
}

function hasUnsavedRows() {
  if (sheetBody.querySelector('tr.editing')) {
    toast.warning('Save or cancel the open spreadsheet rows first.');
    return true;
  }
  return false;
}

function syncUrl(replace) {
  let url = new URL(window.location.href);
  let values = {
    q: searchInput.value.trim(),
    page: qBuilder.page > 1 ? qBuilder.page : '',
    all_stores: showAllStores ? '1' : ''
  };
  Object.keys(values).forEach(function setParam(key) {
    if (values[key]) {
      url.searchParams.set(key, values[key]);
    } else {
      url.searchParams.delete(key);
    }
  });
  window.history[replace ? 'replaceState' : 'pushState']({}, '', url);
}

function readUrl() {
  let params = new URLSearchParams(window.location.search);
  searchInput.value = params.get('q') || '';
  qBuilder.page = parseInt(params.get('page'), 10) || 1;
  showAllStores = params.get('all_stores') === '1';
  allStoresCheck.checked = showAllStores;
}

function handlePopState() {
  readUrl();
  loadHistory();
}

function runSearch() {
  if (hasUnsavedRows()) {
    return;
  }
  qBuilder.page = 1;
  syncUrl(true);
  loadHistory();
}

function handleSearchInput() {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(runSearch, 300);
}

function handleAllStores() {
  if (hasUnsavedRows()) {
    allStoresCheck.checked = showAllStores;
    return;
  }
  showAllStores = allStoresCheck.checked;
  qBuilder.page = 1;
  syncUrl(false);
  loadHistory();
}

function handlePageClick(event) {
  let button = event.target.closest('[data-page]');
  if (!button || button.disabled || hasUnsavedRows()) {
    return;
  }
  qBuilder.page = parseInt(button.dataset.page, 10);
  syncUrl(false);
  loadHistory();
  document.getElementById('cs-history-section').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function handleSort(event) {
  let header = event.target.closest('[data-sort]');
  if (!header || hasUnsavedRows()) {
    return;
  }
  let column = header.dataset.sort;
  qBuilder.sort = qBuilder.order_by === column && qBuilder.sort === 'asc' ? 'desc' : 'asc';
  qBuilder.order_by = column;
  qBuilder.page = 1;

  tableHead.querySelectorAll('[data-sort]').forEach(function markHeader(cell) {
    let label = cell.textContent.replace(/ [▲▼]$/, '');
    cell.textContent = cell === header ? label + (qBuilder.sort === 'asc' ? ' ▲' : ' ▼') : label;
  });
  loadHistory();
}

function switchView(mode) {
  let sheet = mode === 'spreadsheet' && lookups.can_manage;
  summaryBox.classList.toggle('hidden', sheet);
  sheetBox.classList.toggle('hidden', !sheet);
  exportBtn.classList.toggle('hidden', !sheet);

  let base = 'inline-flex items-center gap-1 px-3 py-1.5 text-xs font-bold rounded-md transition-all ';
  let active = 'bg-slate-900 text-white shadow-xs';
  let idle = 'text-slate-600 hover:text-slate-900';
  btnSummary.className = base + (sheet ? idle : active);
  btnSpreadsheet.className = base + (sheet ? active : idle);
  localStorage.setItem('csi_view_mode', sheet ? 'spreadsheet' : 'summary');
}

function showSummary() {
  switchView('summary');
  if (isStale && !sheetBody.querySelector('tr.editing')) {
    loadHistory();
  }
}

function showSpreadsheet() {
  switchView('spreadsheet');
}

function csvCell(value) {
  let text = String(value === null || value === undefined ? '' : value).replace(/\r?\n|\r/g, ' ');
  return /[",]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
}

function onExportLoaded(response) {
  let data = JSON.parse(response.responseText);
  if (data.type !== 'success') {
    toast.error(data.message);
    return;
  }

  let lines = [['BRANCH', 'MONTH', 'DATE', 'PAYEE', 'REF#', 'ITEM_DESCRIPTION', 'QTY', 'PRICE', 'TOTAL',
    '% DISC.', 'DISC', 'TOTAL', 'REMARKS', 'VALIDATED BY', 'ACTION']];
  data.records.forEach(function addSlipLines(record) {
    let items = record.items.length ? record.items : [null];
    items.forEach(function addLine(item) {
      let values = sheetValues(record, item);
      let amounts = rowAmounts(values.qty, values.price, values.disc_pct);
      lines.push([values.store_name, values.month, values.date, values.payee || '—', values.ref,
        values.item_name || 'No items listed', values.qty, peso(values.price), peso(amounts.total),
        values.disc_pct.toFixed(1) + '%', peso(amounts.less), peso(amounts.net),
        values.remarks || '—', values.validated_by, '']);
    });
  });

  let content = '\uFEFF' + lines.map(function joinLine(line) {
    return line.map(csvCell).join(',');
  }).join('\n');
  let link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([content], { type: 'text/csv;charset=utf-8' }));
  link.download = 'Charge_Slips_Spreadsheet_' + new Date().toISOString().slice(0, 10) + '.csv';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(link.href);
}

function handleExport() {
  qBuilder.sendQuery(onExportLoaded, undefined,
    [{ name: 'all_stores', value: showAllStores ? '1' : '0' }, { name: 'export', value: '1' }], onHistoryError);
}

function inlineValue(row, name) {
  let input = row.querySelector('input[name="' + name + '"]');
  return input ? input.value.trim() : '';
}

function recalculateRow(row) {
  let amounts = rowAmounts(inlineValue(row, 'qty'), inlineValue(row, 'price'), inlineValue(row, 'disc_pct'));
  colOf(row, 'item_total').textContent = peso(amounts.total);
  colOf(row, 'disc_val').textContent = peso(amounts.less);
  colOf(row, 'total_sales').textContent = peso(amounts.net);
}

function buildStoreSelect(storeId) {
  let select = cloneTemplate('tmpl-cs-inline-select');
  lookups.stores.forEach(function addStore(store) {
    let option = document.createElement('option');
    option.value = store.id;
    option.textContent = store.name;
    option.selected = String(store.id) === String(storeId);
    select.appendChild(option);
  });
  return select;
}

function buildInput(col, values) {
  let input = cloneTemplate('tmpl-cs-inline-input');
  input.type = INLINE_TYPES[col] || 'text';
  input.name = col;
  if (col === 'qty' || col === 'price' || col === 'disc_pct') {
    input.step = col === 'qty' ? '1' : (col === 'price' ? '0.01' : '0.1');
    input.min = '0';
    input.classList.add('text-right');
  }
  if (col === 'disc_pct') {
    input.max = '100';
  }
  if (col === 'item_name') {
    input.setAttribute('list', 'cs-product-datalist');
    input.placeholder = 'Search or select product...';
  }
  if (values.item_id !== 'new') {
    input.value = col === 'price' ? Number(values.price || 0).toFixed(2) : values[col];
  }
  return input;
}

function enableRowEdit(row, focusCol) {
  if (row.classList.contains('editing')) {
    return;
  }
  let values = row.rowValues;
  row.classList.add('editing');

  EDITABLE_COLS.forEach(function openCell(col) {
    let cell = colOf(row, col);
    cell.classList.add('!p-0');
    cell.innerHTML = '';
    cell.appendChild(col === 'branch' ? buildStoreSelect(values.store_id) : buildInput(col, values));
  });

  let actionCell = colOf(row, 'action');
  actionCell.innerHTML = '';
  actionCell.appendChild(cloneTemplate('tmpl-cs-edit-actions'));
  recalculateRow(row);

  let target = colOf(row, focusCol).querySelector('input, select');
  target.focus();
  if (target.type === 'text' || target.type === 'number') {
    target.select();
  }
}

function addBlankRow() {
  let row = cloneTemplate('tmpl-cs-sheet-row');
  fillSheetRow(row, {
    slip_id: '', item_id: 'new', store_id: lookups.store_id, store_name: lookups.store_name,
    date: '', month: '—', payee: '', ref: '', item_name: '', qty: 0, price: 0, disc_pct: 0,
    remarks: '', status: 'Pending', validated_by: '—', title: 'Click to Validate'
  });
  sheetBody.insertBefore(row, sheetBody.firstChild);
  emptyBox.classList.add('hidden');
  enableRowEdit(row, 'item_name');
}

function cancelRow(row) {
  if (row.rowValues.item_id === 'new') {
    row.remove();
    return;
  }
  fillSheetRow(row, row.rowValues);
}

function applySavedRow(row, data) {
  let old = row.rowValues;
  let shared = {
    slip_id: data.transfer_id || old.slip_id,
    store_id: data.store_id || old.store_id,
    store_name: data.store_name || old.store_name,
    date: data.transaction_date || old.date,
    month: data.month_str || '',
    payee: data.customer_name || '',
    ref: data.control_no || old.ref,
    disc_pct: parseFloat(data.discount_percent) || 0
  };
  fillSheetRow(row, Object.assign({}, old, shared, {
    item_id: data.item_id || old.item_id,
    item_name: data.item_name || '',
    qty: data.quantity,
    price: parseFloat(data.unit_cost) || 0,
    remarks: data.remarks || ''
  }));

  sheetBody.querySelectorAll('tr[data-slip-id="' + shared.slip_id + '"]').forEach(function updatePeer(peer) {
    if (peer !== row && !peer.classList.contains('editing')) {
      fillSheetRow(peer, Object.assign({}, peer.rowValues, shared));
    }
  });

  row.classList.add('bg-emerald-100/80');
  setTimeout(function clearFlash() {
    row.classList.remove('bg-emerald-100/80');
  }, 1200);
}

async function saveRow(row, button) {
  if (button.disabled) {
    return;
  }
  button.disabled = true;
  let payload = {
    transfer_id: String(row.rowValues.slip_id),
    item_id: String(row.rowValues.item_id),
    store_id: row.querySelector('select[name="store_id"]').value,
    transaction_date: inlineValue(row, 'date'),
    payee: inlineValue(row, 'payee'),
    ref_no: inlineValue(row, 'ref'),
    item_name: inlineValue(row, 'item_name'),
    quantity: inlineValue(row, 'qty'),
    unit_cost: inlineValue(row, 'price'),
    discount_percent: inlineValue(row, 'disc_pct'),
    remarks: inlineValue(row, 'remarks')
  };

  try {
    let response = await fetch(CS_HISTORY_ROUTES.inlineUpdate, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    let data = await response.json();
    if (data.success) {
      applySavedRow(row, data);
      toast.success('Row saved.');
      isStale = true;
      return;
    }
    toast.error(data.message || 'Failed to save changes.');
  } catch (error) {
    console.error(error);
    toast.error('An unexpected error occurred while saving.');
  }
  button.disabled = false;
}

async function toggleValidate(row, button) {
  let slipId = row.rowValues.slip_id;
  button.disabled = true;

  try {
    let response = await fetch(CS_HISTORY_ROUTES.validate + slipId, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' }
    });
    let data = await response.json();
    if (!data.success) {
      toast.error(data.message || 'Error updating status');
      button.disabled = false;
      return;
    }

    let record = records.find(function matchSlip(entry) {
      return String(entry.id) === String(slipId);
    });
    let changes = {
      status: data.status,
      validated_by_name: data.validated_by_name || '',
      validated_at_str: data.validated_at_str || ''
    };
    if (record) {
      Object.assign(record, changes);
    }
    sheetBody.querySelectorAll('tr[data-slip-id="' + slipId + '"]').forEach(function updateStatus(sheetRow) {
      Object.assign(sheetRow.rowValues, {
        status: changes.status,
        validated_by: validatorText(changes),
        title: validatorTitle(changes)
      });
      if (!sheetRow.classList.contains('editing')) {
        fillSheetRow(sheetRow, sheetRow.rowValues);
      }
    });
    renderSummary();
  } catch (error) {
    console.error(error);
    toast.error('Error updating status');
    button.disabled = false;
  }
}

function handleSheetClick(event) {
  let button = event.target.closest('[data-action]');
  if (!button) {
    return;
  }
  let row = button.closest('tr');
  if (button.dataset.action === 'save') {
    saveRow(row, button);
  } else if (button.dataset.action === 'cancel') {
    cancelRow(row);
  } else if (row.rowValues.status !== 'Validated') {
    toggleValidate(row, button);
  }
}

function handleSheetDoubleClick(event) {
  let row = event.target.closest('tr');
  let button = event.target.closest('[data-action="validate"]');
  if (button) {
    if (row.rowValues.status === 'Validated') {
      toggleValidate(row, button);
    }
    return;
  }
  let cell = event.target.closest('td[data-col]');
  if (cell && EDITABLE_COLS.indexOf(cell.dataset.col) !== -1) {
    enableRowEdit(row, cell.dataset.col);
  }
}

function handleSheetInput(event) {
  let row = event.target.closest('tr');
  if (event.target.name === 'item_name') {
    let name = event.target.value.trim();
    if (Object.prototype.hasOwnProperty.call(lookups.product_prices, name)) {
      row.querySelector('input[name="price"]').value = lookups.product_prices[name].toFixed(2);
    }
  }
  if (event.target.name === 'date') {
    let value = event.target.value;
    colOf(row, 'month').textContent = value
      ? new Date(value + 'T00:00:00').toLocaleString('en-US', { month: 'long' })
      : '—';
  }
  recalculateRow(row);
}

function handleSheetKeydown(event) {
  if (event.key !== 'Enter' || !event.target.classList.contains('cs-inline-inp')) {
    return;
  }
  event.preventDefault();
  let row = event.target.closest('tr');
  saveRow(row, row.querySelector('[data-action="save"]'));
}

searchInput.addEventListener('input', handleSearchInput);
allStoresCheck.addEventListener('change', handleAllStores);
paginationBox.addEventListener('click', handlePageClick);
tableHead.addEventListener('click', handleSort);
btnSummary.addEventListener('click', showSummary);
btnSpreadsheet.addEventListener('click', showSpreadsheet);
exportBtn.addEventListener('click', handleExport);
addRowBtn.addEventListener('click', addBlankRow);
sheetBody.addEventListener('click', handleSheetClick);
sheetBody.addEventListener('dblclick', handleSheetDoubleClick);
sheetBody.addEventListener('input', handleSheetInput);
sheetBody.addEventListener('keydown', handleSheetKeydown);
window.addEventListener('popstate', handlePopState);

readUrl();
loadHistory();
