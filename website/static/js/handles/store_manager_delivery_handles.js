let DELIVERY_STATE = null;
let deliveryTourActive = false;
let deliveryTourStepIndex = 0;
let deliveryRequestBusy = false;
let rsoReceivedDraftKey = '';
let deliveryTourCompletionKey = '';
let shouldShowDeliveryTour = false;
let isDeliveryGuideMode = false;
let initialDeliveryTab = 'rso';

let SOURCE_CONFIG = {
	delivery: {
		fileLabelId: 'rso-file-label',
		saveBtnId: 'rso-save-btn',
		clearBtnId: 'rso-clear-btn',
		scanBtnId: 'delivery-scan-rso-guide-target',
		draftRowId: 'rso-draft-row',
		tableSlotId: 'rso-table-slot',
		manualSlotId: 'rso-manual-slot',
		saveFormId: 'save-delivery-rso-form',
		manualElemId: 'delivery-tour-manual-form'
	},
	bulk: {
		fileLabelId: 'bulk-rso-file-label',
		saveBtnId: 'bulk-save-btn',
		clearBtnId: 'bulk-clear-btn',
		scanBtnId: 'bulk-rso-scan-guide-target',
		draftRowId: 'bulk-draft-row',
		tableSlotId: 'bulk-table-slot',
		manualSlotId: 'bulk-manual-slot',
		saveFormId: 'save-bulk-rso-form',
		manualElemId: ''
	}
};

let reportDateInput = byId('report_date');
let deliveryBody = byId('delivery-body');
let deliveryTourStartBtn = byId('delivery-tour-start-btn');
let deliveryTourHelpBtn = byId('delivery-tour-help-btn');
let deliveryTourSampleCard = byId('delivery-tour-sample-card');
let saveDeliveryForm = byId('save-delivery-rso-form');
let saveBulkForm = byId('save-bulk-rso-form');
let uploadRsoForm = byId('rso-upload-form');
let uploadBulkForm = byId('bulk-upload-form');
let deleteAllForm = byId('rso-delete-all-form');


// - Helpers -

function byId(id) {
	return document.getElementById(id);
}

function setVisible(el, visible) {
	if(!el) return;
	el.classList.toggle('hidden', !visible);
}

function setText(id, text) {
	let el = byId(id);
	if(el) el.textContent = text;
}

function cloneTemplate(id) {
	let template = byId(id);
	if(!template) return null;
	return template.content.firstElementChild.cloneNode(true);
}

function isStoreManager() {
	return Boolean(DELIVERY_STATE) && DELIVERY_STATE.role === 'Store Manager';
}

function isInventoryStaff() {
	return Boolean(DELIVERY_STATE) && DELIVERY_STATE.role === 'Inventory Staff';
}

function getSelectedDate() {
	return DELIVERY_STATE.selected_report_date || DELIVERY_STATE.today;
}

function notifyDelivery(message, type) {
	let kind = type || 'info';
	if(typeof toast !== 'undefined' && toast) {
		if(typeof toast[kind] === 'function') {
			toast[kind](message);
			return;
		}
		if(typeof toast.show === 'function') {
			toast.show(message, kind);
			return;
		}
	}
	console.warn(message);
}

function formatReportDateLong(isoDate) {
	if(!isoDate) return '--';
	let date = new Date(isoDate + 'T00:00:00');
	if(Number.isNaN(date.getTime())) return isoDate;
	return date.toLocaleDateString('en-US', {
		month: 'long',
		day: 'numeric',
		year: 'numeric'
	});
}

function escapeDeliveryHtml(value) {
	return String(value ?? '').replace(/[&<>'"]/g, function(character) {
		return {
			'&': '&amp;',
			'<': '&lt;',
			'>': '&gt;',
			"'": '&#39;',
			'"': '&quot;'
		} [character];
	});
}


// - Loading -

function readJsonResponse(response) {
	return response.json();
}

function handleDeliveryLoadError() {
	notifyDelivery('Unable to load delivery data. Please refresh the page.', 'error');
}

function loadDelivery() {
	fetch(DELIVERY_ROUTES.data + window.location.search, {
			headers: {
				'Accept': 'application/json'
			}
		})
		.then(readJsonResponse)
		.then(handleDeliveryLoaded)
		.catch(handleDeliveryLoadError);
}

// - Actions -

function resetRsoFileInputs() {
	document.querySelectorAll('.rso-file-input').forEach(function(input) {
		input.value = '';
	});
}

function handleDeliveryActionResult(data) {
	deliveryRequestBusy = false;
	if(!data || data.type !== 'success') {
		notifyDelivery((data && data.message) || 'Request failed.', 'error');
		return;
	}
	notifyDelivery(data.message, 'success');
	resetRsoFileInputs();
	loadDelivery();
}

function handleDeliveryActionError() {
	deliveryRequestBusy = false;
	notifyDelivery('Request failed. Please try again.', 'error');
}

function postDelivery(url, form) {
	if(deliveryRequestBusy) return;
	deliveryRequestBusy = true;
	fetch(url, {
			method: 'POST',
			body: new FormData(form),
			headers: {
				'Accept': 'application/json'
			}
		})
		.then(readJsonResponse)
		.then(handleDeliveryActionResult)
		.catch(handleDeliveryActionError);
}

function handleRsoUploadSubmit(event) {
	event.preventDefault();
	postDelivery(DELIVERY_ROUTES.review, event.currentTarget);
}

function isDraftOrSaved(data) {
	return data.status === 'draft' || data.status === 'saved';
}

function handleDeliveryLoaded(data) {
	if(!data || data.type !== 'success') {
		notifyDelivery((data && data.message) || 'Unable to load delivery data.', 'error');
		return;
	}
	DELIVERY_STATE = data;
	rsoReceivedDraftKey = 'deliveryRsoReceived:' + data.store.id + ':' + getSelectedDate();
	deliveryTourCompletionKey = 'delivery-tour-completed-v2-store-' + data.store.id;
	shouldShowDeliveryTour = Boolean(data.show_delivery_guide);
	isDeliveryGuideMode = Boolean(data.guide_mode);
	initialDeliveryTab = isDraftOrSaved(data.bulk_data) && !isDraftOrSaved(data.delivery_data) ? 'bulk' : 'rso';
	renderAll();
	restoreRsoReceivedDraft();
	document.querySelectorAll('.rso-row').forEach(updateRsoReceivedState);
	initDeliveryTourModal();
}


