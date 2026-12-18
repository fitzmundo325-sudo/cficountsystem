let DB = {
  cluster: null,
  role: '',
  adminShell: false,
  forceClusterSidebar: false,
  canApprove: false,
  stores: [],
  products: [],
  buffersMap: {},
  pendingApprovals: [],
  approvalHistory: [],
  pendingApprovalCounts: {},
  selectedApprovalStoreId: null,
  activeView: 'dashboard'
};
let CLUSTER_ID = '';
let VIEW_RENDERERS = {};

/* - Helpers - */

function cloneTemplate(templateId){
  return document.getElementById(templateId).content.firstElementChild.cloneNode(true);
}

function getCell(root, name){
  return root.querySelector('[data-cell="' + name + '"]');
}

function setCell(root, name, value){
  let element = getCell(root, name);
  if(element) element.textContent = value;
}

function getStoreScope(){
  try{
    return localStorage.getItem('storeScope') || 'official';
  }catch(error){
    return 'official';
  }
}

function getUrlParams(){
  return new URLSearchParams(window.location.search);
}

function syncOracleUrl(tab){
  let params = getUrlParams();
  let dateValue = document.getElementById('dateInput').value;
  if(DB.adminShell && CLUSTER_ID) params.set('cluster_id', CLUSTER_ID);
  if(dateValue) params.set('date', dateValue);
  if(tab && tab !== 'dashboard') params.set('tab', tab); else params.delete('tab');
  history.pushState({tab: tab || 'dashboard'}, '', window.location.pathname + '?' + params.toString());
}

/* - Data loading - */

async function loadOracleData(){
  let refreshBtn = document.getElementById('oracleRefreshBtn');
  let urlParams = getUrlParams();
  let params = new URLSearchParams();
  let clusterParam = urlParams.get('cluster_id');
  let dateValue = document.getElementById('dateInput').value || urlParams.get('date') || '';
  if(clusterParam) params.set('cluster_id', clusterParam);
  if(dateValue) params.set('date', dateValue);
  params.set('store_scope', getStoreScope());
  if(refreshBtn) refreshBtn.disabled = true;

  try{
    let response = await fetch(ORACLE_ROUTES.data + '?' + params.toString(), {cache: 'no-store'});
    let data = await response.json();
    if(data.type !== 'success'){
      toast.error(data.message || 'Could not load Oracle.');
      if(data.redirect_url){
        setTimeout(redirectFromOracle, 1500, data.redirect_url);
      }
      document.getElementById('oracleLoading').textContent = data.message || 'Could not load Oracle.';
      return;
    }
    applyOracleData(data);
  }catch(error){
    toast.error('Could not load Oracle.');
    document.getElementById('oracleLoading').textContent = 'Could not load Oracle.';
  }finally{
    if(refreshBtn) refreshBtn.disabled = false;
  }
}

function redirectFromOracle(url){
  window.location.href = url;
}

function applyOracleData(data){
  DB.cluster = data.cluster;
  DB.role = data.role;
  DB.adminShell = Boolean(data.admin_shell);
  DB.forceClusterSidebar = Boolean(data.force_cluster_sidebar);
  DB.canApprove = Boolean(data.can_approve);
  DB.stores = data.stores || [];
  DB.products = data.products || [];
  DB.buffersMap = data.buffers_map || {};
  DB.pendingApprovals = data.pending_approvals || [];
  DB.approvalHistory = data.approval_history || [];
  CLUSTER_ID = data.cluster.id;

  document.getElementById('dateInput').value = data.selected_date;
  document.getElementById('oracleClusterName').textContent = data.cluster.name;
  document.getElementById('oracleCrumbRoot').textContent = DB.adminShell ? 'Admin' : 'Cluster Manager';
  document.title = 'Oracle - ' + data.cluster.name;

  let showBack = ['Superadmin', 'General Manager', 'Area Manager'].indexOf(DB.role) !== -1 && DB.forceClusterSidebar;
  document.getElementById('oracleBackToClustersWrap').classList.toggle('hidden', !showBack);
  document.getElementById('oracleLoading').classList.add('hidden');

  recountPendingApprovals();
  navigate(DB.activeView, DB.selectedApprovalStoreId, true);
}

