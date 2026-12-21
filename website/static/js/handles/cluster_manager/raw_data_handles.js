// - State -
let tabTitles = {
  sales: 'Sales Data',
  aggregators: 'Aggregators',
  sbi: 'SBI',
  cost: 'Cost Monitoring',
  inventory: 'Inventory Monitoring'
};
let tabOrder = ['sales', 'aggregators', 'sbi', 'cost', 'inventory'];
let monthNamesFull = ['', 'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

let editModeStorageKey = 'cluster_manager_edit_mode';
let isEditModeEnabled = false;
let isInitialLoad = true;
let rawData = null;
let rawFilters = {
  month: RAW_DATA_INIT.month,
  year: RAW_DATA_INIT.year,
  storeId: RAW_DATA_INIT.storeId || ''
};
let editContext = null;
let posPayload = [];

let pencilIcon = '<svg class="edit-icon inline-block w-3.5 h-3.5 ml-1 text-indigo-500 opacity-0 transition-opacity cursor-pointer" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17 3a2.828 2.828 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5L17 3z"></path></svg>';

let tcFieldNames = [
  'pos_tc', 'ci_tc', 'gds_tc', 'grab_tc', 'foodpanda_tc', 'boothselling_tc',
  'bulk_order_tc', 'reseller_tc', 'tieup_tc', 'gow_tc', 'ambulant_tc'
];

let editableCellMap = {
  sales: {
    pos_gross: 'pos_gross_sales',
    ci: 'ci_regular_gross_sales',
    net_sales: 'pos_net_sales',
    tc: 'pos_tc'
  },
  aggregators: {
    gds_sales: 'gds_sales',
    gds_tc: 'gds_tc',
    grab_sales: 'grab_sales',
    grab_tc: 'grab_tc',
    foodpanda_sales: 'foodpanda_sales',
    foodpanda_tc: 'foodpanda_tc'
  },
  sbi: {
    booth_sales: 'boothselling_sales',
    booth_tc: 'boothselling_tc',
    bulk_sales: 'bulk_order_sales',
    bulk_tc: 'bulk_order_tc',
    reseller_sales: 'reseller_sales',
    reseller_tc: 'reseller_tc',
    tieup_sales: 'tieup_sales',
    tieup_tc: 'tieup_tc',
    gow_sales: 'gow_sales',
    gow_tc: 'gow_tc',
    ambulant_sales: 'ambulant_sales',
    ambulant_tc: 'ambulant_tc'
  },
  cost: {
    wastage_amount: 'spoilage_gc',
    senior: 'senior_pwd_discount',
    promo: 'promo_ldts_discount',
    bulk: 'bulk_orders_discount'
  },
  inventory: {}
};

let tabConfig = {
  sales: { bodyId: 'sales-body', templateId: 'tmpl-sales-row', fill: fillSalesRow },
  aggregators: { bodyId: 'aggregators-body', templateId: 'tmpl-aggregators-row', fill: fillAggregatorsRow },
  sbi: { bodyId: 'sbi-body', templateId: 'tmpl-sbi-row', fill: fillSbiRow },
  cost: { bodyId: 'cost-body', templateId: 'tmpl-cost-row', fill: fillCostRow },
  inventory: { bodyId: 'inventory-body', templateId: 'tmpl-inventory-row', fill: fillInventoryRow }
};

// - Formatting -
function toNumber(value) {
  let parsed = Number(value);
  return isNaN(parsed) ? 0 : parsed;
}

function groupNumber(value, decimals) {
  return toNumber(value).toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

function formatCell(value, format) {
  if (value === null || value === undefined || value === '') {
    return '-';
  }
  if (format === 'peso') return '\u20B1' + groupNumber(value, 2);
  if (format === 'plain2') return groupNumber(value, 2);
  if (format === 'p1') return toNumber(value).toFixed(1) + '%';
  if (format === 'p2') return toNumber(value).toFixed(2) + '%';
  if (format === 'int') return groupNumber(Math.round(toNumber(value)), 0);
  return String(value);
}

function getPath(source, path) {
  let current = source;
  let parts = path.split('.');
  for (let index = 0; index < parts.length; index += 1) {
    if (current === null || current === undefined) {
      return undefined;
    }
    current = current[parts[index]];
  }
  return current;
}

function setText(id, text) {
  let element = document.getElementById(id);
  if (element) {
    element.textContent = text;
  }
}

function setCell(row, name, text) {
  let cell = row.querySelector('[data-cell="' + name + '"]');
  if (cell) {
    cell.textContent = text;
  }
  return cell;
}

function setTone(cell, tone) {
  if (!cell) {
    return;
  }
  cell.classList.remove('text-slate-700', 'text-slate-500', 'text-emerald-600', 'text-red-600');
  if (tone === 'good') cell.classList.add('text-emerald-600');
  else if (tone === 'bad') cell.classList.add('text-red-600');
  else if (tone === 'muted') cell.classList.add('text-slate-500');
  else cell.classList.add('text-slate-700');
}

function setPercentCell(row, name, value, format) {
  let cell = setCell(row, name, formatCell(value, format));
  if (value === null || value === undefined) {
    setTone(cell, 'muted');
    return;
  }
  setTone(cell, toNumber(value) >= 0 ? 'good' : 'bad');
}

// - Loading -
function buildSkeleton() {
  let cardTemplate = document.getElementById('tmpl-skeleton-card');
  let rowTemplate = document.getElementById('tmpl-skeleton-row');
  let cards = document.getElementById('skeleton-cards');
  let rows = document.getElementById('skeleton-rows');
  for (let index = 0; index < 8; index += 1) {
    cards.appendChild(cardTemplate.content.firstElementChild.cloneNode(true));
  }
  for (let index = 0; index < 10; index += 1) {
    rows.appendChild(rowTemplate.content.firstElementChild.cloneNode(true));
  }
}

function showSkeleton(visible) {
  let skeleton = document.getElementById('raw-data-skeleton');
  let content = document.getElementById('raw-data-content');
  if (visible) {
    skeleton.classList.remove('hidden');
    content.classList.add('hidden');
  } else {
    skeleton.classList.add('hidden');
    content.classList.remove('hidden');
  }
}

function loadRawData() {
  if (isInitialLoad) {
    showSkeleton(true);
  }
  let params = new URLSearchParams({
    month: rawFilters.month,
    year: rawFilters.year,
    store_id: rawFilters.storeId || '',
    store_scope: localStorage.getItem('storeScope') || 'official'
  });
  fetch(RAW_DATA_ROUTES.data + '?' + params.toString(), { credentials: 'same-origin', cache: 'no-store' })
    .then(readJson)
    .then(handleRawDataResponse)
    .catch(handleRawDataError);
}

function readJson(response) {
  return response.json();
}

function handleRawDataResponse(data) {
  if (data.type !== 'success') {
    showSkeleton(false);
    toast.error(data.message || 'Failed to load raw data');
    return;
  }
  rawData = data;
  rawFilters.month = data.filters.month;
  rawFilters.year = data.filters.year;
  rawFilters.storeId = data.filters.store_id || '';
  renderFilters(data);
  renderOverview(data);
  renderTables(data);
  applySummaryBindings(data.summary, document);
  posPayload = data.pos_modal || [];
  initPosControls();
  showSkeleton(false);
  refreshFullscreenIfOpen();
  if (isInitialLoad) {
    isInitialLoad = false;
    restoreFullscreenState();
  }
}

function handleRawDataError(error) {
  console.error('Error:', error);
  showSkeleton(false);
  toast.error('An error occurred while loading raw data');
}

// - Filters and overview -
function renderFilters(data) {
  let storeSelect = document.getElementById('filter-store');
  let html = '<option value="">All Stores</option>';
  data.stores.forEach(function(store) {
    html += '<option value="' + store.id + '">' + escapeHtml(store.name) + '</option>';
  });
  storeSelect.innerHTML = html;
  storeSelect.value = rawFilters.storeId;
  document.getElementById('filter-month').value = rawFilters.month;
  document.getElementById('filter-year').value = rawFilters.year;
  setText('header-store-name', data.selected_store_name || 'All Stores');
}

function toneClass(value, redAt, amberAt) {
  if (value >= redAt) return 'text-red-600';
  if (value >= amberAt) return 'text-amber-600';
  return 'text-emerald-600';
}

function renderOverview(data) {
  let overview = data.summary.overview;
  setText('overview-store-name', data.selected_store_name || data.team_name || '-');
  setText('overview-month', monthNamesFull[parseInt(data.filters.month, 10)] || '-');

  let variance = document.getElementById('variance-value');
  variance.classList.remove('text-emerald-700', 'text-red-700');
  variance.classList.add(toNumber(overview.variance_amount) >= 0 ? 'text-emerald-700' : 'text-red-700');

  let targetVariance = document.getElementById('target-variance');
  targetVariance.classList.remove('text-emerald-600', 'text-red-600');
  if (toNumber(overview.total_target) > 0) {
    targetVariance.textContent = toNumber(overview.variance_percent).toFixed(1) + '%';
    targetVariance.classList.add(toNumber(overview.variance_percent) >= 0 ? 'text-emerald-600' : 'text-red-600');
  } else {
    targetVariance.textContent = '-';
  }

  let wastagePercent = document.getElementById('performance-mtd-wastage-percent');
  wastagePercent.classList.remove('text-red-600', 'text-amber-600', 'text-emerald-600');
  wastagePercent.classList.add(toneClass(toNumber(overview.wastage_percent), 3, 1.5));

  let discountPercent = document.getElementById('performance-mtd-discount-percent');
  discountPercent.classList.remove('text-red-600', 'text-amber-600', 'text-emerald-600');
  discountPercent.classList.add(toneClass(toNumber(overview.discount_percent), 5, 2));
}

function applySummaryBindings(summary, root) {
  root.querySelectorAll('[data-summary]').forEach(function(element) {
    element.textContent = formatCell(getPath(summary, element.dataset.summary), element.dataset.format);
  });
}

function onFilterSubmit(event) {
  event.preventDefault();
  rawFilters.storeId = document.getElementById('filter-store').value;
  rawFilters.month = document.getElementById('filter-month').value;
  rawFilters.year = document.getElementById('filter-year').value;
  let params = new URLSearchParams({ month: rawFilters.month, year: rawFilters.year });
  if (rawFilters.storeId) {
    params.set('store_id', rawFilters.storeId);
  }
  history.pushState({}, '', RAW_DATA_ROUTES.page + '?' + params.toString());
  loadRawData();
}

function onPopState() {
  let params = new URLSearchParams(window.location.search);
  let today = new Date();
  rawFilters.month = params.get('month') || String(today.getMonth() + 1).padStart(2, '0');
  rawFilters.year = params.get('year') || String(today.getFullYear());
  rawFilters.storeId = params.get('store_id') || '';
  loadRawData();
}

// - Rows -
function buildRowEntries(days) {
  let pending = [];
  let normal = [];
  days.forEach(function(day) {
    day.reports.forEach(function(report) {
      if (report.status === 'Pending') {
        pending.push({ day: day, report: report, kind: 'pending' });
      }
    });
  });
  days.forEach(function(day) {
    let settled = day.reports.filter(function(report) {
      return report.status === 'Approved' || report.status === 'Rejected';
    });
    if (settled.length) {
      settled.forEach(function(report) {
        normal.push({ day: day, report: report, kind: 'settled' });
      });
    } else if (day.show_empty_row && !day.reports.length) {
      normal.push({ day: day, report: null, kind: 'empty' });
    }
  });
  return pending.concat(normal);
}

function renderTables(data) {
  let entries = buildRowEntries(data.days);
  tabOrder.forEach(function(tab) {
    let config = tabConfig[tab];
    let body = document.getElementById(config.bodyId);
    let template = document.getElementById(config.templateId);
    body.innerHTML = '';
    entries.forEach(function(entry) {
      let row = template.content.firstElementChild.cloneNode(true);
      prepareRow(row, entry, data);
      config.fill(row, entry);
      markEditableCells(row, tab, entry);
      body.appendChild(row);
    });
  });
  let main = document.getElementById('main-content');
  bindApproveButtons(main);
  setupEditableCells(main);
}

function prepareRow(row, entry, data) {
  let label = row.querySelector('[data-cell="date-label"]');
  label.textContent = entry.day.label;
  row.classList.add('editable-row');
  if (entry.kind === 'pending') {
    row.dataset.reportId = entry.report.id;
    row.dataset.reportStatus = 'Pending';
    row.querySelector('[data-cell="date"]').classList.add('date-cell-pending');
    row.querySelector('[data-cell="approve-btn"]').classList.remove('hidden');
    return;
  }
  row.classList.add('report-row', 'hover:bg-slate-50');
  if (entry.kind === 'settled') {
    row.dataset.reportId = entry.report.id;
    row.dataset.reportStatus = entry.report.status;
    if (Number(entry.report.id) > 0 && entry.report.status === 'Approved') {
      let dateCell = row.querySelector('[data-cell="date"]');
      let wrap = dateCell ? (dateCell.querySelector('.flex.items-center.justify-between') || dateCell.firstElementChild) : null;
      if (wrap) {
        let revertBtn = document.createElement('button');
        revertBtn.type = 'button';
        revertBtn.className = 'unapprove-btn opacity-0 group-hover:opacity-100 transition-opacity ml-2 p-1 rounded-lg hover:bg-amber-100';
        revertBtn.title = 'Revert to Pending';
        revertBtn.innerHTML = '<svg class="w-4 h-4 text-amber-600" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/></svg>';
        wrap.appendChild(revertBtn);
      }
    }
    return;
  }
  row.dataset.dateKey = entry.day.date;
  if (entry.day.is_missing) {
    label.classList.add('text-red-700', 'font-semibold');
    row.querySelector('[data-cell="missing-flag"]').classList.remove('hidden');
  }
}

function markEditableCells(row, tab, entry) {
  let map = editableCellMap[tab] || {};
  Object.keys(map).forEach(function(cellName) {
    let cell = row.querySelector('[data-cell="' + cellName + '"]');
    if (!cell) {
      return;
    }
    cell.classList.add('editable-cell');
    cell.dataset.field = map[cellName];
    cell.setAttribute('title', 'Click to edit');
    if (entry.kind === 'pending') {
      cell.classList.add('border-2', 'border-yellow-400');
    }
  });
}

function fillSalesRow(row, entry) {
  let report = entry.report;
  let calc = report ? report.calc : null;
  let metrics = entry.day.metrics;
  setCell(row, 'pos_gross', formatCell(report ? report.pos_gross_sales : 0, 'peso'));
  setCell(row, 'ci', formatCell(report ? report.ci_regular_gross_sales : 0, 'peso'));
  setCell(row, 'total_gross', formatCell(calc ? calc.total_gross_sales : 0, 'peso'));
  setCell(row, 'target_net', formatCell(metrics.target_net, 'peso'));
  setCell(row, 'ly_net', formatCell(metrics.last_year_net, 'peso'));
  if (calc) {
    setPercentCell(row, 'vs_tgt', calc.vs_tgt, 'p1');
  } else {
    setTone(setCell(row, 'vs_tgt', '-'), 'muted');
  }
  setCell(row, 'net_sales', formatCell(calc ? calc.net_sales : 0, 'peso'));
  setCell(row, 'acc_net', formatCell(metrics.acc_net_sales, 'peso'));
  setCell(row, 'acc_target', formatCell(metrics.acc_target_net, 'peso'));
  setCell(row, 'acc_ly', formatCell(metrics.acc_ly_net, 'peso'));
  setPercentCell(row, 'mtd_vs_tgt', metrics.mtd_vs_tgt, 'p1');
  setPercentCell(row, 'mtd_vs_ly', metrics.mtd_vs_ly, 'p1');
  setCell(row, 'gbi_target', formatCell(metrics.gbi_target, 'peso'));
  setCell(row, 'gbi_acc', formatCell(metrics.acc_gbi, 'peso'));
  setCell(row, 'ar', calc ? formatCell(calc.ar, 'p1') : '-');
  if (calc) {
    setPercentCell(row, 'vs_ly', calc.vs_ly, 'p1');
  } else {
    setTone(setCell(row, 'vs_ly', '-'), 'muted');
  }
  setCell(row, 'tc', String(calc ? calc.tc_total : 0));
  setCell(row, 'ac', formatCell(calc ? calc.ac : 0, 'int'));
}

function fillAggregatorsRow(row, entry) {
  let report = entry.report || {};
  setCell(row, 'gds_sales', formatCell(report.gds_sales || 0, 'peso'));
  setCell(row, 'gds_tc', formatCell(report.gds_tc || 0, 'int'));
  setCell(row, 'grab_sales', formatCell(report.grab_sales || 0, 'peso'));
  setCell(row, 'grab_tc', formatCell(report.grab_tc || 0, 'int'));
  setCell(row, 'foodpanda_sales', formatCell(report.foodpanda_sales || 0, 'peso'));
  setCell(row, 'foodpanda_tc', formatCell(report.foodpanda_tc || 0, 'int'));
  setCell(row, 'maxim_sales', formatCell(report.maxim_sales || 0, 'peso'));
  setCell(row, 'maxim_tc', formatCell(report.maxim_tc || 0, 'int'));
  let totalSales = (report.gds_sales || 0) + (report.grab_sales || 0) + (report.foodpanda_sales || 0) + (report.maxim_sales || 0);
  let totalTc = (report.gds_tc || 0) + (report.grab_tc || 0) + (report.foodpanda_tc || 0) + (report.maxim_tc || 0);
  setCell(row, 'total_sales', formatCell(totalSales, 'peso'));
  setCell(row, 'total_tc', formatCell(totalTc, 'int'));
}

function fillSbiRow(row, entry) {
  let report = entry.report || {};
  let pairs = [
    ['booth', 'boothselling'], ['bulk', 'bulk_order'], ['reseller', 'reseller'],
    ['tieup', 'tieup'], ['gow', 'gow'], ['ambulant', 'ambulant'], ['other', 'other_sbi']
  ];
  let totalSales = 0;
  let totalTc = 0;
  pairs.forEach(function(pair) {
    let sales = report[pair[1] + '_sales'] || 0;
    let tc = report[pair[1] + '_tc'] || 0;
    setCell(row, pair[0] + '_sales', formatCell(sales, 'peso'));
    setCell(row, pair[0] + '_tc', formatCell(tc, 'int'));
    totalSales += sales;
    totalTc += tc;
  });
  setCell(row, 'total_sales', formatCell(totalSales, 'peso'));
  setCell(row, 'total_tc', formatCell(totalTc, 'int'));
}

function fillCostRow(row, entry) {
  let report = entry.report || {};
  let calc = entry.report ? entry.report.calc : {};
  setCell(row, 'wastage_amount', formatCell(calc.wastage_amount || 0, 'plain2'));
  setCell(row, 'wastage_percent', formatCell(calc.wastage_percent || 0, 'p2'));
  setCell(row, 'senior', formatCell(report.senior_pwd_discount || 0, 'plain2'));
  setCell(row, 'promo', formatCell(report.promo_ldts_discount || 0, 'plain2'));
  setCell(row, 'bulk', formatCell(report.bulk_orders_discount || 0, 'plain2'));
  setCell(row, 'total_discount', formatCell(calc.total_discount || 0, 'plain2'));
  setCell(row, 'discount_percent', formatCell(calc.discount_percent || 0, 'p2'));
}

function fillInventoryRow(row, entry) {
  let report = entry.report || {};
  setCell(row, 'qty_gc', formatCell(report.pos_qty_gc || 0, 'int'));
  setCell(row, 'qty_rolls', formatCell(report.pos_qty_rolls || 0, 'int'));
  setCell(row, 'qty_premium', formatCell(report.pos_qty_premium || 0, 'int'));
  setCell(row, 'qty_cheesy_ensay', formatCell(report.pos_qty_cheesy_ensay || 0, 'int'));
  setCell(row, 'qty_slices', formatCell(report.pos_qty_slices || 0, 'int'));
  setCell(row, 'qty_mamon', formatCell(report.pos_qty_mamon || 0, 'int'));
  setCell(row, 'end_gc', formatCell(report.ending_inv_gc || 0, 'int'));
  setCell(row, 'end_rolls', formatCell(report.ending_inv_rolls || 0, 'int'));
  setCell(row, 'end_premium', formatCell(report.ending_inv_premium || 0, 'int'));
}

function escapeHtml(value) {
  return String(value === null || value === undefined ? '' : value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// - Tabs and fullscreen -
function switchTab(tabName) {
  document.querySelectorAll('.tab-content').forEach(function(content) {
    content.classList.add('hidden');
  });
  document.querySelectorAll('.tab-button').forEach(function(button) {
    button.classList.remove('border-indigo-600', 'text-indigo-600');
    button.classList.add('border-transparent', 'text-slate-600');
  });
  document.getElementById('content-' + tabName).classList.remove('hidden');
  let activeTab = document.getElementById('tab-' + tabName);
  activeTab.classList.remove('border-transparent', 'text-slate-600');
  activeTab.classList.add('border-indigo-600', 'text-indigo-600');
  localStorage.setItem('lastActiveTab', tabName);
}

function getActiveTabId() {
  let activeTab = document.querySelector('.tab-button.border-indigo-600');
  return activeTab ? activeTab.id.replace('tab-', '') : 'sales';
}

function isFullscreenOpen() {
  return !document.getElementById('fullscreen-modal').classList.contains('hidden');
}

function navigateTab(direction) {
  let currentIndex = tabOrder.indexOf(getActiveTabId());
  let newIndex = direction === 'next'
    ? (currentIndex + 1) % tabOrder.length
    : (currentIndex - 1 + tabOrder.length) % tabOrder.length;
  let newTabId = tabOrder[newIndex];
  switchTab(newTabId);
  if (isFullscreenOpen()) {
    updateFullscreenContent(newTabId);
  }
}

function fullscreenSubtitle() {
  let storeLabel = (rawData && (rawData.selected_store_name || rawData.team_name)) || 'All Stores';
  let monthLabel = monthNamesFull[parseInt(rawFilters.month, 10)] || rawFilters.month;
  return storeLabel + ' - ' + monthLabel + ' ' + rawFilters.year;
}

function renderFullscreenTable(tabId) {
  let modalContent = document.getElementById('modal-content');
  let table = document.getElementById('content-' + tabId).querySelector('table');
  let clonedTable = table.cloneNode(true);
  clonedTable.querySelectorAll('.editable-cell').forEach(function(cell) {
    delete cell.dataset.editListenersBound;
  });
  document.getElementById('fullscreen-title').textContent = tabTitles[tabId];
  document.getElementById('fullscreen-subtitle').textContent = fullscreenSubtitle();
  modalContent.innerHTML = '';
  modalContent.appendChild(clonedTable);
  bindApproveButtons(modalContent);
  setupEditableCells(modalContent);
  modalContent.style.opacity = '1';
  modalContent.style.transform = 'translateY(0)';
}

function updateFullscreenContent(tabId) {
  let modalContent = document.getElementById('modal-content');
  if (isFullscreenOpen()) {
    localStorage.setItem('fullscreenTab', tabId);
  }
  modalContent.style.opacity = '0';
  modalContent.style.transform = 'translateY(-10px)';
  setTimeout(function() {
    renderFullscreenTable(tabId);
  }, 150);
}

function refreshFullscreenIfOpen() {
  if (isFullscreenOpen()) {
    renderFullscreenTable(getActiveTabId());
  }
}

function toggleFullscreen() {
  let modal = document.getElementById('fullscreen-modal');
  if (modal.classList.contains('hidden')) {
    let activeTabId = getActiveTabId();
    renderFullscreenTable(activeTabId);
    modal.classList.remove('hidden');
    document.body.style.overflow = 'hidden';
    localStorage.setItem('isFullscreen', 'true');
    localStorage.setItem('fullscreenTab', activeTabId);
  } else {
    modal.classList.add('hidden');
    document.body.style.overflow = '';
    localStorage.removeItem('isFullscreen');
    localStorage.removeItem('fullscreenTab');
  }
}

function restoreFullscreenState() {
  let fullscreenTab = localStorage.getItem('fullscreenTab');
  if (localStorage.getItem('isFullscreen') === 'true' && fullscreenTab && document.getElementById('tab-' + fullscreenTab)) {
    switchTab(fullscreenTab);
    toggleFullscreen();
  }
}

// - Edit mode -
function updateEditModeUI() {
  let toggleButton = document.getElementById('edit-mode-toggle');
  let toggleCircle = document.getElementById('edit-mode-toggle-circle');
  let toggleStatus = document.getElementById('edit-mode-toggle-label');
  toggleButton.setAttribute('aria-pressed', isEditModeEnabled ? 'true' : 'false');
  if (isEditModeEnabled) {
    toggleButton.classList.remove('bg-slate-300');
    toggleButton.classList.add('bg-indigo-600');
    toggleCircle.classList.remove('translate-x-1');
    toggleCircle.classList.add('translate-x-6');
    toggleStatus.textContent = 'ON';
    toggleStatus.classList.remove('text-slate-500');
    toggleStatus.classList.add('text-indigo-600');
  } else {
    toggleButton.classList.remove('bg-indigo-600');
    toggleButton.classList.add('bg-slate-300');
    toggleCircle.classList.remove('translate-x-6');
    toggleCircle.classList.add('translate-x-1');
    toggleStatus.textContent = 'OFF';
    toggleStatus.classList.remove('text-indigo-600');
    toggleStatus.classList.add('text-slate-500');
  }
}

function setEditModeState(enabled) {
  isEditModeEnabled = !!enabled;
  localStorage.setItem(editModeStorageKey, isEditModeEnabled ? 'true' : 'false');
  updateEditModeUI();
  if (!isEditModeEnabled) {
    document.querySelectorAll('.edit-icon').forEach(function(icon) {
      icon.classList.add('opacity-0');
    });
  }
}

function toggleEditModeState() {
  setEditModeState(!isEditModeEnabled);
}

function onCellEnter(event) {
  if (!isEditModeEnabled) {
    return;
  }
  let icon = event.currentTarget.querySelector('.edit-icon');
  if (icon) {
    icon.classList.remove('opacity-0');
  }
}

function onCellLeave(event) {
  let icon = event.currentTarget.querySelector('.edit-icon');
  if (icon) {
    icon.classList.add('opacity-0');
  }
}

function onCellClick(event) {
  if (!isEditModeEnabled) {
    return;
  }
  openEditModal(event.currentTarget);
}

function setupEditableCells(root) {
  root.querySelectorAll('.editable-cell').forEach(function(cell) {
    if (!cell.dataset.field) {
      return;
    }
    if (!cell.querySelector('.edit-icon')) {
      cell.insertAdjacentHTML('beforeend', pencilIcon);
    }
    cell.style.cursor = 'pointer';
    if (cell.dataset.editListenersBound === '1') {
      return;
    }
    cell.addEventListener('mouseenter', onCellEnter);
    cell.addEventListener('mouseleave', onCellLeave);
    cell.addEventListener('click', onCellClick);
    cell.dataset.editListenersBound = '1';
  });
}

// - Edit modal -
function formatFieldName(fieldName) {
  return fieldName
    .replace(/_/g, ' ')
    .replace(/(\w+)/g, function(word) {
      return word.charAt(0).toUpperCase() + word.slice(1);
    });
}

function formatEditValue(value, fieldName) {
  if (tcFieldNames.indexOf(fieldName) !== -1) {
    return Math.round(toNumber(value)).toLocaleString('en-US');
  }
  return '\u20B1' + groupNumber(value, 2);
}

function readCellNumber(cell) {
  if (!cell) {
    return 0;
  }
  return parseFloat(cell.textContent.replace('\u20B1', '').replace(/,/g, '').trim()) || 0;
}

function openEditModal(cell) {
  if (!isEditModeEnabled) {
    return;
  }
  let fieldName = cell.dataset.field;
  let reportRow = cell.closest('.editable-row');
  if (!reportRow) {
    return;
  }
  let reportId = reportRow.dataset.reportId || '';
  let reportDate = reportRow.dataset.dateKey || '';
  if (!reportId && !reportDate) {
    return;
  }

  let currentValue = String(readCellNumber(cell));
  let posGrossSales = 0;
  let ciGrossSales = 0;
  if (fieldName === 'pos_gross_sales' || fieldName === 'ci_regular_gross_sales') {
    posGrossSales = readCellNumber(reportRow.querySelector('[data-field="pos_gross_sales"]'));
    ciGrossSales = readCellNumber(reportRow.querySelector('[data-field="ci_regular_gross_sales"]'));
  }

  editContext = {
    reportId: reportId,
    reportDate: reportDate,
    fieldName: fieldName,
    currentValue: currentValue,
    posGrossSales: posGrossSales,
    ciGrossSales: ciGrossSales,
    affectsTotalGross: fieldName === 'pos_gross_sales' || fieldName === 'ci_regular_gross_sales'
  };
  showEditModal();
}

function previewMoney(value) {
  return '\u20B1' + groupNumber(value, 2);
}

function showEditModal() {
  let existingModal = document.getElementById('edit-value-modal');
  if (existingModal) {
    existingModal.remove();
  }
  let context = editContext;
  let isTcField = tcFieldNames.indexOf(context.fieldName) !== -1;
  let previewHtml = '';
  if (context.affectsTotalGross) {
    previewHtml = '<div id="calculation-preview" class="mt-4 p-4 bg-indigo-50 border border-indigo-200 rounded-xl">'
      + '<div class="flex items-center justify-between mb-2"><span class="text-xs font-medium text-indigo-700 uppercase">Total Gross Sales Preview</span>'
      + '<span id="preview-total" class="text-sm font-bold text-indigo-900">' + previewMoney(context.posGrossSales + context.ciGrossSales) + '</span></div>'
      + '<div class="text-xs text-indigo-600 space-y-1">'
      + '<div class="flex justify-between"><span>Gross Sales:</span><span id="preview-pos">' + previewMoney(context.posGrossSales) + '</span></div>'
      + '<div class="flex justify-between"><span>C.I:</span><span id="preview-ci">' + previewMoney(context.ciGrossSales) + '</span></div>'
      + '</div></div>';
  }

  let modalHtml = '<div id="edit-value-modal" class="fixed inset-0 z-[200] flex items-center justify-center">'
    + '<div id="edit-modal-backdrop" class="absolute inset-0 bg-black/40 backdrop-blur-sm"></div>'
    + '<div id="edit-modal-card" class="relative bg-white rounded-2xl shadow-2xl max-w-md w-full mx-4 overflow-hidden">'
    + '<div class="px-6 py-4 border-b border-slate-200"><h3 class="text-lg font-bold text-slate-900 flex items-center gap-2">'
    + '<svg class="w-5 h-5 text-indigo-600" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"></path><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"></path></svg>'
    + 'Edit ' + escapeHtml(formatFieldName(context.fieldName)) + '</h3></div>'
    + '<div class="px-6 py-5"><label class="block text-sm font-medium text-slate-700 mb-2">Current Value</label>'
    + '<input type="number" id="edit-input-field" step="' + (isTcField ? '1' : '0.01') + '" class="w-full px-4 py-3 text-lg font-semibold text-slate-900 bg-slate-50 border-2 border-slate-300 rounded-xl focus:border-indigo-500 focus:bg-white focus:outline-none transition-all" value="' + escapeHtml(context.currentValue) + '">'
    + '<p class="mt-2 text-xs text-slate-500">Press Enter to save or Esc to cancel</p>' + previewHtml + '</div>'
    + '<div class="px-6 py-4 bg-slate-50 border-t border-slate-200 flex items-center justify-end gap-3">'
    + '<button id="cancel-edit-modal-btn" type="button" class="px-5 py-2.5 text-sm font-medium text-slate-700 bg-white border border-slate-300 rounded-xl hover:bg-slate-50 transition-colors">Cancel</button>'
    + '<button id="save-edit-modal-btn" type="button" class="px-5 py-2.5 text-sm font-medium text-white bg-indigo-600 rounded-xl hover:bg-indigo-700 transition-colors shadow-lg shadow-indigo-600/20">Save Changes</button>'
    + '</div></div></div>';

  document.body.insertAdjacentHTML('beforeend', modalHtml);

  let card = document.getElementById('edit-modal-card');
  let inputField = document.getElementById('edit-input-field');
  card.style.transform = 'scale(0.95)';
  card.style.opacity = '0';
  card.style.transition = 'all 0.2s ease-out';
  setTimeout(function() {
    card.style.transform = 'scale(1)';
    card.style.opacity = '1';
    inputField.focus();
    inputField.select();
  }, 10);

  document.getElementById('save-edit-modal-btn').addEventListener('click', onEditSaveClick);
  document.getElementById('cancel-edit-modal-btn').addEventListener('click', onEditCancelClick);
  document.getElementById('edit-modal-backdrop').addEventListener('click', onEditCancelClick);
  inputField.addEventListener('keydown', onEditInputKeydown);
  if (context.affectsTotalGross) {
    inputField.addEventListener('input', onEditInputChange);
  }
}

function onEditInputChange(event) {
  let newValue = parseFloat(event.currentTarget.value) || 0;
  let newPos = editContext.posGrossSales;
  let newCi = editContext.ciGrossSales;
  if (editContext.fieldName === 'pos_gross_sales') {
    newPos = newValue;
  } else {
    newCi = newValue;
  }
  setText('preview-total', previewMoney(newPos + newCi));
  setText('preview-pos', previewMoney(newPos));
  setText('preview-ci', previewMoney(newCi));
}

function onEditSaveClick() {
  saveEditModal();
}

function onEditCancelClick() {
  closeEditModal();
}

function onEditInputKeydown(event) {
  if (event.key === 'Enter') {
    event.preventDefault();
    saveEditModal();
  } else if (event.key === 'Escape') {
    closeEditModal();
  }
}

function closeEditModal() {
  let modal = document.getElementById('edit-value-modal');
  if (!modal) {
    return;
  }
  let card = document.getElementById('edit-modal-card');
  card.style.transform = 'scale(0.95)';
  card.style.opacity = '0';
  setTimeout(function() {
    modal.remove();
  }, 200);
}

function saveEditModal() {
  let modal = document.getElementById('edit-value-modal');
  let context = editContext;
  let newValue = document.getElementById('edit-input-field').value;
  modal.remove();
  if (newValue === context.currentValue) {
    return;
  }
  let fieldLabel = formatFieldName(context.fieldName);
  confirmAction({
    title: 'Confirm Changes',
    message: 'Change ' + fieldLabel + ' from ' + formatEditValue(context.currentValue, context.fieldName) + ' to ' + formatEditValue(newValue, context.fieldName) + '?',
    confirmText: 'Save Changes',
    cancelText: 'Cancel',
    onConfirm: function() {
      saveEdit(context.reportId, context.fieldName, newValue, context.reportDate);
    }
  });
}

function confirmAction(options) {
  if (typeof showConfirmationModal === 'function') {
    showConfirmationModal(options);
    return;
  }
  if (window.confirm(options.message)) {
    options.onConfirm();
  }
}

function saveEdit(reportId, fieldName, newValue, reportDate) {
  let payload = {
    report_id: reportId || null,
    field_name: fieldName,
    value: newValue,
    store_scope: localStorage.getItem('storeScope') || 'official'
  };
  if (!reportId && reportDate) {
    payload.report_date = reportDate;
  }
  if (rawFilters.storeId) {
    payload.store_id = parseInt(rawFilters.storeId, 10);
  }
  if (rawData && rawData.cluster_id) {
    payload.cluster_id = rawData.cluster_id;
  }
  fetch(RAW_DATA_ROUTES.update, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  })
    .then(readJson)
    .then(handleSaveResponse)
    .catch(handleSaveError);
}

function handleSaveResponse(data) {
  if (data.type === 'success') {
    toast.success('Value updated successfully');
    loadRawData();
  } else {
    toast.error(data.message || 'Failed to update value');
  }
}

function handleSaveError(error) {
  console.error('Error:', error);
  toast.error('An error occurred while saving');
}

// - Approve & Revert -
function bindApproveButtons(root) {
  root.querySelectorAll('.approve-btn').forEach(function(button) {
    button.addEventListener('click', onApproveClick);
  });
  root.querySelectorAll('.unapprove-btn').forEach(function(button) {
    button.addEventListener('click', onUnapproveClick);
  });
}

function onUnapproveClick(event) {
  event.stopPropagation();
  let row = event.currentTarget.closest('tr');
  let reportId = row ? row.dataset.reportId : '';
  if (!reportId || Number(reportId) <= 0) {
    return;
  }
  confirmAction({
    title: 'Revert to Pending',
    message: 'Are you sure you want to revert this Approved report back to Pending?',
    confirmText: 'Revert to Pending',
    cancelText: 'Cancel',
    onConfirm: function() {
      unapproveReport(reportId);
    }
  });
}

function unapproveReport(reportId) {
  fetch(RAW_DATA_ROUTES.unapprove || '/apis/cluster_manager_report_unapprove', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ report_id: reportId })
  })
    .then(readJson)
    .then(function(data) {
      if (data && data.type === 'success') {
        toast.success('Report reverted to pending');
        loadRawData();
      } else {
        toast.error((data && data.message) || 'Failed to revert report');
      }
    })
    .catch(function(error) {
      console.error('Error:', error);
      toast.error('An error occurred while reverting');
    });
}

