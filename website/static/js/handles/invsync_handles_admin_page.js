let invenSyncData = null;
let currentTab = 'summary';
let previusData = "";
let INV_CACHE_KEY = "INV_DASHPREV";
let INV_CACHE_TTL_MS = 3 * 60 * 60 * 1000;



function readInvenSyncCache(storeScope) {
    try {
        let raw = localStorage.getItem(INV_CACHE_KEY);
        if (!raw) return null;
        let cached = JSON.parse(raw);
        if (!cached || !cached.data || !cached.timestamp) return null;
        if (cached.storeScope !== storeScope) return null;
        if (Date.now() - cached.timestamp > INV_CACHE_TTL_MS) {
            localStorage.removeItem(INV_CACHE_KEY);
            return null;
        }
        return cached;
    } catch (e) {
        return null;
    }
}

function writeInvenSyncCache(storeScope, data) {
    try {
        localStorage.setItem(INV_CACHE_KEY, JSON.stringify({
            timestamp: Date.now(),
            storeScope: storeScope,
            data: data
        }));
    } catch (e) {
        console.warn('[InvenSync] cache write failed:', e);
    }
}

function hideInvenSyncLoading() {
    document.getElementById('invensyncStoreLoading').style.display = 'none';
    try {
        postMessageToParent("function:hideSpaLoading");
    } catch (e) {
    }
}

function renderInvenSyncData(data) {
    invenSyncData = data;
    renderStoreCards(data.store_summaries);
    populateForceBeginningSelect(data.stores);
    populateStoreConfigSelect(data.stores);
    renderGlobalConfigFields(data.config_fields, data.global_invensync_config);
    renderStoreConfigFields(data.config_fields);
    renderForceBeginningWaiting(data.stores, data.global_invensync_config);
    filterInvensyncStores();
    hideInvenSyncLoading();
}

function loadInvenSyncData() {
    let storeScope = localStorage.getItem('storeScope') || 'official';
    let clusterParam = (typeof initialClusterId !== 'undefined' && initialClusterId) ? `&cluster_id=${encodeURIComponent(initialClusterId)}` : '';
    let cacheKey = `${storeScope}:${(typeof initialClusterId !== 'undefined' && initialClusterId) ? initialClusterId : 'all'}`;
    let url = `/apis/get_invensync_data?store_scope=${encodeURIComponent(storeScope)}${clusterParam}`;

    let cached = readInvenSyncCache(cacheKey);
    let renderedFromCache = false;

    if (cached) {
        previusData = JSON.stringify(cached.data);
        renderInvenSyncData(cached.data);
        renderedFromCache = true;
		console.log("Rendering from CACHE");
    }

    fetch(url, { credentials: 'same-origin' })
        .then(response => response.json())
        .then(data => {
            if ((localStorage.getItem('storeScope') || 'official') !== storeScope) return;

            if (data.type !== 'success') {
                if (!renderedFromCache) {
                    toast.error(data.message || 'Unable to load Invensync data.');
                    hideInvenSyncLoading();
                } else {
                    console.error('[InvenSync] background refresh failed:', data.message);
                }
                return;
            }

            let freshData = JSON.stringify(data);
            writeInvenSyncCache(cacheKey, data);

            if (renderedFromCache && freshData === previusData) return;

            previusData = freshData;
            renderInvenSyncData(data);
        })
        .catch(error => {
            if (!renderedFromCache) {
                toast.error(error.message || 'Failed to load Invensync data.');
                hideInvenSyncLoading();
            } else {
                console.error('[InvenSync] background refresh failed:', error);
            }
        });
}

// --- Tab switching ---

function initTabsFromRole() {
    let restrictedRoles = ['General Manager', 'Auditor', 'Area Manager', 'Operations Manager', 'Cluster Manager'];
    if (!restrictedRoles.includes(currentUserRole)) {
        let cfgBtn = document.getElementById('configTabBtn');
        let storeCfgBtn = document.getElementById('storeConfigTabBtn');
        if (cfgBtn) cfgBtn.style.display = '';
        if (storeCfgBtn) storeCfgBtn.style.display = '';
    }
}