function recountPendingApprovals(){
  DB.pendingApprovalCounts = {};
  DB.pendingApprovals.forEach(function(order){
    let storeId = Number(order.storeId);
    DB.pendingApprovalCounts[storeId] = (DB.pendingApprovalCounts[storeId] || 0) + 1;
  });
}

/* - Navigation - */

function navigate(id, storeId, skipPush){
  let view = document.getElementById('view-' + id);
  if(!view) return;
  if(id === 'approvals') DB.selectedApprovalStoreId = (storeId === null || storeId === undefined) ? null : Number(storeId);
  DB.activeView = id;
  document.querySelectorAll('.view').forEach(function(v){ v.classList.remove('active'); });
  view.classList.add('active', 'fade-up');
  setTimeout(function(){ view.classList.remove('fade-up'); }, 300);

  let breadcrumbBack = document.getElementById('oracleBreadcrumbBack');
  if(breadcrumbBack){
    breadcrumbBack.classList.toggle('hidden', ['approvals', 'store-performance'].indexOf(id) === -1);
  }
  if(!skipPush) syncOracleUrl(id);
  let renderer = VIEW_RENDERERS[id];
  if(renderer) renderer();
}

function navigateStoreApprovals(storeId){
  navigate('approvals', storeId);
}

function updateDate(){
  let dateValue = document.getElementById('dateInput').value;
  if(!dateValue) return;
  syncOracleUrl(DB.activeView);
  loadOracleData();
}

/* - Dashboard - */

function buildStoreOrderFormUrl(storeId){
  let base = ORACLE_ROUTES.storeOrderForm.replace('987654321', String(storeId));
  let url = new URL(base, window.location.origin);
  url.searchParams.set('cluster_id', CLUSTER_ID);
  url.searchParams.set('date', document.getElementById('dateInput').value);
  return url.pathname + url.search;
}

function renderDashboard(){
  let grid = document.getElementById('store-grid');
  let empty = document.getElementById('store-grid-empty');
  grid.replaceChildren();
  empty.classList.toggle('hidden', DB.stores.length > 0);

  DB.stores.forEach(function(store){
    let card = cloneTemplate('tmpl-store-card');
    card.setAttribute('data-store-id', store.id);
    card.setAttribute('data-store-name', store.name);
    setCell(card, 'name', store.name);
    setCell(card, 'id', store.id);
    setCell(card, 'address', store.address);
    getCell(card, 'address-row').classList.toggle('hidden', !store.address);
    getCell(card, 'no-address-row').classList.toggle('hidden', Boolean(store.address));
    getCell(card, 'oracle-link').setAttribute('href', buildStoreOrderFormUrl(store.id));
    grid.appendChild(card);
  });
  updateApprovalsBadge();
}

function updateApprovalsBadge(){
  document.querySelectorAll('#store-grid [data-store-id]').forEach(function(card){
    let storeId = Number(card.getAttribute('data-store-id'));
    let count = Number(DB.pendingApprovalCounts[storeId] || 0);
    let badge = getCell(card, 'approval-count');
    badge.textContent = count;
    badge.classList.toggle('hidden', count <= 0);
  });
}

function handleStoreGridClick(event){
  let button = event.target.closest('[data-action]');
  if(!button) return;
  let card = button.closest('[data-store-id]');
  if(!card) return;
  let storeId = Number(card.getAttribute('data-store-id'));
  let action = button.getAttribute('data-action');
  if(action === 'approvals') navigateStoreApprovals(storeId);
  if(action === 'performance') navigate('store-performance');
  if(action === 'daily-averages') openStoreDailyAverages(storeId, card.getAttribute('data-store-name'));
}

/* - Approvals - */