// - Rendering -

function renderAll() {
	renderHeader();
	renderBody();
}

function renderHeader() {
	let storeName = DELIVERY_STATE.store.name || '';
	let dateValue = getSelectedDate();

	setText('header-store-name', storeName);
	setText('tour-store-name', storeName);
	setText('finalized-date', dateValue);
	document.title = 'Delivery - ' + storeName;

	if(reportDateInput) {
		reportDateInput.value = dateValue;
		if(DELIVERY_STATE.today) {
			reportDateInput.max = DELIVERY_STATE.today;
		}
	}

	document.querySelectorAll('.rso-report-date-field').forEach(function(field) {
		field.value = dateValue;
	});

	let exportLink = byId('delivery-export-link');
	if(exportLink) {
		let showExport = isInventoryStaff() && Boolean(DELIVERY_STATE.export_url);
		setVisible(exportLink, showExport);
		if(showExport) exportLink.href = DELIVERY_STATE.export_url;
	}
}

function renderBody() {
	let sm = isStoreManager();
	let staff = isInventoryStaff();
	let finalized = Boolean(DELIVERY_STATE.delivery_day_finalized);
	let deliveryData = DELIVERY_STATE.delivery_data;
	let bulkData = DELIVERY_STATE.bulk_data;
	let hasFinalizedItems = deliveryData.items.length > 0 || bulkData.items.length > 0;

	setVisible(byId('finalized-banner'), sm && finalized);
	setVisible(byId('finalized-saved-data'), sm && finalized && hasFinalizedItems);
	if(sm && finalized) renderFinalizedSaved();

	setVisible(byId('delivery-tabs-block'), sm && !finalized);
	if(sm && !finalized) {
		renderSourcePanel('delivery', deliveryData);
		renderSourcePanel('bulk', bulkData);
		setDeliveryTab(initialDeliveryTab);
	}

	setVisible(byId('staff-empty-box'), !sm && staff);
	renderSavedActions();
	renderStaffTables();
}

function renderFinalizedSaved() {
	let sources = [{
			data: DELIVERY_STATE.delivery_data,
			label: 'Delivery RSO',
			prefix: 'finalized-delivery'
		},
		{
			data: DELIVERY_STATE.bulk_data,
			label: 'Bulk Order RSO',
			prefix: 'finalized-bulk'
		}
	];
	sources.forEach(function(source) {
		let hasItems = source.data.items.length > 0;
		setVisible(byId(source.prefix + '-wrap'), hasItems);
		let slot = byId(source.prefix + '-table');
		slot.innerHTML = '';
		if(!hasItems) return;
		setText(source.prefix + '-title', source.label + (source.data.rso_no ? ' · ' + source.data.rso_no : ''));
		slot.appendChild(buildRsoTable(source.data.items, source.data.rso_no, 'saved', ''));
	});
}

function renderSourcePanel(source, data) {
	let config = SOURCE_CONFIG[source];
	let isDraft = data.status === 'draft';
	let isSaved = data.status === 'saved';
	let hasTable = (isDraft && (data.items.length > 0 || Boolean(data.rso_no))) || isSaved;

	let fileLabel = byId(config.fileLabelId);
	if(fileLabel) {
		let showFilename = isDraft && Boolean(data.filename);
		fileLabel.textContent = showFilename ? data.filename : 'No file chosen';
		fileLabel.className = 'truncate px-3 py-2 ' + (showFilename ? 'font-semibold text-slate-700' : 'text-slate-500');
	}

	setVisible(byId(config.saveBtnId), isDraft);
	setVisible(byId(config.clearBtnId), isDraft);
	setVisible(byId(config.scanBtnId), !isDraft);
	setVisible(byId(config.draftRowId), isDraft);

	let tableSlot = byId(config.tableSlotId);
	tableSlot.innerHTML = '';
	if(hasTable) {
		tableSlot.appendChild(buildRsoTable(data.items, data.rso_no, data.status, config.saveFormId));
	}
	setVisible(tableSlot, hasTable);

	let manualSlot = byId(config.manualSlotId);
	manualSlot.innerHTML = '';
	manualSlot.appendChild(buildManualForm(config.saveFormId, config.manualElemId));
}

function renderSavedActions() {
	let sm = isStoreManager();
	let finalized = Boolean(DELIVERY_STATE.delivery_day_finalized);
	let deliverySaved = DELIVERY_STATE.delivery_data.status === 'saved';
	let bulkSaved = DELIVERY_STATE.bulk_data.status === 'saved';

	setVisible(byId('saved-actions'), sm && !finalized && (deliverySaved || bulkSaved));
	setVisible(byId('rso-save-changes-btn'), deliverySaved);
	setVisible(byId('bulk-save-changes-btn'), bulkSaved);
}

function renderStaffTables() {
	let staff = isInventoryStaff();
	let sources = [{
			data: DELIVERY_STATE.delivery_data,
			block: 'staff-delivery-block',
			slot: 'staff-delivery-table'
		},
		{
			data: DELIVERY_STATE.bulk_data,
			block: 'staff-bulk-block',
			slot: 'staff-bulk-table'
		}
	];
	sources.forEach(function(source) {
		let hasItems = staff && source.data.items.length > 0;
		setVisible(byId(source.block), hasItems);
		let slot = byId(source.slot);
		slot.innerHTML = '';
		if(hasItems) {
			slot.appendChild(buildRsoTable(source.data.items, source.data.rso_no, source.data.status, ''));
		}
	});
}