function switchInvenSyncTab(tab, pushState) {
    let restrictedRoles = ['General Manager', 'Auditor', 'Area Manager', 'Operations Manager', 'Cluster Manager'];
    if (restrictedRoles.includes(currentUserRole) && (tab === 'config' || tab === 'store_config')) {
        tab = 'summary';
    }
    currentTab = tab;

    let summaryTab = document.getElementById('summaryTab');
    let configTab = document.getElementById('configTab');
    let storeConfigTab = document.getElementById('storeConfigTab');
    if (summaryTab) summaryTab.style.display = tab === 'summary' ? 'block' : 'none';
    if (configTab) configTab.style.display = tab === 'config' ? 'block' : 'none';
    if (storeConfigTab) storeConfigTab.style.display = tab === 'store_config' ? 'block' : 'none';

    [
        [document.getElementById('summaryTabBtn'), tab === 'summary'],
        [document.getElementById('configTabBtn'), tab === 'config'],
        [document.getElementById('storeConfigTabBtn'), tab === 'store_config']
    ].forEach(([button, isActive]) => {
        if (!button) return;
        button.classList.toggle('bg-slate-900', isActive);
        button.classList.toggle('text-white', isActive);
        button.classList.toggle('bg-slate-100', !isActive);
        button.classList.toggle('text-slate-700', !isActive);
        button.setAttribute('aria-pressed', isActive ? 'true' : 'false');
    });

    if (pushState) {
        let params = new URLSearchParams(window.location.search);
        params.set('tab', tab);
        history.pushState({ tab }, '', `${window.location.pathname}?${params.toString()}`);
    }
}

function handleSummaryTabClick() { switchInvenSyncTab('summary', true); }
function handleConfigTabClick() { switchInvenSyncTab('config', true); }
function handleStoreConfigTabClick() { switchInvenSyncTab('store_config', true); }

window.addEventListener('popstate', (event) => {
    let tab = (event.state && event.state.tab) || 'summary';
    switchInvenSyncTab(tab, false);
});

// --- Store card rendering ---

function getStoreNameSizeClass(name) {
    let storeScope = localStorage.getItem('storeScope') || 'official';
    let length = (name || '').length;
    if (storeScope === 'starlink' && length > 32) return 'text-xs';
    if (storeScope === 'starlink' && length > 22) return 'text-sm';
    return 'text-base';
}

function getPresenceClasses(state) {
    if (state === 'online') return ['shadow-[0_0_20px_6px_rgba(52,211,153,0.45)]', 'ring-emerald-400/50'];
    if (state === 'active') return ['shadow-[0_0_20px_6px_rgba(56,189,248,0.45)]', 'ring-sky-400/50'];
    if (state === 'idle') return ['shadow-[0_0_20px_6px_rgba(148,163,184,0.4)]', 'ring-slate-400/50'];
    return ['shadow-[0_0_20px_6px_rgba(248,113,113,0.45)]', 'ring-red-400/50'];
}

function getPresenceTitle(state) {
    if (state === 'online') return 'Online / Browsing';
    if (state === 'active') return 'Typing / Inputting / Uploading';
    if (state === 'idle') return 'Idle / AFK';
    return 'Offline';
}