function renderApprovals(){
  let tbody = document.getElementById('approvals-tbody');
  let approvals = DB.pendingApprovals;
  tbody.replaceChildren();
  if(DB.selectedApprovalStoreId !== null){
    approvals = approvals.filter(function(a){ return Number(a.storeId) === DB.selectedApprovalStoreId; });
  }
  if(!approvals.length){
    tbody.appendChild(cloneTemplate('tmpl-approvals-empty'));
    return;
  }

  [...approvals].sort(function(a, b){ return new Date(b.timestamp) - new Date(a.timestamp); }).forEach(function(a){
    let row = cloneTemplate('tmpl-approval-row');
    let variance = a.suggested > 0 ? Math.round((a.finalOrder - a.suggested) / a.suggested * 100) : 0;
    let varianceColor = variance > 20 ? ORACLE_UI.varianceHigh : variance < -20 ? ORACLE_UI.varianceLow : ORACLE_UI.varianceFlat;
    let varianceBg = variance > 0 ? ORACLE_UI.variancePositiveBg : ORACLE_UI.varianceNegativeBg;
    let reason = variance > 0 ? variance + '% above suggested' : Math.abs(variance) + '% below suggested';
    let timeLabel = new Date(a.timestamp).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});

    row.setAttribute('data-order-id', a.id);
    setCell(row, 'order-date', a.orderDate);
    setCell(row, 'order-time', timeLabel);
    setCell(row, 'delivery-date', a.deliveryDate || '');
    setCell(row, 'store-name', a.storeName);
    setCell(row, 'store-id', a.storeId);
    setCell(row, 'product-name', a.productName);
    setCell(row, 'product-id', a.productId);
    setCell(row, 'reason', 'Reason: ' + a.finalOrder + ' requested vs ' + a.suggested + ' suggested (' + reason + '; range ' + a.minSug + '–' + a.maxSug + ')');
    setCell(row, 'min', a.minSug);
    setCell(row, 'suggested', a.suggested);
    setCell(row, 'max', a.maxSug);
    setCell(row, 'final', a.finalOrder);
    setCell(row, 'total', '₱' + Number(a.totalCost).toLocaleString());
    setCell(row, 'manager', a.manager);
    setCell(row, 'variance', (variance > 0 ? '+' : '') + variance + '%');
    getCell(row, 'variance').className = ORACLE_UI.varianceBase + ' ' + varianceColor + ' ' + varianceBg;

    if(!DB.canApprove){
      getCell(row, 'actions').classList.add('hidden');
      getCell(row, 'read-only').classList.remove('hidden');
    }
    tbody.appendChild(row);
  });
}

function handleApprovalsClick(event){
  let button = event.target.closest('[data-action]');
  if(!button) return;
  let row = button.closest('[data-order-id]');
  if(!row) return;
  let orderId = Number(row.getAttribute('data-order-id'));
  let action = button.getAttribute('data-action');
  if(action === 'approve') decideOracleOrder(orderId, 'approve', row);
  if(action === 'reject') decideOracleOrder(orderId, 'reject', row);
}

async function decideOracleOrder(id, decision, row){
  if(!DB.canApprove) return;
  let order = DB.pendingApprovals.find(function(item){ return Number(item.id) === Number(id); });
  if(!order) return;
  let buttons = row ? row.querySelectorAll('[data-action]') : [];
  buttons.forEach(function(b){ b.disabled = true; });

  try{
    let url = ORACLE_ROUTES.decision.replace('987654321', encodeURIComponent(id));
    let response = await fetch(url, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({decision: decision})
    });
    let result = await response.json();
    let succeeded = response.ok && (result.ok || result.type === 'success');
    if(!succeeded) throw new Error(result.error || result.message || 'Could not update this order.');

    DB.pendingApprovals = DB.pendingApprovals.filter(function(item){ return Number(item.id) !== Number(id); });
    order.status = result.status;
    order.reviewer = result.reviewer;
    order.reviewedAt = result.reviewedAt;
    DB.approvalHistory.unshift(order);
    recountPendingApprovals();
    updateApprovalsBadge();
    renderApprovals();
    renderClusterDashboard();
    renderStorePerformance();
    toast.success('Order from ' + order.storeName + ' ' + (decision === 'approve' ? 'approved' : 'rejected') + ' by ' + result.reviewer + '.');
  }catch(error){
    buttons.forEach(function(b){ b.disabled = false; });
    toast.error(error.message || 'Unable to save approval decision.');
  }
}