function buildRsoTable(items, number, status, saveFormId) {
	let wrap = cloneTemplate('tmpl-rso-table');
	let body = wrap.querySelector('[data-cell="rows"]');
	let noSearchRow = body.querySelector('.rso-no-search-results');
	let readOnly = Boolean(DELIVERY_STATE.delivery_day_finalized) || isInventoryStaff();
	let checkDisabled = status === 'saved' || isInventoryStaff();

	items.forEach(function(item) {
		body.insertBefore(buildRsoRow(item, number, saveFormId, readOnly, checkDisabled), noSearchRow);
	});
	if(!items.length) {
		body.insertBefore(cloneTemplate('tmpl-rso-empty-row'), noSearchRow);
	}
	return wrap;
}

function buildRsoRow(item, number, saveFormId, readOnly, checkDisabled) {
	let row = cloneTemplate('tmpl-rso-row');
	row.dataset.rsoQty = item.quantity === null || item.quantity === undefined ? '' : String(item.quantity);

	row.querySelector('[data-cell="code"]').textContent = item.product_code ? item.product_code : '-';
	row.querySelector('[data-cell="name"]').textContent = item.product_name;
	row.querySelector('[data-cell="rso-no"]').textContent = item.rso_no ? item.rso_no : number;
	row.querySelector('[data-cell="qty"]').textContent = item.quantity === null || item.quantity === undefined ? '' : item.quantity;

	let nameWrap = row.querySelector('[data-cell="name"]').parentElement;
	if(item.is_manual) {
		nameWrap.appendChild(cloneTemplate('tmpl-manual-badge'));
	}
	if(item.manual_note) {
		let note = cloneTemplate('tmpl-manual-note');
		note.textContent = item.manual_note;
		nameWrap.parentElement.appendChild(note);
	}

	let input = row.querySelector('[data-cell="received"]');
	input.setAttribute('form', saveFormId);
	input.value = item.received_quantity !== null && item.received_quantity !== undefined ? item.received_quantity : '';
	if(readOnly) input.readOnly = true;

	let checkButton = row.querySelector('[data-cell="check"]');
	if(checkDisabled) checkButton.disabled = true;
	return row;
}

function buildManualForm(saveFormId, elemId) {
	let form = cloneTemplate('tmpl-manual-form');
	form.dataset.saveForm = saveFormId;
	if(elemId) form.id = elemId;
	form.querySelectorAll('[data-id-suffix]').forEach(function(el) {
		el.id = elemId + el.dataset.idSuffix;
	});
	form.querySelectorAll('[data-save-form-attr]').forEach(function(el) {
		el.setAttribute('form', saveFormId);
	});

	let select = form.querySelector('.manual-product-select');
	(DELIVERY_STATE.manual_products || []).forEach(function(product) {
		let option = document.createElement('option');
		option.value = product.id;
		option.dataset.code = product.code || '-';
		option.dataset.motifCharge = product.description === 'ADDITIONAL CHARGE FOR MOTIF' ? '1' : '0';
		option.textContent = product.description;
		select.appendChild(option);
	});
	return form;
}


// - Tabs -

function setDeliveryTab(activeTab) {
	document.querySelectorAll('.delivery-tab-btn').forEach(function(button) {
		let isActive = button.dataset.deliveryTab === activeTab;
		button.classList.toggle('bg-slate-950', isActive);
		button.classList.toggle('text-white', isActive);
		button.classList.toggle('shadow-sm', isActive);
		button.classList.toggle('shadow-slate-950/20', isActive);
		button.classList.toggle('border', !isActive);
		button.classList.toggle('border-slate-200', !isActive);
		button.classList.toggle('bg-white', !isActive);
		button.classList.toggle('text-slate-900', !isActive);
		button.classList.toggle('hover:bg-slate-50', !isActive);
	});

	document.querySelectorAll('.delivery-tab-panel').forEach(function(panel) {
		panel.classList.toggle('hidden', panel.id !== 'delivery-tab-panel-' + activeTab);
	});
}


// - Manual product form -

function updateMotifNoteVisibility(row) {
	let select = row ? row.querySelector('.manual-product-select') : null;
	let noteWrap = row ? row.querySelector('.manual-motif-note') : null;
	let noteInput = noteWrap ? noteWrap.querySelector('textarea[name="manual_note[]"]') : null;
	let option = select ? select.options[select.selectedIndex] : null;
	let isMotifCharge = option && option.dataset.motifCharge === '1';
	if(noteWrap) noteWrap.classList.toggle('hidden', !isMotifCharge);
	if(noteInput) {
		if(!isMotifCharge) noteInput.value = '';
	}
}

function updateManualSaveState(container) {
	let saveButton = container.querySelector('.manual-product-save-btn');
	if(!saveButton) return;
	let hasValidManualProduct = Array.from(container.querySelectorAll('.manual-product-row')).some(function(row) {
		let productSelect = row.querySelector('.manual-product-select');
		let quantityInput = row.querySelector('input[name="manual_quantity[]"]');
		let quantity = Number(quantityInput?.value || 0);
		return Boolean(productSelect?.value) && quantity > 0;
	});
	saveButton.disabled = !hasValidManualProduct;
}

function handleManualAddRow(addButton, container) {
	let currentRow = addButton.closest('.manual-product-row');
	let rows = container.querySelector('.manual-product-rows');
	if(!currentRow || !rows) return;
	let newRow = currentRow.cloneNode(true);
	let saveButton = newRow.querySelector('.manual-product-save-btn');
	let select = newRow.querySelector('.manual-product-select');
	let quantity = newRow.querySelector('input[name="manual_quantity[]"]');
	let codeField = newRow.querySelector('.manual-product-code');
	let noteInput = newRow.querySelector('textarea[name="manual_note[]"]');
	if(saveButton) saveButton.remove();
	if(select) select.value = '';
	if(quantity) quantity.value = '';
	if(noteInput) noteInput.value = '';
	if(codeField) codeField.textContent = '—';
	updateMotifNoteVisibility(newRow);
	rows.appendChild(newRow);
	updateManualSaveState(container);
}