function onApproveClick(event) {
  event.stopPropagation();
  let row = event.currentTarget.closest('tr');
  let reportId = row ? row.dataset.reportId : '';
  if (!reportId) {
    return;
  }
  confirmAction({
    title: 'Approve Report',
    message: 'Are you sure you want to approve this report? This will change the status from Pending to Approved.',
    confirmText: 'Approve',
    cancelText: 'Cancel',
    onConfirm: function() {
      approveReport(reportId);
    }
  });
}

function approveReport(reportId) {
  fetch(RAW_DATA_ROUTES.approve, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ report_id: reportId })
  })
    .then(readJson)
    .then(handleApproveResponse)
    .catch(handleApproveError);
}

function handleApproveResponse(data) {
  if (data.type === 'success') {
    toast.success('Report approved successfully');
    loadRawData();
  } else {
    toast.error(data.message || 'Failed to approve report');
  }
}

function handleApproveError(error) {
  console.error('Error:', error);
  toast.error('An error occurred while approving');
}

// - POS Sold modal -
function pad2(value) {
  return String(value).padStart(2, '0');
}

function daysInMonth(year, month) {
  return new Date(year, month, 0).getDate();
}

function openPosModal() {
  document.getElementById('pos-sold-modal').classList.remove('hidden');
  document.body.classList.add('overflow-hidden');
}