/* - Cluster dashboard - */

function renderClusterDashboard(){
  document.getElementById('kpi-pending').textContent = DB.pendingApprovals.length;
  document.getElementById('kpi-approved').textContent = DB.approvalHistory.length;
  document.getElementById('kpi-stores').textContent = DB.stores.length;
  document.getElementById('kpi-products').textContent = DB.products.length;
}

/* - Store performance - */

function renderStorePerformance(){
  let tbody = document.getElementById('store-performance-tbody');
  tbody.replaceChildren();
  if(!DB.stores.length){
    tbody.appendChild(cloneTemplate('tmpl-performance-empty'));
    return;
  }

  DB.stores.forEach(function(store, index){
    let row = cloneTemplate('tmpl-performance-row');
    let approved = DB.approvalHistory.filter(function(a){ return a.storeId === store.id; });
    let pending = DB.pendingApprovals.filter(function(a){ return a.storeId === store.id; });
    setCell(row, 'name', store.name);
    setCell(row, 'manager', 'Manager ' + (index + 1));
    setCell(row, 'approved', approved.length);
    setCell(row, 'pending', pending.length);
    getCell(row, 'pending').className = ORACLE_UI.pendingBase + ' ' + (pending.length > 0 ? ORACLE_UI.pendingActive : ORACLE_UI.pendingIdle);
    setCell(row, 'rejection-rate', '0%');
    tbody.appendChild(row);
  });
}

/* - Store daily averages modal - */

function closeStoreDailyAverages(){
  let modal = document.getElementById('store-daily-averages-modal');
  if(!modal) return;
  modal.classList.add('hidden');
  modal.setAttribute('aria-hidden', 'true');
  document.documentElement.classList.remove('overflow-hidden');
}

function averageNumber(value){
  return Number(value || 0).toLocaleString('en-PH', {minimumFractionDigits: 1, maximumFractionDigits: 1});
}

function averageMoney(value){
  return '₱' + Number(value || 0).toLocaleString('en-PH', {maximumFractionDigits: 0});
}

function averageDateLabel(value, includeYear){
  let options = {month: 'short', day: 'numeric'};
  if(includeYear) options.year = 'numeric';
  return new Date(value + 'T00:00:00').toLocaleDateString('en-PH', options);
}

function averageDateKey(value){
  return value.getFullYear() + '-' + String(value.getMonth() + 1).padStart(2, '0') + '-' + String(value.getDate()).padStart(2, '0');
}