function fillStatusPill(container, status, label) {
    let template = document.getElementById('statusPillTemplate');
    let node = template.content.cloneNode(true);
    let wrapper = node.querySelector('[data-cell="wrapper"]');
    let titleText = node.querySelector('[data-cell="title-text"]');
    let dot = node.querySelector('[data-cell="dot"]');
    let copy = node.querySelector('[data-cell="copy"]');
    let pills = node.querySelector('[data-cell="pills"]');

    let isUpToDate = status ? status.is_up_to_date : false;

    if (isUpToDate) {
        wrapper.classList.add('is-current', 'border-emerald-200', 'bg-emerald-50');
        wrapper.querySelector('[data-cell="title-row"]').classList.add('text-emerald-700');
        dot.classList.add('bg-emerald-500');
        titleText.textContent = `${label} up to date through ${status.latest_date || 'N/A'}`;
    } else {
        wrapper.classList.add('is-missing', 'border-amber-200', 'bg-amber-50');
        wrapper.querySelector('[data-cell="title-row"]').classList.add('text-amber-800');
        dot.classList.add('bg-amber-500');
        titleText.textContent = `${label} not up to date`;

        let missingCount = status ? status.missing_count : 0;
        copy.textContent = `${missingCount} missing date${missingCount === 1 ? '' : 's'} this month.`;
        copy.classList.add('text-amber-800/80');
        copy.style.display = '';

        let missingDates = (status && status.missing_dates) || [];
        let missingRanges = (status && status.missing_ranges) || [];
        let pillItems = [];
        if (missingDates.length && missingDates.length <= 3) {
            pillItems = missingDates.slice(0, 3).map(d => d.label);
        } else if (missingRanges.length) {
            pillItems = missingRanges.slice(0, 3).map(r => r.label);
            if (missingRanges.length > 3) {
                pillItems.push(`+${missingRanges.length - 3} more range${missingRanges.length - 3 === 1 ? '' : 's'}`);
            }
        }
        if (pillItems.length) {
            pillItems.forEach(text => {
                let pillSpan = document.createElement('span');
                pillSpan.className = 'status-pill rounded-full bg-white/80 px-2 py-0.5 text-[11px] font-semibold text-amber-800 ring-1 ring-amber-200';
                pillSpan.textContent = text;
                pills.appendChild(pillSpan);
            });
            pills.style.display = '';
        }
    }

    container.appendChild(node);
}

function renderStoreCards(storeSummaries) {
    let grid = document.getElementById('invensyncStoreGrid');
    grid.innerHTML = '';
    let template = document.getElementById('storeCardTemplate');

    let upToDateCount = 0;
    storeSummaries.forEach(summary => {
        if (summary.update_status && summary.update_status.inventory && summary.update_status.inventory.is_up_to_date && summary.update_status.pos_sold && summary.update_status.pos_sold.is_up_to_date && summary.update_status.delivery && summary.update_status.delivery.is_up_to_date) {
            upToDateCount += 1;
        }
        let node = template.content.cloneNode(true);
        let card = node.querySelector('[data-cell="card"]');
        let store = summary.store;

        card.dataset.storeSearch = `${store.name} ${store.id}`.toLowerCase();

        let presenceIcon = node.querySelector('[data-cell="presence-icon"]');
        presenceIcon.dataset.storeId = store.id;
        presenceIcon.classList.add(...getPresenceClasses(summary.presence_state));
        presenceIcon.title = getPresenceTitle(summary.presence_state);
        presenceIcon.classList.add('invensync-presence-icon');

        let nameEl = node.querySelector('[data-cell="store-name"]');
        nameEl.textContent = store.name;
        nameEl.classList.add(getStoreNameSizeClass(store.name));

        node.querySelector('[data-cell="store-id"]').textContent = `Store ID: ${store.id}`;

        if (summary.has_data && summary.inventory) {
            let link = node.querySelector('[data-cell="view-details-link"]');
            let params = new URLSearchParams();
            if (summary.inventory.inventory_date_iso) params.set('date', summary.inventory.inventory_date_iso);
            params.set('store_id', store.id);
            link.href = `${invenSyncDetailBaseUrl}?${params.toString()}`;
            link.style.display = '';

            let dateWrap = node.querySelector('[data-cell="inventory-date-wrap"]');
            node.querySelector('[data-cell="inventory-date"]').textContent = summary.inventory.inventory_date || 'N/A';
            dateWrap.style.display = '';
        } else {
            node.querySelector('[data-cell="no-data-badge"]').style.display = '';
            node.querySelector('[data-cell="no-records"]').style.display = '';
        }

        let statusScroll = node.querySelector('[data-cell="status-scroll"]');
        statusScroll.setAttribute('aria-label', `Update status for ${store.name}`);
        fillStatusPill(statusScroll, summary.update_status.inventory, 'Inventory');
        fillStatusPill(statusScroll, summary.update_status.pos_sold, 'POS Sold');
        fillStatusPill(statusScroll, summary.update_status.delivery, 'Delivery');

        let tierButtons = {
            '5_percent': node.querySelector('[data-cell="tier-5-btn"]'),
            '10_percent': node.querySelector('[data-cell="tier-10-btn"]'),
            '30_percent': node.querySelector('[data-cell="tier-30-btn"]'),
        };
        if (tierButtons['5_percent'] && tierButtons['10_percent'] && tierButtons['30_percent']) {
            Object.entries(tierButtons).forEach(([tier, button]) => {
                button.id = `tier-${tier}-${store.id}`;
                button.addEventListener('click', () => changePricingTier(store.id, tier));
            });
            applyTierButtonClasses(tierButtons, store.store_group);
        }

        grid.appendChild(node);
    });

    let countEl = document.getElementById('invensyncStoreCount');
    if (countEl) countEl.textContent = String(storeSummaries.length);
    let checksEl = document.getElementById('invensyncChecksCurrent');
    if (checksEl) checksEl.textContent = `${upToDateCount}/${storeSummaries.length}`;

    initializeInvensyncCardScrolling();
}

