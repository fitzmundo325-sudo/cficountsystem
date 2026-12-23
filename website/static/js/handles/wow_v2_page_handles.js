//Note: changed all vars to use let instead of const
//     uses better and standard syntax which should 
//     be followed on all instances.




let init = window.__WOW_V2_INIT || {};
let state = {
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
	let num = Math.round(Number(n) || 0);
	return num ? num.toLocaleString() : '';
}

function fmtPeso(n) {
	let num = Math.round(Number(n) || 0);
	return num ? num.toLocaleString() : '';
}

function buildParams() {
	let params = new URLSearchParams();
	if (state.clusterId) params.set('cluster_id', state.clusterId);
	if (state.areaId) params.set('area_id', state.areaId);
	if (state.date) params.set('date', state.date);
	if (state.storeId) params.set('store_id', state.storeId);
	if (state.storeScope) params.set('store_scope', state.storeScope);
	return params;
}

function updateExportLink() {
	let btn = byId('wowExportBtn');
	if (btn) btn.href = '/cluster-manager/wow/export?' + buildParams().toString();
}

function setLoading(isLoading) {
	let badge = byId('wowLoadingBadge');
	let main = byId('main-content');
	if (badge) badge.classList.toggle('hidden', !isLoading);
	if (main) main.classList.toggle('opacity-60', isLoading);
}

function renderKpis(data) {
	let ck = data.cluster_kpis || {};
	state.eiPeso = Number(ck.ei_peso || 0);
	state.nextDayTgt = Number(ck.next_day_tgt || 0);

	byId('wowNextDelDisplay').textContent = data.filters.next_date_display || '-';
	byId('wowConsoDateDisplay').textContent = data.filters.date_display || '-';

	byId('wowKpiActual').textContent = Math.round(Number(ck.actual || 0)).toLocaleString();
	let actualSub = byId('wowKpiActualSub');
	actualSub.className = 'text-[11px] font-semibold flex flex-wrap items-center gap-x-1';
	let subParts = [];
	if (ck.vs_tgt_pct !== null && ck.vs_tgt_pct !== undefined) {
		let pct = Number(ck.vs_tgt_pct);
		subParts.push(`<span class="${pct >= 0 ? 'text-emerald-600' : 'text-rose-600'}">${pct >= 0 ? '+' : ''}${pct.toFixed(1)}% vs Tgt</span>`);
	} else {
		subParts.push(`<span class="text-slate-500">Tgt: ${Math.round(Number(ck.target || 0)).toLocaleString()}</span>`);
	}
	if (ck.vs_ly_pct !== null && ck.vs_ly_pct !== undefined) {
		let lyPct = Number(ck.vs_ly_pct);
		subParts.push(`<span class="text-slate-300">|</span><span class="${lyPct >= 0 ? 'text-emerald-600' : 'text-rose-600'}">${lyPct >= 0 ? '+' : ''}${lyPct.toFixed(1)}% vs. LY</span>`);
	} else {
		subParts.push('<span class="text-slate-300">|</span><span class="text-slate-400">N/A vs. LY</span>');
	}
	actualSub.innerHTML = subParts.join('');

	byId('wowKpiEiPeso').textContent = Math.round(state.eiPeso).toLocaleString();
	byId('wowKpiDelTom').textContent = Math.round(Number(ck.delivery_tom || 0)).toLocaleString();
	byId('wowKpiNextTgt').textContent = 'Next Tgt: ' + Math.round(state.nextDayTgt).toLocaleString();

	updateVarianceCard(Number(ck.variance_peso || 0));

	byId('wowKpiWastage').textContent = Math.round(Number(ck.wastage_peso || 0)).toLocaleString();
	byId('wowKpiWastagePct').textContent = Number(ck.wastage_pct || 0).toFixed(2) + '% of Sales';
}