function renderStoreWeeklyAverages(data){
  let container = document.getElementById('store-daily-averages-weekly-container');
  let products = data.products || [];
  let sales = data.pos_sales_data || {};
  let bulkProducts = data.bulk_order_product_data || {};
  let bulkWeeks = data.bulk_order_weeks || [];
  let displayedDays = [1, 2, 3, 4, 5, 6, 0];
  let weekdayNames = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  let weekColors = [
    {header: 'bg-amber-800', cell: 'bg-amber-50 text-amber-900'},
    {header: 'bg-sky-800', cell: 'bg-sky-50 text-sky-900'},
    {header: 'bg-emerald-800', cell: 'bg-emerald-50 text-emerald-900'},
    {header: 'bg-rose-800', cell: 'bg-rose-50 text-rose-900'}
  ];
  let start = new Date(data.period_start + 'T00:00:00');
  container.replaceChildren();

  for(let weekIndex = 0; weekIndex < 4; weekIndex++){
    let weekStart = new Date(start);
    weekStart.setDate(weekStart.getDate() + weekIndex * 7);
    let weekEnd = new Date(weekStart);
    weekEnd.setDate(weekEnd.getDate() + 6);
    let weekSales = sales;
    let dailyTotals = displayedDays.map(function(){ return 0; });
    let weekUnits = 0;
    let weekRevenue = 0;

    let card = document.createElement('section');
    card.className = 'overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm';
    let header = document.createElement('div');
    header.className = 'flex flex-wrap items-center justify-between gap-2 px-5 py-3 text-white ' + weekColors[weekIndex].header;
    let heading = document.createElement('div');
    heading.className = 'text-sm font-bold';
    heading.textContent = 'Week ' + (weekIndex + 1) + ' (' + averageDateLabel(averageDateKey(weekStart)) + ' – ' + averageDateLabel(averageDateKey(weekEnd)) + ')';
    let weekMeta = bulkWeeks[weekIndex] || {};
    let headerTotals = document.createElement('div');
    headerTotals.className = 'text-xs text-white/90';
    let weekBadge = document.createElement('span');
    weekBadge.className = weekMeta.has_bulk_order ? 'rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800' : 'rounded-full bg-white/10 px-2 py-0.5 text-[10px] font-semibold text-white/80';
    weekBadge.textContent = weekMeta.has_bulk_order ? 'Bulk Order' : 'No Bulk Order';
    let headingGroup = document.createElement('div');
    headingGroup.className = 'flex flex-wrap items-center gap-2';
    headingGroup.append(heading, weekBadge);
    header.append(headingGroup, headerTotals);
    card.appendChild(header);

    let scroll = document.createElement('div');
    scroll.className = 'overflow-x-auto';
    let table = document.createElement('table');
    table.className = 'w-full min-w-[1100px] table-fixed border-collapse text-xs';
    let thead = document.createElement('thead');
    thead.className = 'bg-slate-100 text-slate-600';
    let headerRow = document.createElement('tr');
    let headers = ['Product'].concat(weekdayNames, ['Total', 'Revenue']);
    headers.forEach(function(label, index){
      let th = document.createElement('th');
      th.className = 'border-l border-slate-200 px-3 py-2 ' + (index === 0 ? 'w-[190px] text-left' : 'text-center');
      th.textContent = label;
      headerRow.appendChild(th);
    });
    thead.appendChild(headerRow);
    let tbody = document.createElement('tbody');
    tbody.className = 'divide-y divide-slate-100';

    products.forEach(function(product){
      let row = document.createElement('tr');
      row.className = 'hover:bg-slate-50';
      let nameCell = document.createElement('td');
      nameCell.className = 'px-3 py-2 font-semibold text-slate-800';
      let name = document.createElement('div');
      name.textContent = product.name || 'Unnamed product';
      let category = document.createElement('div');
      category.className = 'text-[10px] font-normal text-slate-400';
      category.textContent = product.category || '';
      nameCell.append(name, category);
      row.appendChild(nameCell);
      let productUnits = 0;

      displayedDays.forEach(function(dayIndex, columnIndex){
        let qty = Number(weekSales[String(product.id)]?.[weekIndex]?.[dayIndex]) || 0;
        let bulkRaw = bulkProducts[String(product.id)]?.[weekIndex]?.[dayIndex];
        let bulkQty = Number(typeof bulkRaw === 'object' ? bulkRaw?.qty : bulkRaw) || 0;
        productUnits += qty;
        dailyTotals[columnIndex] += qty;
        let cell = document.createElement('td');
        cell.className = 'border-l border-slate-200 px-2 py-2 text-center';
        let value = document.createElement('span');
        value.className = 'inline-flex min-w-10 items-center justify-center rounded-md px-2 py-1 font-semibold ' + weekColors[weekIndex].cell;
        value.textContent = Number(qty).toLocaleString('en-PH');
        cell.appendChild(value);
        if(bulkQty > 0){
          let tags = document.createElement('div');
          tags.className = 'mt-1 flex flex-wrap justify-center gap-1 text-[9px]';
          let posTag = document.createElement('span');
          posTag.className = 'rounded-full bg-sky-100 px-1.5 py-0.5 font-bold text-sky-800';
          posTag.textContent = 'POS ' + Math.max(qty - bulkQty, 0);
          let bulkTag = document.createElement('span');
          bulkTag.className = 'rounded-full bg-amber-100 px-1.5 py-0.5 font-bold text-amber-800';
          bulkTag.textContent = 'BO ' + bulkQty;
          tags.append(posTag, bulkTag);
          cell.appendChild(tags);
        }
        row.appendChild(cell);
      });

      let totalCell = document.createElement('td');
      totalCell.className = 'border-l border-slate-200 px-3 py-2 text-center font-bold text-slate-700';
      totalCell.textContent = Number(productUnits).toLocaleString('en-PH');
      row.appendChild(totalCell);
      let revenue = productUnits * Number(product.selling_price || 0);
      weekUnits += productUnits;
      weekRevenue += revenue;
      let revenueCell = document.createElement('td');
      revenueCell.className = 'border-l border-slate-200 px-3 py-2 text-center font-semibold text-amber-700';
      revenueCell.textContent = averageMoney(revenue);
      row.appendChild(revenueCell);
      tbody.appendChild(row);
    });

    let tfoot = document.createElement('tfoot');
    let footRow = document.createElement('tr');
    footRow.className = 'font-bold text-white ' + weekColors[weekIndex].header;
    let footLabel = document.createElement('td');
    footLabel.className = 'px-3 py-2';
    footLabel.textContent = 'Day Total';
    footRow.appendChild(footLabel);
    displayedDays.forEach(function(dayIndex, columnIndex){
      let cell = document.createElement('td');
      cell.className = 'border-l border-white/20 px-2 py-2 text-center';
      cell.textContent = Number(dailyTotals[columnIndex]).toLocaleString('en-PH');
      footRow.appendChild(cell);
    });
    let unitsCell = document.createElement('td');
    unitsCell.className = 'border-l border-white/20 px-3 py-2 text-center';
    unitsCell.textContent = Number(weekUnits).toLocaleString('en-PH');
    footRow.appendChild(unitsCell);
    let revenueTotalCell = document.createElement('td');
    revenueTotalCell.className = 'border-l border-white/20 px-3 py-2 text-center';
    revenueTotalCell.textContent = averageMoney(weekRevenue);
    footRow.appendChild(revenueTotalCell);
    tfoot.appendChild(footRow);
    table.append(thead, tbody, tfoot);
    scroll.appendChild(table);
    card.appendChild(scroll);
    headerTotals.textContent = 'Units: ' + Number(weekUnits).toLocaleString('en-PH') + ' | Rev: ' + averageMoney(weekRevenue) + (weekMeta.has_bulk_order ? ' | Bulk: ' + averageMoney(weekMeta.sales || 0) + ' / TC ' + Number(weekMeta.tc || 0).toLocaleString('en-PH') : '');
    container.appendChild(card);
  }
}