function handleManualChange(target, container) {
	let select = target.closest('.manual-product-select');
	if(!select) {
		updateManualSaveState(container);
		return;
	}
	let row = select.closest('.manual-product-row');
	let codeField = row ? row.querySelector('.manual-product-code') : null;
	let option = select.options[select.selectedIndex];
	if(row) updateMotifNoteVisibility(row);
	if(codeField) codeField.textContent = option && option.value ? (option.dataset.code || '-') : '—';
	updateManualSaveState(container);
}


// - Received quantity -

function updateRsoReceivedState(row) {
	if(!row) return;
	let input = row.querySelector('.rso-received-input');
	let button = row.querySelector('.rso-check-btn');
	let expectedQty = parseInt(row.dataset.rsoQty || '0', 10) || 0;
	let receivedQty = parseInt(input?.value || '0', 10) || 0;
	let isMatched = receivedQty === expectedQty;

	if(input) {
		input.classList.toggle('border-emerald-300', isMatched);
		input.classList.toggle('bg-emerald-50', isMatched);
		input.classList.toggle('text-emerald-900', isMatched);
		input.classList.toggle('border-rose-300', !isMatched && receivedQty > 0);
		input.classList.toggle('bg-rose-50', !isMatched && receivedQty > 0);
		input.classList.toggle('text-rose-900', !isMatched && receivedQty > 0);
	}

	if(button) {
		button.classList.toggle('bg-emerald-600', isMatched);
		button.classList.toggle('text-white', isMatched);
		button.classList.toggle('border-emerald-600', isMatched);
	}
}

function getRsoReceivedDraft() {
	return Array.from(document.querySelectorAll('.rso-row')).map(function(row, index) {
		let input = row.querySelector('.rso-received-input');
		return {
			index: index,
			productCode: row.children[0]?.textContent?.trim() || '',
			productName: row.children[1]?.textContent?.trim() || '',
			qty: row.dataset.rsoQty || '0',
			received: input ? input.value : ''
		};
	});
}

function saveRsoReceivedDraft() {
	if(!isStoreManager()) return;
	try {
		localStorage.setItem(rsoReceivedDraftKey, JSON.stringify(getRsoReceivedDraft()));
	} catch (error) {
		console.warn('Could not save RSO received draft:', error);
	}
}

function restoreRsoReceivedDraft() {
	if(!isStoreManager()) return;
	let draft = null;
	try {
		draft = JSON.parse(localStorage.getItem(rsoReceivedDraftKey) || 'null');
	} catch (error) {
		console.warn('Could not read RSO received draft:', error);
	}
	if(!Array.isArray(draft) || !draft.length) return;

	let rows = Array.from(document.querySelectorAll('.rso-row'));
	draft.forEach(function(item) {
		let row = rows[item.index];
		if(!row) return;
		let input = row.querySelector('.rso-received-input');
		if(!input) return;
		input.value = item.received || '';
		updateRsoReceivedState(row);
	});
}

function clearRsoReceivedDraft() {
	try {
		localStorage.removeItem(rsoReceivedDraftKey);
	} catch (error) {
		console.warn('Could not clear RSO received draft:', error);
	}
}

function handleCheckButtonClick(button) {
	let row = button.closest('.rso-row');
	let input = row?.querySelector('.rso-received-input');
	if(input && !input.readOnly) {
		input.value = row.dataset.rsoQty || '0';
		updateRsoReceivedState(row);
		saveRsoReceivedDraft();
	}
}

function handleClearInlineClick(button) {
	clearRsoReceivedDraft();
	let form = byId(button.dataset.source === 'bulk' ? 'clear-bulk-rso-form' : 'clear-delivery-rso-form');
	if(form) postDelivery(DELIVERY_ROUTES.clear, form);
}

function handleReceivedInput(input) {
	if(input.readOnly) return;
	updateRsoReceivedState(input.closest('.rso-row'));
	saveRsoReceivedDraft();
}

function handleReceivedKeydown(event, input) {
	if(event.key !== 'Enter' || input.readOnly) return;
	event.preventDefault();
	let inputs = Array.from(document.querySelectorAll('.rso-received-input')).filter(function(item) {
		return !item.readOnly && item.offsetParent !== null;
	});
	let currentIndex = inputs.indexOf(input);
	let nextInput = inputs[currentIndex + 1];
	if(nextInput) {
		nextInput.focus();
		nextInput.select();
	}
}

function handleLiveSearch(input) {
	let query = input.value.trim().toLowerCase();
	let card = input.closest('form') || document;
	let rows = Array.from(card.querySelectorAll('.rso-row'));
	let noResultsRow = card.querySelector('.rso-no-search-results');
	let visibleCount = 0;

	rows.forEach(function(row) {
		let productCode = row.children[0]?.textContent?.toLowerCase() || '';
		let productName = row.children[1]?.textContent?.toLowerCase() || '';
		let matches = !query || productCode.includes(query) || productName.includes(query);
		row.classList.toggle('hidden', !matches);
		if(matches) visibleCount += 1;
	});

	if(noResultsRow) {
		noResultsRow.classList.toggle('hidden', !query || visibleCount > 0);
	}
}

function handleFileInputChange(input) {
	let labelId = input.dataset.fileLabel;
	let label = labelId ? byId(labelId) : null;
	let fileName = input.files && input.files.length ? input.files[0].name : 'No file chosen';
	if(label) {
		label.textContent = fileName;
		label.classList.toggle('text-slate-700', fileName !== 'No file chosen');
		label.classList.toggle('font-semibold', fileName !== 'No file chosen');
	}
}


// - Delegated body events -

function handleBodyClick(event) {
	let target = event.target;
	let tabButton = target.closest('.delivery-tab-btn');
	if(tabButton) {
		setDeliveryTab(tabButton.dataset.deliveryTab || 'rso');
		return;
	}
	let checkButton = target.closest('.rso-check-btn');
	if(checkButton) {
		handleCheckButtonClick(checkButton);
		return;
	}
	let clearButton = target.closest('.clear-rso-inline-btn');
	if(clearButton) {
		handleClearInlineClick(clearButton);
		return;
	}
	let addButton = target.closest('.add-manual-product-row');
	if(addButton) {
		let container = addButton.closest('.manual-product-form');
		if(container) handleManualAddRow(addButton, container);
	}
}