function closePosModal() {
  document.getElementById('pos-sold-modal').classList.add('hidden');
  document.body.classList.remove('overflow-hidden');
}

function setDayOptions(year, month, selectedDay) {
  let totalDays = daysInMonth(year, month);
  let safeDay = Math.min(selectedDay, totalDays);
  let html = '';
  for (let day = 1; day <= totalDays; day += 1) {
    html += '<option value="' + day + '"' + (day === safeDay ? ' selected' : '') + '>' + day + '</option>';
  }
  document.getElementById('pos-filter-day').innerHTML = html;
}

function showPosState(state, message) {
  document.getElementById('pos-sold-empty').classList.toggle('hidden', state !== 'empty');
  let noRows = document.getElementById('pos-sold-no-rows');
  noRows.classList.toggle('hidden', state !== 'no-rows');
  if (state === 'no-rows') {
    noRows.textContent = message;
  }
  document.getElementById('pos-sold-table-wrap').classList.toggle('hidden', state !== 'table');
}

function renderPosResults(isoDate) {
  let caption = document.getElementById('pos-sold-caption');
  let matched = posPayload.filter(function(item) {
    return item.date === isoDate;
  });
  if (!matched.length) {
    caption.textContent = 'No submitted POS sold data found for selected date';
    showPosState('empty');
    return;
  }

  let dateLabel = matched[0].label || isoDate;
  let storeCount = new Set(matched.map(function(item) { return item.store_id; })).size;
  caption.textContent = storeCount > 1 ? 'Showing ' + dateLabel + ' across ' + storeCount + ' stores' : 'Showing ' + dateLabel;

  let body = document.getElementById('pos-sold-body');
  let template = document.getElementById('tmpl-pos-row');
  body.innerHTML = '';
  let rowCount = 0;
  matched.forEach(function(report) {
    (report.items || []).forEach(function(item) {
      let row = template.content.firstElementChild.cloneNode(true);
      setCell(row, 'store', report.store_name);
      setCell(row, 'product', item.product_name);
      setCell(row, 'quantity', groupNumber(item.quantity || 0, 0));
      body.appendChild(row);
      rowCount += 1;
    });
  });

  if (!rowCount) {
    showPosState('no-rows', 'No POS sold rows found for ' + dateLabel + '.');
    return;
  }
  showPosState('table');
}

