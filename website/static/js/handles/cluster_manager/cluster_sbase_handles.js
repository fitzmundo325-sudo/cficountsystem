let TABS = ['sales', 'aggregators', 'sbi', 'cost', 'inventory'];
let TAB_TITLES = {
  sales: 'Sales Data',
  aggregators: 'Aggregators',
  sbi: 'SBI',
  cost: 'Cost Monitoring',
  inventory: 'Inventory Monitoring'
};
let MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
let AGG_KEYS = ['gds', 'grab', 'foodpanda'];
let SBI_KEYS = ['boothselling', 'bulk_order', 'reseller', 'tieup', 'ambulant'];
let QTY_KEYS = ['pos_qty_gc', 'pos_qty_rolls', 'pos_qty_premium', 'pos_qty_cheesy_ensay', 'pos_qty_slices', 'pos_qty_mamon'];
let INV_KEYS = ['ending_inv_gc', 'ending_inv_rolls', 'ending_inv_premium'];

let sbaseData = null;
let reportsById = {};
let activeTab = localStorage.getItem('lastActiveTab') || 'sales';
let editMode = localStorage.getItem('cluster_manager_edit_mode') === 'true';
let pendingEdit = null;
let requestCounter = 0;

if (typeof firstLoad === 'undefined') {
  window.firstLoad = true;
}

// - Formatting -
function num(value) {
  return Number(value) || 0;
}