function applyTierButtonClasses(buttons, storeGroup) {
    let base = 'flex-1 text-center px-2 py-2 text-xs font-medium rounded-lg transition';
    let selectedTier = storeGroup === 'non_premium' ? '5_percent'
        : storeGroup === 'premium' ? '10_percent'
        : storeGroup;
    let activeClasses = {
        '5_percent': 'bg-amber-600 text-white',
        '10_percent': 'bg-indigo-600 text-white',
        '30_percent': 'bg-emerald-600 text-white',
    };
    Object.entries(buttons).forEach(([tier, button]) => {
        button.className = `${base} ${tier === selectedTier
            ? activeClasses[tier]
            : 'bg-slate-200 text-slate-700 hover:bg-slate-300'}`;
    });
}

// --- Search filter ---

function filterInvensyncStores() {
    let searchInput = document.getElementById('invensyncStoreSearch');
    let query = String(searchInput?.value || '').trim().toLowerCase();
    let cards = Array.from(document.querySelectorAll('.invensync-store-card'));
    let visibleCount = 0;

    cards.forEach((card) => {
        let haystack = `${card.dataset.storeSearch || ''} ${card.textContent || ''}`.toLowerCase();
        let isMatch = !query || haystack.includes(query);
        card.classList.toggle('hidden', !isMatch);
        if (isMatch) visibleCount += 1;
    });

    let noResults = document.getElementById('invensyncStoreNoResults');
    if (noResults) noResults.classList.toggle('hidden', visibleCount !== 0 || cards.length === 0);
}

// --- Card scroll activation ---

function initializeInvensyncCardScrolling() {
    let cards = Array.from(document.querySelectorAll('.invensync-store-card'));

    let deactivateCards = (exceptCard = null) => {
        cards.forEach((card) => {
            if (card === exceptCard) return;
            card.classList.remove('is-scroll-active');
            card.querySelector('.invensync-card-status-scroll')?.setAttribute('tabindex', '-1');
        });
    };

    cards.forEach((card) => {
        card.addEventListener('click', () => {
            let statusList = card.querySelector('.invensync-card-status-scroll');
            if (!statusList) return;
            deactivateCards(card);
            card.classList.add('is-scroll-active');
            statusList.setAttribute('tabindex', '0');
            statusList.focus({ preventScroll: true });
        });
    });

    document.addEventListener('click', (event) => {
        if (!event.target.closest('.invensync-store-card')) deactivateCards();
    });

    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') deactivateCards();
    });
}

// --- Pricing tier ---

function changePricingTier(storeId, tier) {
    fetch('/apis/update_store_pricing', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ store_id: storeId, tier: tier })
    })
        .then(response => response.json())
        .then(data => {
            if (data.type === 'success') {
                let buttons = {
                    '5_percent': document.getElementById(`tier-5_percent-${storeId}`),
                    '10_percent': document.getElementById(`tier-10_percent-${storeId}`),
                    '30_percent': document.getElementById(`tier-30_percent-${storeId}`),
                };
                applyTierButtonClasses(buttons, tier);
                toast.success(`Pricing tier updated to ${tier.replace('_percent', '%')}.`);
            } else {
                toast.error(data.message || 'Error updating pricing tier');
            }
        })
        .catch(error => toast.error('Error updating pricing tier: ' + error.message));
}