function applyPosFilter() {
  let year = parseInt(document.getElementById('pos-filter-year').value, 10);
  let month = parseInt(document.getElementById('pos-filter-month').value, 10);
  let day = parseInt(document.getElementById('pos-filter-day').value, 10);
  renderPosResults(year + '-' + pad2(month) + '-' + pad2(day));
}

function getLatestPosDate() {
  if (!posPayload.length || !posPayload[0].date) {
    return null;
  }
  let parts = posPayload[0].date.split('-');
  if (parts.length !== 3) {
    return null;
  }
  return { year: parseInt(parts[0], 10), month: parseInt(parts[1], 10), day: parseInt(parts[2], 10) };
}

function selectPosDate(base) {
  document.getElementById('pos-filter-year').value = String(base.year);
  document.getElementById('pos-filter-month').value = String(base.month);
  setDayOptions(base.year, base.month, base.day);
  applyPosFilter();
}

function initPosControls() {
  let today = rawData.today;
  let years = Array.from(new Set(posPayload
    .map(function(item) { return Number((item.date || '').slice(0, 4)); })
    .filter(function(value) { return isFinite(value) && value > 0; })))
    .sort(function(a, b) { return a - b; });
  if (!years.length) {
    for (let year = today.year - 2; year <= today.year + 2; year += 1) {
      years.push(year);
    }
  } else if (years.indexOf(today.year) === -1) {
    years.push(today.year);
    years.sort(function(a, b) { return a - b; });
  }
  document.getElementById('pos-filter-year').innerHTML = years.map(function(year) {
    return '<option value="' + year + '">' + year + '</option>';
  }).join('');
  selectPosDate(getLatestPosDate() || { year: today.year, month: today.month, day: today.day });
}