function handleBodyInput(event) {
	let target = event.target;
	if(target.matches('.rso-received-input')) {
		handleReceivedInput(target);
		return;
	}
	if(target.matches('.rso-live-search')) {
		handleLiveSearch(target);
		return;
	}
	if(target.closest('input[name="manual_quantity[]"]')) {
		let container = target.closest('.manual-product-form');
		if(container) updateManualSaveState(container);
	}
}

function handleBodyChange(event) {
	let target = event.target;
	if(target.matches('.rso-file-input')) {
		handleFileInputChange(target);
		return;
	}
	let container = target.closest('.manual-product-form');
	if(container) handleManualChange(target, container);
}

function handleBodyKeydown(event) {
	if(event.target.matches('.rso-received-input')) {
		handleReceivedKeydown(event, event.target);
	}
}

function handleBodyWheel(event) {
	if(event.target.matches && event.target.matches('.rso-received-input')) {
		event.target.blur();
	}
}


// - Save preview and confirmation -

function buildDeliverySavePreview(saveRsoForm, isBulkSave) {
	let sourceLabel = isBulkSave ? 'Bulk Order RSO' : 'Delivery RSO';
	let receivedInputs = Array.from(document.querySelectorAll('.rso-received-input[form="' + saveRsoForm.id + '"]'));
	let reviewRows = receivedInputs.map(function(input) {
		let row = input.closest('.rso-row');
		let productCell = row?.children[1];
		let productName = productCell?.querySelector('.flex span')?.textContent?.trim() ||
			productCell?.textContent?.trim() ||
			'Unnamed product';
		let expected = Number(row?.dataset.rsoQty || 0);
		let receivedValue = String(input.value || '').trim();
		let received = receivedValue === '' ? null : Number(receivedValue);
		return {
			code: row?.children[0]?.textContent?.trim() || '-',
			product: productName,
			rsoNo: row?.children[2]?.textContent?.trim() || '-',
			expected: Number.isFinite(expected) ? expected : 0,
			received: received !== null && Number.isFinite(received) ? received : null,
			manual: false
		};
	});

	let manualContainer = document.querySelector('.manual-product-form[data-save-form="' + saveRsoForm.id + '"]');
	let manualRows = manualContainer ?
		Array.from(manualContainer.querySelectorAll('.manual-product-row')).map(function(row) {
			let select = row.querySelector('.manual-product-select');
			let selectedOption = select?.options[select.selectedIndex];
			let quantity = Number(row.querySelector('input[name="manual_quantity[]"]')?.value || 0);
			if(!select?.value || !Number.isFinite(quantity) || quantity <= 0) return null;
			return {
				code: selectedOption?.dataset.code || '-',
				product: selectedOption?.textContent?.trim() || 'Manual product',
				rsoNo: 'Manual',
				expected: quantity,
				received: quantity,
				manual: true
			};
		}).filter(Boolean) : [];

	let rows = reviewRows.concat(manualRows);
	let expectedTotal = rows.reduce(function(total, row) {
		return total + row.expected;
	}, 0);
	let receivedTotal = rows.reduce(function(total, row) {
		return total + (row.received ?? 0);
	}, 0);
	let matchedCount = rows.filter(function(row) {
		return row.received !== null && row.received === row.expected;
	}).length;
	let reviewCount = rows.length - matchedCount;
	let rsoNumbers = Array.from(new Set(reviewRows.map(function(row) {
		return row.rsoNo;
	}).filter(function(value) {
		return value && value !== '-';
	})));

	let tableRows = rows.length ?
		rows.map(function(row) {
			let difference = row.received === null ? null : row.received - row.expected;
			let statusLabel = 'Not entered';
			let statusClass = 'bg-amber-100 text-amber-800';
			if(row.manual || difference === 0) {
				statusLabel = row.manual ? 'Manual' : 'Matched';
				statusClass = row.manual ? 'bg-sky-100 text-sky-800' : 'bg-emerald-100 text-emerald-800';
			} else if(difference < 0) {
				statusLabel = `Short ${Math.abs(difference)}`;
				statusClass = 'bg-rose-100 text-rose-800';
			} else if(difference > 0) {
				statusLabel = `Over ${difference}`;
				statusClass = 'bg-violet-100 text-violet-800';
			}
			return `
          <tr class="border-t border-slate-100">
            <td class="px-3 py-2.5 text-left">
              <p class="font-semibold text-slate-900">${escapeDeliveryHtml(row.product)}</p>
              <p class="mt-0.5 text-xs text-slate-500">${escapeDeliveryHtml(row.code)} · ${escapeDeliveryHtml(row.rsoNo)}</p>
            </td>
            <td class="px-3 py-2.5 text-right font-semibold text-slate-700">${row.expected}</td>
            <td class="px-3 py-2.5 text-right font-semibold text-slate-900">${row.received === null ? '—' : row.received}</td>
            <td class="px-3 py-2.5 text-center"><span class="inline-flex rounded-full px-2 py-1 text-xs font-bold ${statusClass}">${escapeDeliveryHtml(statusLabel)}</span></td>
          </tr>
        `;
		}).join('') :
		'<tr><td colspan="4" class="px-4 py-8 text-center text-sm text-slate-500">No delivery products are included in this save.</td></tr>';

	return `
    <div class="mt-5 overflow-hidden rounded-2xl border border-slate-200 bg-white text-left">
      <div class="border-b border-slate-200 bg-slate-50 px-5 py-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p class="text-xs font-bold uppercase tracking-wide text-slate-500">Delivery Preview Summary</p>
            <p class="mt-1 text-lg font-extrabold text-slate-900">${sourceLabel}</p>
          </div>
          <p class="text-sm font-semibold text-slate-600">RSO: ${escapeDeliveryHtml(rsoNumbers.join(', ') || 'Manual entry')}</p>
        </div>
      </div>
      <div class="grid grid-cols-2 gap-3 p-4 sm:grid-cols-4">
        <div class="rounded-xl bg-slate-100 p-3"><p class="text-xs font-bold uppercase text-slate-500">Products</p><p class="mt-1 text-2xl font-black text-slate-900">${rows.length}</p></div>
        <div class="rounded-xl bg-sky-50 p-3"><p class="text-xs font-bold uppercase text-sky-700">Expected Qty</p><p class="mt-1 text-2xl font-black text-sky-950">${expectedTotal}</p></div>
        <div class="rounded-xl bg-emerald-50 p-3"><p class="text-xs font-bold uppercase text-emerald-700">Received Qty</p><p class="mt-1 text-2xl font-black text-emerald-950">${receivedTotal}</p></div>
        <div class="rounded-xl ${reviewCount ? 'bg-amber-50' : 'bg-emerald-50'} p-3"><p class="text-xs font-bold uppercase ${reviewCount ? 'text-amber-700' : 'text-emerald-700'}">Needs Review</p><p class="mt-1 text-2xl font-black ${reviewCount ? 'text-amber-950' : 'text-emerald-950'}">${reviewCount}</p></div>
      </div>
      <div class="max-h-72 overflow-auto border-t border-slate-200">
        <table class="min-w-full text-sm">
          <thead class="sticky top-0 bg-slate-100 text-xs font-bold uppercase text-slate-500">
            <tr><th class="px-3 py-2 text-left">Product / RSO</th><th class="px-3 py-2 text-right">Qty</th><th class="px-3 py-2 text-right">Received</th><th class="px-3 py-2 text-center">Status</th></tr>
          </thead>
          <tbody>${tableRows}</tbody>
        </table>
      </div>
    </div>
  `;
}