// --- Global config tab ---

function populateForceBeginningSelect(stores) {
    let select = document.getElementById('forceBeginningStore');
    if (!select) return;
    select.innerHTML = '<option value="">Select affected store</option>';
    stores.forEach(store => {
        let option = document.createElement('option');
        option.value = store.id;
        option.textContent = store.name;
        select.appendChild(option);
    });
}

function renderForceBeginningWaiting(stores, config) {
    let forcedIds = new Set((config.force_beginning_store_ids || []).map(String));
    let waitingWrap = document.getElementById('forceBeginningWaiting');
    let waitingList = document.getElementById('forceBeginningWaitingList');
    if (!waitingWrap || !waitingList) return;
    waitingList.innerHTML = '';

    let waitingStores = stores.filter(store => forcedIds.has(String(store.id)));
    if (!waitingStores.length) {
        waitingWrap.style.display = 'none';
        return;
    }
    waitingStores.forEach(store => {
        let badge = document.createElement('span');
        badge.className = 'ml-1 inline-flex rounded-full bg-amber-200 px-2 py-1 font-semibold';
        badge.textContent = store.name;
        waitingList.appendChild(badge);
    });
    waitingWrap.style.display = '';
}

function forceBeginningEntry() {
    let storeId = document.getElementById('forceBeginningStore').value;
    let button = document.getElementById('forceBeginningBtn');
    if (!storeId) {
        toast.warn('Please select a store.');
        return;
    }
    button.disabled = true;
    button.classList.add('opacity-50', 'cursor-not-allowed');

    fetch('/apis/force_invensync_beginning', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ store_id: Number(storeId) })
    })
        .then(response => response.json())
        .then(data => {
            if (data.type !== 'success') throw new Error(data.message || 'Unable to enable Beginning entry.');
            toast.success(data.message);
            loadInvenSyncData();
        })
        .catch(error => toast.error(error.message))
        .finally(() => {
            button.disabled = false;
            button.classList.remove('opacity-50', 'cursor-not-allowed');
        });
}

function backfillPosSold() {
    let button = document.getElementById('backfillPosSoldBtn');
    button.disabled = true;
    button.classList.add('opacity-50', 'cursor-not-allowed');
    button.textContent = 'Running backfill...';

    fetch('/apis/backfill_pos_sold', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
        .then(response => response.json())
        .then(data => {
            if (data.type === 'success') {
                toast.success(data.message || 'Backfill complete.');
            } else {
                toast.error(data.message || 'Backfill failed.');
            }
        })
        .catch(error => toast.error(error.message || 'Request failed.'))
        .finally(() => {
            button.disabled = false;
            button.classList.remove('opacity-50', 'cursor-not-allowed');
            button.textContent = 'Run Backfill';
        });
}

function toggleSelectAll(cls, btn) {
    let checkboxes = document.querySelectorAll('.' + cls);
    let allChecked = Array.from(checkboxes).every(cb => cb.checked);
    checkboxes.forEach(cb => cb.checked = !allChecked);
    btn.textContent = allChecked ? 'Select All' : 'Deselect All';
}

function renderGlobalConfigFields(configFields, globalConfig) {
    let tbody = document.getElementById('globalConfigFieldsBody');
    if (!tbody || !Array.isArray(configFields)) return;
    tbody.innerHTML = '';
    let template = document.getElementById('configFieldRowTemplate');
    let hidden = new Set(globalConfig.hidden_columns || []);
    let locked = new Set(globalConfig.locked_columns || []);
    let editable = new Set(globalConfig.editable_columns || []);

    configFields.forEach(field => {
        let node = template.content.cloneNode(true);
        node.querySelector('[data-cell="label"]').textContent = field.label;
        let hiddenCb = node.querySelector('[data-cell="hidden-checkbox"]');
        let lockedCb = node.querySelector('[data-cell="locked-checkbox"]');
        let editableCb = node.querySelector('[data-cell="editable-checkbox"]');
        hiddenCb.value = field.value;
        lockedCb.value = field.value;
        editableCb.value = field.value;
        hiddenCb.checked = hidden.has(field.value);
        lockedCb.checked = locked.has(field.value);
        editableCb.checked = editable.has(field.value);
        tbody.appendChild(node);
    });
}

function saveInvensyncConfig() {
    let hiddenColumns = Array.from(document.querySelectorAll('.hidden-column-checkbox:checked')).map(el => el.value);
    let lockedColumns = Array.from(document.querySelectorAll('.locked-column-checkbox:checked')).map(el => el.value);
    let editableColumns = Array.from(document.querySelectorAll('.editable-column-checkbox:checked')).map(el => el.value);
    let globalConfig = invenSyncData.global_invensync_config;

    let saveBtn = document.getElementById('saveConfigBtn');
    saveBtn.disabled = true;
    saveBtn.classList.add('opacity-50', 'cursor-not-allowed');
    saveBtn.textContent = 'Saving...';

    fetch('/apis/update_invensync_config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            hidden_rows: globalConfig.hidden_rows || [],
            hidden_columns: hiddenColumns,
            hidden_cells: globalConfig.hidden_cells || [],
            locked_rows: globalConfig.locked_rows || [],
            locked_columns: lockedColumns,
            locked_cells: globalConfig.locked_cells || [],
            editable_columns: editableColumns
        })
    })
        .then(response => response.json())
        .then(data => {
            if (data.type === 'success') {
                toast.success(data.message || 'Global config saved.');
            } else {
                toast.error(data.message || 'Unable to save config.');
            }
        })
        .catch(() => toast.error('Error saving config.'))
        .finally(() => {
            saveBtn.disabled = false;
            saveBtn.classList.remove('opacity-50', 'cursor-not-allowed');
            saveBtn.textContent = 'Save Global Config';
        });
}