function fixed(value, digits) {
  return num(value).toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function peso(value) {
  return '₱' + fixed(value, 2);
}

function formatValue(value, format) {
  if (format === 'peso') return peso(value);
  if (format === 'p1') return num(value).toFixed(1) + '%';
  if (format === 'p2') return num(value).toFixed(2) + '%';
  if (format === 'plain2') return fixed(value, 2);
  return fixed(value, 0);
}

function pad(value) {
  return String(value).padStart(2, '0');
}

// - Loading -
function getParams() {
  let url = new URLSearchParams(window.location.search);
  let now = new Date();
  return {
    cluster_id: url.get('cluster_id') || '',
    store_id: url.get('store_id') || '',
    month: url.get('month') || pad(now.getMonth() + 1),
    year: url.get('year') || String(now.getFullYear()),
    store_scope: url.get('store_scope') || localStorage.getItem('storeScope') || 'official'
  };
}

function setState(state, message) {
  document.getElementById('sbase-skeleton').classList.toggle('hidden', state !== 'loading');
  document.getElementById('sbase-content').classList.toggle('hidden', state !== 'ready');
  let errorBox = document.getElementById('sbase-error');
  errorBox.classList.toggle('hidden', state !== 'error');
  errorBox.textContent = message || '';
}

function loadData(silent) {
  let params = getParams();
  let requestId = ++requestCounter;

  document.getElementById('filter-cluster-id').value = params.cluster_id;
  document.getElementById('filter-store-scope').value = params.store_scope;
  document.getElementById('filter-month').value = params.month;
  document.getElementById('filter-year').value = params.year;
  if (!silent) setState('loading');

  fetch(SBASE_CONFIG.dataUrl + '?' + new URLSearchParams(params).toString(), { credentials: 'same-origin' })
    .then(function handleResponse(response) {
      return response.json();
    })
    .then(function handleData(data) {
      if (requestId !== requestCounter) return;
      if (data.type !== 'success') {
        setState('error', data.message || 'Failed to load CL Sbase data.');
        toast.error(data.message || 'Failed to load CL Sbase data.');
        return;
      }
      sbaseData = data;
      renderAll();
      setState('ready');
      restoreFullscreen();
    })
    .catch(function handleError(error) {
      if (requestId !== requestCounter) return;
      console.error(error);
      setState('error', 'Failed to load CL Sbase data.');
      toast.error('Failed to load CL Sbase data.');
    });
}

function loadFilters() {
  let params = getParams();
  let scope = localStorage.getItem('storeScope') || 'official';
  if (scope !== params.store_scope) {
    params.store_scope = scope;
    params.store_id = '';
    history.replaceState(null, '', window.location.pathname + '?' + new URLSearchParams(params).toString());
  }
  loadData();
}

// - Rendering -
function selectedStoreName() {
  let match = sbaseData.stores.find(function findStore(store) {
    return String(store.id) === String(sbaseData.store_filter);
  });
  return match ? match.name : '';
}

function renderAll() {
  reportsById = {};
  renderStoreOptions();
  renderOverview();
  renderSummaryCells();
  TABS.forEach(renderTable);
  applyEditMode();
  switchTab(activeTab);
}

function renderStoreOptions() {
  let select = document.getElementById('filter-store');
  select.length = 1;
  sbaseData.stores.forEach(function addOption(store) {
    select.add(new Option(store.name, store.id));
  });
  select.value = sbaseData.store_filter || '';
}

function setColor(element, classes, active) {
  classes.forEach(function removeClass(name) {
    element.classList.remove(name);
  });
  if (active) element.classList.add(active);
}

function renderSummaryCells() {
  document.querySelectorAll('#sbase-content [data-summary]').forEach(function fillCell(cell) {
    let path = cell.dataset.summary.split('.');
    let section = sbaseData.summary[path[0]] || {};
    cell.textContent = formatValue(section[path[1]], cell.dataset.format);
  });
}

function renderOverview() {
  let overview = sbaseData.summary.overview;
  let colors = ['text-emerald-600', 'text-red-600', 'text-amber-600'];

  document.getElementById('cluster-name').textContent = sbaseData.cluster.name;
  document.title = 'CL Sbase - ' + sbaseData.cluster.name;
  document.getElementById('store-name-value').textContent = sbaseData.store_filter ? selectedStoreName() : sbaseData.team_name;
  document.getElementById('month-value').textContent = MONTHS[Number(sbaseData.current_month) - 1];

  let targetVariance = document.getElementById('target-variance');
  let hasTarget = num(overview.total_target) > 0;
  targetVariance.textContent = hasTarget ? formatValue(overview.variance_percent, 'p1') : '-';
  setColor(targetVariance, colors, hasTarget ? (num(overview.variance_percent) >= 0 ? colors[0] : colors[1]) : '');

  setColor(document.getElementById('variance-value'), ['text-emerald-700', 'text-red-700'],
    num(overview.variance_amount) >= 0 ? 'text-emerald-700' : 'text-red-700');

  let wastage = num(overview.wastage_percent);
  setColor(document.getElementById('performance-mtd-wastage-percent'), colors,
    wastage >= 3 ? 'text-red-600' : (wastage >= 1.5 ? 'text-amber-600' : 'text-emerald-600'));

  let discount = num(overview.discount_percent);
  setColor(document.getElementById('performance-mtd-discount-percent'), colors,
    discount >= 5 ? 'text-red-600' : (discount >= 2 ? 'text-amber-600' : 'text-emerald-600'));
}

function setCell(row, key, text) {
  let cell = row.querySelector('[data-cell="' + key + '"]');
  if (cell) cell.textContent = text;
  return cell;
}

function setTrendCell(row, key, value) {
  let empty = value === null || value === undefined;
  let cell = setCell(row, key, empty ? '-' : formatValue(value, 'p1'));
  if (!cell) return;
  cell.classList.add(empty ? 'text-slate-500' : (num(value) >= 0 ? 'text-emerald-600' : 'text-red-600'));
}

function sumOf(report, keys, suffix) {
  return keys.reduce(function addValue(total, key) {
    return total + num(report[key + suffix]);
  }, 0);
}

function fillDayCells(row, dateKey) {
  let target = sbaseData.daily_targets[dateKey] || {};
  let accTarget = sbaseData.acc_daily_targets[dateKey] || {};
  let accSales = sbaseData.acc_daily_sales[dateKey] || {};
  let mtd = sbaseData.mtd_metrics_by_day[dateKey] || {};

  setCell(row, 'target_net', peso(target.target_net));
  setCell(row, 'last_year_net', peso(target.last_year_net));
  setCell(row, 'acc_net_sales', peso(accSales.net_sales));
  setCell(row, 'acc_target_net', peso(accTarget.target_net));
  setCell(row, 'acc_ly_net', peso(accTarget.last_year_net));
  setTrendCell(row, 'mtd_vs_tgt', mtd.mtd_vs_tgt);
  setTrendCell(row, 'mtd_vs_ly', mtd.mtd_vs_ly);
  setCell(row, 'gbi_target', peso(target.gbi_target));
  setCell(row, 'acc_gbi', peso(accTarget.gbi_target));
}

let ROW_FILLERS = {
  sales: function fillSales(row, report) {
    let calc = report ? report.calc : {};
    let data = report || {};
    setCell(row, 'pos_gross_sales', peso(data.pos_gross_sales));
    setCell(row, 'ci_regular_gross_sales', peso(data.ci_regular_gross_sales));
    setCell(row, 'total_gross_sales', peso(calc.total_gross_sales));
    setCell(row, 'net_sales', peso(calc.net_sales));
    setCell(row, 'ar', report ? formatValue(calc.ar, 'p1') : '-');
    setTrendCell(row, 'vs_tgt', report ? calc.vs_tgt : null);
    setTrendCell(row, 'vs_ly', report ? calc.vs_ly : null);
    setCell(row, 'tc_total', report ? String(calc.tc_total) : '0');
    setCell(row, 'ac', report ? fixed(calc.ac, 0) : '0');
  },
  aggregators: function fillAggregators(row, report) {
    fillChannels(row, report || {}, AGG_KEYS);
  },
  sbi: function fillSbi(row, report) {
    fillChannels(row, report || {}, SBI_KEYS);
  },
  cost: function fillCost(row, report) {
    let data = report || {};
    let calc = report ? report.calc : {};
    setCell(row, 'wastage_amount', fixed(calc.wastage_amount, 2));
    setCell(row, 'wastage_percent', formatValue(calc.wastage_percent, 'p2'));
    setCell(row, 'senior_pwd_discount', fixed(data.senior_pwd_discount, 2));
    setCell(row, 'promo_ldts_discount', fixed(data.promo_ldts_discount, 2));
    setCell(row, 'bulk_orders_discount', fixed(data.bulk_orders_discount, 2));
    setCell(row, 'total_discount', fixed(calc.total_discount, 2));
    setCell(row, 'discount_percent', formatValue(calc.discount_percent, 'p2'));
  },
  inventory: function fillInventory(row, report) {
    QTY_KEYS.concat(INV_KEYS).forEach(function fillQty(key) {
      let value = report ? report[key] : 0;
      setCell(row, key, value === null || value === undefined ? '-' : String(value));
    });
  }
};

function fillChannels(row, report, keys) {
  keys.forEach(function fillChannel(key) {
    setCell(row, key + '_sales', peso(report[key + '_sales']));
    setCell(row, key + '_tc', String(num(report[key + '_tc'])));
  });
  setCell(row, 'total_sales', peso(sumOf(report, keys, '_sales')));
  setCell(row, 'total_tc', String(sumOf(report, keys, '_tc')));
}

function buildRow(tab, day, dateKey, report, type) {
  let row = document.getElementById('tmpl-' + tab + '-row').content.firstElementChild.cloneNode(true);
  let label = MONTHS[Number(sbaseData.current_month) - 1].slice(0, 3) + ' ' + pad(day) + ', ' + sbaseData.current_year;
  let dateCell = setCell(row, 'date', label);

  row.className = 'transition-colors' + (type === 'pending' ? '' : ' hover:bg-slate-50');
  fillDayCells(row, dateKey);
  ROW_FILLERS[tab](row, report);

  if (type === 'missing') {
    let today = sbaseData.today;
    let isThisMonth = Number(sbaseData.current_year) === today.year && Number(sbaseData.current_month) === today.month;
    if (!isThisMonth || day <= today.day) {
      let marker = row.querySelector('[data-cell="missing"]');
      dateCell.classList.add('text-red-700', 'font-semibold');
      marker.classList.remove('hidden');
      marker.classList.add('inline-flex');
    }
    return row;
  }

  reportsById[report.id] = { report: report, date: dateKey, label: label };
  row.dataset.reportId = report.id;
  row.dataset.reportStatus = report.status;

  if (tab !== 'inventory' || type === 'pending') row.classList.add('editable-row');
  if (tab !== 'inventory' && type !== 'pending') row.classList.add('report-row');

  if (type === 'pending') {
    row.querySelector('[data-cell="date-td"]').classList.add('date-cell-pending');
    row.querySelector('[data-cell="approve"]').classList.remove('hidden');
    row.querySelectorAll('[data-field]').forEach(function markPending(cell) {
      cell.classList.add('editable-cell', 'border-2', 'border-yellow-400', 'cursor-pointer');
      cell.title = 'Click to edit';
    });
  }
  return row;
}

function renderTable(tab) {
  let body = document.getElementById(tab + '-body');
  let month = Number(sbaseData.current_month);
  let year = Number(sbaseData.current_year);
  let totalDays = new Date(year, month, 0).getDate();
  let fragment = document.createDocumentFragment();
  let days = [];

  body.innerHTML = '';
  for (let day = 1; day <= totalDays; day++) {
    let dateKey = year + '-' + pad(month) + '-' + pad(day);
    days.push({ day: day, key: dateKey, reports: sbaseData.reports_by_date[dateKey] || [] });
  }

  // Sales keeps every report in date order, the other tabs pin Pending rows on top
  if (tab !== 'sales') {
    days.forEach(function addPending(item) {
      item.reports.forEach(function addRow(report) {
        if (report.status === 'Pending') fragment.appendChild(buildRow(tab, item.day, item.key, report, 'pending'));
      });
    });
  }

  days.forEach(function addDay(item) {
    let list = tab === 'sales' ? item.reports : item.reports.filter(function isReviewed(report) {
      return report.status === 'Approved' || report.status === 'Rejected';
    });
    if (!list.length) {
      fragment.appendChild(buildRow(tab, item.day, item.key, null, 'missing'));
      return;
    }
    list.forEach(function addRow(report) {
      fragment.appendChild(buildRow(tab, item.day, item.key, report, 'report'));
    });
  });

  body.appendChild(fragment);
}

// - Tabs and fullscreen -
function switchTab(tab) {
  activeTab = TABS.indexOf(tab) === -1 ? 'sales' : tab;
  localStorage.setItem('lastActiveTab', activeTab);

  TABS.forEach(function toggleTab(name) {
    let button = document.getElementById('tab-' + name);
    let selected = name === activeTab;
    document.getElementById('content-' + name).classList.toggle('hidden', !selected);
    button.classList.toggle('border-indigo-600', selected);
    button.classList.toggle('text-indigo-600', selected);
    ['border-transparent', 'text-slate-600', 'hover:text-slate-900', 'hover:border-slate-300'].forEach(function toggleIdle(cls) {
      button.classList.toggle(cls, !selected);
    });
  });

  if (isFullscreen()) renderFullscreen();
}

function isFullscreen() {
  return !document.getElementById('fullscreen-modal').classList.contains('hidden');
}

function renderFullscreen() {
  let holder = document.getElementById('modal-content');
  let clone = document.getElementById('content-' + activeTab).cloneNode(true);
  clone.removeAttribute('id');
  clone.classList.remove('hidden');
  clone.querySelectorAll('[id]').forEach(function stripId(element) {
    element.removeAttribute('id');
  });
  holder.innerHTML = '';
  holder.appendChild(clone);

  document.getElementById('fullscreen-title').textContent = TAB_TITLES[activeTab];
  document.getElementById('fullscreen-subtitle').textContent =
    (selectedStoreName() || 'All 1-Year Stores') + ' - ' + MONTHS[Number(sbaseData.current_month) - 1] + ' ' + sbaseData.current_year;
  localStorage.setItem('fullscreenTab', activeTab);
}

function setFullscreen(open) {
  document.getElementById('fullscreen-modal').classList.toggle('hidden', !open);
  document.body.classList.toggle('overflow-hidden', open);
  localStorage.setItem('isFullscreen', open ? 'true' : 'false');
  if (open) renderFullscreen();
}

function toggleFullscreen() {
  if (sbaseData) setFullscreen(!isFullscreen());
}

function restoreFullscreen() {
  if (localStorage.getItem('isFullscreen') !== 'true') return;
  let saved = localStorage.getItem('fullscreenTab');
  if (saved) switchTab(saved);
  setFullscreen(true);
}

function navigateTab(step) {
  let index = TABS.indexOf(activeTab);
  switchTab(TABS[(index + step + TABS.length) % TABS.length]);
}

// - Edit mode -
function applyEditMode() {
  let toggle = document.getElementById('edit-mode-toggle');
  let circle = document.getElementById('edit-mode-toggle-circle');

  toggle.setAttribute('aria-pressed', editMode ? 'true' : 'false');
  toggle.classList.toggle('bg-indigo-600', editMode);
  toggle.classList.toggle('bg-slate-300', !editMode);
  circle.classList.toggle('translate-x-6', editMode);
  circle.classList.toggle('translate-x-1', !editMode);
  document.getElementById('edit-mode-toggle-label').textContent = editMode ? 'ON' : 'OFF';

  document.querySelectorAll('#sbase-content tr.report-row [data-field]').forEach(function markCell(cell) {
    cell.classList.toggle('editable-cell', editMode);
    cell.classList.toggle('cursor-pointer', editMode);
    cell.classList.toggle('hover:bg-indigo-100', editMode);
    cell.title = editMode ? 'Click to edit' : '';
  });
}

function toggleEditMode() {
  editMode = !editMode;
  localStorage.setItem('cluster_manager_edit_mode', editMode ? 'true' : 'false');
  applyEditMode();
}

function cellFields(cell) {
  return ['data-field', 'data-field2', 'data-field3', 'data-field4']
    .map(function readField(name) {
      return cell.getAttribute(name);
    })
    .filter(Boolean);
}

function openEditModal(cell, entry) {
  let fields = cellFields(cell);
  if (fields[0].indexOf('ending_inv_') === 0) {
    toast.warning('Ending inventory cannot be edited here.');
    return;
  }

  let holder = document.getElementById('edit-fields');
  holder.innerHTML = '';
  fields.forEach(function addInput(field) {
    let node = document.getElementById('tmpl-edit-field').content.firstElementChild.cloneNode(true);
    let input = node.querySelector('[data-cell="input"]');
    node.querySelector('[data-cell="label"]').textContent = field.replace(/_/g, ' ');
    input.name = field;
    input.value = num(entry.report[field]);
    input.dataset.original = input.value;
    holder.appendChild(node);
  });

  pendingEdit = entry;
  document.getElementById('edit-modal-subtitle').textContent = entry.label;
  setEditModal(true);
}

function setEditModal(open) {
  let modal = document.getElementById('edit-modal');
  modal.classList.toggle('hidden', !open);
  modal.classList.toggle('flex', open);
}

function confirmAction(title, message, confirmText, onConfirm) {
  if (typeof showConfirmationModal === 'function') {
    showConfirmationModal({ title: title, message: message, confirmText: confirmText, cancelText: 'Cancel', onConfirm: onConfirm });
  } else if (confirm(message)) {
    onConfirm();
  }
}

function postJson(url, payload) {
  return fetch(url, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  }).then(function handleResponse(response) {
    return response.json().then(function checkResult(data) {
      if (!response.ok || data.type === 'error' || data.success === false) {
        throw new Error(data.message || data.error || 'Request failed.');
      }
      return data;
    });
  });
}