function submitRsoSave(saveRsoForm) {
	clearRsoReceivedDraft();
	postDelivery(DELIVERY_ROUTES.save, saveRsoForm);
}

function handleRsoSaveSubmit(event) {
	let saveRsoForm = event.currentTarget;
	event.preventDefault();

	if(typeof showConfirmationModal === 'function') {
		let savingDate = reportDateInput ? reportDateInput.value : '';
		let isBulkSave = saveRsoForm.id === 'save-bulk-rso-form';
		let deliverySavePreview = buildDeliverySavePreview(saveRsoForm, isBulkSave);
		showConfirmationModal({
			title: isBulkSave ? 'Save Bulk RSO Data?' : 'Save RSO Data?',
			size: 'large',
			modalWidth: '980px',
			compactHeader: true,
			messageHtml: `
        <div class="min-h-0 flex-1 overflow-y-auto pr-1">
          <div class="rounded-3xl border border-emerald-200 bg-emerald-50 px-8 py-7 text-left">
            <p class="text-base font-bold uppercase tracking-wide text-emerald-700">Saving Date Indicator</p>
            <p class="mt-3 text-4xl font-extrabold leading-tight text-slate-900">You are saving for the day of: ${formatReportDateLong(savingDate)}</p>
            <p class="mt-3 text-lg text-slate-600">This follows the date selected in the calendar.</p>
          </div>
          ${deliverySavePreview}
          <p class="mt-7 text-xl text-slate-700">Are you sure you want to save this delivery data?</p>
        </div>
      `,
			confirmText: 'Save Data',
			cancelText: 'Cancel',
			onConfirm: function() {
				submitRsoSave(saveRsoForm);
			}
		});
		return;
	}

	submitRsoSave(saveRsoForm);
}

function handleDeleteAllSubmit(event) {
	let message = 'Delete ALL saved RSO records for ' + getSelectedDate() + '? Delivery quantities in InvenSync will be cleared.';
	event.preventDefault();
	if(!window.confirm(message)) return;
	postDelivery(DELIVERY_ROUTES.delete_all, event.currentTarget);
}


// - Report date -

function syncRsoDateFields() {
	if(!reportDateInput) return;
	let dateValue = reportDateInput.value || '';
	['rso-upload-report-date', 'bulk-rso-upload-report-date', 'rso-clear-report-date', 'rso-save-report-date'].forEach(function(id) {
		let field = byId(id);
		if(field) field.value = dateValue;
	});
}

function handleReportDateChange() {
	syncRsoDateFields();
	let selectedDate = reportDateInput.value;
	if(selectedDate) {
		window.location.href = DELIVERY_ROUTES.page + '?date=' + encodeURIComponent(selectedDate);
	}
}


// - Guided tour -

function getDeliveryTourElementGroupRect(elements) {
	let visibleElements = elements.filter(function(el) {
		return el && el.offsetParent !== null;
	});
	if(!visibleElements.length) return null;

	let rects = visibleElements.map(function(el) {
		return el.getBoundingClientRect();
	});
	let padding = 10;
	return {
		top: Math.max(0, Math.min.apply(null, rects.map(function(rect) {
			return rect.top;
		})) - padding),
		left: Math.max(0, Math.min.apply(null, rects.map(function(rect) {
			return rect.left;
		})) - padding),
		right: Math.min(window.innerWidth, Math.max.apply(null, rects.map(function(rect) {
			return rect.right;
		})) + padding),
		bottom: Math.min(window.innerHeight, Math.max.apply(null, rects.map(function(rect) {
			return rect.bottom;
		})) + padding)
	};
}

function prepareBulkTab() {
	setDeliveryTab('bulk');
}

function prepareRsoTab() {
	setDeliveryTab('rso');
}