// --- Store config tab ---

function populateStoreConfigSelect(stores) {
    let select = document.getElementById('storeConfigSelect');
    if (!select) return;
    select.innerHTML = '<option value="">Select store</option>';
    stores.forEach(store => {
        let option = document.createElement('option');
        option.value = store.id;
        option.textContent = store.name;
        select.appendChild(option);
    });
}

function renderStoreConfigFields(configFields) {
    let tbody = document.getElementById('storeConfigFieldsBody');
    if (!tbody || !Array.isArray(configFields)) return;
    tbody.innerHTML = '';
    let template = document.getElementById('storeConfigFieldRowTemplate');

    configFields.forEach(field => {
        let node = template.content.cloneNode(true);
        let row = node.querySelector('[data-cell="row"]');
        if (row) row.dataset.field = field.value;
        node.querySelector('[data-cell="label"]').textContent = field.label;
        node.querySelector('[data-cell="hidden-checkbox"]').value = field.value;
        node.querySelector('[data-cell="locked-checkbox"]').value = field.value;
        node.querySelector('[data-cell="editable-checkbox"]').value = field.value;
        tbody.appendChild(node);
    });
}

function formatAutoRelockRemaining(isoString) {
    if (!isoString) return '';
    let deadlineMs = Date.parse(isoString);
    if (!Number.isFinite(deadlineMs)) return '';
    let diffMs = deadlineMs - Date.now();
    if (diffMs <= 0) return 'Auto-locking soon';
    let totalMins = Math.ceil(diffMs / 60000);
    let hrs = Math.floor(totalMins / 60);
    let mins = totalMins % 60;
    if (hrs > 0 && mins > 0) return `Auto-locks in ${hrs}h ${mins}m`;
    if (hrs > 0) return `Auto-locks in ${hrs}h`;
    return `Auto-locks in ${mins}m`;
}

