let clusterInvenSyncData = null;
let previousData = '';
let CLUSTER_INV_CACHE_KEY = 'INV_CLUSTER_DASHPREV';
let CLUSTER_INV_CACHE_TTL_MS = 3 * 60 * 60 * 1000;
let CLUSTER_INV_DATA_URL = '/apis/get_cluster_invensync_data';
let presenceRefreshInFlight = false;
let hasFirstOpen = true;

let ALL_PRESENCE_CLASSES = [
    'shadow-[0_0_20px_6px_rgba(52,211,153,0.45)]', 'ring-emerald-400/50',
    'shadow-[0_0_20px_6px_rgba(56,189,248,0.45)]', 'ring-sky-400/50',
    'shadow-[0_0_20px_6px_rgba(148,163,184,0.4)]', 'ring-slate-400/50',
    'shadow-[0_0_20px_6px_rgba(248,113,113,0.45)]', 'ring-red-400/50'
];

let STATUS_VARIANTS = {
    current: {
        wrapper: 'is-current border-emerald-200 bg-emerald-50',
        iconBox: 'bg-emerald-100 text-emerald-700',
        title: 'text-emerald-700',
        copy: 'text-emerald-600/80',
        trail: 'text-emerald-600',
        pill: '',
        pillMore: ''
    },
    missing: {
        wrapper: 'is-missing border-amber-200 bg-amber-50',
        iconBox: 'bg-amber-100 text-amber-700',
        title: 'text-amber-800',
        copy: 'text-amber-700/80',
        trail: 'text-amber-600',
        pill: 'text-amber-800 ring-amber-200',
        pillMore: 'bg-amber-100 text-amber-900 ring-amber-200'
    },
    notice: {
        wrapper: 'is-notice border-sky-200 bg-sky-50',
        iconBox: 'bg-sky-100 text-sky-700',
        title: 'text-sky-800',
        copy: 'text-sky-700/80',
        trail: 'text-sky-600',
        pill: 'text-sky-800 ring-sky-200',
        pillMore: 'bg-sky-100 text-sky-900 ring-sky-200'
    }
};

// - Cache -

function getCacheScope(storeScope) {
    return `${storeScope}|${clusterId}`;
}

function readInvenSyncCache(cacheScope) {
    try {
        let raw = localStorage.getItem(CLUSTER_INV_CACHE_KEY);
        if (!raw) return null;
        let cached = JSON.parse(raw);
        if (!cached || !cached.data || !cached.timestamp) return null;
        if (cached.cacheScope !== cacheScope) return null;
        if (Date.now() - cached.timestamp > CLUSTER_INV_CACHE_TTL_MS) {
            localStorage.removeItem(CLUSTER_INV_CACHE_KEY);
            return null;
        }
        return cached;
    } catch (e) {
        return null;
    }
}

function writeInvenSyncCache(cacheScope, data) {
    try {
        localStorage.setItem(CLUSTER_INV_CACHE_KEY, JSON.stringify({
            timestamp: Date.now(),
            cacheScope: cacheScope,
            data: data
        }));
    } catch (e) {
        console.warn('[InvenSync] cache write failed:', e);
    }
}

// - Loading -

function hideInvenSyncLoading() {
    document.getElementById('invensyncStoreLoading').style.display = 'none';
    try {
        postMessageToParent("function:hideSpaLoading");
    } catch (e) {
    }
}

function renderInvenSyncData(data) {
    clusterInvenSyncData = data;
    renderStoreCards(data.store_summaries || []);
    updateHeaderStats(data.store_summaries || []);
    filterInvensyncStores();
    hideInvenSyncLoading();
}