function getDeliveryTourStep() {
	let steps = [{
			elements: [byId('delivery-rso-choose-file-guide-target')],
			text: 'Click Choose File under RSO Excel File to select your delivery Excel file first.',
			placement: 'bottom',
			nextText: 'Next',
			showSample: false
		},
		{
			elements: [byId('delivery-scan-rso-guide-target')],
			text: 'Click Scan Del RSO to extract the delivery rows from the file.',
			placement: 'left',
			nextText: 'Next',
			showSample: false
		},
		{
			elements: [byId('bulk-rso-choose-file-guide-target')],
			text: 'Use Bulk Order RSO Excel File only when you need to upload a separate bulk order RSO file.',
			placement: 'top',
			topGap: 64,
			inlineAction: true,
			nextText: 'Next',
			showSample: false,
			prepare: prepareBulkTab
		},
		{
			elements: [byId('bulk-rso-scan-guide-target')],
			text: 'Click Scan BO RSO to extract the bulk order RSO rows for review.',
			placement: 'left',
			nextText: 'Next',
			showSample: false,
			prepare: prepareBulkTab
		},
		{
			elements: [byId('delivery-tour-manual-form')],
			text: 'Use this section to add products not included in the RSO file.',
			placement: 'bottom',
			nextText: 'Next',
			showSample: false
		},
		{
			elements: [byId('delivery-tour-manual-select')],
			text: 'Select a product from the Product Master list.',
			placement: 'bottom',
			nextText: 'Next',
			showSample: false
		},
		{
			elements: [byId('delivery-tour-manual-qty')],
			text: 'Enter the quantity or received amount for this product.',
			placement: 'bottom',
			nextText: 'Next',
			showSample: false
		},
		{
			elements: [byId('delivery-tour-manual-add')],
			text: 'Click + to add another product row.',
			placement: 'left',
			nextText: 'Next',
			showSample: false
		},
		{
			elements: [byId('delivery-tour-sample-card')],
			text: 'After scanning, extracted rows will appear here for review before saving.',
			placement: 'bottom-right',
			align: 'right',
			nextText: 'Next',
			showSample: true,
			prepare: prepareRsoTab
		},
		{
			elements: [byId('delivery-tour-clear-target')],
			text: 'Use X to clear the extracted data if this is not the correct file.',
			placement: 'left',
			nextText: 'Next',
			showSample: true,
			prepare: prepareRsoTab
		},
		{
			elements: [
				byId('delivery-tour-qty-target'),
				byId('delivery-tour-qty-cell-target'),
				byId('delivery-tour-received-target'),
				byId('delivery-tour-check-target'),
				byId('delivery-tour-check-button-target')
			],
			text: 'Check the Qty and use the check button when the received quantity matches.',
			placement: 'bottom',
			nextText: 'Next',
			showSample: true,
			prepare: prepareRsoTab
		},
		{
			elements: [byId('delivery-tour-save-target')],
			text: 'Click Save Data when the reviewed rows are correct.',
			placement: 'bottom',
			nextText: 'Finish',
			showSample: true,
			prepare: prepareRsoTab
		}
	];
	return steps[deliveryTourStepIndex] || null;
}

function removeDeliveryTourPanels() {
	document.querySelectorAll('.delivery-tour-panel').forEach(function(panel) {
		panel.remove();
	});
	document.querySelectorAll('.delivery-tour-label').forEach(function(label) {
		label.remove();
	});
}

function clearDeliveryTour() {
	deliveryTourActive = false;
	deliveryTourStepIndex = 0;
	removeDeliveryTourPanels();
	document.querySelectorAll('.delivery-tour-target').forEach(function(el) {
		el.classList.remove('delivery-tour-target');
	});
	if(deliveryTourSampleCard) {
		deliveryTourSampleCard.classList.add('hidden');
	}
}

function applyDeliveryTourTarget() {
	document.querySelectorAll('.delivery-tour-target').forEach(function(el) {
		el.classList.remove('delivery-tour-target');
	});

	let step = getDeliveryTourStep();
	if(!step) return;

	step.elements.forEach(function(el) {
		if(el) el.classList.add('delivery-tour-target');
	});
}

function renderDeliveryTourSpotlight() {
	removeDeliveryTourPanels();

	let step = getDeliveryTourStep();
	if(!step) {
		clearDeliveryTour();
		return;
	}

	let rect = getDeliveryTourElementGroupRect(step.elements) || {
		top: Math.max(24, window.innerHeight / 2 - 40),
		left: Math.max(16, window.innerWidth / 2 - 160),
		right: Math.min(window.innerWidth - 16, window.innerWidth / 2 + 160),
		bottom: Math.min(window.innerHeight - 24, window.innerHeight / 2 + 40)
	};

	let panels = [{
			top: 0,
			left: 0,
			width: window.innerWidth,
			height: rect.top
		},
		{
			top: rect.bottom,
			left: 0,
			width: window.innerWidth,
			height: window.innerHeight - rect.bottom
		},
		{
			top: rect.top,
			left: 0,
			width: rect.left,
			height: rect.bottom - rect.top
		},
		{
			top: rect.top,
			left: rect.right,
			width: window.innerWidth - rect.right,
			height: rect.bottom - rect.top
		}
	];

	panels.forEach(function(panel) {
		let el = document.createElement('div');
		el.className = 'delivery-tour-panel';
		el.style.top = `${panel.top}px`;
		el.style.left = `${panel.left}px`;
		el.style.width = `${Math.max(0, panel.width)}px`;
		el.style.height = `${Math.max(0, panel.height)}px`;
		document.body.appendChild(el);
	});

	let label = document.createElement('div');
	label.className = 'delivery-tour-label';
	if(step.inlineAction) {
		label.classList.add('delivery-tour-label-inline');
	}
	let message = document.createElement('div');
	message.textContent = step.text;
	let nextButton = document.createElement('button');
	nextButton.type = 'button';
	nextButton.textContent = step.nextText;
	nextButton.addEventListener('click', nextDeliveryTourStep);
	label.appendChild(message);
	label.appendChild(nextButton);
	if(step.align === 'right') {
		label.style.textAlign = 'right';
	}

	if(step.placement === 'bottom') {
		label.style.left = `${Math.max(16, Math.min(rect.left, window.innerWidth - 376))}px`;
		label.style.top = `${Math.min(window.innerHeight - 120, rect.bottom + 18)}px`;
	} else if(step.placement === 'bottom-right') {
		label.style.left = `${Math.max(16, Math.min(rect.right - 360, window.innerWidth - 376))}px`;
		label.style.top = `${Math.min(window.innerHeight - 120, rect.bottom + 18)}px`;
	} else if(step.placement === 'top') {
		label.style.left = `${Math.max(16, Math.min(rect.left, window.innerWidth - 376))}px`;
		label.style.top = `${Math.max(24, rect.top - (step.topGap || 118))}px`;
	} else if(step.placement === 'left') {
		label.style.left = `${Math.max(16, rect.left - 380)}px`;
		label.style.top = `${Math.max(24, rect.top)}px`;
	} else if(step.placement === 'right') {
		let labelLeft = rect.right + 24;
		let hasRightSpace = labelLeft + 320 <= window.innerWidth;
		label.style.left = `${hasRightSpace ? labelLeft : Math.max(16, rect.left - 340)}px`;
		label.style.top = `${Math.max(24, Math.min(window.innerHeight - 140, rect.top + Math.min(96, Math.max(0, (rect.bottom - rect.top) / 3))))}px`;
	} else {
		let labelLeft = rect.right + 24;
		let hasRightSpace = labelLeft + 320 <= window.innerWidth;
		label.style.left = `${hasRightSpace ? labelLeft : Math.max(16, rect.left - 340)}px`;
		label.style.top = `${Math.max(24, rect.top + Math.min(96, Math.max(0, (rect.bottom - rect.top) / 3)))}px`;
	}
	document.body.appendChild(label);

	let labelRect = label.getBoundingClientRect();
	let viewportMargin = 16;
	let maxTop = Math.max(viewportMargin, window.innerHeight - labelRect.height - viewportMargin);
	let maxLeft = Math.max(viewportMargin, window.innerWidth - labelRect.width - viewportMargin);
	let requestedTop = Number.parseFloat(label.style.top) || viewportMargin;
	let requestedLeft = Number.parseFloat(label.style.left) || viewportMargin;
	label.style.top = `${Math.min(Math.max(requestedTop, viewportMargin), maxTop)}px`;
	label.style.left = `${Math.min(Math.max(requestedLeft, viewportMargin), maxLeft)}px`;
}