function renderStoreAutoRelockBadges(autoRelockMap) {
    let map = (autoRelockMap && typeof autoRelockMap === 'object') ? autoRelockMap : {};
    document.querySelectorAll('#storeConfigFieldsBody tr[data-field]').forEach(row => {
        let field = row.dataset.field;
        let labelCell = row.querySelector('[data-cell="label"]');
        if (!labelCell) return;
        let existing = labelCell.querySelector('.auto-relock-badge');
        if (existing) existing.remove();
        let iso = map[field];
        let text = formatAutoRelockRemaining(iso);
        if (text) {
            let badge = document.createElement('span');
            badge.className = 'auto-relock-badge ml-2 inline-flex items-center rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800';
            badge.textContent = text;
            badge.title = `Will automatically re-lock at ${new Date(iso).toLocaleString()}`;
            labelCell.appendChild(badge);
        }
    });
}

function setCheckboxGroupValues(cls, values) {
    let valueSet = new Set((values || []).map(value => String(value)));
    document.querySelectorAll('.' + cls).forEach((checkbox) => {
        checkbox.checked = valueSet.has(String(checkbox.value));
    });
}

function getCheckboxGroupValues(cls) {
    return Array.from(document.querySelectorAll('.' + cls + ':checked')).map(el => el.value);
}

function loadStoreInvensyncConfig() {
    let storeSelect = document.getElementById('storeConfigSelect');
    let storeId = storeSelect.value;
    let saveBtn = document.getElementById('saveStoreConfigBtn');
    let storeConfigs = invenSyncData.store_invensync_configs || {};
    let globalColumnConfig = invenSyncData.global_invensync_config;

    let storeConfig = storeId && storeConfigs[String(storeId)]
        ? storeConfigs[String(storeId)]
        : globalColumnConfig;

    setCheckboxGroupValues('store-hidden-column-checkbox', storeConfig.hidden_columns || []);
    setCheckboxGroupValues('store-locked-column-checkbox', storeConfig.locked_columns || []);
    setCheckboxGroupValues('store-editable-column-checkbox', storeConfig.editable_columns || []);
    renderStoreAutoRelockBadges(storeId && storeConfigs[String(storeId)] ? storeConfigs[String(storeId)].auto_relock_at : null);

    saveBtn.disabled = !storeId;
    saveBtn.classList.toggle('opacity-50', !storeId);
    saveBtn.classList.toggle('cursor-not-allowed', !storeId);
}

function saveStoreInvensyncConfig() {
    let storeSelect = document.getElementById('storeConfigSelect');
    let storeId = storeSelect.value;
    let saveBtn = document.getElementById('saveStoreConfigBtn');

    if (!storeId) {
        toast.warn('Please select a store.');
        return;
    }

    saveBtn.disabled = true;
    saveBtn.classList.add('opacity-50', 'cursor-not-allowed');
    saveBtn.textContent = 'Saving...';

    fetch('/apis/update_store_invensync_config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            store_id: Number(storeId),
            hidden_columns: getCheckboxGroupValues('store-hidden-column-checkbox'),
            locked_columns: getCheckboxGroupValues('store-locked-column-checkbox'),
            editable_columns: getCheckboxGroupValues('store-editable-column-checkbox')
        })
    })
        .then(response => response.json())
        .then(data => {
            if (data.type !== 'success') throw new Error(data.message || 'Unable to save store config.');
            let savedConfig = data.store_config || {
                hidden_columns: getCheckboxGroupValues('store-hidden-column-checkbox'),
                locked_columns: getCheckboxGroupValues('store-locked-column-checkbox'),
                editable_columns: getCheckboxGroupValues('store-editable-column-checkbox'),
                auto_relock_at: {}
            };
            invenSyncData.store_invensync_configs[String(storeId)] = savedConfig;
            renderStoreAutoRelockBadges(savedConfig.auto_relock_at);
            toast.success(data.message || 'Store config saved.');
        })
        .catch(error => toast.error(error.message))
        .finally(() => {
            saveBtn.disabled = false;
            saveBtn.classList.remove('opacity-50', 'cursor-not-allowed');
            saveBtn.textContent = 'Save Store Config';
        });
}

// --- Presence polling ---