function updateVarianceCard(variance) {
	let varEl = byId('wowKpiVariance');
	let varCard = byId('wowKpiVarianceCard');
	if (varEl) {
		let amtEl = byId('wowKpiVarianceAmt');
		let sepEl = byId('wowKpiVarianceSep');
		let daysEl = byId('wowKpiVarianceDays');
		let amtTxt = (variance > 0 ? '+' : '') + Math.round(variance).toLocaleString();
		if (amtEl) {
			amtEl.textContent = amtTxt;
		} else {
			varEl.textContent = amtTxt;
		}
		if (daysEl && sepEl) {
			if (state.nextDayTgt > 0) {
				let vdays = variance / state.nextDayTgt;
				sepEl.classList.remove('hidden');
				daysEl.classList.remove('hidden', 'text-red-700', 'text-emerald-900', 'text-orange-600');
				daysEl.classList.add((vdays < 1 || vdays >= 2) ? 'text-red-700' : (vdays <= 1.5 ? 'text-emerald-900' : 'text-orange-600'));
				daysEl.textContent = `${vdays.toFixed(2)} days`;
			} else {
				sepEl.classList.add('hidden');
				daysEl.classList.add('hidden');
			}
		}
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
	let labels = data.labels || {};
	byId('wowConsoD5Hdr').textContent = labels.d5 || '-';
	byId('wowConsoD4Hdr').textContent = labels.d4 || '-';
	byId('wowConsoD3Hdr').textContent = labels.d3 || '-';
	byId('wowConsoD2Hdr').textContent = labels.d2 || '-';
	byId('wowTblD2Hdr').textContent = labels.d2 || '-';
	byId('wowTblD5Hdr').textContent = labels.d5 || '-';
	byId('wowTblD4Hdr').textContent = labels.d4 || '-';
	byId('wowTblD3Hdr').textContent = labels.d3 || '-';
	byId('wowAlertsD3Label').textContent = labels.d3 || '-';
	byId('wowAlertsThD3').textContent = labels.d3 || '-';
	byId('wowAlertsThD3Stores').textContent = labels.d3 || '-';

	let conso = data.cluster_conso || {};
	let keys = ['GREETING CAKES', 'ROLLS', 'PREMIUM', 'TOTAL CAKES', 'PBD'];
	byId('wowConsoBody').innerHTML = keys.map(k => {
		let r = conso[k] || {};
		let isTotal = k === 'TOTAL CAKES';
		return `<tr class="${isTotal ? 'bg-emerald-50/60 font-bold' : ''}">
	<td class="py-1.5 text-slate-800 font-semibold">${esc(k)}</td>
	<td class="py-1.5 text-right text-slate-700">${Number(r.qty_sold || 0).toLocaleString()}</td>
	<td class="py-1.5 text-right text-slate-700">${Number(r.d5 || 0).toLocaleString()}</td>
	<td class="py-1.5 text-right text-slate-700">${Number(r.d4 || 0).toLocaleString()}</td>
	<td class="py-1.5 text-right font-bold ${(r.d3 || 0) > 0 ? 'text-amber-700' : 'text-slate-400'}">${Number(r.d3 || 0).toLocaleString()}</td>
	<td class="py-1.5 text-right font-bold ${(r.d2 || 0) > 0 ? 'text-rose-600' : 'text-slate-400'}">${Number(r.d2 || 0).toLocaleString()}</td>
	<td class="py-1.5 text-right font-bold text-slate-900">${Number(r.total_ei || 0).toLocaleString()}</td>
  </tr>`;
	}).join('');
}

function renderPills(groups) {
	let pillsEl = byId('wowCategoryPills');
	let mkBtn = (cat, label, active) =>
		`<button type="button" data-cat="${esc(cat)}" onclick="selectWowCategory(this)" class="wow-cat-pill px-3 py-1.5 rounded-lg text-xs ${active ? 'font-bold bg-slate-900 text-white border border-slate-900' : 'font-semibold bg-white text-slate-700 border border-slate-200 hover:bg-slate-50'} transition">${esc(label)}</button>`;
	let html = mkBtn('', 'All', state.activeCategory === '');
	groups.forEach(g => {
		html += mkBtn(g.group, g.group, state.activeCategory === g.group.toUpperCase());
	});
	pillsEl.innerHTML = html;
}

function renderMatrix(data) {
	let groups = data.grouped_sku_rows || [];
	let showRemarks = Boolean(state.storeId);
	let totalsHdr = byId('wowTotalsGroupHdr');
	if (totalsHdr) {
		totalsHdr.colSpan = showRemarks ? 3 : 2;
		totalsHdr.textContent = showRemarks ? 'TOTALS & REMARKS' : 'TOTALS';
	}
	let remarksHdr = byId('wowRemarksHdr');
	if (remarksHdr) remarksHdr.classList.toggle('hidden', !showRemarks);

	let totalSkus = 0;
	groups.forEach(g => {
		totalSkus += (g.items || []).length;
	});
	byId('wowSkuCount').textContent = String(totalSkus);
	renderPills(groups);

	let fmtPeso2 = v => Number(v || 0) > 0 ? Number(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '';
	let rowsHtml = [];
	groups.forEach(g => {
		let grpName = g.group;
		let items = g.items || [];
		rowsHtml.push(`
	<tr class="bg-slate-100 wow-category-header cursor-pointer select-none" data-group="${esc(grpName)}" onclick="toggleWowCategory(this)">
	  <td class="px-4 py-2.5 bg-slate-100 sticky left-0 z-20 border-r border-slate-200 shadow-lg">
		<div class="flex items-center gap-2.5">
		  <svg class="wow-cat-chevron w-3.5 h-3.5 text-slate-500 shrink-0" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>
		  <span class="font-bold text-slate-700 text-xs uppercase tracking-wide">${esc(grpName)}</span>
		  <span class="px-2 py-0.5 bg-slate-200 text-slate-600 text-xs font-medium rounded-full">${items.length} items</span>
		</div>
	  </td>
	  <td colspan="${showRemarks ? 11 : 10}" class="bg-slate-100"></td>
	</tr>
  `);

		items.forEach(sku => {
			let srp = Number(sku.srp || 0);
			let searchStr = `${sku.code || ''} ${sku.description || ''} ${grpName} ${srp.toFixed(2)}`.toLowerCase();
			let delQty = Number(sku.delivery_tom_qty || 0);
			let delPeso = Number(sku.delivery_tom_peso || 0);
			let wQty = Number(sku.wastage_qty || 0);
			let wAmt = Number(sku.wastage_amount || 0);
			let d3 = Number(sku.ending_d3_qty || 0);

			rowsHtml.push(`
	  <tr class="wow-sku-row hover:bg-slate-50 transition-colors" data-product-id="${esc(sku.product_id || '')}" data-srp="${srp}" data-group="${esc(grpName)}" data-kpi-excluded="${sku.kpi_excluded ? '1' : '0'}" data-search="${esc(searchStr)}">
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
		<td class="wow-del-tom-peso-cell px-3 pr-4 py-2 text-right bg-sky-50/20 text-xs ${delPeso > 0 ? 'text-sky-800 font-semibold' : 'text-slate-400'}" data-field="del_tom_peso" data-peso="${delPeso}">${fmtPeso2(delPeso)}</td>
		<td class="px-2.5 py-2 text-center border-l-2 border-emerald-300 bg-rose-50/30 font-semibold ${wQty > 0 ? 'text-rose-700' : 'text-slate-400'}" data-field="wastage_qty">${fmtInt(wQty)}</td>
		<td class="px-3 pr-4 py-2 text-right bg-rose-50/30 text-xs ${wAmt > 0 ? 'text-rose-700 font-semibold' : 'text-slate-400'}" data-field="wastage_amount">${fmtPeso2(wAmt)}</td>
		<td class="px-2.5 py-2 text-center font-semibold text-slate-800" data-field="quantity_sold">${fmtInt(sku.qty_sold)}</td>
		<td class="px-2.5 py-2 text-center border-l-2 border-emerald-200 text-slate-700" data-field="ending_d5_qty">${fmtInt(sku.ending_d5_qty)}</td>
		<td class="px-2.5 py-2 text-center text-slate-700" data-field="ending_d4_qty">${fmtInt(sku.ending_d4_qty)}</td>
		<td class="px-2.5 py-2 text-center bg-amber-50/40 font-bold ${d3 > 0 ? 'text-amber-700' : 'text-slate-400'}" data-field="ending_d3_qty">${fmtInt(d3)}</td>
		<td class="px-2.5 py-2 text-center border-l-2 border-indigo-200 bg-indigo-50/40 font-bold text-indigo-950" data-field="total_ending_qty">${fmtInt(sku.total_ending_qty)}</td>
		<td class="px-2.5 py-2 text-right bg-indigo-50/40 text-xs font-semibold text-indigo-900" data-field="total_peso_srp">${fmtPeso(sku.total_peso_srp)}</td>
		${showRemarks ? `<td class="px-3 py-2 text-xs text-slate-500 max-w-[200px] truncate" data-field="remarks" title="${esc(sku.remarks)}">${esc(sku.remarks || '')}</td>` : ''}
	  </tr>
	`);
		});
	});

	byId('wowMatrixBody').innerHTML = rowsHtml.join('');
	filterWowRows();
}

function renderStores(data) {
	let stores = data.store_summaries || [];
	byId('wowStoreCount').textContent = String(stores.length);
	byId('wowStoresGrid').innerHTML = stores.map(st => {
		let varPos = Number(st.variance_peso || 0) > 0;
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
	let alerts = data.alerts || [];
	let stores = data.store_summaries || [];
	let d3Lbl = (data.labels && data.labels.d3) || 'D+3';
	let badge = byId('wowAlertsBadge');
	badge.textContent = String(alerts.length);
	badge.classList.toggle('hidden', alerts.length === 0);

	if (!alerts.length) {
		byId('wowAlertsBody').innerHTML = `<tr><td colspan="7" class="px-6 py-10 text-center text-sm text-emerald-700 font-semibold">Zero wastage and zero near-expiry (${esc(d3Lbl)}) stock recorded for ${esc(data.filters.date_display)}.</td></tr>`;
		return;
	}

	byId('wowAlertsBody').innerHTML = alerts.map(sku => {
		let chips = stores.map(st => {
			let sdata = (sku.by_store || {})[st.id];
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
		let resp = await fetch('/apis/wow_v2?' + buildParams().toString(), {
			headers: {
				'Accept': 'application/json'
			},
			credentials: 'same-origin'
		});
		let data = await resp.json();
		if (data.type !== 'success') {
			alert(data.message || 'Unable to load WOW data.');
			return;
		}
		state.data = data;
		if (data.cluster) {
			state.clusterId = data.cluster.id;
			let badge = byId('wowClusterBadge');
			if (badge) badge.textContent = data.cluster.name || '';
			let clusterSel = byId('wowFilterCluster');
			if (clusterSel && String(clusterSel.value) !== String(data.cluster.id)) {
				clusterSel.value = String(data.cluster.id);
			}
		}
		if (Array.isArray(data.stores)) {
			let storeSel = byId('wowFilterStore');
			if (storeSel) {
				let curStore = String(data.filters?.store_id || '');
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
			let url = new URL(window.location.href);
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
	let kpis = data.cluster_kpis || {};
	let fmtInt = v => Math.round(Number(v || 0)).toLocaleString('en-US');
	if (byId('wowDashSoldQty')) byId('wowDashSoldQty').textContent = fmtInt(kpis.sold_qty);
	if (byId('wowDashSoldSales')) byId('wowDashSoldSales').textContent = fmtInt(kpis.actual);
	if (byId('wowDashBestEstimate')) byId('wowDashBestEstimate').textContent = fmtInt(kpis.best_estimate);
	if (byId('wowDashStockBalance')) byId('wowDashStockBalance').textContent = fmtInt((kpis.ei_peso || 0) + (kpis.delivery_tom || 0));
	if (byId('wowDashWastage')) byId('wowDashWastage').textContent = fmtInt(kpis.wastage_peso);

	let allSkus = [];
	(data.grouped_sku_rows || []).forEach(g => (g.items || []).forEach(i => allSkus.push(i)));
	let labels = data.labels || {};

	let grpGroups = new Set(['GREETING CAKES', 'ROLLS', 'PREMIUM', 'CREMA DE FRUTA']);
	let pbdGroups = new Set(['BREADS', 'TRAY PRODUCTS', 'PBD']);
	let renderTopRankedList = (containerId, items, metricKey, barColorClass, emptyLabel) => {
		let container = byId(containerId);
		if (!container) return;
		let top = items
			.filter(s => Number(s[metricKey] || 0) > 0)
			.sort((a, b) => Number(b[metricKey] || 0) - Number(a[metricKey] || 0))
			.slice(0, 10);
		if (!top.length) {
			container.innerHTML = `<div class="px-4 py-6 text-center text-xs text-slate-400">${emptyLabel}</div>`;
			return;
		}
		container.innerHTML = top.map((s, idx) => {
			let val = Math.round(Number(s[metricKey] || 0));
			let catTxt = s.wow_group || s.category || '-';
			return `
	  <div class="grid grid-cols-12 items-center px-3 py-2.5 hover:bg-slate-50/70 transition">
		<div class="col-span-1 text-xs font-semibold text-slate-400 tabular-nums">${idx + 1}</div>
		<div class="col-span-3 pr-2 text-[11px] font-semibold text-slate-500 truncate" title="${esc(catTxt)}">${esc(catTxt)}</div>
		<div class="col-span-6 pr-3 min-w-0">
		  <div class="text-xs font-semibold text-slate-800 truncate" title="${esc(s.description)}">${esc(s.description)}</div>
		</div>
		<div class="col-span-2 text-right text-xs font-bold text-slate-900 tabular-nums">${fmtInt(val)}</div>
	  </div>
	`;
		}).join('');
	};

	let grpSkus = allSkus.filter(s => grpGroups.has(String(s.wow_group || '').trim().toUpperCase()));
	let pbdSkus = allSkus.filter(s => pbdGroups.has(String(s.wow_group || '').trim().toUpperCase()));
	renderTopRankedList('wowTopGrpVolumeList', grpSkus, 'qty_sold', 'bg-blue-500', 'No GRP sales recorded');
	renderTopRankedList('wowTopGrpVulnList', grpSkus, 'ending_d3_qty', 'bg-amber-500', 'No GRP Day 3 stock');
	renderTopRankedList('wowTopPbdVolumeList', pbdSkus, 'qty_sold', 'bg-sky-500', 'No PBD sales recorded');
	renderTopRankedList('wowTopPbdVulnList', pbdSkus, 'ending_d3_qty', 'bg-orange-500', 'No PBD Day 3 stock');

	document.querySelectorAll('.wowAgeD5Label').forEach(el => {
		el.textContent = labels.d5 || 'Day 1';
	});
	document.querySelectorAll('.wowAgeD4Label').forEach(el => {
		el.textContent = labels.d4 || 'Day 2';
	});
	document.querySelectorAll('.wowAgeD3Label').forEach(el => {
		el.textContent = labels.d3 || 'Day 3';
	});
	document.querySelectorAll('.wowAgeD2Label').forEach(el => {
		el.textContent = labels.d2 || 'Day 4';
	});

	let sumSkus = list => list.reduce((acc, s) => {
		let d5 = Number(s.ending_d5_qty || 0);
		let d4 = Number(s.ending_d4_qty || 0);
		let d3 = Number(s.ending_d3_qty || 0);
		let d2 = Number(s.wastage_qty ?? s.ending_d2_qty ?? 0);
		acc.qty_sold += Number(s.qty_sold || 0);
		acc.d5 += d5;
		acc.d4 += d4;
		acc.d3 += d3;
		acc.d2 += d2;
		return acc;
	}, {
		qty_sold: 0,
		d5: 0,
		d4: 0,
		d3: 0,
		d2: 0
	});

	let grpRows = [{
			label: 'Greeting Cakes',
			...sumSkus(allSkus.filter(s => String(s.wow_group || '').trim().toUpperCase() === 'GREETING CAKES'))
		},
		{
			label: 'Rolls',
			...sumSkus(allSkus.filter(s => String(s.wow_group || '').trim().toUpperCase() === 'ROLLS'))
		},
		{
			label: 'Premium',
			...sumSkus(allSkus.filter(s => ['PREMIUM', 'CREMA DE FRUTA'].includes(String(s.wow_group || '').trim().toUpperCase())))
		},
	];
	let grpTotal = {
		label: 'TOTAL CAKES',
		qty_sold: grpRows.reduce((s, r) => s + Number(r.qty_sold || 0), 0),
		d5: grpRows.reduce((s, r) => s + Number(r.d5 || 0), 0),
		d4: grpRows.reduce((s, r) => s + Number(r.d4 || 0), 0),
		d3: grpRows.reduce((s, r) => s + Number(r.d3 || 0), 0),
		d2: grpRows.reduce((s, r) => s + Number(r.d2 || 0), 0),
		isTotal: true,
	};

	let breadsSum = sumSkus(allSkus.filter(s => String(s.wow_group || '').trim().toUpperCase() === 'BREADS'));
	let traySum = sumSkus(allSkus.filter(s => String(s.wow_group || '').trim().toUpperCase() === 'TRAY PRODUCTS'));
	let gmSum = sumSkus(allSkus.filter(s => String(s.wow_group || '').trim().toUpperCase() === 'GM PRODUCTS'));
	let pbdRows = [{
			label: 'Breads',
			...breadsSum
		},
		{
			label: 'Tray',
			...traySum
		},
		{
			label: 'GM',
			...gmSum
		},
	];
	let pbdTotal = {
		label: 'TOTAL PBD',
		qty_sold: pbdRows.reduce((s, r) => s + Number(r.qty_sold || 0), 0),
		d5: pbdRows.reduce((s, r) => s + Number(r.d5 || 0), 0),
		d4: pbdRows.reduce((s, r) => s + Number(r.d4 || 0), 0),
		d3: pbdRows.reduce((s, r) => s + Number(r.d3 || 0), 0),
		d2: pbdRows.reduce((s, r) => s + Number(r.d2 || 0), 0),
		isTotal: true,
	};

	let renderAgeTable = (tbodyId, rows, totalRow) => {
		let tbody = byId(tbodyId);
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

	let invClassGrid = byId('wowInvLevelClassGrid');
	if (invClassGrid) {
		let storeList = data.store_summaries || [];
		let buckets = [
			{ key: 'manageable', title: 'MANAGEABLE', headerCls: 'bg-emerald-600 text-white', wrapCls: 'border-emerald-300 bg-emerald-50/40', rows: [] },
			{ key: 'low', title: 'CRITICALLY LOW', headerCls: 'bg-orange-600 text-white', wrapCls: 'border-orange-300 bg-orange-50/40', rows: [] },
			{ key: 'vulnerable', title: 'VULNERABLE', headerCls: 'bg-amber-500 text-white', wrapCls: 'border-amber-300 bg-amber-50/40', rows: [] },
			{ key: 'high', title: 'CRITICALLY HIGH', headerCls: 'bg-red-700 text-white', wrapCls: 'border-red-300 bg-red-50/40', rows: [] },
		];
		storeList.forEach(st => {
			let ntgt = Number(st.next_day_tgt || 0);
			if (ntgt <= 0) return;
			let vpeso = Number(st.variance_peso || 0);
			let vdays = vpeso / ntgt;
			let item = { name: st.name || '-', variance_peso: vpeso, days: vdays };
			if (vdays < 1) buckets[1].rows.push(item);
			else if (vdays <= 1.5) buckets[0].rows.push(item);
			else if (vdays < 2) buckets[2].rows.push(item);
			else buckets[3].rows.push(item);
		});
		let fmtPesoVar = v => `${v >= 0 ? '+' : '-'}₱${Math.abs(Math.round(v)).toLocaleString('en-US')}`;
		invClassGrid.innerHTML = buckets.map(b => {
			b.rows.sort((a, c) => c.days - a.days);
			let countLabel = `${b.rows.length} ${b.rows.length === 1 ? 'Store' : 'Stores'}`;
			let bodyHtml = b.rows.length
				? b.rows.map(r => `
					<tr class="border-t border-slate-200/70 hover:bg-white/70">
					  <td class="py-1.5 px-2 font-semibold text-slate-800">${esc(r.name)}</td>
					  <td class="py-1.5 px-2 text-right font-semibold text-slate-700 tabular-nums whitespace-nowrap">${fmtPesoVar(r.variance_peso)}</td>
					  <td class="py-1.5 px-2 text-right font-bold text-slate-900 tabular-nums whitespace-nowrap">${r.days.toFixed(2)}</td>
					</tr>`).join('')
				: `<tr><td colspan="3" class="py-5 text-center text-xs text-slate-400">No stores</td></tr>`;
			return `
				<div class="rounded-xl border ${b.wrapCls} overflow-hidden shadow-sm flex flex-col">
				  <div class="${b.headerCls} px-3 py-2 text-center">
					<div class="text-xs font-extrabold tracking-wide uppercase">${b.title}</div>
					<div class="text-[11px] font-semibold opacity-90">(${countLabel})</div>
				  </div>
				  <div class="overflow-x-auto bg-white/80 flex-1">
					<table class="min-w-full text-xs">
					  <thead>
						<tr class="border-b border-slate-200 bg-slate-50/90 text-[11px] font-bold text-slate-600">
						  <th class="py-1.5 px-2 text-left">Store</th>
						  <th class="py-1.5 px-2 text-right">Peso Var</th>
						  <th class="py-1.5 px-2 text-right">Days</th>
						</tr>
					  </thead>
					  <tbody>${bodyHtml}</tbody>
					</table>
				  </div>
				</div>`;
		}).join('');
	}
	return {
		grpTotal,
		pbdTotal
	};
}

function renderWowDashboardCharts(data) {
	if (!data) return;
	let ageTotals = renderWowDashboardListsAndTables(data);
	if (typeof Chart === 'undefined') return;

	// 1. 7-Day Sold & Wastage Trend
	let trend = data.trend_7d || [];
	destroyWowChart('trend');
	let trendCtx = byId('wowTrendChart')?.getContext('2d');
	if (trendCtx) {
		wowCharts.trend = new Chart(trendCtx, {
			type: 'bar',
			data: {
				labels: trend.map(t => t.label),
				datasets: [{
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
					y: {
						beginAtZero: true,
						title: {
							display: true,
							text: 'Amount'
						}
					},
					y1: {
						beginAtZero: true,
						position: 'right',
						grid: {
							drawOnChartArea: false
						},
						title: {
							display: true,
							text: '%'
						}
					},
				},
			},
		});
	}

	// 2. Per-Cluster (All / Multi-Cluster) or Per-Store Comparison
	let clusterComparison = data.cluster_comparison || [];
	let isMultiCluster = String(data.cluster?.id || '') === 'all' && Array.isArray(clusterComparison) && clusterComparison.length > 0;
	let rows = isMultiCluster ? clusterComparison : (data.store_summaries || []);
	let isStoreLevel = !isMultiCluster;
	if (byId('wowComparisonTitle')) {
		byId('wowComparisonTitle').textContent = isMultiCluster ?
			'Per-Cluster Sold, Best Estimate & Stock' :
			'Per-Store Sold, Best Estimate & Stock';
	}
	if (byId('wowComparisonSub')) {
		byId('wowComparisonSub').textContent = isMultiCluster ?
			'Sold (Net Sales), Best Estimate (7d Avg), EI Peso, Next Tgt & Wastage' :
			'Sold (Net Sales), Best Estimate (7d Avg), EI + Del Tom, Next Tgt & Wastage';
	}
	destroyWowChart('store');
	let storeCtx = byId('wowStoreChart')?.getContext('2d');
	if (storeCtx) {
		wowCharts.store = new Chart(storeCtx, {
			type: 'bar',
			data: {
				labels: rows.map(r => r.name),
				datasets: [{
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
				scales: {
					y: {
						beginAtZero: true
					}
				},
			},
		});
	}

	// 3. Top 10 Wastage SKUs
	let allSkus = [];
	(data.grouped_sku_rows || []).forEach(g => (g.items || []).forEach(i => allSkus.push(i)));
	let topWaste = allSkus
		.filter(s => Number(s.wastage_amount || 0) > 0)
		.sort((a, b) => Number(b.wastage_amount || 0) - Number(a.wastage_amount || 0))
		.slice(0, 10);
	destroyWowChart('topWaste');
	let topCtx = byId('wowTopWasteChart')?.getContext('2d');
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
				plugins: {
					legend: {
						display: false
					}
				},
				scales: {
					x: {
						beginAtZero: true
					}
				},
			},
		});
	}

	// 4. Category Expiry Aging
	let conso = data.cluster_conso || {};
	let labels = data.labels || {};
	let cats = ['GREETING CAKES', 'ROLLS', 'PREMIUM', 'PBD'];
	destroyWowChart('aging');
	let agingCtx = byId('wowAgingChart')?.getContext('2d');
	if (agingCtx) {
		wowCharts.aging = new Chart(agingCtx, {
			type: 'bar',
			data: {
				labels: cats,
				datasets: [{
						label: labels.d5 || 'D+5',
						data: cats.map(c => Number(conso[c]?.d5 || 0)),
						backgroundColor: 'rgba(16, 185, 129, 0.78)'
					},
					{
						label: labels.d4 || 'D+4',
						data: cats.map(c => Number(conso[c]?.d4 || 0)),
						backgroundColor: 'rgba(14, 165, 233, 0.78)'
					},
					{
						label: labels.d3 || 'D+3',
						data: cats.map(c => Number(conso[c]?.d3 || 0)),
						backgroundColor: 'rgba(245, 158, 11, 0.85)'
					},
					{
						label: labels.d2 || 'Day 4',
						data: cats.map(c => Number(conso[c]?.d2 || 0)),
						backgroundColor: 'rgba(244, 63, 94, 0.85)'
					},
				],
			},
			options: {
				responsive: true,
				maintainAspectRatio: false,
				scales: {
					x: {
						stacked: true
					},
					y: {
						stacked: true,
						beginAtZero: true
					}
				},
			},
		});
	}

	let grpTotal = ageTotals?.grpTotal || {
		d5: 0,
		d4: 0,
		d3: 0,
		d2: 0
	};
	let pbdTotal = ageTotals?.pbdTotal || {
		d5: 0,
		d4: 0,
		d3: 0,
		d2: 0
	};

	let renderAgeDonut = (chartKey, canvasId, titleLabel, totalRow) => {
		destroyWowChart(chartKey);
		let ctx = byId(canvasId)?.getContext('2d');
		if (!ctx) return;
		let totalEi = Math.round(Number(totalRow.d5 || 0) + Number(totalRow.d4 || 0) + Number(totalRow.d3 || 0) + Number(totalRow.d2 || 0));
		let values = totalEi > 0 ? [Math.round(totalRow.d5 || 0), Math.round(totalRow.d4 || 0), Math.round(totalRow.d3 || 0), Math.round(totalRow.d2 || 0)] : [1];
		let colors = totalEi > 0 ? ['#10b981', '#0ea5e9', '#f59e0b', '#ef4444'] : ['#e2e8f0'];
		let centerTextPlugin = {
			id: 'wowDonutCenter_' + chartKey,
			afterDraw(chart) {
				let {
					ctx: c,
					chartArea: area
				} = chart;
				if (!area) return;
				let cx = (area.left + area.right) / 2;
				let cy = (area.top + area.bottom) / 2;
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
				datasets: [{
					data: values,
					backgroundColor: colors,
					borderWidth: 0,
					hoverOffset: 4
				}],
			},
			options: {
				responsive: true,
				maintainAspectRatio: false,
				cutout: '70%',
				plugins: {
					legend: {
						display: false
					}
				},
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
	let panel = byId('wow-panel-' + tab);
	let btn = byId('wow-tab-' + tab);
	if (panel) panel.classList.remove('hidden');
	if (btn) {
		btn.classList.add('bg-slate-900', 'text-white');
		btn.classList.remove('bg-white', 'border', 'border-slate-200', 'text-slate-700');
	}
	let filterBar = byId('wowFilterBar');
	if (filterBar) filterBar.classList.toggle('hidden', tab !== 'matrix');
	if (tab === 'dashboard' && state.data) {
		renderWowDashboardCharts(state.data);
	}
};

window.selectWowCategory = function (btn) {
	state.activeCategory = (btn.dataset.cat || '').trim().toUpperCase();
	document.querySelectorAll('.wow-cat-pill').forEach(pill => {
		let isActive = (pill.dataset.cat || '').trim().toUpperCase() === state.activeCategory;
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
	let group = headerRow.dataset.group;
	let collapsed = headerRow.classList.toggle('is-collapsed');
	document.querySelectorAll(`.wow-sku-row[data-group="${CSS.escape(group)}"]`).forEach(row => {
		row.classList.toggle('hidden', collapsed);
	});
};

window.filterWowRows = function () {
	let query = (byId('wowSkuSearch').value || '').trim().toLowerCase();
	let cat = state.activeCategory;
	let visibleGroups = new Set();
	document.querySelectorAll('.wow-sku-row').forEach(row => {
		let matchSearch = !query || (row.dataset.search || '').includes(query);
		let matchCat = !cat || (row.dataset.group || '').toUpperCase() === cat;
		let show = matchSearch && matchCat;
		row.style.display = show ? '' : 'none';
		if (show) visibleGroups.add((row.dataset.group || '').toUpperCase());
	});
	document.querySelectorAll('.wow-category-header').forEach(hdr => {
		let grp = (hdr.dataset.group || '').toUpperCase();
		hdr.style.display = visibleGroups.has(grp) ? '' : 'none';
	});
};

window.updateWowDeliveryPeso = function (inputEl) {
	let qty = Math.max(0, parseInt(inputEl.value || '0', 10) || 0);
	let srp = parseFloat(inputEl.dataset.srp || '0') || 0;
	let peso = qty * srp;
	let row = inputEl.closest('tr');
	let pesoCell = row ? row.querySelector('.wow-del-tom-peso-cell') : null;
	if (pesoCell) {
		pesoCell.dataset.peso = String(peso);
		pesoCell.textContent = peso > 0 ? peso.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '';
		pesoCell.classList.toggle('text-sky-800', peso > 0);
		pesoCell.classList.toggle('font-semibold', peso > 0);
		pesoCell.classList.toggle('text-slate-400', peso <= 0);
	}
	let totalDelTom = 0;
	document.querySelectorAll('.wow-del-tom-peso-cell').forEach(cell => {
		if (cell.closest('tr')?.dataset.kpiExcluded === '1') return;
		totalDelTom += parseFloat(cell.dataset.peso || '0') || 0;
	});
	let delTomEl = byId('wowKpiDelTom');
	if (delTomEl) delTomEl.textContent = Math.round(totalDelTom).toLocaleString();
	updateVarianceCard(state.eiPeso + totalDelTom - state.nextDayTgt);
};

window.saveWowDeliveryTomorrow = async function (inputEl) {
	let productId = inputEl.dataset.productId;
	if (!productId) return;
	let qty = Math.max(0, parseInt(inputEl.value || '0', 10) || 0);
	inputEl.value = qty > 0 ? String(qty) : '';
	window.updateWowDeliveryPeso(inputEl);

	inputEl.classList.add('ring-2', 'ring-amber-300');
	try {
		let resp = await fetch('/cluster-manager/wow/save-delivery-tomorrow', {
			method: 'POST',
			headers: {
				'Content-Type': 'application/json'
			},
			body: JSON.stringify({
				date: state.date,
				cluster_id: state.clusterId,
				store_id: state.storeId || null,
				product_id: productId,
				quantity: qty
			})
		});
		let res = await resp.json();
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

window.updateInventoryRow = function (inp) {
	if (!inp || !inp.classList || !inp.classList.contains('wow-del-tom-input')) return;
	let td = inp.closest('td');
	if (td && td.classList.contains('excel-cell-editing')) {
		window.updateWowDeliveryPeso(inp);
	} else {
		window.saveWowDeliveryTomorrow(inp);
	}
};

let areaSelEl = byId('wowFilterArea');
let clusterSelEl = byId('wowFilterCluster');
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
	let params = new URLSearchParams(window.location.search);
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