function onPosDatePartChange() {
  setDayOptions(
    parseInt(document.getElementById('pos-filter-year').value, 10),
    parseInt(document.getElementById('pos-filter-month').value, 10),
    parseInt(document.getElementById('pos-filter-day').value, 10)
  );
  applyPosFilter();
}

function onPosLatestClick() {
  let latest = getLatestPosDate();
  if (!latest) {
    applyPosFilter();
    return;
  }
  selectPosDate(latest);
}

// - Export -
function exportRawData() {
  if (!RAW_DATA_ROUTES.export) {
    toast.warning('Export is not available yet');
    return;
  }
  let params = new URLSearchParams({
    month: rawFilters.month,
    year: rawFilters.year,
    store_id: rawFilters.storeId || '',
    store_scope: localStorage.getItem('storeScope') || 'official'
  });
  window.location.href = RAW_DATA_ROUTES.export + '?' + params.toString();
}

// - Init -
function initRawData() {
  buildSkeleton();
  let lastActiveTab = localStorage.getItem('lastActiveTab');
  if (lastActiveTab && document.getElementById('tab-' + lastActiveTab)) {
    switchTab(lastActiveTab);
  }
  setEditModeState(localStorage.getItem(editModeStorageKey) === 'true');
  loadRawData();
}

document.getElementById('raw-data-filter-form').addEventListener('submit', onFilterSubmit);
document.getElementById('edit-mode-toggle').addEventListener('click', toggleEditModeState);
document.getElementById('export-excel-btn').addEventListener('click', exportRawData);
document.getElementById('open-pos-sold-modal-btn').addEventListener('click', openPosModal);
document.getElementById('pos-sold-overlay').addEventListener('click', closePosModal);
document.getElementById('pos-sold-close').addEventListener('click', closePosModal);
document.getElementById('pos-filter-year').addEventListener('change', onPosDatePartChange);
document.getElementById('pos-filter-month').addEventListener('change', onPosDatePartChange);
document.getElementById('pos-filter-day').addEventListener('change', applyPosFilter);
document.getElementById('pos-filter-apply').addEventListener('click', applyPosFilter);
document.getElementById('pos-filter-latest').addEventListener('click', onPosLatestClick);
window.addEventListener('popstate', onPopState);

initRawData();

if (typeof monitorChangesHere === 'function') {
  monitorChangesHere('hasStoreScopeChanges', loadRawData, 1000);
}