function loadInvenSyncData() {
    let storeScope = localStorage.getItem('storeScope') || 'official';
    let cacheScope = getCacheScope(storeScope);
    let url = `${CLUSTER_INV_DATA_URL}?cluster_id=${encodeURIComponent(clusterId)}&store_scope=${encodeURIComponent(storeScope)}`;

    let cached = readInvenSyncCache(cacheScope);
    let renderedFromCache = false;

    if (cached) {
        previousData = JSON.stringify(cached.data);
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
            writeInvenSyncCache(cacheScope, data);

            if (renderedFromCache && freshData === previousData) return;

            previousData = freshData;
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

// - Header -

function initHeaderFromRole() {
    document.getElementById('invensyncClusterName').textContent = clusterName;

    let backRoles = ['Superadmin', 'General Manager', 'Area Manager'];
    if (forceClusterSidebar && backRoles.includes(currentUserRole)) {
        let link = document.getElementById('backToClustersLink');
        link.href = clustersListUrl;
        link.style.display = '';
    }
}

function updateHeaderStats(storeSummaries) {
    let currentChecks = 0;
    storeSummaries.forEach(function (summary) {
        let updateStatus = summary.update_status || {};
        ['inventory', 'pos_sold', 'delivery'].forEach(function (key) {
            if (updateStatus[key] && updateStatus[key].is_up_to_date) currentChecks += 1;
        });
    });

    document.getElementById('invensyncStoreCount').textContent = storeSummaries.length;
    document.getElementById('invensyncChecksCurrent').textContent = `${currentChecks}/${storeSummaries.length * 3}`;
}

// - Presence -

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

function applyPresenceState(icon, state) {
    icon.classList.remove(...ALL_PRESENCE_CLASSES);
    icon.classList.add(...getPresenceClasses(state));
    icon.title = getPresenceTitle(state);
}

function refreshInvensyncPresence() {
    if (presenceRefreshInFlight) return;
    presenceRefreshInFlight = true;
    fetch(storePresenceUrl, { credentials: 'same-origin', cache: 'no-store' })
        .then(response => response.ok ? response.json() : Promise.reject(new Error('Presence unavailable')))
        .then(data => {
            let statuses = data.stores || {};
            document.querySelectorAll('.invensync-presence-icon').forEach(function (icon) {
                let state = statuses[String(icon.dataset.storeId)] || 'offline';
                applyPresenceState(icon, state);
            });
        })
        .catch(() => {})
        .finally(() => { presenceRefreshInFlight = false; });
}

// - Status cards -

function addClasses(element, classString) {
    if (!classString) return;
    classString.split(' ').filter(Boolean).forEach(function (name) {
        element.classList.add(name);
    });
}

function getStatusVariantName(status, label) {
    if (status.is_up_to_date) return 'current';
    if (label === 'Delivery') return 'notice';
    return 'missing';
}

function buildStatusPills(status, variant, missingCount) {
    let missingDates = status.missing_dates || [];
    let missingRanges = status.missing_ranges || [];
    let items = [];

    if (missingCount <= 3) {
        missingDates.forEach(function (item) {
            items.push({ text: item.label, isMore: false });
        });
    } else {
        missingRanges.slice(0, 3).forEach(function (item) {
            items.push({ text: item.label, isMore: false });
        });
        if (missingRanges.length > 3) {
            items.push({ text: `+${missingRanges.length - 3} more`, isMore: true });
        }
    }

    return items.map(function (item) {
        let span = document.createElement('span');
        if (item.isMore) {
            span.className = 'status-pill rounded-full px-2 py-0.5 text-[11px] font-bold ring-1';
            addClasses(span, variant.pillMore);
        } else {
            span.className = 'status-pill rounded-full bg-white/80 px-2 py-0.5 text-[11px] font-bold ring-1';
            addClasses(span, variant.pill);
        }
        span.textContent = item.text;
        return span;
    });
}

function fillStatusCard(container, status, label, kind) {
    let node = document.getElementById('statusCardTemplate').content.cloneNode(true);
    let wrapper = node.querySelector('[data-cell="wrapper"]');
    let iconBox = node.querySelector('[data-cell="icon-box"]');
    let titleRow = node.querySelector('[data-cell="title-row"]');
    let titleText = node.querySelector('[data-cell="title-text"]');
    let dot = node.querySelector('[data-cell="dot"]');
    let copy = node.querySelector('[data-cell="copy"]');
    let trail = node.querySelector('[data-cell="trail"]');
    let pills = node.querySelector('[data-cell="pills"]');

    status = status || {};
    let variantName = getStatusVariantName(status, label);
    let variant = STATUS_VARIANTS[variantName];
    let missingCount = status.missing_count || 0;
    let plural = missingCount === 1 ? '' : 's';

    addClasses(wrapper, variant.wrapper);
    addClasses(iconBox, variant.iconBox);
    addClasses(titleRow, variant.title);
    addClasses(copy, variant.copy);
    addClasses(trail, variant.trail);

    node.querySelector('[data-cell="icon-inventory"]').style.display = kind === 'inventory' ? '' : 'none';
    node.querySelector('[data-cell="icon-upload"]').style.display = kind === 'upload' ? '' : 'none';
    node.querySelector('[data-cell="trail-check"]').style.display = variantName === 'current' ? '' : 'none';
    node.querySelector('[data-cell="trail-info"]').style.display = variantName === 'notice' ? '' : 'none';
    node.querySelector('[data-cell="trail-alert"]').style.display = variantName === 'missing' ? '' : 'none';

    if (variantName === 'current') {
        if (kind === 'inventory') {
            titleText.textContent = 'Inventory up to date';
            copy.textContent = `Through ${status.latest_date || 'N/A'}`;
        } else {
            titleText.textContent = `${label} uploads complete`;
            copy.textContent = status.latest_date ? `Through ${status.latest_date}` : 'No previous dates to check';
        }
    } else if (variantName === 'notice') {
        titleText.textContent = 'No Delivery File Uploaded';
        let orSpan = document.createElement('span');
        orSpan.className = 'status-or font-extrabold text-sky-900';
        orSpan.textContent = 'OR';
        copy.appendChild(orSpan);
        copy.appendChild(document.createTextNode(' No Delivery on this Date'));
    } else {
        dot.style.display = '';
        if (kind === 'inventory') {
            titleText.textContent = 'Inventory not updated';
            copy.textContent = `${missingCount} missing date${plural}`;
        } else {
            titleText.textContent = `${label} not uploaded`;
            copy.textContent = `${missingCount} missing previous date${plural}`;
        }
    }

    if (!status.is_up_to_date && (status.missing_dates || []).length) {
        let pillNodes = buildStatusPills(status, variant, missingCount);
        pillNodes.forEach(function (pill) {
            pills.appendChild(pill);
        });
        if (pillNodes.length) pills.style.display = '';
    }

    container.appendChild(node);
}

// - Store cards -

function getStoreNameSizeClass(name) {
    let storeName = name || '';
    let isStarlink = storeName.toLowerCase().includes('starlink');
    if (isStarlink && storeName.length > 32) return 'text-xs';
    if (isStarlink && storeName.length > 22) return 'text-sm';
    return 'text-base';
}

function renderStoreCards(storeSummaries) {
    let grid = document.getElementById('invensyncStoreGrid');
    grid.innerHTML = '';
    let template = document.getElementById('storeCardTemplate');

    storeSummaries.forEach(function (summary) {
        let node = template.content.cloneNode(true);
        let card = node.querySelector('[data-cell="card"]');
        let store = summary.store;
        let updateStatus = summary.update_status || {};

        card.dataset.storeSearch = `${store.name} ${store.id}`.toLowerCase();
        card.addEventListener('click', handleCardClick);

        let presenceIcon = node.querySelector('[data-cell="presence-icon"]');
        presenceIcon.dataset.storeId = store.id;
        applyPresenceState(presenceIcon, summary.presence_state);

        let nameEl = node.querySelector('[data-cell="store-name"]');
        nameEl.textContent = store.name;
        nameEl.classList.add(getStoreNameSizeClass(store.name));

        node.querySelector('[data-cell="store-id"]').textContent = `Store ID: ${store.id}`;

        if (summary.has_data) {
            let link = node.querySelector('[data-cell="view-details-link"]');
            let params = new URLSearchParams();
            if (summary.inventory && summary.inventory.inventory_date_iso) {
                params.set('date', summary.inventory.inventory_date_iso);
            }
            params.set('store_id', store.id);
            link.href = `${invenSyncDetailBaseUrl}?${params.toString()}`;
            link.style.display = '';

            if (summary.inventory) {
                node.querySelector('[data-cell="latest-date"]').textContent = summary.inventory.inventory_date || 'N/A';
                node.querySelector('[data-cell="latest-row"]').style.display = '';
            }
        } else {
            node.querySelector('[data-cell="no-data-badge"]').style.display = '';
            node.querySelector('[data-cell="no-records"]').style.display = '';
        }

        let statusScroll = node.querySelector('[data-cell="status-scroll"]');
        statusScroll.setAttribute('aria-label', `Update status for ${store.name}`);
        fillStatusCard(statusScroll, updateStatus.inventory, 'Inventory', 'inventory');
        fillStatusCard(statusScroll, updateStatus.pos_sold, 'POS Sold', 'upload');
        fillStatusCard(statusScroll, updateStatus.delivery, 'Delivery', 'upload');

        grid.appendChild(node);
    });

    document.getElementById('invensyncNoStores').classList.toggle('hidden', storeSummaries.length !== 0);
}

// - Search filter -

function filterInvensyncStores() {
    let searchInput = document.getElementById('invensyncStoreSearch');
    let query = String(searchInput ? searchInput.value : '').trim().toLowerCase();
    let cards = Array.from(document.querySelectorAll('.invensync-store-card'));
    let visibleCount = 0;

    cards.forEach(function (card) {
        let isMatch = !query || (card.dataset.storeSearch || '').includes(query);
        card.classList.toggle('hidden', !isMatch);
        if (isMatch) visibleCount += 1;
    });

    let noResults = document.getElementById('invensyncStoreNoResults');
    if (noResults) noResults.classList.toggle('hidden', visibleCount !== 0 || cards.length === 0);
}

// - Card scroll activation -

function deactivateCards(exceptCard) {
    document.querySelectorAll('.invensync-store-card').forEach(function (card) {
        if (card === exceptCard) return;
        card.classList.remove('is-scroll-active');
        let statusList = card.querySelector('.invensync-card-status-scroll');
        if (statusList) statusList.setAttribute('tabindex', '-1');
    });
}

function handleCardClick(event) {
    let card = event.currentTarget;
    let statusList = card.querySelector('.invensync-card-status-scroll');
    if (!statusList) return;
    deactivateCards(card);
    card.classList.add('is-scroll-active');
    statusList.setAttribute('tabindex', '0');
    statusList.focus({ preventScroll: true });
}

function handleDocumentClick(event) {
    if (!event.target.closest('.invensync-store-card')) deactivateCards(null);
}

function handleDocumentKeydown(event) {
    if (event.key === 'Escape') deactivateCards(null);
}

function handleVisibilityChange() {
    if (!document.hidden) refreshInvensyncPresence();
}

// - Store scope changes -

function monitorChangesHere(key = "shouldReload", loader = undefined, custom_counter = 2000) {
    let timer_c = setInterval(check, custom_counter);
    function check() {
        if (firstLoad) {
            firstLoad = false;
            return;
        }
        let rl = localStorage.getItem(key);
        if (rl == 'true') {
            localStorage.removeItem(key);
            if (loader == undefined) {
            } else {
                loader();
            }
        }
    }
}

function handleStoreScopeChanges() {
    let storeScope = localStorage.getItem('storeScope') || 'official';

    postMessageToParent("function:showSpaLoading");
    loadInvenSyncData();

    if (hasFirstOpen) {
        return hasFirstOpen = false;
    }
    toast.info("Store View Changed to " + storeScope);
}

// - Init -

initHeaderFromRole();

let invensyncStoreSearch = document.getElementById('invensyncStoreSearch');
if (invensyncStoreSearch) {
    invensyncStoreSearch.addEventListener('input', filterInvensyncStores);
    invensyncStoreSearch.addEventListener('search', filterInvensyncStores);
}

document.addEventListener('click', handleDocumentClick);
document.addEventListener('keydown', handleDocumentKeydown);
document.addEventListener('visibilitychange', handleVisibilityChange);

loadInvenSyncData();
window.setInterval(refreshInvensyncPresence, 5000);

monitorChangesHere("hasStoreScopeChanges", handleStoreScopeChanges, 1000);