let presenceRefreshInFlight = false;
function refreshInvensyncPresence() {
    if (presenceRefreshInFlight) return;
    presenceRefreshInFlight = true;
    fetch(storePresenceUrl, { credentials: 'same-origin', cache: 'no-store' })
        .then(response => response.ok ? response.json() : Promise.reject(new Error('Presence unavailable')))
        .then(data => {
            let statuses = data.stores || {};
            document.querySelectorAll('.invensync-presence-icon').forEach(icon => {
                let state = statuses[String(icon.dataset.storeId)] || 'offline';
                icon.classList.remove(
                    'shadow-[0_0_20px_6px_rgba(52,211,153,0.45)]', 'ring-emerald-400/50',
                    'shadow-[0_0_20px_6px_rgba(56,189,248,0.45)]', 'ring-sky-400/50',
                    'shadow-[0_0_20px_6px_rgba(148,163,184,0.4)]', 'ring-slate-400/50',
                    'shadow-[0_0_20px_6px_rgba(248,113,113,0.45)]', 'ring-red-400/50'
                );
                icon.classList.add(...getPresenceClasses(state));
                icon.title = getPresenceTitle(state);
            });
        })
        .catch(() => {})
        .finally(() => { presenceRefreshInFlight = false; });
}

// --- Init ---

initTabsFromRole();

let initialTab = new URLSearchParams(window.location.search).get('tab') || 'summary';
switchInvenSyncTab(initialTab, false);

document.getElementById('summaryTabBtn')?.addEventListener('click', handleSummaryTabClick);
document.getElementById('configTabBtn')?.addEventListener('click', handleConfigTabClick);
document.getElementById('storeConfigTabBtn')?.addEventListener('click', handleStoreConfigTabClick);

let invensyncStoreSearch = document.getElementById('invensyncStoreSearch');
invensyncStoreSearch?.addEventListener('input', filterInvensyncStores);
invensyncStoreSearch?.addEventListener('search', filterInvensyncStores);

document.getElementById('forceBeginningBtn')?.addEventListener('click', forceBeginningEntry);
document.getElementById('backfillPosSoldBtn')?.addEventListener('click', backfillPosSold);
document.getElementById('saveConfigBtn')?.addEventListener('click', saveInvensyncConfig);
document.getElementById('storeConfigSelect')?.addEventListener('change', loadStoreInvensyncConfig);
document.getElementById('saveStoreConfigBtn')?.addEventListener('click', saveStoreInvensyncConfig);

document.getElementById('selectAllHiddenGlobalBtn')?.addEventListener('click', function () { toggleSelectAll('hidden-column-checkbox', this); });
document.getElementById('selectAllLockedGlobalBtn')?.addEventListener('click', function () { toggleSelectAll('locked-column-checkbox', this); });
document.getElementById('selectAllEditableGlobalBtn')?.addEventListener('click', function () { toggleSelectAll('editable-column-checkbox', this); });
document.getElementById('selectAllHiddenStoreBtn')?.addEventListener('click', function () { toggleSelectAll('store-hidden-column-checkbox', this); });
document.getElementById('selectAllLockedStoreBtn')?.addEventListener('click', function () { toggleSelectAll('store-locked-column-checkbox', this); });
document.getElementById('selectAllEditableStoreBtn')?.addEventListener('click', function () { toggleSelectAll('store-editable-column-checkbox', this); });

loadInvenSyncData();
window.setInterval(refreshInvensyncPresence, 5000);
document.addEventListener('visibilitychange', () => {
    if (!document.hidden) refreshInvensyncPresence();
});





function monitorChangesHere(key="shouldReload",loader=undefined, custom_counter=2000){
	let timer_c = setInterval(check, custom_counter);
	function check(){
		if(firstLoad){
			firstLoad = false;
			return;
		}
		let rl = localStorage.getItem(key);
		if(rl == 'true'){
			localStorage.removeItem(key);
			if(loader == undefined){
			}else{
				loader();
			}
			
		}
	}
}



//Extra Changes Monitor
monitorChangesHere("hasStoreScopeChanges", handleStoreScopeChanges, 1000);
let hasFirstOpen = true;

function handleStoreScopeChanges(){
	
	let storeScope = localStorage.getItem('storeScope') || 'official';
	
	postMessageToParent("function:showSpaLoading");
	loadInvenSyncData();
	
	if(hasFirstOpen){
		return hasFirstOpen = false;
	}
	toast.info("Store View Changed to "+ storeScope);
}