function renderStoreAverageSummary(data){
  let body = document.getElementById('store-daily-averages-body');
  let foot = document.getElementById('store-daily-averages-foot');
  let sales = data.pos_sales_data || {};
  let products = data.products || [];
  let weekdays = [1, 2, 3, 4, 5, 6, 0];
  let dayUnits = weekdays.map(function(){ return 0; });
  let dayRevenue = weekdays.map(function(){ return 0; });

  let averagesByProduct = products.map(function(product){
    let weeks = sales[String(product.id)] || [];
    let averages = weekdays.map(function(dayIndex){
      return weeks.reduce(function(sum, week){ return sum + (Number(week?.[dayIndex]) || 0); }, 0) / 4;
    });
    let revenues = averages.map(function(value){ return value * Number(product.selling_price || 0); });
    averages.forEach(function(value, index){
      dayUnits[index] += value;
      dayRevenue[index] += revenues[index];
    });
    return {
      product: product,
      averages: averages,
      revenues: revenues,
      totalAverage: averages.reduce(function(sum, value){ return sum + value; }, 0),
      totalRevenue: revenues.reduce(function(sum, value){ return sum + value; }, 0)
    };
  });
  let totalRevenue = dayRevenue.reduce(function(sum, value){ return sum + value; }, 0);
  body.replaceChildren();

  averagesByProduct.forEach(function(item){
    let product = item.product;
    let row = document.createElement('tr');
    row.className = 'hover:bg-slate-50';
    let nameCell = document.createElement('td');
    nameCell.className = 'px-3 py-2.5';
    let name = document.createElement('div');
    name.className = 'font-semibold text-slate-800';
    name.textContent = product.name || 'Unnamed product';
    let category = document.createElement('div');
    category.className = 'text-[10px] text-slate-400';
    category.textContent = product.category || '';
    nameCell.append(name, category);
    row.appendChild(nameCell);

    item.averages.forEach(function(average, index){
      let cell = document.createElement('td');
      cell.className = 'px-3 py-2.5 text-center';
      let avg = document.createElement('div');
      avg.className = 'font-bold text-slate-800';
      avg.textContent = averageNumber(average);
      let share = document.createElement('div');
      share.className = 'text-[9px] font-semibold text-purple-500';
      share.textContent = (dayRevenue[index] > 0 ? (item.revenues[index] / dayRevenue[index] * 100).toFixed(1) : '0.0') + '%';
      let revenue = document.createElement('div');
      revenue.className = 'text-[9px] font-medium text-emerald-600';
      revenue.textContent = averageMoney(item.revenues[index]);
      cell.append(avg, share, revenue);
      row.appendChild(cell);
    });

    let totalCell = document.createElement('td');
    totalCell.className = 'px-3 py-2.5 text-center';
    let total = document.createElement('div');
    total.className = 'font-bold text-sky-600';
    total.textContent = averageNumber(item.totalAverage);
    let totalShare = document.createElement('div');
    totalShare.className = 'text-[9px] text-slate-500';
    totalShare.textContent = (totalRevenue > 0 ? (item.totalRevenue / totalRevenue * 100).toFixed(1) : '0.0') + '%';
    let totalRevenueLabel = document.createElement('div');
    totalRevenueLabel.className = 'text-[9px] text-emerald-600';
    totalRevenueLabel.textContent = averageMoney(item.totalRevenue);
    totalCell.append(total, totalShare, totalRevenueLabel);
    row.appendChild(totalCell);
    body.appendChild(row);
  });

  let footerRow = document.createElement('tr');
  let label = document.createElement('td');
  label.className = 'px-3 py-2.5 font-bold text-slate-800';
  label.textContent = 'All Products';
  footerRow.appendChild(label);
  dayUnits.forEach(function(average, index){
    let cell = document.createElement('td');
    cell.className = 'px-3 py-2.5 text-center';
    let avg = document.createElement('div');
    avg.className = 'font-bold text-slate-800';
    avg.textContent = averageNumber(average);
    let revenue = document.createElement('div');
    revenue.className = 'text-[9px] text-emerald-600';
    revenue.textContent = averageMoney(dayRevenue[index]);
    cell.append(avg, revenue);
    footerRow.appendChild(cell);
  });
  let totalCell = document.createElement('td');
  totalCell.className = 'px-3 py-2.5 text-center';
  let totalAverage = document.createElement('div');
  totalAverage.className = 'font-bold text-sky-700';
  totalAverage.textContent = averageNumber(dayUnits.reduce(function(sum, value){ return sum + value; }, 0));
  let totalRevenueLabel = document.createElement('div');
  totalRevenueLabel.className = 'text-[9px] text-emerald-600';
  totalRevenueLabel.textContent = averageMoney(totalRevenue);
  totalCell.append(totalAverage, totalRevenueLabel);
  footerRow.appendChild(totalCell);
  foot.replaceChildren(footerRow);
}

