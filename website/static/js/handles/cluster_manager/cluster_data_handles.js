/* - State - */
let CLUSTER_DATA_STATE = { data: null, tab: 'sales', rows: [], salesRows: [], fullscreenTab: 'sales', restoreFullscreen: false, storeId: '', editMode: false, redirectUrl: '' };
let EDIT_STATE = { reportId: '', reportDate: '', fieldName: '', currentValue: 0, newValue: '', posGross: 0, ciGross: 0 };
let APPROVE_STATE = { reportId: '' };
let EDIT_MODE_KEY = 'cluster_manager_edit_mode';
let MONTH_ABBR = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
let MONTH_FULL = ['', 'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
let TAB_ORDER = ['sales', 'aggregators', 'sbi', 'cost', 'inventory'];
let TAB_TITLES = { sales: 'Sales Data', aggregators: 'Aggregators', sbi: 'SBI', cost: 'Cost Monitoring', inventory: 'Inventory Monitoring' };
let TAB_ACTIVE_CLASSES = ['border-indigo-600', 'text-indigo-600'];
let TAB_INACTIVE_CLASSES = ['border-transparent', 'text-slate-600', 'hover:text-slate-900', 'hover:border-slate-300'];
let TONE_CLASSES = ['text-emerald-600', 'text-red-600', 'text-amber-600', 'text-emerald-700', 'text-red-700', 'text-slate-500', 'text-slate-700'];
let PENDING_BORDER_CLASSES = ['border-2', 'border-yellow-400'];
let PENDING_CELLS = {
  aggregators: ['gds_sales', 'gds_tc', 'grab_sales', 'grab_tc', 'foodpanda_sales', 'foodpanda_tc'],
  sbi: ['booth_sales', 'booth_tc', 'bulk_sales', 'bulk_tc', 'reseller_sales', 'reseller_tc', 'tieup_sales', 'tieup_tc', 'gow_sales', 'gow_tc', 'ambulant_sales', 'ambulant_tc'],
  cost: ['wastage_amount', 'senior', 'promo', 'bulk']
};
let EDITABLE_CELLS = {
  sales: { pos_gross: 'pos_gross_sales', ci: 'ci_regular_gross_sales', net_sales: 'pos_net_sales', tc: 'pos_tc' },
  aggregators: { gds_sales: 'gds_sales', gds_tc: 'gds_tc', grab_sales: 'grab_sales', grab_tc: 'grab_tc', foodpanda_sales: 'foodpanda_sales', foodpanda_tc: 'foodpanda_tc' },
  sbi: {
    booth_sales: 'boothselling_sales', booth_tc: 'boothselling_tc', bulk_sales: 'bulk_order_sales', bulk_tc: 'bulk_order_tc',
    reseller_sales: 'reseller_sales', reseller_tc: 'reseller_tc', tieup_sales: 'tieup_sales', tieup_tc: 'tieup_tc',
    gow_sales: 'gow_sales', gow_tc: 'gow_tc', ambulant_sales: 'ambulant_sales', ambulant_tc: 'ambulant_tc'
  },
  cost: { wastage_amount: 'spoilage_gc', senior: 'senior_pwd_discount', promo: 'promo_ldts_discount', bulk: 'bulk_orders_discount' }
};
let COUNT_FIELDS = ['pos_tc', 'ci_tc', 'gds_tc', 'grab_tc', 'foodpanda_tc', 'boothselling_tc', 'bulk_order_tc', 'reseller_tc', 'tieup_tc', 'gow_tc', 'ambulant_tc', 'other_sbi_tc', 'ending_inv_gc', 'ending_inv_rolls', 'ending_inv_premium'];
let GROSS_FIELDS = ['pos_gross_sales', 'ci_regular_gross_sales'];

let filterForm = document.getElementById('cluster-data-filter-form');
let storeSelect = document.getElementById('filter-store');
let monthSelect = document.getElementById('filter-month');
let yearSelect = document.getElementById('filter-year');
let editModeToggle = document.getElementById('edit-mode-toggle');
let editModeCircle = document.getElementById('edit-mode-toggle-circle');
let editModeLabel = document.getElementById('edit-mode-toggle-label');
let posOpenButton = document.getElementById('open-pos-sold-modal-btn');
let posModal = document.getElementById('pos-sold-modal');
let posOverlay = document.getElementById('pos-sold-overlay');
let posCloseButton = document.getElementById('pos-sold-close');
let posCaption = document.getElementById('pos-sold-caption');
let posMonthSelect = document.getElementById('pos-filter-month');
let posDaySelect = document.getElementById('pos-filter-day');
let posYearSelect = document.getElementById('pos-filter-year');
let posApplyButton = document.getElementById('pos-filter-apply');
let posLatestButton = document.getElementById('pos-filter-latest');
let posEmpty = document.getElementById('pos-sold-empty');
let posNoRows = document.getElementById('pos-sold-no-rows');
let posTableWrap = document.getElementById('pos-sold-table-wrap');
let posBody = document.getElementById('pos-sold-body');
let approveModal = document.getElementById('approve-confirm-modal');
let approveOverlay = document.getElementById('approve-confirm-overlay');
let approveConfirmButton = document.getElementById('confirm-approve-btn');
let approveCancelButton = document.getElementById('cancel-approve-btn');
let editModal = document.getElementById('edit-value-modal');
let editOverlay = document.getElementById('edit-value-overlay');
let editInput = document.getElementById('edit-input-field');
let editSaveButton = document.getElementById('save-edit-modal-btn');
let editCancelButton = document.getElementById('cancel-edit-modal-btn');
let editPreview = document.getElementById('edit-preview');
let editConfirmModal = document.getElementById('edit-confirm-modal');
let editConfirmOverlay = document.getElementById('edit-confirm-overlay');
let editConfirmButton = document.getElementById('confirm-save-btn');
let editConfirmCancelButton = document.getElementById('cancel-confirm-btn');
let exportModal = document.getElementById('exportClusterDataModal');
let exportOverlay = document.getElementById('export-overlay');
let exportOpenButton = document.getElementById('openExportClusterDataModal');
let exportCancelButton = document.getElementById('export-cancel-btn');
let exportSubmitButton = document.getElementById('export-submit-btn');
let exportForm = document.getElementById('exportClusterDataForm');
let EXPORT_BUTTON_HTML = exportSubmitButton.innerHTML;
let EXPORT_SPINNER_HTML = '<svg class="animate-spin -ml-1 mr-2 h-4 w-4" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"><circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle><path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path></svg>Downloading...';

/* - Formatting helpers - */
function pad2(value) {
  return String(value).padStart(2, '0');
}

function numberOf(value) {
  let parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function formatDecimal(value, digits) {
  return numberOf(value).toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function formatPeso(value) {
  return '\u20B1' + formatDecimal(value, 2);
}

function formatPercent(value, digits) {
  return numberOf(value).toFixed(digits) + '%';
}

function formatWhole(value) {
  return Math.round(numberOf(value)).toLocaleString('en-US');
}

function formatRaw(value) {
  return String(numberOf(value));
}

function formatByType(value, type) {
  if (type === 'peso') { return formatPeso(value); }
  if (type === 'plain2') { return formatDecimal(value, 2); }
  if (type === 'p1') { return formatPercent(value, 1); }
  if (type === 'p2') { return formatPercent(value, 2); }
  return formatWhole(value);
}

function formatFieldValue(value, fieldName) {
  if (COUNT_FIELDS.indexOf(fieldName) !== -1) { return formatWhole(value); }
  return formatPeso(value);
}

function formatFieldName(fieldName) {
  return fieldName.replace(/_/g, ' ').replace(/(\w+)/g, function(word) { return word.charAt(0).toUpperCase() + word.slice(1); });
}

function parseCellNumber(text) {
  let parsed = parseFloat(String(text).replace(/[^0-9.\-]/g, ''));
  return Number.isFinite(parsed) ? parsed : 0;
}

function resolvePath(source, path) {
  let current = source;
  let parts = path.split('.');
  for (let i = 0; i < parts.length; i++) {
    if (current === null || current === undefined) { return 0; }
    current = current[parts[i]];
  }
  return current;
}

function fieldOf(report, name) {
  return report ? report[name] : 0;
}

function calcOf(report, name) {
  return report && report.calc ? report.calc[name] : 0;
}

function setCell(row, name, text) {
  let cell = row.querySelector('[data-cell="' + name + '"]');
  if (cell) { cell.textContent = text; }
  return cell;
}

function setTone(element, toneClass) {
  if (!element) { return; }
  for (let i = 0; i < TONE_CLASSES.length; i++) {
    element.classList.remove(TONE_CLASSES[i]);
  }
  if (toneClass) { element.classList.add(toneClass); }
}

function toneByValue(value) {
  return numberOf(value) >= 0 ? 'text-emerald-600' : 'text-red-600';
}

function getStoreScope() {
  return localStorage.getItem('storeScope') || CLUSTER_DATA_INIT.storeScope || 'official';
}

function showModal(modal) {
  modal.classList.remove('hidden');
}

function hideModal(modal) {
  modal.classList.add('hidden');
}

function isModalOpen(modal) {
  return !modal.classList.contains('hidden');
}

/* - Row descriptors - */
function getMonthContext() {
  let data = CLUSTER_DATA_STATE.data;
  let year = data.filters.year;
  let month = data.filters.month;
  let totalDays = data.days_in_month;
  let cutoffDay = totalDays;
  if (data.today.year === year && data.today.month === month) { cutoffDay = data.today.day; }
  return { year: year, month: month, totalDays: totalDays, cutoffDay: cutoffDay };
}

function buildPinnedRows() {
  let data = CLUSTER_DATA_STATE.data;
  let ctx = getMonthContext();
  let pendingRows = [];
  let dailyRows = [];
  for (let day = 1; day <= ctx.totalDays; day++) {
    let dateKey = ctx.year + '-' + pad2(ctx.month) + '-' + pad2(day);
    let label = MONTH_ABBR[ctx.month] + ' ' + pad2(day) + ', ' + ctx.year;
    let dayReports = data.reports_by_date[dateKey] || [];
    let settledCount = 0;
    for (let i = 0; i < dayReports.length; i++) {
      let report = dayReports[i];
      if (report.status === 'Pending') {
        pendingRows.push({ day: day, dateKey: dateKey, label: label, report: report, pending: true, flagged: false });
      } else if (report.status === 'Approved' || report.status === 'Rejected') {
        dailyRows.push({ day: day, dateKey: dateKey, label: label, report: report, pending: false, flagged: false });
        settledCount++;
      }
    }
    if (dayReports.length === 0) {
      dailyRows.push({ day: day, dateKey: dateKey, label: label, report: null, pending: false, flagged: day <= ctx.cutoffDay });
    }
  }
  return pendingRows.concat(dailyRows);
}

function buildSalesRows() {
  let data = CLUSTER_DATA_STATE.data;
  let ctx = getMonthContext();
  let rows = [];
  for (let day = 1; day <= ctx.totalDays; day++) {
    let dateKey = ctx.year + '-' + pad2(ctx.month) + '-' + pad2(day);
    let label = MONTH_ABBR[ctx.month] + ' ' + pad2(day) + ', ' + ctx.year;
    let dayReports = data.reports_by_date[dateKey] || [];
    if (dayReports.length === 0) {
      rows.push({ day: day, dateKey: dateKey, label: label, report: null, pending: false, flagged: day <= ctx.cutoffDay });
      continue;
    }
    for (let i = 0; i < dayReports.length; i++) {
      rows.push({ day: day, dateKey: dateKey, label: label, report: dayReports[i], pending: false, flagged: false });
    }
  }
  return rows;
}

function fillDateCell(row, desc) {
  let dateCell = row.querySelector('[data-cell="date"]');
  let label = row.querySelector('[data-cell="date-label"]');
  let flag = row.querySelector('[data-cell="missing-flag"]');
  let approve = row.querySelector('[data-cell="approve"]');
  label.textContent = desc.label;
  if (desc.dateKey) {
    row.setAttribute('data-date-key', desc.dateKey);
  }
  if (desc.report) {
    row.setAttribute('data-report-id', desc.report.id);
    row.setAttribute('data-report-status', desc.report.status);
  }
  if (desc.pending) {
    dateCell.classList.add('date-cell-pending');
    if (approve) { approve.classList.remove('hidden'); }
  } else {
    row.classList.add('hover:bg-slate-50');
    if (desc.report && Number(desc.report.id) > 0 && desc.report.status === 'Approved') {
      let wrap = dateCell.querySelector('.flex.items-center.justify-between') || dateCell.firstElementChild;
      if (wrap) {
        let revertBtn = document.createElement('button');
        revertBtn.type = 'button';
        revertBtn.className = 'unapprove-btn opacity-0 group-hover:opacity-100 transition-opacity ml-2 p-1 rounded-lg hover:bg-amber-100';
        revertBtn.title = 'Revert to Pending';
        revertBtn.innerHTML = '<svg class="w-4 h-4 text-amber-600" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/></svg>';
        wrap.appendChild(revertBtn);
      }
    }
  }
  if (desc.flagged) {
    label.classList.add('text-red-700', 'font-semibold');
    flag.classList.remove('hidden');
  }
}

function markPending(row, tab) {
  let names = PENDING_CELLS[tab] || [];
  for (let i = 0; i < names.length; i++) {
    let cell = row.querySelector('[data-cell="' + names[i] + '"]');
    if (cell) { cell.classList.add(...PENDING_BORDER_CLASSES); }
  }
}

function markEditable(row, tab, desc) {
  let map = EDITABLE_CELLS[tab];
  if (!map || (!desc.report && !desc.dateKey)) { return; }
  let names = Object.keys(map);
  for (let i = 0; i < names.length; i++) {
    let cell = row.querySelector('[data-cell="' + names[i] + '"]');
    if (!cell) { continue; }
    cell.classList.add('editable-cell');
    cell.setAttribute('data-field', map[names[i]]);
    cell.setAttribute('title', 'Click to edit');
  }
}

function renderTable(tab, fillFunction, rows) {
  let body = document.getElementById(tab + '-body');
  let template = document.getElementById('tmpl-' + tab + '-row');
  let fragment = document.createDocumentFragment();
  for (let i = 0; i < rows.length; i++) {
    let node = template.content.firstElementChild.cloneNode(true);
    fillDateCell(node, rows[i]);
    fillFunction(node, rows[i]);
    if (rows[i].pending) { markPending(node, tab); }
    markEditable(node, tab, rows[i]);
    fragment.appendChild(node);
  }
  body.replaceChildren(fragment);
}

/* - Row fillers - */
function fillMtdCell(row, name, value) {
  let hasValue = value !== null && value !== undefined;
  let cell = setCell(row, name, hasValue ? formatPercent(value, 1) : '-');
  setTone(cell, hasValue ? toneByValue(value) : 'text-slate-500');
}

function fillSalesRow(row, desc) {
  let data = CLUSTER_DATA_STATE.data;
  let report = desc.report;
  let key = desc.dateKey;
  let dailyTarget = data.daily_targets[key] || {};
  let accTarget = data.acc_daily_targets[key] || {};
  let accSales = data.acc_daily_sales[key] || {};
  let mtd = data.mtd_metrics_by_day[key] || {};

  setCell(row, 'pos_gross', formatPeso(fieldOf(report, 'pos_gross_sales')));
  setCell(row, 'ci', formatPeso(fieldOf(report, 'ci_regular_gross_sales')));
  setCell(row, 'total_gross', formatPeso(calcOf(report, 'total_gross_sales')));
  setCell(row, 'target_net', formatPeso(dailyTarget.target_net));
  setCell(row, 'ly_net', formatPeso(dailyTarget.last_year_net));
  let vsTarget = setCell(row, 'vs_tgt', report ? formatPercent(calcOf(report, 'vs_tgt'), 1) : '-');
  setTone(vsTarget, report ? toneByValue(calcOf(report, 'vs_tgt')) : 'text-slate-500');
  setCell(row, 'net_sales', formatPeso(calcOf(report, 'net_sales')));
  setCell(row, 'acc_net', formatPeso(accSales.net_sales));
  setCell(row, 'acc_target', formatPeso(accTarget.target_net));
  setCell(row, 'acc_ly', formatPeso(accTarget.last_year_net));
  fillMtdCell(row, 'mtd_vs_tgt', mtd.mtd_vs_tgt);
  fillMtdCell(row, 'mtd_vs_ly', mtd.mtd_vs_ly);
  setCell(row, 'gbi_target', formatPeso(dailyTarget.gbi_target));
  setCell(row, 'gbi_acc', formatPeso(accTarget.gbi_target));
  setCell(row, 'ar', report ? formatPercent(calcOf(report, 'ar'), 1) : '-');
  let vsLy = setCell(row, 'vs_ly', report ? formatPercent(calcOf(report, 'vs_ly'), 1) : '-');
  setTone(vsLy, report ? toneByValue(calcOf(report, 'vs_ly')) : 'text-slate-500');
  setCell(row, 'tc', report ? formatRaw(calcOf(report, 'tc_total')) : '0');
  setCell(row, 'ac', report ? formatWhole(calcOf(report, 'ac')) : '0');
}

function fillAggregatorsRow(row, desc) {
  let report = desc.report;
  setCell(row, 'gds_sales', formatPeso(fieldOf(report, 'gds_sales')));
  setCell(row, 'gds_tc', formatRaw(fieldOf(report, 'gds_tc')));
  setCell(row, 'grab_sales', formatPeso(fieldOf(report, 'grab_sales')));
  setCell(row, 'grab_tc', formatRaw(fieldOf(report, 'grab_tc')));
  setCell(row, 'foodpanda_sales', formatPeso(fieldOf(report, 'foodpanda_sales')));
  setCell(row, 'foodpanda_tc', formatRaw(fieldOf(report, 'foodpanda_tc')));
  setCell(row, 'maxim_sales', formatPeso(0));
  setCell(row, 'maxim_tc', '0');
  setCell(row, 'total_sales', formatPeso(numberOf(fieldOf(report, 'gds_sales')) + numberOf(fieldOf(report, 'grab_sales')) + numberOf(fieldOf(report, 'foodpanda_sales'))));
  setCell(row, 'total_tc', formatRaw(numberOf(fieldOf(report, 'gds_tc')) + numberOf(fieldOf(report, 'grab_tc')) + numberOf(fieldOf(report, 'foodpanda_tc'))));
}

function fillSbiRow(row, desc) {
  let report = desc.report;
  setCell(row, 'booth_sales', formatPeso(fieldOf(report, 'boothselling_sales')));
  setCell(row, 'booth_tc', formatRaw(fieldOf(report, 'boothselling_tc')));
  setCell(row, 'bulk_sales', formatPeso(fieldOf(report, 'bulk_order_sales')));
  setCell(row, 'bulk_tc', formatRaw(fieldOf(report, 'bulk_order_tc')));
  setCell(row, 'reseller_sales', formatPeso(fieldOf(report, 'reseller_sales')));
  setCell(row, 'reseller_tc', formatRaw(fieldOf(report, 'reseller_tc')));
  setCell(row, 'tieup_sales', formatPeso(fieldOf(report, 'tieup_sales')));
  setCell(row, 'tieup_tc', formatRaw(fieldOf(report, 'tieup_tc')));
  setCell(row, 'gow_sales', formatPeso(fieldOf(report, 'gow_sales')));
  setCell(row, 'gow_tc', formatRaw(fieldOf(report, 'gow_tc')));
  setCell(row, 'ambulant_sales', formatPeso(fieldOf(report, 'ambulant_sales')));
  setCell(row, 'ambulant_tc', formatRaw(fieldOf(report, 'ambulant_tc')));
  setCell(row, 'other_sales', formatPeso(0));
  setCell(row, 'other_tc', '0');
  let totalSales = numberOf(fieldOf(report, 'boothselling_sales')) + numberOf(fieldOf(report, 'bulk_order_sales')) + numberOf(fieldOf(report, 'reseller_sales')) + numberOf(fieldOf(report, 'tieup_sales')) + numberOf(fieldOf(report, 'gow_sales')) + numberOf(fieldOf(report, 'ambulant_sales'));
  let totalTc = numberOf(fieldOf(report, 'boothselling_tc')) + numberOf(fieldOf(report, 'bulk_order_tc')) + numberOf(fieldOf(report, 'reseller_tc')) + numberOf(fieldOf(report, 'tieup_tc')) + numberOf(fieldOf(report, 'gow_tc')) + numberOf(fieldOf(report, 'ambulant_tc'));
  setCell(row, 'total_sales', formatPeso(totalSales));
  setCell(row, 'total_tc', formatRaw(totalTc));
}

function fillCostRow(row, desc) {
  let report = desc.report;
  setCell(row, 'wastage_amount', formatDecimal(calcOf(report, 'wastage_amount'), 2));
  setCell(row, 'wastage_percent', formatPercent(calcOf(report, 'wastage_percent'), 2));
  setCell(row, 'senior', formatDecimal(fieldOf(report, 'senior_pwd_discount'), 2));
  setCell(row, 'promo', formatDecimal(fieldOf(report, 'promo_ldts_discount'), 2));
  setCell(row, 'bulk', formatDecimal(fieldOf(report, 'bulk_orders_discount'), 2));
  setCell(row, 'total_discount', formatDecimal(calcOf(report, 'total_discount'), 2));
  setCell(row, 'discount_percent', formatPercent(calcOf(report, 'discount_percent'), 2));
}

function fillInventoryRow(row, desc) {
  let report = desc.report;
  setCell(row, 'qty_gc', formatRaw(fieldOf(report, 'pos_qty_gc')));
  setCell(row, 'qty_rolls', formatRaw(fieldOf(report, 'pos_qty_rolls')));
  setCell(row, 'qty_premium', formatRaw(fieldOf(report, 'pos_qty_premium')));
  setCell(row, 'qty_cheesy_ensay', formatRaw(fieldOf(report, 'pos_qty_cheesy_ensay')));
  setCell(row, 'qty_slices', formatRaw(fieldOf(report, 'pos_qty_slices')));
  setCell(row, 'qty_mamon', formatRaw(fieldOf(report, 'pos_qty_mamon')));
  let endGc = setCell(row, 'end_gc', formatRaw(fieldOf(report, 'ending_inv_gc')));
  let endRolls = setCell(row, 'end_rolls', formatRaw(fieldOf(report, 'ending_inv_rolls')));
  let endPremium = setCell(row, 'end_premium', formatRaw(fieldOf(report, 'ending_inv_premium')));
  if (desc.pending) {
    endGc.title = 'Automated from InvenSync';
    endRolls.title = 'Automated from InvenSync';
    endPremium.title = 'Automated from InvenSync';
  }
}

/* - Summary and overview - */
function renderSummaryCells() {
  let summary = CLUSTER_DATA_STATE.data.summary;
  let nodes = document.querySelectorAll('[data-summary]');
  for (let i = 0; i < nodes.length; i++) {
    let value = resolvePath(summary, nodes[i].dataset.summary);
    nodes[i].textContent = formatByType(value, nodes[i].dataset.format);
  }
}

function renderOverviewTones() {
  let overview = CLUSTER_DATA_STATE.data.summary.overview;

  let targetVariance = document.getElementById('target-variance');
  if (numberOf(overview.total_target) > 0) {
    targetVariance.textContent = formatPercent(overview.variance_percent, 1);
    setTone(targetVariance, toneByValue(overview.variance_percent));
  } else {
    targetVariance.textContent = '-';
    setTone(targetVariance, '');
  }

  let varianceValue = document.getElementById('variance-value');
  setTone(varianceValue, numberOf(overview.variance_amount) >= 0 ? 'text-emerald-700' : 'text-red-700');

  let wastageTone = 'text-emerald-600';
  if (numberOf(overview.wastage_percent) >= 3) { wastageTone = 'text-red-600'; }
  else if (numberOf(overview.wastage_percent) >= 1.5) { wastageTone = 'text-amber-600'; }
  setTone(document.getElementById('performance-mtd-wastage-percent'), wastageTone);

  let discountTone = 'text-emerald-600';
  if (numberOf(overview.discount_percent) >= 5) { discountTone = 'text-red-600'; }
  else if (numberOf(overview.discount_percent) >= 2) { discountTone = 'text-amber-600'; }
  setTone(document.getElementById('performance-mtd-discount-percent'), discountTone);
}

function renderHeaderAndFilters() {
  let data = CLUSTER_DATA_STATE.data;
  document.title = 'Cluster Data - ' + data.cluster.name;
  document.getElementById('header-cluster-name').textContent = data.cluster.name;
  document.getElementById('overview-store-name').textContent = data.scope_name || data.team_name;
  document.getElementById('overview-month').textContent = MONTH_FULL[data.filters.month];
  document.getElementById('back-to-clusters-wrap').classList.toggle('hidden', !data.show_back_to_clusters);
  monthSelect.value = pad2(data.filters.month);
  yearSelect.value = String(data.filters.year);

  CLUSTER_DATA_STATE.storeId = data.filters.store_id ? String(data.filters.store_id) : '';
  let fragment = document.createDocumentFragment();
  let allOption = document.createElement('option');
  allOption.value = '';
  allOption.textContent = 'All Stores';
  fragment.appendChild(allOption);
  for (let i = 0; i < data.stores.length; i++) {
    let option = document.createElement('option');
    option.value = String(data.stores[i].id);
    option.textContent = data.stores[i].name;
    fragment.appendChild(option);
  }
  storeSelect.replaceChildren(fragment);
  storeSelect.value = CLUSTER_DATA_STATE.storeId;
}

/* - Tabs and fullscreen - */
function switchTab(tab) {
  CLUSTER_DATA_STATE.tab = tab;
  for (let i = 0; i < TAB_ORDER.length; i++) {
    let name = TAB_ORDER[i];
    let content = document.getElementById('content-' + name);
    let button = document.getElementById('tab-' + name);
    content.classList.toggle('hidden', name !== tab);
    if (name === tab) {
      button.classList.remove(...TAB_INACTIVE_CLASSES);
      button.classList.add(...TAB_ACTIVE_CLASSES);
    } else {
      button.classList.remove(...TAB_ACTIVE_CLASSES);
      button.classList.add(...TAB_INACTIVE_CLASSES);
    }
  }
  localStorage.setItem('lastActiveTab', tab);
}

function applyFullscreenContent() {
  let tabId = CLUSTER_DATA_STATE.fullscreenTab;
  let data = CLUSTER_DATA_STATE.data;
  let modalContent = document.getElementById('modal-content');
  let activeContent = document.getElementById('content-' + tabId);

  document.getElementById('fullscreen-title').textContent = TAB_TITLES[tabId];
  if (data) {
    let storeLabel = data.filters.store_id ? data.scope_name : 'All Stores';
    document.getElementById('fullscreen-subtitle').textContent = storeLabel + ' - ' + data.cluster.name + ' - ' + data.filters.month + '/' + data.filters.year;
  }

  let table = activeContent.querySelector('.overflow-x-auto table');
  let clonedTable = table.cloneNode(true);
  let withIds = clonedTable.querySelectorAll('[id]');
  for (let i = 0; i < withIds.length; i++) { withIds[i].removeAttribute('id'); }
  modalContent.replaceChildren(clonedTable);

  modalContent.style.opacity = '1';
  modalContent.style.transform = 'translateY(0)';
}

function updateFullscreenContent(tabId) {
  let modalContent = document.getElementById('modal-content');
  let modal = document.getElementById('fullscreen-modal');
  if (!modal.classList.contains('hidden')) {
    localStorage.setItem('fullscreenTab', tabId);
  }
  CLUSTER_DATA_STATE.fullscreenTab = tabId;
  modalContent.style.opacity = '0';
  modalContent.style.transform = 'translateY(-10px)';
  setTimeout(applyFullscreenContent, 150);
}

function navigateTab(direction) {
  let currentIndex = TAB_ORDER.indexOf(CLUSTER_DATA_STATE.tab);
  let step = direction === 'next' ? 1 : -1;
  let newTab = TAB_ORDER[(currentIndex + step + TAB_ORDER.length) % TAB_ORDER.length];
  let modal = document.getElementById('fullscreen-modal');
  let isFullscreen = !modal.classList.contains('hidden');

  switchTab(newTab);
  if (isFullscreen) { updateFullscreenContent(newTab); }
}

function toggleFullscreen() {
  let modal = document.getElementById('fullscreen-modal');
  if (modal.classList.contains('hidden')) {
    let activeTab = CLUSTER_DATA_STATE.tab;
    updateFullscreenContent(activeTab);
    modal.classList.remove('hidden');
    document.body.style.overflow = 'hidden';
    localStorage.setItem('isFullscreen', 'true');
    localStorage.setItem('fullscreenTab', activeTab);
    return;
  }
  modal.classList.add('hidden');
  document.body.style.overflow = '';
  localStorage.removeItem('isFullscreen');
  localStorage.removeItem('fullscreenTab');
}

function restoreTabState() {
  let fullscreenFlag = localStorage.getItem('isFullscreen');
  let fullscreenTab = localStorage.getItem('fullscreenTab');
  if (fullscreenFlag === 'true' && fullscreenTab && document.getElementById('tab-' + fullscreenTab)) {
    switchTab(fullscreenTab);
    CLUSTER_DATA_STATE.restoreFullscreen = true;
    return;
  }
  let lastActiveTab = localStorage.getItem('lastActiveTab');
  if (lastActiveTab && document.getElementById('tab-' + lastActiveTab)) {
    switchTab(lastActiveTab);
  }
}

function syncFullscreen() {
  let modal = document.getElementById('fullscreen-modal');
  if (CLUSTER_DATA_STATE.restoreFullscreen) {
    CLUSTER_DATA_STATE.restoreFullscreen = false;
    updateFullscreenContent(CLUSTER_DATA_STATE.tab);
    modal.classList.remove('hidden');
    document.body.style.overflow = 'hidden';
    return;
  }
  if (!modal.classList.contains('hidden')) {
    updateFullscreenContent(CLUSTER_DATA_STATE.tab);
  }
}

/* - Edit mode - */
function applyEditModeUI() {
  let enabled = CLUSTER_DATA_STATE.editMode;
  editModeToggle.setAttribute('aria-pressed', enabled ? 'true' : 'false');
  editModeToggle.classList.toggle('bg-indigo-600', enabled);
  editModeToggle.classList.toggle('bg-slate-300', !enabled);
  editModeCircle.classList.toggle('translate-x-6', enabled);
  editModeCircle.classList.toggle('translate-x-1', !enabled);
  editModeLabel.textContent = enabled ? 'ON' : 'OFF';
  editModeLabel.classList.toggle('text-indigo-600', enabled);
  editModeLabel.classList.toggle('text-slate-500', !enabled);
  document.body.classList.toggle('cluster-edit-on', enabled);
}

function setEditMode(enabled) {
  CLUSTER_DATA_STATE.editMode = !!enabled;
  localStorage.setItem(EDIT_MODE_KEY, CLUSTER_DATA_STATE.editMode ? 'true' : 'false');
  applyEditModeUI();
}

function handleEditModeToggle() {
  setEditMode(!CLUSTER_DATA_STATE.editMode);
}

/* - Requests - */
function readJsonResponse(response) {
  return response.json();
}

function postJson(url, payload) {
  return fetch(url, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  }).then(readJsonResponse);
}

function isOkResponse(data) {
  return !!data && (data.success === true || data.type === 'success');
}

function messageOf(data, fallback) {
  return (data && (data.error || data.message)) || fallback;
}

function getClusterId() {
  let data = CLUSTER_DATA_STATE.data;
  return data && data.cluster ? data.cluster.id : CLUSTER_DATA_INIT.clusterId;
}

/* - Approve flow - */
function openApproveModal(button) {
  let row = button.closest('tr[data-report-id]');
  if (!row) { return; }
  APPROVE_STATE.reportId = row.getAttribute('data-report-id');
  showModal(approveModal);
  approveConfirmButton.focus();
}

function closeApproveModal() {
  hideModal(approveModal);
}

function handleApproveResponse(data) {
  if (isOkResponse(data)) {
    toast.success('Report approved successfully');
    loadClusterData(false, true);
    return;
  }
  toast.error(messageOf(data, 'Failed to approve report'));
}

function handleApproveError(error) {
  console.error(error);
  toast.error('An error occurred while approving');
}

function confirmApprove() {
  closeApproveModal();
  postJson(CLUSTER_DATA_ROUTES.approve, { report_id: APPROVE_STATE.reportId })
    .then(handleApproveResponse)
    .catch(handleApproveError);
}

function openUnapproveModal(button) {
  let row = button.closest('tr[data-report-id]');
  if (!row) { return; }
  let reportId = row.getAttribute('data-report-id');
  if (!reportId || Number(reportId) <= 0) { return; }
  let existing = document.getElementById('cm-unapprove-modal');
  if (existing) { existing.remove(); }
  document.body.insertAdjacentHTML('beforeend',
    '<div id="cm-unapprove-modal" class="fixed inset-0 z-[120] flex items-center justify-center">'
    + '<div id="cm-unapprove-overlay" class="absolute inset-0 bg-black/40 backdrop-blur-sm"></div>'
    + '<div class="relative bg-white rounded-2xl shadow-2xl max-w-md w-full mx-4 overflow-hidden">'
    + '<div class="px-6 py-4 border-b border-slate-200"><h3 class="text-lg font-bold text-slate-900">Revert to Pending</h3></div>'
    + '<div class="px-6 py-4"><p class="text-sm text-slate-600">Change status from <strong>Approved</strong> back to <strong>Pending</strong>?</p></div>'
    + '<div class="px-6 py-4 bg-slate-50 border-t border-slate-200 flex justify-end gap-3">'
    + '<button type="button" id="cm-unapprove-cancel" class="px-4 py-2 text-sm font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50">Cancel</button>'
    + '<button type="button" id="cm-unapprove-confirm" class="px-4 py-2 text-sm font-medium text-white bg-amber-600 rounded-lg hover:bg-amber-700">Revert to Pending</button>'
    + '</div></div></div>'
  );
  let modal = document.getElementById('cm-unapprove-modal');
  let close = function() { if (modal) { modal.remove(); } };
  document.getElementById('cm-unapprove-overlay').addEventListener('click', close);
  document.getElementById('cm-unapprove-cancel').addEventListener('click', close);
  document.getElementById('cm-unapprove-confirm').addEventListener('click', function() {
    close();
    postJson(CLUSTER_DATA_ROUTES.unapprove || '/cluster-manager/raw-data/unapprove', { report_id: reportId })
      .then(function(data) {
        if (isOkResponse(data)) {
          toast.success('Report reverted to pending');
          loadClusterData(false, true);
          return;
        }
        toast.error(messageOf(data, 'Failed to revert report'));
      })
      .catch(function(error) {
        console.error(error);
        toast.error('An error occurred while reverting');
      });
  });
}

/* - Edit flow - */
function updateEditPreview() {
  let newValue = numberOf(editInput.value);
  let pos = EDIT_STATE.posGross;
  let ci = EDIT_STATE.ciGross;
  if (EDIT_STATE.fieldName === 'pos_gross_sales') { pos = newValue; }
  if (EDIT_STATE.fieldName === 'ci_regular_gross_sales') { ci = newValue; }
  document.getElementById('preview-total').textContent = formatPeso(pos + ci);
  document.getElementById('preview-pos').textContent = formatPeso(pos);
  document.getElementById('preview-ci').textContent = formatPeso(ci);
}

function openEditModal(cell) {
  let row = cell.closest('tr');
  let fieldName = cell.getAttribute('data-field');
  let reportId = row ? (row.getAttribute('data-report-id') || '') : '';
  let reportDate = row ? (row.getAttribute('data-date-key') || '') : '';
  if (!row || !fieldName || (!reportId && !reportDate)) { return; }

  EDIT_STATE.reportId = reportId;
  EDIT_STATE.reportDate = reportDate;
  EDIT_STATE.fieldName = fieldName;
  EDIT_STATE.currentValue = parseCellNumber(cell.textContent);
  EDIT_STATE.newValue = '';
  EDIT_STATE.posGross = 0;
  EDIT_STATE.ciGross = 0;

  let affectsGross = GROSS_FIELDS.indexOf(fieldName) !== -1;
  if (affectsGross) {
    let posCell = row.querySelector('[data-field="pos_gross_sales"]');
    let ciCell = row.querySelector('[data-field="ci_regular_gross_sales"]');
    EDIT_STATE.posGross = posCell ? parseCellNumber(posCell.textContent) : 0;
    EDIT_STATE.ciGross = ciCell ? parseCellNumber(ciCell.textContent) : 0;
  }

  document.getElementById('edit-field-title').textContent = 'Edit ' + formatFieldName(fieldName);
  editInput.step = COUNT_FIELDS.indexOf(fieldName) !== -1 ? '1' : '0.01';
  editInput.value = String(EDIT_STATE.currentValue);
  editPreview.classList.toggle('hidden', !affectsGross);
  if (affectsGross) { updateEditPreview(); }

  showModal(editModal);
  editInput.focus();
  editInput.select();
}

function closeEditModal() {
  hideModal(editModal);
}

function closeEditConfirmModal() {
  hideModal(editConfirmModal);
}

function saveEditValue() {
  let rawValue = editInput.value;
  if (rawValue === '' || !Number.isFinite(Number(rawValue))) {
    toast.warning('Enter a valid number.');
    return;
  }
  if (Number(rawValue) === EDIT_STATE.currentValue) {
    closeEditModal();
    return;
  }
  EDIT_STATE.newValue = rawValue;
  closeEditModal();
  document.getElementById('confirm-field-name').textContent = formatFieldName(EDIT_STATE.fieldName);
  document.getElementById('confirm-old-value').textContent = formatFieldValue(EDIT_STATE.currentValue, EDIT_STATE.fieldName);
  document.getElementById('confirm-new-value').textContent = formatFieldValue(Number(rawValue), EDIT_STATE.fieldName);
  showModal(editConfirmModal);
  editConfirmButton.focus();
}

function handleUpdateResponse(data) {
  if (isOkResponse(data)) {
    toast.success('Value updated successfully');
    loadClusterData(false, true);
    return;
  }
  toast.error(messageOf(data, 'Failed to update value'));
}

function handleUpdateError(error) {
  console.error(error);
  toast.error('An error occurred while saving');
}

function confirmEdit() {
  closeEditConfirmModal();
  postJson(CLUSTER_DATA_ROUTES.update, {
    report_id: EDIT_STATE.reportId || null,
    report_date: EDIT_STATE.reportDate || null,
    store_id: CLUSTER_DATA_STATE.storeId || null,
    store_scope: getStoreScope(),
    field_name: EDIT_STATE.fieldName,
    value: EDIT_STATE.newValue,
    cluster_id: getClusterId()
  }).then(handleUpdateResponse).catch(handleUpdateError);
}

function handleEditInputKeydown(event) {
  if (event.key === 'Enter') {
    event.preventDefault();
    event.stopPropagation();
    saveEditValue();
  }
}

/* - Document level handlers - */
function handleDocumentClick(event) {
  let approveButton = event.target.closest('.approve-btn');
  if (approveButton) {
    event.stopPropagation();
    openApproveModal(approveButton);
    return;
  }
  let unapproveButton = event.target.closest('.unapprove-btn');
  if (unapproveButton) {
    event.stopPropagation();
    openUnapproveModal(unapproveButton);
    return;
  }
  let cell = event.target.closest('td.editable-cell');
  if (cell && CLUSTER_DATA_STATE.editMode) {
    openEditModal(cell);
  }
}

function handleDocumentKeydown(event) {
  if (event.key === 'Escape') {
    if (isModalOpen(editConfirmModal)) { closeEditConfirmModal(); return; }
    if (isModalOpen(editModal)) { closeEditModal(); return; }
    if (isModalOpen(approveModal)) { closeApproveModal(); return; }
    if (isModalOpen(exportModal)) { closeExportModal(); return; }
    if (isModalOpen(posModal)) { closePosModal(); return; }
    return;
  }
  if (event.key === 'Enter') {
    if (isModalOpen(editConfirmModal)) {
      event.preventDefault();
      confirmEdit();
      return;
    }
    if (isModalOpen(approveModal)) {
      event.preventDefault();
      confirmApprove();
    }
  }
}

/* - Export modal - */
function resetExportButton() {
  exportSubmitButton.disabled = false;
  exportSubmitButton.innerHTML = EXPORT_BUTTON_HTML;
}

function openExportModal() {
  let data = CLUSTER_DATA_STATE.data;
  if (!data) { return; }
  document.getElementById('export-cluster-id').value = String(data.cluster.id);
  document.getElementById('export-month').value = pad2(data.filters.month);
  document.getElementById('export-year').value = String(data.filters.year);
  document.getElementById('export-store-id').value = CLUSTER_DATA_STATE.storeId;
  resetExportButton();
  showModal(exportModal);
}

function closeExportModal() {
  hideModal(exportModal);
  resetExportButton();
}

function handleExportSubmit() {
  exportSubmitButton.disabled = true;
  exportSubmitButton.innerHTML = EXPORT_SPINNER_HTML;
  setTimeout(closeExportModal, 1000);
}

/* - POS Sold modal - */
function openPosModal() {
  showModal(posModal);
  document.body.classList.add('overflow-hidden');
}

function closePosModal() {
  hideModal(posModal);
  document.body.classList.remove('overflow-hidden');
}

function getPosPayload() {
  let data = CLUSTER_DATA_STATE.data;
  return data && data.pos_modal_payload ? data.pos_modal_payload : [];
}

function findPosReportsByDate(isoDate) {
  let payload = getPosPayload();
  let matched = [];
  for (let i = 0; i < payload.length; i++) {
    if (payload[i].date === isoDate) { matched.push(payload[i]); }
  }
  return matched;
}

function countDistinctStores(reports) {
  let seen = [];
  for (let i = 0; i < reports.length; i++) {
    if (seen.indexOf(reports[i].store_id) === -1) { seen.push(reports[i].store_id); }
  }
  return seen.length;
}

function setPosCaption(reports) {
  if (!reports.length) {
    posCaption.textContent = 'No submitted POS sold data found for selected date';
    return;
  }
  let storeCount = countDistinctStores(reports);
  posCaption.textContent = storeCount > 1 ? 'Showing ' + reports[0].label + ' across ' + storeCount + ' stores' : 'Showing ' + reports[0].label;
}

function renderPosResults(reports) {
  posEmpty.classList.add('hidden');
  posNoRows.classList.add('hidden');
  posTableWrap.classList.add('hidden');

  if (!reports.length) {
    posEmpty.classList.remove('hidden');
    return;
  }

  let template = document.getElementById('tmpl-pos-row');
  let fragment = document.createDocumentFragment();
  let rowCount = 0;
  for (let i = 0; i < reports.length; i++) {
    let items = Array.isArray(reports[i].items) ? reports[i].items : [];
    for (let j = 0; j < items.length; j++) {
      let node = template.content.firstElementChild.cloneNode(true);
      setCell(node, 'store', reports[i].store_name || '');
      setCell(node, 'product', items[j].product_name || '');
      setCell(node, 'quantity', Number(items[j].quantity || 0).toLocaleString('en-US'));
      fragment.appendChild(node);
      rowCount++;
    }
  }

  if (rowCount === 0) {
    posNoRows.textContent = 'No POS sold rows found for ' + reports[0].label + '.';
    posNoRows.classList.remove('hidden');
    return;
  }
  posBody.replaceChildren(fragment);
  posTableWrap.classList.remove('hidden');
}

function setPosDayOptions(year, month, day) {
  let totalDays = new Date(year, month, 0).getDate();
  let safeDay = Math.min(day, totalDays);
  let fragment = document.createDocumentFragment();
  for (let d = 1; d <= totalDays; d++) {
    let option = document.createElement('option');
    option.value = String(d);
    option.textContent = String(d);
    fragment.appendChild(option);
  }
  posDaySelect.replaceChildren(fragment);
  posDaySelect.value = String(safeDay);
}

function applyPosFilter() {
  let year = parseInt(posYearSelect.value, 10);
  let month = parseInt(posMonthSelect.value, 10);
  let day = parseInt(posDaySelect.value, 10);
  let reports = findPosReportsByDate(year + '-' + pad2(month) + '-' + pad2(day));
  setPosCaption(reports);
  renderPosResults(reports);
}

function initPosFilters() {
  let payload = getPosPayload();
  let today = CLUSTER_DATA_STATE.data.today;
  let years = [];
  for (let i = 0; i < payload.length; i++) {
    let year = Number((payload[i].date || '').slice(0, 4));
    if (Number.isFinite(year) && year > 0 && years.indexOf(year) === -1) { years.push(year); }
  }
  if (years.length === 0) {
    for (let y = today.year - 2; y <= today.year + 2; y++) { years.push(y); }
  } else if (years.indexOf(today.year) === -1) {
    years.push(today.year);
  }
  years.sort(function(a, b) { return a - b; });

  let fragment = document.createDocumentFragment();
  for (let i = 0; i < years.length; i++) {
    let option = document.createElement('option');
    option.value = String(years[i]);
    option.textContent = String(years[i]);
    fragment.appendChild(option);
  }
  posYearSelect.replaceChildren(fragment);

  let baseYear = today.year;
  let baseMonth = today.month;
  let baseDay = today.day;
  if (payload.length && payload[0].date) {
    let parts = payload[0].date.split('-');
    if (parts.length === 3) {
      baseYear = parseInt(parts[0], 10);
      baseMonth = parseInt(parts[1], 10);
      baseDay = parseInt(parts[2], 10);
    }
  }
  posYearSelect.value = String(baseYear);
  posMonthSelect.value = String(baseMonth);
  setPosDayOptions(baseYear, baseMonth, baseDay);
  applyPosFilter();
}

function handlePosDatePartChange() {
  setPosDayOptions(parseInt(posYearSelect.value, 10), parseInt(posMonthSelect.value, 10), parseInt(posDaySelect.value, 10));
  applyPosFilter();
}

function handlePosLatest() {
  let payload = getPosPayload();
  if (!(payload.length && payload[0].date)) {
    applyPosFilter();
    return;
  }
  let parts = payload[0].date.split('-');
  if (parts.length !== 3) { return; }
  let year = parseInt(parts[0], 10);
  let month = parseInt(parts[1], 10);
  let day = parseInt(parts[2], 10);
  posYearSelect.value = String(year);
  posMonthSelect.value = String(month);
  setPosDayOptions(year, month, day);
  applyPosFilter();
}

/* - Loading - */
function buildSkeleton() {
  let cardTemplate = document.getElementById('tmpl-skeleton-card');
  let rowTemplate = document.getElementById('tmpl-skeleton-row');
  let cards = document.createDocumentFragment();
  let rows = document.createDocumentFragment();
  for (let i = 0; i < 8; i++) { cards.appendChild(cardTemplate.content.firstElementChild.cloneNode(true)); }
  for (let j = 0; j < 12; j++) { rows.appendChild(rowTemplate.content.firstElementChild.cloneNode(true)); }
  document.getElementById('skeleton-cards').replaceChildren(cards);
  document.getElementById('skeleton-rows').replaceChildren(rows);
}

function showSkeleton(visible) {
  document.getElementById('cluster-data-skeleton').classList.toggle('hidden', !visible);
  document.getElementById('cluster-data-content').classList.toggle('hidden', visible);
}

function renderAll() {
  CLUSTER_DATA_STATE.rows = buildPinnedRows();
  CLUSTER_DATA_STATE.salesRows = buildSalesRows();
  renderHeaderAndFilters();
  renderSummaryCells();
  renderOverviewTones();
  renderTable('sales', fillSalesRow, CLUSTER_DATA_STATE.salesRows);
  renderTable('aggregators', fillAggregatorsRow, CLUSTER_DATA_STATE.rows);
  renderTable('sbi', fillSbiRow, CLUSTER_DATA_STATE.rows);
  renderTable('cost', fillCostRow, CLUSTER_DATA_STATE.rows);
  renderTable('inventory', fillInventoryRow, CLUSTER_DATA_STATE.rows);
  initPosFilters();
  syncFullscreen();
}

function goToRedirect() {
  window.location.href = CLUSTER_DATA_STATE.redirectUrl;
}

function handleDataResponse(data) {
  showSkeleton(false);
  if (!data || data.type !== 'success') {
    toast.error((data && data.message) || 'Failed to load cluster data.');
    if (data && data.redirect) {
      CLUSTER_DATA_STATE.redirectUrl = data.redirect;
      setTimeout(goToRedirect, 1200);
    }
    return;
  }
  CLUSTER_DATA_STATE.data = data;
  renderAll();
}

function handleDataError(error) {
  showSkeleton(false);
  console.error(error);
  toast.error('Failed to load cluster data.');
}

function buildPageParams() {
  let params = new URLSearchParams();
  if (CLUSTER_DATA_INIT.clusterId) { params.set('cluster_id', String(CLUSTER_DATA_INIT.clusterId)); }
  if (CLUSTER_DATA_STATE.storeId) { params.set('store_id', CLUSTER_DATA_STATE.storeId); }
  params.set('month', monthSelect.value);
  params.set('year', yearSelect.value);
  return params;
}

function loadClusterData(shouldPush, silent) {
  let pageParams = buildPageParams();
  if (shouldPush) {
    history.pushState({ month: monthSelect.value, year: yearSelect.value }, '', '?' + pageParams.toString());
  }
  if (!silent) { showSkeleton(true); }
  let query = new URLSearchParams(pageParams.toString());
  query.set('store_scope', getStoreScope());
  fetch(CLUSTER_DATA_ROUTES.data + '?' + query.toString(), { credentials: 'same-origin', cache: 'no-store' })
    .then(readJsonResponse)
    .then(handleDataResponse)
    .catch(handleDataError);
}

function applyUrlToFilters() {
  let params = new URLSearchParams(window.location.search);
  monthSelect.value = pad2(parseInt(params.get('month') || CLUSTER_DATA_INIT.month, 10));
  yearSelect.value = String(params.get('year') || CLUSTER_DATA_INIT.year);
  CLUSTER_DATA_STATE.storeId = params.get('store_id') || CLUSTER_DATA_INIT.storeId || '';
}

function handleFilterSubmit(event) {
  event.preventDefault();
  CLUSTER_DATA_STATE.storeId = storeSelect.value;
  loadClusterData(true, false);
}

function handlePopState() {
  applyUrlToFilters();
  loadClusterData(false, false);
}

function handleStoreScopeChange() {
  CLUSTER_DATA_STATE.storeId = '';
  loadClusterData(false, false);
}

/* - Bind events - */
filterForm.addEventListener('submit', handleFilterSubmit);
window.addEventListener('popstate', handlePopState);
document.addEventListener('click', handleDocumentClick);
document.addEventListener('keydown', handleDocumentKeydown);
editModeToggle.addEventListener('click', handleEditModeToggle);
if (posOpenButton) posOpenButton.addEventListener('click', openPosModal);
posOverlay.addEventListener('click', closePosModal);
posCloseButton.addEventListener('click', closePosModal);
posApplyButton.addEventListener('click', applyPosFilter);
posLatestButton.addEventListener('click', handlePosLatest);
posYearSelect.addEventListener('change', handlePosDatePartChange);
posMonthSelect.addEventListener('change', handlePosDatePartChange);
posDaySelect.addEventListener('change', applyPosFilter);
approveOverlay.addEventListener('click', closeApproveModal);
approveCancelButton.addEventListener('click', closeApproveModal);
approveConfirmButton.addEventListener('click', confirmApprove);
editOverlay.addEventListener('click', closeEditModal);
editCancelButton.addEventListener('click', closeEditModal);
editSaveButton.addEventListener('click', saveEditValue);
editInput.addEventListener('input', updateEditPreview);
editInput.addEventListener('keydown', handleEditInputKeydown);
editConfirmOverlay.addEventListener('click', closeEditConfirmModal);
editConfirmCancelButton.addEventListener('click', closeEditConfirmModal);
editConfirmButton.addEventListener('click', confirmEdit);
exportOpenButton.addEventListener('click', openExportModal);
exportOverlay.addEventListener('click', closeExportModal);
exportCancelButton.addEventListener('click', closeExportModal);
exportForm.addEventListener('submit', handleExportSubmit);

/* - Start - */
exportForm.setAttribute('action', CLUSTER_DATA_ROUTES.export);
buildSkeleton();
applyUrlToFilters();
restoreTabState();
setEditMode(localStorage.getItem(EDIT_MODE_KEY) === 'true');
loadClusterData(false, false);
if (typeof monitorChangesHere === 'function') {
  monitorChangesHere('hasStoreScopeChanges', handleStoreScopeChange, 1000);
}