function applyAndRenderDeliveryTour() {
	applyDeliveryTourTarget();
	renderDeliveryTourSpotlight();
}

function showDeliveryTourStep() {
	let step = getDeliveryTourStep();
	if(!step) {
		clearDeliveryTour();
		return;
	}

	if(step.prepare) step.prepare();
	step = getDeliveryTourStep();

	if(deliveryTourSampleCard) {
		deliveryTourSampleCard.classList.toggle('hidden', !step.showSample);
	}

	let target = step.elements.find(function(el) {
		return el && el.offsetParent !== null;
	});
	if(target) {
		target.scrollIntoView({
			behavior: 'smooth',
			block: 'center',
			inline: 'center'
		});
	}

	setTimeout(applyAndRenderDeliveryTour, 350);
}

function nextDeliveryTourStep() {
	deliveryTourStepIndex += 1;
	if(!getDeliveryTourStep()) {
		try {
			window.localStorage.setItem(deliveryTourCompletionKey, '1');
		} catch (error) {}
		clearDeliveryTour();
		return;
	}
	showDeliveryTourStep();
}

function startDeliveryTour(force) {
	let tourCompleted = false;
	try {
		tourCompleted = window.localStorage.getItem(deliveryTourCompletionKey) === '1';
	} catch (error) {}
	if(!force && (tourCompleted || !shouldShowDeliveryTour)) return;
	let startModal = byId('delivery-tour-start-modal');
	if(startModal) {
		startModal.remove();
	}
	clearDeliveryTour();
	deliveryTourActive = true;
	deliveryTourStepIndex = 0;
	showDeliveryTourStep();
}

function initDeliveryTourModal() {
	let startModal = byId('delivery-tour-start-modal');
	if(!startModal) return;
	let showModal = shouldShowDeliveryTour || isDeliveryGuideMode;
	startModal.classList.toggle('hidden', !showModal);
	startModal.classList.toggle('flex', showModal);
	try {
		if(!isDeliveryGuideMode && window.localStorage.getItem(deliveryTourCompletionKey) === '1') {
			startModal.remove();
		}
	} catch (error) {}
}

function handleTourStartClick() {
	startDeliveryTour(isDeliveryGuideMode);
}

function handleTourHelpClick() {
	startDeliveryTour(true);
}

function handleWindowResize() {
	if(deliveryTourActive) renderDeliveryTourSpotlight();
}

function handleWindowScroll() {
	if(deliveryTourActive) renderDeliveryTourSpotlight();
}


// - Event binding -

if(reportDateInput) {
	reportDateInput.addEventListener('change', handleReportDateChange);
	reportDateInput.addEventListener('input', syncRsoDateFields);
}
if(deliveryBody) {
	deliveryBody.addEventListener('click', handleBodyClick);
	deliveryBody.addEventListener('input', handleBodyInput);
	deliveryBody.addEventListener('change', handleBodyChange);
	deliveryBody.addEventListener('keydown', handleBodyKeydown);
	deliveryBody.addEventListener('wheel', handleBodyWheel, {
		passive: true
	});
}
if(saveDeliveryForm) saveDeliveryForm.addEventListener('submit', handleRsoSaveSubmit);
if(saveBulkForm) saveBulkForm.addEventListener('submit', handleRsoSaveSubmit);
if(uploadRsoForm) uploadRsoForm.addEventListener('submit', handleRsoUploadSubmit);
if(uploadBulkForm) uploadBulkForm.addEventListener('submit', handleRsoUploadSubmit);
if(deleteAllForm) deleteAllForm.addEventListener('submit', handleDeleteAllSubmit);
if(deliveryTourStartBtn) deliveryTourStartBtn.addEventListener('click', handleTourStartClick);
if(deliveryTourHelpBtn) deliveryTourHelpBtn.addEventListener('click', handleTourHelpClick);

window.addEventListener('resize', handleWindowResize);
window.addEventListener('scroll', handleWindowScroll, {
	passive: true
});

loadDelivery();