async function openStoreDailyAverages(storeId, storeName){
  let modal = document.getElementById('store-daily-averages-modal');
  let title = document.getElementById('store-daily-averages-title');
  let period = document.getElementById('store-daily-averages-period');
  let body = document.getElementById('store-daily-averages-body');
  let foot = document.getElementById('store-daily-averages-foot');
  let weekly = document.getElementById('store-daily-averages-weekly-container');
  let count = document.getElementById('store-daily-averages-count');
  if(!modal || !body || !foot || !weekly) return;

  title.textContent = storeName + ' Daily Averages';
  period.textContent = 'Loading the latest four weeks of POS sales…';
  body.innerHTML = '<tr><td colspan="9" class="px-4 py-12 text-center text-slate-500">Loading averages…</td></tr>';
  foot.replaceChildren();
  weekly.replaceChildren();
  count.textContent = '';
  modal.classList.remove('hidden');
  modal.setAttribute('aria-hidden', 'false');
  document.documentElement.classList.add('overflow-hidden');
  modal.querySelector('[aria-label="Close daily averages"]')?.focus();

  try{
    let params = new URLSearchParams({store_id: String(storeId), cluster_id: String(CLUSTER_ID)});
    let selectedDate = document.getElementById('dateInput')?.value;
    if(selectedDate) params.set('date', selectedDate);
    let response = await fetch(ORACLE_ROUTES.dailyAverages + '?' + params.toString(), {cache: 'no-store'});
    let data = await response.json();
    if(!response.ok || data.type !== 'success') throw new Error(data.message || 'Could not load store averages.');

    period.textContent = 'Average POS units by weekday · ' + averageDateLabel(data.period_start, true) + ' – ' + averageDateLabel(data.anchor_date, true);
    renderStoreWeeklyAverages(data);
    renderStoreAverageSummary(data);
    count.textContent = (data.products || []).length + ' products · Weeks 1–4';
    if(!(data.products || []).length){
      body.innerHTML = '<tr><td colspan="9" class="px-4 py-12 text-center text-slate-500">No products are available for this store.</td></tr>';
      foot.replaceChildren();
      weekly.innerHTML = '<div class="rounded-xl border border-slate-200 bg-white px-4 py-8 text-center text-slate-500">No product data is available.</div>';
    }
  }catch(error){
    body.replaceChildren();
    let errorRow = document.createElement('tr');
    let errorCell = document.createElement('td');
    errorCell.colSpan = 9;
    errorCell.className = 'px-4 py-12 text-center text-rose-600';
    errorCell.textContent = error.message || 'Could not load store averages.';
    errorRow.appendChild(errorCell);
    body.appendChild(errorRow);
    period.textContent = 'Unable to retrieve this store’s averages.';
  }
}