function submitEdit(event) {
  event.preventDefault();
  let entry = pendingEdit;
  let changes = [];

  document.querySelectorAll('#edit-fields input').forEach(function collectChange(input) {
    if (input.value !== '' && input.value !== input.dataset.original) {
      changes.push({ field: input.name, value: input.value });
    }
  });

  setEditModal(false);
  if (!changes.length) return;

  confirmAction('Confirm Update', 'Save the changes for ' + entry.label + '?', 'Update', function saveChanges() {
    let chain = Promise.resolve();
    changes.forEach(function queueChange(change) {
      chain = chain.then(function sendChange() {
        return postJson(SBASE_CONFIG.updateUrl, {
          report_id: entry.report.id,
          field_name: change.field,
          value: change.value,
          cluster_id: sbaseData.cluster.id,
          report_date: entry.date,
          store_id: entry.report.store_id
        });
      });
    });
    chain
      .then(function handleSaved() {
        toast.success('Report updated.');
      })
      .catch(function handleFailed(error) {
        toast.error(error.message);
      })
      .finally(function refresh() {
        loadData(true);
      });
  });
}

function approveReport(entry) {
  confirmAction('Approve Report', 'Approve the report for ' + entry.label + '?', 'Approve', function sendApproval() {
    postJson(SBASE_CONFIG.approveUrl, { report_id: entry.report.id })
      .then(function handleApproved() {
        toast.success('Report approved.');
        loadData(true);
      })
      .catch(function handleFailed(error) {
        toast.error(error.message);
      });
  });
}

