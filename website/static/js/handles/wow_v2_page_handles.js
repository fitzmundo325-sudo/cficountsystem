(function () {
  const init = window.__WOW_V2_INIT || {};
  const state = {
    clusterId: init.clusterId || '',
    areaId: init.areaId || '',
    date: init.date || '',
    storeId: init.storeId || '',
    storeScope: init.storeScope || '',
    activeCategory: '',
    activeTab: 'matrix',
    eiPeso: 0,
    nextDayTgt: 0,
    data: null,
  };

  function byId(id) {
    return document.getElementById(id);
  }

  function esc(val) {
    return String(val ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function fmtInt(n) {
    const num = Math.round(Number(n) || 0);
    return num ? num.toLocaleString() : '';
  }

  function fmtPeso(n) {
    const num = Math.round(Number(n) || 0);
    return num ? num.toLocaleString() : '';
  }

  function buildParams() {
    const params = new URLSearchParams();
    if (state.clusterId) params.set('cluster_id', state.clusterId);
    if (state.areaId) params.set('area_id', state.areaId);
    if (state.date) params.set('date', state.date);
    if (state.storeId) params.set('store_id', state.storeId);
    if (state.storeScope) params.set('store_scope', state.storeScope);
    return params;
  }

  function updateExportLink() {
    const btn = byId('wowExportBtn');
    if (btn) btn.href = '/cluster-manager/wow/export?' + buildParams().toString();
  }

  function setLoading(isLoading) {
    const badge = byId('wowLoadingBadge');
    const main = byId('main-content');
    if (badge) badge.classList.toggle('hidden', !isLoading);
    if (main) main.classList.toggle('opacity-60', isLoading);
  }

  function renderKpis(data) {
    const ck = data.cluster_kpis || {};
    state.eiPeso = Number(ck.ei_peso || 0);
    state.nextDayTgt = Number(ck.next_day_tgt || 0);

    byId('wowNextDelDisplay').textContent = data.filters.next_date_display || '-';
    byId('wowConsoDateDisplay').textContent = data.filters.date_display || '-';

    byId('wowKpiActual').textContent = Math.round(Number(ck.actual || 0)).toLocaleString();
    const actualSub = byId('wowKpiActualSub');
    if (ck.vs_tgt_pct !== null && ck.vs_tgt_pct !== undefined) {
      const pct = Number(ck.vs_tgt_pct);
      actualSub.textContent = (pct >= 0 ? '+' : '') + pct.toFixed(1) + '% vs Tgt';
      actualSub.className = 'text-[11px] font-semibold ' + (pct >= 0 ? 'text-emerald-600' : 'text-rose-600');
    } else {
      actualSub.textContent = 'Tgt: ' + Math.round(Number(ck.target || 0)).toLocaleString();
      actualSub.className = 'text-[11px] font-semibold text-slate-500';
    }

    byId('wowKpiEiPeso').textContent = Math.round(state.eiPeso).toLocaleString();
    byId('wowKpiDelTom').textContent = Math.round(Number(ck.delivery_tom || 0)).toLocaleString();
    byId('wowKpiNextTgt').textContent = 'Next Tgt: ' + Math.round(state.nextDayTgt).toLocaleString();

    updateVarianceCard(Number(ck.variance_peso || 0));

    byId('wowKpiWastage').textContent = Math.round(Number(ck.wastage_peso || 0)).toLocaleString();
    byId('wowKpiWastagePct').textContent = Number(ck.wastage_pct || 0).toFixed(2) + '% of Sales';
  }

  function updateVarianceCard(variance) {
    const varEl = byId('wowKpiVariance');
    const varCard = byId('wowKpiVarianceCard');
    if (varEl) {
      varEl.textContent = (variance > 0 ? '+' : '') + Math.round(variance).toLocaleString();
      varEl.classList.toggle('text-amber-800', variance > 0);
      varEl.classList.toggle('text-emerald-800', variance <= 0);
    }
    if (varCard) {
      varCard.classList.toggle('bg-amber-50', variance > 0);
      varCard.classList.toggle('border-amber-200', variance > 0);
      varCard.classList.toggle('bg-emerald-50', variance <= 0);
      varCard.classList.toggle('border-emerald-200', variance <= 0);
    }
  }

  function renderConso(data) {
    const labels = data.labels || {};
    byId('wowConsoD5Hdr').textContent = labels.d5 || '-';
    byId('wowConsoD4Hdr').textContent = labels.d4 || '-';
    byId('wowConsoD3Hdr').textContent = labels.d3 || '-';
    byId('wowTblD2Hdr').textContent = labels.d2 || '-';
    byId('wowTblD5Hdr').textContent = labels.d5 || '-';
    byId('wowTblD4Hdr').textContent = labels.d4 || '-';
    byId('wowTblD3Hdr').textContent = labels.d3 || '-';
    byId('wowAlertsD3Label').textContent = labels.d3 || '-';
    byId('wowAlertsThD3').textContent = labels.d3 || '-';
    byId('wowAlertsThD3Stores').textContent = labels.d3 || '-';

    const conso = data.cluster_conso || {};
    const keys = ['GREETING CAKES', 'ROLLS', 'PREMIUM', 'TOTAL CAKES', 'PBD'];
    byId('wowConsoBody').innerHTML = keys.map(k => {
      const r = conso[k] || {};
      const isTotal = k === 'TOTAL CAKES';
      return `<tr class="${isTotal ? 'bg-emerald-50/60 font-bold' : ''}">
        <td class="py-1.5 text-slate-800 font-semibold">${esc(k)}</td>
        <td class="py-1.5 text-right text-slate-700">${Number(r.qty_sold || 0).toLocaleString()}</td>
        <td class="py-1.5 text-right text-slate-700">${Number(r.d5 || 0).toLocaleString()}</td>
        <td class="py-1.5 text-right text-slate-700">${Number(r.d4 || 0).toLocaleString()}</td>
        <td class="py-1.5 text-right font-bold ${(r.d3 || 0) > 0 ? 'text-amber-700' : 'text-slate-400'}">${Number(r.d3 || 0).toLocaleString()}</td>
        <td class="py-1.5 text-right font-bold text-slate-900">${Number(r.total_ei || 0).toLocaleString()}</td>
      </tr>`;
    }).join('');
  }

  function renderPills(groups) {
    const pillsEl = byId('wowCategoryPills');
    const mkBtn = (cat, label, active) =>
      `<button type="button" data-cat="${esc(cat)}" onclick="selectWowCategory(this)" class="wow-cat-pill px-3 py-1.5 rounded-lg text-xs ${active ? 'font-bold bg-slate-900 text-white border border-slate-900' : 'font-semibold bg-white text-slate-700 border border-slate-200 hover:bg-slate-50'} transition">${esc(label)}</button>`;
    let html = mkBtn('', 'All', state.activeCategory === '');
    groups.forEach(g => {
      html += mkBtn(g.group, g.group, state.activeCategory === g.group.toUpperCase());
    });
    pillsEl.innerHTML = html;
  }

  function renderMatrix(data) {
    const groups = data.grouped_sku_rows || [];
    let totalSkus = 0;
    groups.forEach(g => { totalSkus += (g.items || []).length; });
    byId('wowSkuCount').textContent = String(totalSkus);
    renderPills(groups);

    const rowsHtml = [];
    groups.forEach(g => {
      const grpName = g.group;
      const items = g.items || [];
      rowsHtml.push(`
        <tr class="bg-slate-100 wow-category-header cursor-pointer select-none" data-group="${esc(grpName)}" onclick="toggleWowCategory(this)">
          <td class="px-4 py-2.5 bg-slate-100 sticky left-0 z-20 border-r border-slate-200 shadow-lg">
            <div class="flex items-center gap-2.5">
              <svg class="wow-cat-chevron w-3.5 h-3.5 text-slate-500 shrink-0" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>
              <span class="font-bold text-slate-700 text-xs uppercase tracking-wide">${esc(grpName)}</span>
              <span class="px-2 py-0.5 bg-slate-200 text-slate-600 text-xs font-medium rounded-full">${items.length} items</span>
            </div>
          </td>
          <td colspan="11" class="bg-slate-100"></td>
        </tr>
      `);

      items.forEach(sku => {
        const srp = Number(sku.srp || 0);
        const searchStr = `${sku.code || ''} ${sku.description || ''} ${grpName} ${srp.toFixed(2)}`.toLowerCase();
        const delQty = Number(sku.delivery_tom_qty || 0);
        const delPeso = Number(sku.delivery_tom_peso || 0);
        const wQty = Number(sku.wastage_qty || 0);
        const wAmt = Number(sku.wastage_amount || 0);
        const d3 = Number(sku.ending_d3_qty || 0);

        rowsHtml.push(`
          <tr class="wow-sku-row hover:bg-slate-50 transition-colors" data-product-id="${esc(sku.product_id || '')}" data-srp="${srp}" data-group="${esc(grpName)}" data-search="${esc(searchStr)}">
            <td class="px-3 py-2 bg-emerald-50/90 sticky left-0 z-10 border-r border-slate-200 shadow-lg">
              <div class="font-medium text-slate-900 text-sm leading-snug">${esc(sku.description)}</div>
              <div class="text-xs text-slate-500 truncate max-w-[260px]">${esc(sku.code || 'N/A')} - <span class="font-semibold text-slate-700">Php ${srp.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</span></div>
            </td>
            <td class="wow-del-tom-cell border-l-2 border-sky-200 bg-sky-50/20" data-field="del_tom_qty">
              <input type="number" min="0" step="1"
                     value="${delQty > 0 ? delQty : ''}"
                     data-product-id="${esc(sku.product_id || '')}"
                     data-srp="${srp}"
                     onchange="saveWowDeliveryTomorrow(this)"
                     oninput="updateWowDeliveryPeso(this)"
                     class="wow-del-tom-input text-sky-950">
            </td>
            <td class="wow-del-tom-peso-cell px-2.5 py-2 text-right bg-sky-50/20 text-xs ${delPeso > 0 ? 'text-sky-800 font-semibold' : 'text-slate-400'}" data-field="del_tom_peso" data-peso="${delPeso}">${fmtPeso(delPeso)}</td>
            <td class="px-2.5 py-2 text-center border-l-2 border-emerald-300 bg-rose-50/30 font-semibold ${wQty > 0 ? 'text-rose-700' : 'text-slate-400'}" data-field="wastage_qty">${fmtInt(wQty)}</td>
            <td class="px-2.5 py-2 text-right bg-rose-50/30 text-xs ${wAmt > 0 ? 'text-rose-700 font-semibold' : 'text-slate-400'}" data-field="wastage_amount">${fmtPeso(wAmt)}</td>
            <td class="px-2.5 py-2 text-center font-semibold text-slate-800" data-field="quantity_sold">${fmtInt(sku.qty_sold)}</td>
            <td class="px-2.5 py-2 text-center border-l-2 border-emerald-200 text-slate-700" data-field="ending_d5_qty">${fmtInt(sku.ending_d5_qty)}</td>
            <td class="px-2.5 py-2 text-center text-slate-700" data-field="ending_d4_qty">${fmtInt(sku.ending_d4_qty)}</td>
            <td class="px-2.5 py-2 text-center bg-amber-50/40 font-bold ${d3 > 0 ? 'text-amber-700' : 'text-slate-400'}" data-field="ending_d3_qty">${fmtInt(d3)}</td>
            <td class="px-2.5 py-2 text-center border-l-2 border-indigo-200 bg-indigo-50/40 font-bold text-indigo-950" data-field="total_ending_qty">${fmtInt(sku.total_ending_qty)}</td>
            <td class="px-2.5 py-2 text-right bg-indigo-50/40 text-xs font-semibold text-indigo-900" data-field="total_peso_srp">${fmtPeso(sku.total_peso_srp)}</td>
            <td class="px-3 py-2 text-xs text-slate-500 max-w-[200px] truncate" data-field="remarks" title="${esc(sku.remarks)}">${esc(sku.remarks || '')}</td>
          </tr>
        `);
      });
    });

    byId('wowMatrixBody').innerHTML = rowsHtml.join('');
    filterWowRows();
  }

  function renderStores(data) {
    const stores = data.store_summaries || [];
    byId('wowStoreCount').textContent = String(stores.length);
    byId('wowStoresGrid').innerHTML = stores.map(st => {
      const varPos = Number(st.variance_peso || 0) > 0;
      return `
        <div class="rounded-xl border border-slate-200 bg-white overflow-hidden shadow-sm">
          <div class="bg-slate-900 px-4 py-3 flex items-center justify-between">
            <div class="font-bold text-white text-sm truncate">${esc(st.name)}</div>
            <span class="px-2 py-0.5 rounded-full text-[11px] font-bold ${st.inv_finalized ? 'bg-emerald-500/20 text-emerald-200' : 'bg-amber-500/20 text-amber-200'}">${st.inv_finalized ? 'Finalized' : 'Open'}</span>
          </div>
          <div class="p-4 grid grid-cols-2 gap-2.5 text-xs">
            <div class="rounded-lg bg-slate-50 border border-slate-200 p-2.5">
              <div class="text-slate-500">Actual / Tgt</div>
              <div class="font-bold text-slate-900">${Math.round(st.actual || 0).toLocaleString()} / ${Math.round(st.target || 0).toLocaleString()}</div>
            </div>
            <div class="rounded-lg bg-sky-50 border border-sky-200 p-2.5">
              <div class="text-sky-700">EI + Del Tom</div>
              <div class="font-bold text-sky-950">${Math.round((st.ei_peso || 0) + (st.delivery_tom || 0)).toLocaleString()}</div>
            </div>
            <div class="rounded-lg ${varPos ? 'bg-amber-50 border-amber-200' : 'bg-emerald-50 border-emerald-200'} border p-2.5">
              <div class="text-slate-600">Variance (+/-)</div>
              <div class="font-bold ${varPos ? 'text-amber-800' : 'text-emerald-800'}">${(st.variance_peso > 0 ? '+' : '') + Math.round(st.variance_peso || 0).toLocaleString()}</div>
            </div>
            <div class="rounded-lg bg-rose-50 border border-rose-200 p-2.5">
              <div class="text-rose-700">Wastage</div>
              <div class="font-bold text-rose-900">${Math.round(st.wastage_peso || 0).toLocaleString()} (${Number(st.wastage_pct || 0).toFixed(1)}%)</div>
            </div>
          </div>
        </div>
      `;
    }).join('');
  }

  function renderAlerts(data) {
    const alerts = data.alerts || [];
    const stores = data.store_summaries || [];
    const d3Lbl = (data.labels && data.labels.d3) || 'D+3';
    const badge = byId('wowAlertsBadge');
    badge.textContent = String(alerts.length);
    badge.classList.toggle('hidden', alerts.length === 0);

    if (!alerts.length) {
      byId('wowAlertsBody').innerHTML = `<tr><td colspan="7" class="px-6 py-10 text-center text-sm text-emerald-700 font-semibold">Zero wastage and zero near-expiry (${esc(d3Lbl)}) stock recorded for ${esc(data.filters.date_display)}.</td></tr>`;
      return;
    }

    byId('wowAlertsBody').innerHTML = alerts.map(sku => {
      const chips = stores.map(st => {
        const sdata = (sku.by_store || {})[st.id];
        if (!sdata || (!(sdata.d3 > 0) && !(sdata.wastage_qty > 0))) return '';
        return `<span class="inline-flex items-center gap-1 px-2 py-0.5 mr-1 mb-1 rounded bg-slate-100 border border-slate-200 text-slate-700">
          <strong>${esc(st.name)}</strong>:
          ${sdata.d3 > 0 ? `<span class="text-amber-700 font-semibold">${esc(d3Lbl)}=${sdata.d3}</span>` : ''}
          ${sdata.wastage_qty > 0 ? `<span class="text-rose-700 font-semibold">W=${sdata.wastage_qty}</span>` : ''}
        </span>`;
      }).join('');
      return `<tr class="hover:bg-slate-50">
        <td class="px-4 py-2.5 font-semibold text-slate-900">${esc(sku.description)}</td>
        <td class="px-3 py-2.5 text-slate-500">${esc(sku.wow_group)}</td>
        <td class="px-3 py-2.5 text-right font-bold text-rose-700">${sku.wastage_qty}</td>
        <td class="px-3 py-2.5 text-right font-bold text-rose-700">${Number(sku.wastage_amount || 0).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</td>
        <td class="px-3 py-2.5 text-right font-bold text-amber-700">${sku.ending_d3_qty}</td>
        <td class="px-3 py-2.5 text-right text-slate-700">${sku.qty_sold}</td>
        <td class="px-4 py-2.5 text-slate-600">${chips}</td>
      </tr>`;
    }).join('');
  }

  async function loadWowData(pushHistory) {
    setLoading(true);
    updateExportLink();
    try {
      const resp = await fetch('/apis/wow_v2?' + buildParams().toString(), {
        headers: {'Accept': 'application/json'},
        credentials: 'same-origin'
      });
      const data = await resp.json();
      if (data.type !== 'success') {
        alert(data.message || 'Unable to load WOW data.');
        return;
      }
      state.data = data;
      if (data.cluster) {
        state.clusterId = data.cluster.id;
        const badge = byId('wowClusterBadge');
        if (badge) badge.textContent = data.cluster.name || '';
        const clusterSel = byId('wowFilterCluster');
        if (clusterSel && String(clusterSel.value) !== String(data.cluster.id)) {
          clusterSel.value = String(data.cluster.id);
        }
      }
      if (Array.isArray(data.stores)) {
        const storeSel = byId('wowFilterStore');
        if (storeSel) {
          const curStore = String(data.filters?.store_id || '');
          storeSel.innerHTML = `<option value="">All Cluster Stores (${data.stores.length})</option>` +
            data.stores.map(s => `<option value="${esc(s.id)}" ${String(s.id) === curStore ? 'selected' : ''}>${esc(s.name)}</option>`).join('');
          state.storeId = curStore;
        }
      }
      renderKpis(data);
      renderConso(data);
      renderMatrix(data);
      renderStores(data);
      renderAlerts(data);
      renderWowDashboardListsAndTables(data);
      if (state.activeTab === 'dashboard') {
        renderWowDashboardCharts(data);
      }
      if (pushHistory) {
        const url = new URL(window.location.href);
        if (state.clusterId) url.searchParams.set('cluster_id', state.clusterId);
        if (state.areaId) url.searchParams.set('area_id', state.areaId);
        else url.searchParams.delete('area_id');
        url.searchParams.set('date', state.date);
        if (state.storeId) url.searchParams.set('store_id', state.storeId);
        else url.searchParams.delete('store_id');
        history.pushState({}, '', url.toString());
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  }

  let wowCharts = {};

  function destroyWowChart(key) {
    if (wowCharts[key]) {
      wowCharts[key].destroy();
      wowCharts[key] = null;
    }
  }

  function renderWowDashboardListsAndTables(data) {
    if (!data) return;
    const kpis = data.cluster_kpis || {};
    const fmtInt = v => Math.round(Number(v || 0)).toLocaleString('en-US');
    if (byId('wowDashSoldQty')) byId('wowDashSoldQty').textContent = fmtInt(kpis.sold_qty);
    if (byId('wowDashSoldSales')) byId('wowDashSoldSales').textContent = fmtInt(kpis.actual);
    if (byId('wowDashBestEstimate')) byId('wowDashBestEstimate').textContent = fmtInt(kpis.best_estimate);
    if (byId('wowDashStockBalance')) byId('wowDashStockBalance').textContent = fmtInt((kpis.ei_peso || 0) + (kpis.delivery_tom || 0));
    if (byId('wowDashWastage')) byId('wowDashWastage').textContent = fmtInt(kpis.wastage_peso);

    const allSkus = [];
    (data.grouped_sku_rows || []).forEach(g => (g.items || []).forEach(i => allSkus.push(i)));
    const labels = data.labels || {};

    const grpGroups = new Set(['GREETING CAKES', 'ROLLS', 'PREMIUM', 'CREMA DE FRUTA']);
    const pbdGroups = new Set(['BREADS', 'TRAY PRODUCTS', 'PBD']);
    const renderTopRankedList = (containerId, items, metricKey, barColorClass, emptyLabel) => {
      const container = byId(containerId);
      if (!container) return;
      const top = items
        .filter(s => Number(s[metricKey] || 0) > 0)
        .sort((a, b) => Number(b[metricKey] || 0) - Number(a[metricKey] || 0))
        .slice(0, 10);
      if (!top.length) {
        container.innerHTML = `<div class="px-4 py-6 text-center text-xs text-slate-400">${emptyLabel}</div>`;
        return;
      }
      const maxVal = Math.max(...top.map(s => Number(s[metricKey] || 0)), 1);
      container.innerHTML = top.map((s, idx) => {
        const val = Math.round(Number(s[metricKey] || 0));
        const pct = Math.max(4, Math.round((val / maxVal) * 100));
        return `
          <div class="grid grid-cols-12 items-center px-3 py-2.5 hover:bg-slate-50/70 transition">
            <div class="col-span-1 text-xs font-semibold text-slate-400 tabular-nums">${idx + 1}</div>
            <div class="col-span-9 pr-3 min-w-0">
              <div class="text-xs font-semibold text-slate-800 truncate" title="${esc(s.description)}">${esc(s.description)}</div>
              <div class="mt-1.5 h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
                <div class="h-full rounded-full ${barColorClass}" style="width: ${pct}%"></div>
              </div>
            </div>
            <div class="col-span-2 text-right text-xs font-bold text-slate-900 tabular-nums">${fmtInt(val)}</div>
          </div>
        `;
      }).join('');
    };

    const grpSkus = allSkus.filter(s => grpGroups.has(String(s.wow_group || '').trim().toUpperCase()));
    const pbdSkus = allSkus.filter(s => pbdGroups.has(String(s.wow_group || '').trim().toUpperCase()));
    renderTopRankedList('wowTopGrpVolumeList', grpSkus, 'qty_sold', 'bg-blue-500', 'No GRP sales recorded');
    renderTopRankedList('wowTopGrpVulnList', grpSkus, 'ending_d3_qty', 'bg-amber-500', 'No GRP Day 3 stock');
    renderTopRankedList('wowTopPbdVolumeList', pbdSkus, 'qty_sold', 'bg-sky-500', 'No PBD sales recorded');
    renderTopRankedList('wowTopPbdVulnList', pbdSkus, 'ending_d3_qty', 'bg-orange-500', 'No PBD Day 3 stock');

    document.querySelectorAll('.wowAgeD5Label').forEach(el => { el.textContent = labels.d5 || 'Day 1'; });
    document.querySelectorAll('.wowAgeD4Label').forEach(el => { el.textContent = labels.d4 || 'Day 2'; });
    document.querySelectorAll('.wowAgeD3Label').forEach(el => { el.textContent = labels.d3 || 'Day 3'; });
    document.querySelectorAll('.wowAgeD2Label').forEach(el => { el.textContent = labels.d2 || 'Day 4'; });

    const sumSkus = list => list.reduce((acc, s) => {
      const d5 = Number(s.ending_d5_qty || 0);
      const d4 = Number(s.ending_d4_qty || 0);
      const d3 = Number(s.ending_d3_qty || 0);
      const tot = Number(s.total_ending_qty != null ? s.total_ending_qty : (d5 + d4 + d3));
      acc.qty_sold += Number(s.qty_sold || 0);
      acc.d5 += d5;
      acc.d4 += d4;
      acc.d3 += d3;
      acc.d2 += Math.max(0, tot - (d5 + d4 + d3));
      return acc;
    }, { qty_sold: 0, d5: 0, d4: 0, d3: 0, d2: 0 });

    const grpRows = [
      { label: 'Greeting Cakes', ...sumSkus(allSkus.filter(s => String(s.wow_group || '').trim().toUpperCase() === 'GREETING CAKES')) },
      { label: 'Rolls', ...sumSkus(allSkus.filter(s => String(s.wow_group || '').trim().toUpperCase() === 'ROLLS')) },
      { label: 'Premium', ...sumSkus(allSkus.filter(s => ['PREMIUM', 'CREMA DE FRUTA'].includes(String(s.wow_group || '').trim().toUpperCase()))) },
    ];
    const grpTotal = {
      label: 'TOTAL CAKES',
      qty_sold: grpRows.reduce((s, r) => s + Number(r.qty_sold || 0), 0),
      d5: grpRows.reduce((s, r) => s + Number(r.d5 || 0), 0),
      d4: grpRows.reduce((s, r) => s + Number(r.d4 || 0), 0),
      d3: grpRows.reduce((s, r) => s + Number(r.d3 || 0), 0),
      d2: grpRows.reduce((s, r) => s + Number(r.d2 || 0), 0),
      isTotal: true,
    };

    const breadsSum = sumSkus(allSkus.filter(s => String(s.wow_group || '').trim().toUpperCase() === 'BREADS'));
    const traySum = sumSkus(allSkus.filter(s => String(s.wow_group || '').trim().toUpperCase() === 'TRAY PRODUCTS'));
    const gmSum = sumSkus(allSkus.filter(s => String(s.wow_group || '').trim().toUpperCase() === 'GM PRODUCTS'));
    const pbdRows = [
      { label: 'Breads', ...breadsSum },
      { label: 'Tray', ...traySum },
      { label: 'GM', ...gmSum },
    ];
    const pbdTotal = {
      label: 'TOTAL PBD',
      qty_sold: pbdRows.reduce((s, r) => s + Number(r.qty_sold || 0), 0),
      d5: pbdRows.reduce((s, r) => s + Number(r.d5 || 0), 0),
      d4: pbdRows.reduce((s, r) => s + Number(r.d4 || 0), 0),
      d3: pbdRows.reduce((s, r) => s + Number(r.d3 || 0), 0),
      d2: pbdRows.reduce((s, r) => s + Number(r.d2 || 0), 0),
      isTotal: true,
    };

    const renderAgeTable = (tbodyId, rows, totalRow) => {
      const tbody = byId(tbodyId);
      if (!tbody) return;
      tbody.innerHTML = [...rows, totalRow].map(r => `
        <tr class="${r.isTotal ? 'bg-slate-100/80 font-extrabold text-slate-900 border-t border-slate-200' : 'hover:bg-slate-50/70 text-slate-700 font-medium'}">
          <td class="py-2.5 px-3.5">${r.label}</td>
          <td class="py-2.5 px-3.5 text-right tabular-nums">${fmtInt(r.qty_sold)}</td>
          <td class="py-2.5 px-3.5 text-right tabular-nums">${fmtInt(r.d5)}</td>
          <td class="py-2.5 px-3.5 text-right tabular-nums">${fmtInt(r.d4)}</td>
          <td class="py-2.5 px-3.5 text-right tabular-nums ${r.d3 > 0 && !r.isTotal ? 'text-amber-700 font-semibold' : ''}">${fmtInt(r.d3)}</td>
          <td class="py-2.5 px-3.5 text-right tabular-nums ${r.d2 > 0 && !r.isTotal ? 'text-rose-600 font-semibold' : ''}">${fmtInt(r.d2)}</td>
        </tr>
      `).join('');
    };

    renderAgeTable('wowGrpAgeBody', grpRows, grpTotal);
    renderAgeTable('wowPbdAgeBody', pbdRows, pbdTotal);
    return { grpTotal, pbdTotal };
  }

  function renderWowDashboardCharts(data) {
    if (!data) return;
    const ageTotals = renderWowDashboardListsAndTables(data);
    if (typeof Chart === 'undefined') return;

    // 1. 7-Day Sold & Wastage Trend
    const trend = data.trend_7d || [];
    destroyWowChart('trend');
    const trendCtx = byId('wowTrendChart')?.getContext('2d');
    if (trendCtx) {
      wowCharts.trend = new Chart(trendCtx, {
        type: 'bar',
        data: {
          labels: trend.map(t => t.label),
          datasets: [
            {
              label: 'Sold (Sales)',
              data: trend.map(t => Math.round(t.sales_peso || 0)),
              backgroundColor: 'rgba(16, 185, 129, 0.72)',
              borderColor: 'rgb(5, 150, 105)',
              borderWidth: 1,
              borderRadius: 6,
              yAxisID: 'y',
            },
            {
              label: 'Wastage Amt',
              data: trend.map(t => t.wastage_peso),
              backgroundColor: 'rgba(244, 63, 94, 0.72)',
              borderColor: 'rgb(225, 29, 72)',
              borderWidth: 1,
              borderRadius: 6,
              yAxisID: 'y',
            },
            {
              type: 'line',
              label: 'Wastage % to Sales',
              data: trend.map(t => t.wastage_pct),
              borderColor: 'rgb(217, 119, 6)',
              backgroundColor: 'rgba(245, 158, 11, 0.15)',
              tension: 0.3,
              fill: false,
              yAxisID: 'y1',
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: {
            y: { beginAtZero: true, title: { display: true, text: 'Amount' } },
            y1: { beginAtZero: true, position: 'right', grid: { drawOnChartArea: false }, title: { display: true, text: '%' } },
          },
        },
      });
    }

    // 2. Per-Cluster (All / Multi-Cluster) or Per-Store Comparison
    const clusterComparison = data.cluster_comparison || [];
    const isMultiCluster = String(data.cluster?.id || '') === 'all' && Array.isArray(clusterComparison) && clusterComparison.length > 0;
    const rows = isMultiCluster ? clusterComparison : (data.store_summaries || []);
    const isStoreLevel = !isMultiCluster;
    if (byId('wowComparisonTitle')) {
      byId('wowComparisonTitle').textContent = isMultiCluster
        ? 'Per-Cluster Sold, Best Estimate & Stock'
        : 'Per-Store Sold, Best Estimate & Stock';
    }
    if (byId('wowComparisonSub')) {
      byId('wowComparisonSub').textContent = isMultiCluster
        ? 'Sold (Net Sales), Best Estimate (7d Avg), EI Peso, Next Tgt & Wastage'
        : 'Sold (Net Sales), Best Estimate (7d Avg), EI + Del Tom, Next Tgt & Wastage';
    }
    destroyWowChart('store');
    const storeCtx = byId('wowStoreChart')?.getContext('2d');
    if (storeCtx) {
      wowCharts.store = new Chart(storeCtx, {
        type: 'bar',
        data: {
          labels: rows.map(r => r.name),
          datasets: [
            {
              label: 'Sold (Sales)',
              data: rows.map(r => Math.round(r.actual || 0)),
              backgroundColor: 'rgba(16, 185, 129, 0.78)',
              borderRadius: 6,
            },
            {
              label: 'Best Estimate',
              data: rows.map(r => Math.round(r.best_estimate || 0)),
              backgroundColor: 'rgba(245, 158, 11, 0.78)',
              borderRadius: 6,
            },
            {
              label: isStoreLevel ? 'EI + Del Tom' : 'EI Peso',
              data: rows.map(r => Math.round((r.ei_peso || 0) + (isStoreLevel ? (r.delivery_tom || 0) : 0))),
              backgroundColor: 'rgba(14, 165, 233, 0.75)',
              borderRadius: 6,
            },
            {
              label: 'Next Day Tgt',
              data: rows.map(r => Math.round(r.next_day_tgt || 0)),
              backgroundColor: 'rgba(99, 102, 241, 0.72)',
              borderRadius: 6,
            },
            {
              label: 'Wastage',
              data: rows.map(r => Math.round(r.wastage_peso || 0)),
              backgroundColor: 'rgba(244, 63, 94, 0.8)',
              borderRadius: 6,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: { y: { beginAtZero: true } },
        },
      });
    }

    // 3. Top 10 Wastage SKUs
    const allSkus = [];
    (data.grouped_sku_rows || []).forEach(g => (g.items || []).forEach(i => allSkus.push(i)));
    const topWaste = allSkus
      .filter(s => Number(s.wastage_amount || 0) > 0)
      .sort((a, b) => Number(b.wastage_amount || 0) - Number(a.wastage_amount || 0))
      .slice(0, 10);
    destroyWowChart('topWaste');
    const topCtx = byId('wowTopWasteChart')?.getContext('2d');
    if (topCtx) {
      wowCharts.topWaste = new Chart(topCtx, {
        type: 'bar',
        data: {
          labels: topWaste.length ? topWaste.map(s => s.description) : ['No wastage recorded'],
          datasets: [{
            label: 'Wastage Amt',
            data: topWaste.length ? topWaste.map(s => Math.round(s.wastage_amount || 0)) : [0],
            backgroundColor: 'rgba(244, 63, 94, 0.78)',
            borderRadius: 6,
          }],
        },
        options: {
          indexAxis: 'y',
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: { x: { beginAtZero: true } },
        },
      });
    }

    // 4. Category Expiry Aging
    const conso = data.cluster_conso || {};
    const labels = data.labels || {};
    const cats = ['GREETING CAKES', 'ROLLS', 'PREMIUM', 'PBD'];
    destroyWowChart('aging');
    const agingCtx = byId('wowAgingChart')?.getContext('2d');
    if (agingCtx) {
      wowCharts.aging = new Chart(agingCtx, {
        type: 'bar',
        data: {
          labels: cats,
          datasets: [
            { label: labels.d5 || 'D+5', data: cats.map(c => Number(conso[c]?.d5 || 0)), backgroundColor: 'rgba(16, 185, 129, 0.78)' },
            { label: labels.d4 || 'D+4', data: cats.map(c => Number(conso[c]?.d4 || 0)), backgroundColor: 'rgba(14, 165, 233, 0.78)' },
            { label: labels.d3 || 'D+3', data: cats.map(c => Number(conso[c]?.d3 || 0)), backgroundColor: 'rgba(245, 158, 11, 0.85)' },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true } },
        },
      });
    }

    const grpTotal = ageTotals?.grpTotal || { d5: 0, d4: 0, d3: 0, d2: 0 };
    const pbdTotal = ageTotals?.pbdTotal || { d5: 0, d4: 0, d3: 0, d2: 0 };

    const renderAgeDonut = (chartKey, canvasId, titleLabel, totalRow) => {
      destroyWowChart(chartKey);
      const ctx = byId(canvasId)?.getContext('2d');
      if (!ctx) return;
      const totalEi = Math.round(Number(totalRow.d5 || 0) + Number(totalRow.d4 || 0) + Number(totalRow.d3 || 0) + Number(totalRow.d2 || 0));
      const values = totalEi > 0 ? [Math.round(totalRow.d5 || 0), Math.round(totalRow.d4 || 0), Math.round(totalRow.d3 || 0), Math.round(totalRow.d2 || 0)] : [1];
      const colors = totalEi > 0 ? ['#10b981', '#0ea5e9', '#f59e0b', '#ef4444'] : ['#e2e8f0'];
      const centerTextPlugin = {
        id: 'wowDonutCenter_' + chartKey,
        afterDraw(chart) {
          const { ctx: c, chartArea: area } = chart;
          if (!area) return;
          const cx = (area.left + area.right) / 2;
          const cy = (area.top + area.bottom) / 2;
          c.save();
          c.textAlign = 'center';
          c.textBaseline = 'middle';
          c.fillStyle = '#64748b';
          c.font = '700 10px system-ui, -apple-system, sans-serif';
          c.fillText(titleLabel, cx, cy - 11);
          c.fillStyle = '#0f172a';
          c.font = '800 22px system-ui, -apple-system, sans-serif';
          c.fillText(totalEi.toLocaleString('en-US'), cx, cy + 10);
          c.restore();
        },
      };
      wowCharts[chartKey] = new Chart(ctx, {
        type: 'doughnut',
        data: {
          labels: totalEi > 0 ? ['Day 1 (Fresh)', 'Day 2', 'Day 3 (Vulnerable)', 'Day 4 (Critical)'] : ['No stock'],
          datasets: [{ data: values, backgroundColor: colors, borderWidth: 0, hoverOffset: 4 }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: '70%',
          plugins: { legend: { display: false } },
        },
        plugins: [centerTextPlugin],
      });
    };

    renderAgeDonut('grpDonut', 'wowGrpDonutChart', 'TOTAL GRP', grpTotal);
    renderAgeDonut('pbdDonut', 'wowPbdDonutChart', 'TOTAL PBD', pbdTotal);
  }

  window.switchWowTab = function (tab) {
    state.activeTab = tab;
    document.querySelectorAll('.wow-panel').forEach(el => el.classList.add('hidden'));
    document.querySelectorAll('.wow-tab-btn').forEach(btn => {
      btn.classList.remove('bg-slate-900', 'text-white');
      btn.classList.add('bg-white', 'border', 'border-slate-200', 'text-slate-700');
    });
    const panel = byId('wow-panel-' + tab);
    const btn = byId('wow-tab-' + tab);
    if (panel) panel.classList.remove('hidden');
    if (btn) {
      btn.classList.add('bg-slate-900', 'text-white');
      btn.classList.remove('bg-white', 'border', 'border-slate-200', 'text-slate-700');
    }
    const filterBar = byId('wowFilterBar');
    if (filterBar) filterBar.classList.toggle('hidden', tab !== 'matrix');
    if (tab === 'dashboard' && state.data) {
      renderWowDashboardCharts(state.data);
    }
  };

  window.selectWowCategory = function (btn) {
    state.activeCategory = (btn.dataset.cat || '').trim().toUpperCase();
    document.querySelectorAll('.wow-cat-pill').forEach(pill => {
      const isActive = (pill.dataset.cat || '').trim().toUpperCase() === state.activeCategory;
      pill.classList.toggle('bg-slate-900', isActive);
      pill.classList.toggle('text-white', isActive);
      pill.classList.toggle('border-slate-900', isActive);
      pill.classList.toggle('font-bold', isActive);
      pill.classList.toggle('bg-white', !isActive);
      pill.classList.toggle('text-slate-700', !isActive);
      pill.classList.toggle('border-slate-200', !isActive);
      pill.classList.toggle('font-semibold', !isActive);
    });
    filterWowRows();
  };

  window.toggleWowCategory = function (headerRow) {
    const group = headerRow.dataset.group;
    const collapsed = headerRow.classList.toggle('is-collapsed');
    document.querySelectorAll(`.wow-sku-row[data-group="${CSS.escape(group)}"]`).forEach(row => {
      row.classList.toggle('hidden', collapsed);
    });
  };

  window.filterWowRows = function () {
    const query = (byId('wowSkuSearch').value || '').trim().toLowerCase();
    const cat = state.activeCategory;
    const visibleGroups = new Set();
    document.querySelectorAll('.wow-sku-row').forEach(row => {
      const matchSearch = !query || (row.dataset.search || '').includes(query);
      const matchCat = !cat || (row.dataset.group || '').toUpperCase() === cat;
      const show = matchSearch && matchCat;
      row.style.display = show ? '' : 'none';
      if (show) visibleGroups.add((row.dataset.group || '').toUpperCase());
    });
    document.querySelectorAll('.wow-category-header').forEach(hdr => {
      const grp = (hdr.dataset.group || '').toUpperCase();
      hdr.style.display = visibleGroups.has(grp) ? '' : 'none';
    });
  };

  window.updateWowDeliveryPeso = function (inputEl) {
    const qty = Math.max(0, parseInt(inputEl.value || '0', 10) || 0);
    const srp = parseFloat(inputEl.dataset.srp || '0') || 0;
    const peso = qty * srp;
    const row = inputEl.closest('tr');
    const pesoCell = row ? row.querySelector('.wow-del-tom-peso-cell') : null;
    if (pesoCell) {
      pesoCell.dataset.peso = String(peso);
      pesoCell.textContent = peso > 0 ? Math.round(peso).toLocaleString() : '';
      pesoCell.classList.toggle('text-sky-800', peso > 0);
      pesoCell.classList.toggle('font-semibold', peso > 0);
      pesoCell.classList.toggle('text-slate-400', peso <= 0);
    }
    let totalDelTom = 0;
    document.querySelectorAll('.wow-del-tom-peso-cell').forEach(cell => {
      totalDelTom += parseFloat(cell.dataset.peso || '0') || 0;
    });
    const delTomEl = byId('wowKpiDelTom');
    if (delTomEl) delTomEl.textContent = Math.round(totalDelTom).toLocaleString();
    updateVarianceCard(state.eiPeso + totalDelTom - state.nextDayTgt);
  };

  window.saveWowDeliveryTomorrow = async function (inputEl) {
    const productId = inputEl.dataset.productId;
    if (!productId) return;
    const qty = Math.max(0, parseInt(inputEl.value || '0', 10) || 0);
    inputEl.value = qty > 0 ? String(qty) : '';
    window.updateWowDeliveryPeso(inputEl);

    inputEl.classList.add('ring-2', 'ring-amber-300');
    try {
      const resp = await fetch('/cluster-manager/wow/save-delivery-tomorrow', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          date: state.date,
          cluster_id: state.clusterId,
          store_id: state.storeId || null,
          product_id: productId,
          quantity: qty
        })
      });
      const res = await resp.json();
      inputEl.classList.remove('ring-2', 'ring-amber-300');
      if (res.success) {
        inputEl.classList.add('ring-2', 'ring-emerald-400');
        setTimeout(() => inputEl.classList.remove('ring-2', 'ring-emerald-400'), 700);
      } else {
        inputEl.classList.add('ring-2', 'ring-rose-500');
      }
    } catch (err) {
      inputEl.classList.remove('ring-2', 'ring-amber-300');
      inputEl.classList.add('ring-2', 'ring-rose-500');
    }
  };

  window.openWowRsoModal = function () {
    const modal = byId('wowRsoUploadModal');
    const label = byId('wowRsoTargetLabel');
    const status = byId('wowRsoStatusMsg');
    const fileInp = byId('wowRsoFileInput');
    if (fileInp) fileInp.value = '';
    if (status) {
      status.classList.add('hidden');
      status.textContent = '';
    }
    if (label) {
      const clusterName = state.data?.cluster?.name || 'Cluster';
      const nextDel = state.data?.filters?.next_date_display || 'Tomorrow';
      const storeSel = byId('wowFilterStore');
      const storeTxt = state.storeId && storeSel ? storeSel.options[storeSel.selectedIndex]?.text : 'All Cluster Stores';
      label.textContent = `${clusterName} · ${storeTxt} · Delivery: ${nextDel}`;
    }
    if (modal) modal.classList.remove('hidden');
  };

  window.closeWowRsoModal = function () {
    const modal = byId('wowRsoUploadModal');
    if (modal) modal.classList.add('hidden');
  };

  const rsoForm = byId('wowRsoUploadForm');
  if (rsoForm) {
    rsoForm.addEventListener('submit', async function (e) {
      e.preventDefault();
      const fileInp = byId('wowRsoFileInput');
      const status = byId('wowRsoStatusMsg');
      const submitBtn = byId('wowRsoSubmitBtn');
      const file = fileInp?.files?.[0];
      if (!file) return;

      const fd = new FormData();
      fd.append('file', file);
      fd.append('date', state.date);
      fd.append('cluster_id', state.clusterId);
      if (state.storeId) fd.append('store_id', state.storeId);

      submitBtn.disabled = true;
      submitBtn.textContent = 'Uploading...';
      status.classList.add('hidden');

      try {
        const resp = await fetch('/cluster-manager/wow/upload-rso-delivery-tomorrow', {
          method: 'POST',
          body: fd,
        });
        const res = await resp.json();
        if (!resp.ok || !res.success) {
          status.className = 'rounded-xl px-3 py-2 text-xs font-medium bg-rose-50 border border-rose-200 text-rose-700';
          status.textContent = res.error || 'Failed to upload RSO file.';
          status.classList.remove('hidden');
          return;
        }
        status.className = 'rounded-xl px-3 py-2 text-xs font-medium bg-emerald-50 border border-emerald-200 text-emerald-700';
        const unmatchedNote = (res.unmatched && res.unmatched.length)
          ? ` (${res.unmatched.length} unmatched)`
          : '';
        status.textContent = `Applied ${res.matched_count} products (${res.total_qty} total qty) from ${res.rso_no}${unmatchedNote}.`;
        status.classList.remove('hidden');
        await loadWowData(false);
        setTimeout(() => window.closeWowRsoModal(), 900);
      } catch (err) {
        status.className = 'rounded-xl px-3 py-2 text-xs font-medium bg-rose-50 border border-rose-200 text-rose-700';
        status.textContent = 'Error uploading RSO file.';
        status.classList.remove('hidden');
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Upload & Apply';
      }
    });
  }

  window.updateInventoryRow = function (inp) {
    if (!inp || !inp.classList || !inp.classList.contains('wow-del-tom-input')) return;
    const td = inp.closest('td');
    if (td && td.classList.contains('excel-cell-editing')) {
      window.updateWowDeliveryPeso(inp);
    } else {
      window.saveWowDeliveryTomorrow(inp);
    }
  };

  const areaSelEl = byId('wowFilterArea');
  const clusterSelEl = byId('wowFilterCluster');
  if (areaSelEl) {
    areaSelEl.addEventListener('change', function () {
      state.areaId = areaSelEl.value;
      state.clusterId = 'all';
      if (clusterSelEl) clusterSelEl.value = 'all';
      state.storeId = '';
      state.date = byId('wowFilterDate').value;
      loadWowData(true);
    });
  }
  if (clusterSelEl) {
    clusterSelEl.addEventListener('change', function () {
      state.clusterId = clusterSelEl.value;
      state.storeId = '';
      state.date = byId('wowFilterDate').value;
      loadWowData(true);
    });
  }

  byId('wowFilterForm').addEventListener('submit', function (e) {
    e.preventDefault();
    if (areaSelEl) state.areaId = areaSelEl.value;
    if (clusterSelEl) state.clusterId = clusterSelEl.value;
    state.date = byId('wowFilterDate').value;
    state.storeId = byId('wowFilterStore').value;
    loadWowData(true);
  });

  window.addEventListener('popstate', function () {
    const params = new URLSearchParams(window.location.search);
    if (params.get('cluster_id')) state.clusterId = params.get('cluster_id');
    state.areaId = params.get('area_id') || '';
    state.date = params.get('date') || state.date;
    state.storeId = params.get('store_id') || '';
    if (areaSelEl) areaSelEl.value = String(state.areaId);
    if (clusterSelEl && state.clusterId) clusterSelEl.value = String(state.clusterId);
    byId('wowFilterDate').value = state.date;
    byId('wowFilterStore').value = state.storeId;
    loadWowData(false);
  });

  loadWowData(false);
})();