/* - Event handlers - */

function handleBreadcrumbBack(){
  navigate('dashboard');
}

function handleDateKeypress(event){
  if(event.key === 'Enter') updateDate();
}

function handleOracleKeydown(event){
  if(event.key === 'Escape') closeStoreDailyAverages();
}

function handleDailyAveragesBackdropClick(event){
  if(event.target === event.currentTarget) closeStoreDailyAverages();
}

function handlePopState(){
  let tab = getUrlParams().get('tab');
  navigate(ORACLE_ALLOWED_TABS.indexOf(tab) !== -1 ? tab : 'dashboard', null, true);
}

function handleStoreScopeChange(){
  loadOracleData();
}

/* - Init - */

VIEW_RENDERERS = {
  'dashboard': renderDashboard,
  'approvals': renderApprovals,
  'cluster-dashboard': renderClusterDashboard,
  'store-performance': renderStorePerformance
};

function initOracle(){
  let initialDate = getUrlParams().get('date');
  let initialTab = getUrlParams().get('tab');
  let initialCluster = getUrlParams().get('cluster_id');
  if(initialDate) document.getElementById('dateInput').value = initialDate;
  if(initialCluster) CLUSTER_ID = initialCluster;
  DB.activeView = ORACLE_ALLOWED_TABS.indexOf(initialTab) !== -1 ? initialTab : 'dashboard';
  loadOracleData();
  if(typeof monitorChangesHere === 'function'){
    monitorChangesHere('hasStoreScopeChanges', handleStoreScopeChange, 1000);
  }
}

document.getElementById('oracleRefreshBtn').addEventListener('click', updateDate);
document.getElementById('dateInput').addEventListener('keypress', handleDateKeypress);
document.getElementById('oracleBreadcrumbBack').addEventListener('click', handleBreadcrumbBack);
document.getElementById('store-grid').addEventListener('click', handleStoreGridClick);
document.getElementById('approvals-tbody').addEventListener('click', handleApprovalsClick);
document.getElementById('storeDailyAveragesClose').addEventListener('click', closeStoreDailyAverages);
document.getElementById('store-daily-averages-modal').addEventListener('click', handleDailyAveragesBackdropClick);
document.addEventListener('keydown', handleOracleKeydown);
window.addEventListener('popstate', handlePopState);

initOracle();