// - Events -
function handleTableClick(event) {
  let row = event.target.closest('tr[data-report-id]');
  if (!row) return;
  let entry = reportsById[row.dataset.reportId];

  if (event.target.closest('.approve-btn')) {
    approveReport(entry);
    return;
  }

  let cell = event.target.closest('.editable-cell');
  if (cell) openEditModal(cell, entry);
}

function handleFilterSubmit(event) {
  event.preventDefault();
  let params = new URLSearchParams(new FormData(event.target));
  if (!params.get('cluster_id')) params.delete('cluster_id');
  history.pushState(null, '', window.location.pathname + '?' + params.toString());
  loadData();
}

function handlePopState() {
  loadData();
}

function handleTabClick(event) {
  switchTab(event.currentTarget.dataset.tab);
}

function showPreviousTab() {
  navigateTab(-1);
}

function showNextTab() {
  navigateTab(1);
}

function closeEditModal() {
  setEditModal(false);
}

function toggleMobileMenu() {
  document.documentElement.classList.toggle('sidebar-open');
}

function initSbasePage() {
  loadData();
  if (typeof monitorChangesHere === 'function') {
    monitorChangesHere('hasStoreScopeChanges', loadFilters, 1000);
  }
}

document.querySelectorAll('.tab-button').forEach(function bindTab(button) {
  button.addEventListener('click', handleTabClick);
});
document.getElementById('filters-form').addEventListener('submit', handleFilterSubmit);
document.getElementById('edit-mode-toggle').addEventListener('click', toggleEditMode);
document.getElementById('fullscreen-btn').addEventListener('click', toggleFullscreen);
document.getElementById('modal-exit-btn').addEventListener('click', toggleFullscreen);
document.getElementById('modal-prev-btn').addEventListener('click', showPreviousTab);
document.getElementById('modal-next-btn').addEventListener('click', showNextTab);
document.getElementById('sbase-content').addEventListener('click', handleTableClick);
document.getElementById('modal-content').addEventListener('click', handleTableClick);
document.getElementById('edit-form').addEventListener('submit', submitEdit);
document.getElementById('edit-cancel-btn').addEventListener('click', closeEditModal);
document.getElementById('toggle-mobile').addEventListener('click', toggleMobileMenu);
window.addEventListener('popstate', handlePopState);
initSbasePage();
