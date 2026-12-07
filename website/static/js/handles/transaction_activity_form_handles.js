/* - Constants and state - */
let EGI_PLANT_DESTINATION = 'EGI Plant';
let SR_PER_PAGE = 10;
let SUBMITTABLE_TYPES = ['Product Transfer', 'Wastage Transfer', 'EGI Plant Transfer', 'Supplies Transfer'];
let WASTAGE_LOCK_MESSAGE = 'End of Day is already done for this date. Wastage can no longer be entered or edited. Contact an Admin to unfinalize the day.';
let WASTAGE_LOCK_TITLE = 'End of Day is already done for this date. Wastage can no longer be entered or edited.';
let REQUEST_STATUS_CLASSES = {
  Pending: ['bg-amber-100', 'text-amber-700'],
  Approved: ['bg-emerald-100', 'text-emerald-700'],
  Rejected: ['bg-rose-100', 'text-rose-700'],
  Other: ['bg-slate-100', 'text-slate-700']
};
let PAGE_BUTTON_ACTIVE = ['bg-indigo-600', 'text-white', 'border-indigo-600'];
let PAGE_BUTTON_INACTIVE = ['bg-white', 'text-slate-700', 'hover:bg-slate-50'];
let PAGE_BUTTON_DISABLED = ['opacity-40', 'cursor-not-allowed', 'bg-white', 'text-slate-400'];

let TAF_STATE = {
  data: null,
  firstLoad: true,
  selectedDate: TAF_INIT.date,
  wastageLocked: false,
  isSubmitting: false,
  productNameLookup: new Map(),
  productPriceMap: {},
  transferToStoreOptions: [],
  supplyItems: [],
  cart: [],
  requests: [],
  filteredRequests: [],
  requestPage: 1,
  tourActive: false,
  tourStepIndex: 0
};

let tafItemsBodyEl = document.getElementById('taf-items-body');
let addBtn = document.getElementById('add-item-row-btn');
let formEl = document.getElementById('taf-form');
let submitBtnEl = document.getElementById('taf-submit-btn');
let tafDateEl = document.getElementById('taf_date');
let grandTotalEl = document.getElementById('taf-grand-total');
let transactionTypeEl = document.getElementById('transaction_type');
let transactionTypeCardEls = document.querySelectorAll('.transaction-type-card');
let controlNoEl = document.getElementById('control_no');
let transferFromEl = document.getElementById('transfer_from');
let transferToEl = document.getElementById('transfer_to');
let transferToStoreEl = document.getElementById('transfer_to_store');
let transferToWastageEl = document.getElementById('transfer_to_wastage');
let preparedByEl = document.getElementById('prepared_by_name');
let productOptionsEl = document.getElementById('taf-product-options');
let finalizedBannerEl = document.getElementById('taf-finalized-banner');
let suppliesToggleWrapEl = document.getElementById('supplies-toggle-wrap');
let suppliesModeEl = document.getElementById('supplies_request_mode');
let suppliesModeBtnsEl = document.querySelectorAll('.supplies-mode-btn');
let suppliesPanelEl = document.getElementById('supplies-panel');
let tafTransferSectionEl = document.getElementById('taf-transfer-section');
let tafItemsSectionEl = document.getElementById('taf-items-section');
let tafSignatoriesSectionEl = document.getElementById('taf-signatories-section');
let tafSubmitSectionEl = document.getElementById('taf-submit-section');
let tafTourStartModal = document.getElementById('taf-tour-start-modal');
let tafTourStartBtn = document.getElementById('taf-tour-start-btn');
let tafTourHelpBtn = document.getElementById('taf-tour-help-btn');
let productTransferCardEl = document.querySelector('[data-transaction-type="Product Transfer"]');
let wastageTransferCardEl = document.querySelector('[data-transaction-type="Wastage Transfer"]');
let egiPlantTransferCardEl = document.querySelector('[data-transaction-type="EGI Plant Transfer"]');
let suppliesRequestCardEl = document.querySelector('[data-transaction-type="Supplies Request"]');

let srCategoryEl = document.getElementById('sr-category');
let srItemEl = document.getElementById('sr-item');
let srQtyEl = document.getElementById('sr-qty');
let srCartBodyEl = document.getElementById('sr-cart-body');
let srRemarksEl = document.getElementById('sr-remarks');
let srAddBtn = document.getElementById('sr-add-btn');
let srClearBtn = document.getElementById('sr-clear');
let srSubmitBtn = document.getElementById('sr-submit');
let srSubmitLabelEl = document.getElementById('sr-submit-label');
let srHistBodyEl = document.getElementById('sr-hist-tbody');
let srHistEmptyEl = document.getElementById('sr-hist-empty');
let srHistTableWrapEl = document.getElementById('sr-hist-table-wrap');
let srHistPaginationEl = document.getElementById('sr-hist-pagination');
let srHistPageLabelEl = document.getElementById('sr-hist-page-label');
let srHistPageButtonsEl = document.getElementById('sr-hist-page-buttons');
let srHistCountLabelEl = document.getElementById('sr-hist-count-label');
let srHistSearchEl = document.getElementById('sr-hist-search');

/* - Helpers - */
function asNumber(value) {
  let n = Number(value);
  return Number.isFinite(n) ? n : 0;
}

function normalizeProductName(value) {
  return String(value || '').trim().toLowerCase().replace(/\s+/g, ' ');
}

function readJsonResponse(response) {
  return response.json();
}

function cloneTemplate(templateId) {
  return document.getElementById(templateId).content.firstElementChild.cloneNode(true);
}

function setCell(root, name, text) {
  let cell = root.querySelector('[data-cell="' + name + '"]');
  if (cell) { cell.textContent = text; }
  return cell;
}

function getTourCompletionKey() {
  return 'taf-tour-completed-store-' + TAF_STATE.data.store.id;
}

/* - Items table - */
function refreshTotals() {
  let grand = 0;
  let rows = tafItemsBodyEl.querySelectorAll('.taf-row');
  for (let i = 0; i < rows.length; i++) {
    let unitCost = asNumber(rows[i].querySelector('.taf-unit-cost').value);
    let qty = asNumber(rows[i].querySelector('.taf-qty').value);
    let rowTotal = unitCost * qty;
    rows[i].querySelector('.taf-row-total').textContent = rowTotal.toFixed(2);
    grand += rowTotal;
  }
  grandTotalEl.textContent = grand.toFixed(2);
}

function usesProductMasterLookup(transactionType) {
  return SUBMITTABLE_TYPES.indexOf(transactionType) !== -1;
}

function autoFillUnitCostForRow(row, itemName) {
  let normalizedName = String(itemName || '').trim().toLowerCase();
  if (!normalizedName) { return; }
  let unitCostInput = row.querySelector('.taf-unit-cost');
  if (!unitCostInput) { return; }
  let matchedPrice = TAF_STATE.productPriceMap[normalizedName];
  if (!Number.isFinite(matchedPrice)) { return; }
  unitCostInput.value = matchedPrice.toFixed(2);
}

function validateProductMasterInput(input, canonicalize) {
  if (!input) { return false; }
  let rawValue = String(input.value || '').trim();
  if (!rawValue) {
    input.setCustomValidity('Please select a Product Master item.');
    return false;
  }
  let canonicalName = TAF_STATE.productNameLookup.get(normalizeProductName(rawValue));
  if (!canonicalName) {
    input.setCustomValidity('Select a valid item from Product Master.');
    return false;
  }
  input.setCustomValidity('');
  if (canonicalize) { input.value = canonicalName; }
  return true;
}

function syncItemNameMode() {
  let transactionType = transactionTypeEl.value || '';
  let shouldUseProductMaster = usesProductMasterLookup(transactionType);
  let inputs = tafItemsBodyEl.querySelectorAll('.taf-item-name');
  for (let i = 0; i < inputs.length; i++) {
    inputs[i].required = shouldUseProductMaster;
    inputs[i].setAttribute('list', 'taf-product-options');
  }
  if (shouldUseProductMaster) {
    let rows = tafItemsBodyEl.querySelectorAll('.taf-row');
    for (let j = 0; j < rows.length; j++) {
      let itemName = rows[j].querySelector('.taf-item-name').value || '';
      autoFillUnitCostForRow(rows[j], itemName);
    }
    refreshTotals();
  }
}

function addRow() {
  tafItemsBodyEl.appendChild(cloneTemplate('tmpl-taf-row'));
  syncItemNameMode();
  refreshTotals();
}

function handleItemsInput(event) {
  let target = event.target;
  if (target.classList.contains('taf-unit-cost') || target.classList.contains('taf-qty')) {
    refreshTotals();
    return;
  }
  if (target.classList.contains('taf-item-name')) {
    let transactionType = transactionTypeEl.value || '';
    if (!usesProductMasterLookup(transactionType)) { return; }
    let row = target.closest('.taf-row');
    if (!row) { return; }
    let isValidProduct = validateProductMasterInput(target, false);
    if (isValidProduct) { autoFillUnitCostForRow(row, target.value); }
    refreshTotals();
  }
}

function handleItemsChange(event) {
  let target = event.target;
  if (!target.classList.contains('taf-item-name')) { return; }
  let row = target.closest('.taf-row');
  if (!row) { return; }
  if (!validateProductMasterInput(target, true)) { return; }
  autoFillUnitCostForRow(row, target.value);
  refreshTotals();
}

function handleItemsClick(event) {
  let button = event.target.closest('.taf-remove-row');
  if (!button) { return; }
  let rows = tafItemsBodyEl.querySelectorAll('.taf-row');
  if (rows.length <= 1) {
    let inputs = rows[0] ? rows[0].querySelectorAll('input, select') : [];
    for (let i = 0; i < inputs.length; i++) { inputs[i].value = ''; }
  } else {
    let row = button.closest('.taf-row');
    if (row) { row.remove(); }
  }
  refreshTotals();
}

/* - Transfer mode, submit mode, type cards - */
function setSelectOptions(selectEl, options, selectedValue) {
  if (!selectEl) { return; }
  selectEl.replaceChildren();
  for (let i = 0; i < options.length; i++) {
    let item = options[i];
    let option = new Option(item.text, item.value);
    option.disabled = Boolean(item.disabled);
    option.selected = item.value === selectedValue || (!selectedValue && Boolean(item.selected));
    selectEl.add(option);
  }
  if (selectedValue) { selectEl.value = selectedValue; }
}

function syncTransferMode() {
  let transactionType = transactionTypeEl.value || '';
  let isProductTransfer = transactionType === 'Product Transfer';
  let isWastageTransfer = transactionType === 'Wastage Transfer';
  let isEgiPlantTransfer = transactionType === 'EGI Plant Transfer';
  let isSuppliesTransfer = transactionType === 'Supplies Transfer';
  let currentStoreName = transferFromEl.dataset.currentStore || '';

  if (isProductTransfer || isEgiPlantTransfer || isSuppliesTransfer) {
    transferFromEl.value = currentStoreName;
    transferFromEl.readOnly = true;
    transferFromEl.classList.add('cursor-not-allowed', 'text-slate-600');

    transferToEl.classList.add('hidden');
    transferToEl.removeAttribute('name');
    transferToEl.required = false;
    transferToStoreEl.classList.remove('hidden');
    transferToStoreEl.setAttribute('name', 'transfer_to');
    transferToStoreEl.required = true;
    if (isEgiPlantTransfer) {
      setSelectOptions(transferToStoreEl, [{ text: EGI_PLANT_DESTINATION, value: EGI_PLANT_DESTINATION }], EGI_PLANT_DESTINATION);
    } else {
      setSelectOptions(transferToStoreEl, TAF_STATE.transferToStoreOptions, '');
    }
    transferToWastageEl.classList.add('hidden');
    transferToWastageEl.removeAttribute('name');
    transferToWastageEl.required = false;
  } else if (isWastageTransfer) {
    transferFromEl.value = currentStoreName;
    transferFromEl.readOnly = true;
    transferFromEl.classList.add('cursor-not-allowed', 'text-slate-600');

    transferToEl.classList.add('hidden');
    transferToEl.removeAttribute('name');
    transferToEl.required = false;
    transferToStoreEl.classList.add('hidden');
    transferToStoreEl.removeAttribute('name');
    transferToStoreEl.required = false;
    transferToWastageEl.classList.remove('hidden');
    transferToWastageEl.setAttribute('name', 'transfer_to');
    transferToWastageEl.required = true;
  } else {
    transferFromEl.readOnly = false;
    transferFromEl.classList.remove('cursor-not-allowed', 'text-slate-600');

    transferToStoreEl.classList.add('hidden');
    transferToStoreEl.removeAttribute('name');
    transferToStoreEl.required = false;
    transferToWastageEl.classList.add('hidden');
    transferToWastageEl.removeAttribute('name');
    transferToWastageEl.required = false;
    transferToEl.classList.remove('hidden');
    transferToEl.setAttribute('name', 'transfer_to');
    transferToEl.required = true;
  }
}

function canSubmitType(transactionType) {
  if (SUBMITTABLE_TYPES.indexOf(transactionType) === -1) { return false; }
  if (TAF_STATE.wastageLocked && transactionType === 'Wastage Transfer') { return false; }
  return true;
}

function syncSubmitMode() {
  let transactionType = transactionTypeEl.value || '';
  let canSubmit = canSubmitType(transactionType);
  if (TAF_STATE.isSubmitting) {
    submitBtnEl.disabled = true;
    submitBtnEl.classList.add('opacity-60', 'cursor-not-allowed');
    submitBtnEl.textContent = 'Submitting...';
    return;
  }
  submitBtnEl.disabled = !canSubmit;
  submitBtnEl.classList.toggle('opacity-60', !canSubmit);
  submitBtnEl.classList.toggle('cursor-not-allowed', !canSubmit);
  submitBtnEl.textContent = canSubmit ? 'Submit ' + transactionType : 'Submission Disabled';
  preparedByEl.required = canSubmit;
}

function markTafSubmitting() {
  TAF_STATE.isSubmitting = true;
  submitBtnEl.disabled = true;
  submitBtnEl.classList.add('opacity-60', 'cursor-not-allowed');
  submitBtnEl.textContent = 'Submitting...';
}

function renderTransactionTypeCards() {
  let selectedType = transactionTypeEl.value || '';
  for (let i = 0; i < transactionTypeCardEls.length; i++) {
    let card = transactionTypeCardEls[i];
    let cardType = card.dataset.transactionType || '';
    let isActive = (cardType === selectedType) || (cardType === 'Supplies Request' && selectedType === 'Supplies Transfer');
    let isWastage = cardType === 'Wastage Transfer';
    let isLocked = card.dataset.locked === '1';
    card.classList.toggle('opacity-50', isLocked);
    card.classList.toggle('cursor-not-allowed', isLocked);
    card.classList.toggle('border-cyan-500', isActive && !isWastage);
    card.classList.toggle('bg-cyan-50', isActive && !isWastage);
    card.classList.toggle('border-emerald-200', isActive && isWastage);
    card.classList.toggle('bg-emerald-50', isActive && isWastage);
    card.classList.toggle('ring-2', isActive);
    card.classList.toggle('ring-cyan-200', isActive && !isWastage);
    card.classList.toggle('ring-emerald-100', isActive && isWastage);
  }
}

function renderSuppliesModeButtons() {
  let isMainOffice = suppliesModeEl.value === 'main_office';
  for (let i = 0; i < suppliesModeBtnsEl.length; i++) {
    let btn = suppliesModeBtnsEl[i];
    let isActive = (btn.dataset.suppliesMode === 'main_office') === isMainOffice;
    btn.classList.toggle('bg-white', isActive);
    btn.classList.toggle('text-slate-900', isActive);
    btn.classList.toggle('shadow-sm', isActive);
    btn.classList.toggle('text-slate-500', !isActive);
  }
}

function syncSuppliesMode() {
  let transactionType = transactionTypeEl.value || '';
  let isSuppliesRequestType = transactionType === 'Supplies Request' || transactionType === 'Supplies Transfer';
  suppliesToggleWrapEl.classList.toggle('hidden', !isSuppliesRequestType);
  if (!isSuppliesRequestType) {
    suppliesModeEl.value = 'other_store';
    suppliesPanelEl.classList.add('hidden');
    tafTransferSectionEl.classList.remove('hidden');
    tafItemsSectionEl.classList.remove('hidden');
    tafSignatoriesSectionEl.classList.remove('hidden');
    tafSubmitSectionEl.classList.remove('hidden');
    renderSuppliesModeButtons();
    return;
  }
  let isMainOffice = suppliesModeEl.value === 'main_office';
  if (isMainOffice) {
    transactionTypeEl.value = 'Supplies Request';
    suppliesPanelEl.classList.remove('hidden');
    tafTransferSectionEl.classList.add('hidden');
    tafItemsSectionEl.classList.add('hidden');
    tafSignatoriesSectionEl.classList.add('hidden');
    tafSubmitSectionEl.classList.add('hidden');
  } else {
    transactionTypeEl.value = 'Supplies Transfer';
    suppliesPanelEl.classList.add('hidden');
    tafTransferSectionEl.classList.remove('hidden');
    tafItemsSectionEl.classList.remove('hidden');
    tafSignatoriesSectionEl.classList.remove('hidden');
    tafSubmitSectionEl.classList.remove('hidden');
  }
  renderSuppliesModeButtons();
  syncItemNameMode();
  syncTransferMode();
}

function syncAllModes() {
  syncItemNameMode();
  syncTransferMode();
  syncSuppliesMode();
  syncSubmitMode();
  renderTransactionTypeCards();
}

function selectTransactionType(typeValue) {
  if ((transactionTypeEl.value || '') === typeValue) { return; }
  transactionTypeEl.value = typeValue;
  renderTransactionTypeCards();
  transactionTypeEl.dispatchEvent(new Event('change'));
}

function handleTransactionTypeChange() {
  syncItemNameMode();
  syncTransferMode();
  syncSuppliesMode();
  syncSubmitMode();
  renderTransactionTypeCards();
}

function handleTransactionCardClick(event) {
  let selectedValue = event.currentTarget.dataset.transactionType || '';
  if (TAF_STATE.wastageLocked && selectedValue === 'Wastage Transfer') {
    toast.warning(WASTAGE_LOCK_MESSAGE);
    return;
  }
  selectTransactionType(selectedValue);
}

function handleSuppliesModeClick(event) {
  suppliesModeEl.value = event.currentTarget.dataset.suppliesMode || 'other_store';
  syncSuppliesMode();
  syncSubmitMode();
  renderTransactionTypeCards();
}

/* - Date and finalized state - */
function applyFinalizedState() {
  let locked = Boolean(TAF_STATE.data.taf_date_finalized);
  TAF_STATE.wastageLocked = locked;
  finalizedBannerEl.classList.toggle('hidden', !locked);
  if (locked) {
    wastageTransferCardEl.dataset.locked = '1';
    wastageTransferCardEl.title = WASTAGE_LOCK_TITLE;
  } else {
    delete wastageTransferCardEl.dataset.locked;
    wastageTransferCardEl.removeAttribute('title');
  }
  if (locked && (transactionTypeEl.value || '') === 'Wastage Transfer') {
    selectTransactionType('Product Transfer');
  }
  syncSubmitMode();
  renderTransactionTypeCards();
}

function handleDateChange() {
  let selectedDate = tafDateEl.value || '';
  if (!selectedDate) { return; }
  TAF_STATE.selectedDate = selectedDate;
  let targetUrl = new URL(window.location.href);
  targetUrl.searchParams.set('date', selectedDate);
  history.pushState({ date: selectedDate }, '', targetUrl.toString());
  loadFormData();
}

function handlePopState() {
  let params = new URLSearchParams(window.location.search);
  TAF_STATE.selectedDate = params.get('date') || '';
  loadFormData();
}

/* - Submit - */
function resetTafForm() {
  controlNoEl.value = '';
  preparedByEl.value = '';
  transferToEl.value = '';
  suppliesModeEl.value = 'other_store';
  transactionTypeEl.value = 'Product Transfer';
  tafItemsBodyEl.replaceChildren();
  addRow();
  syncAllModes();
}

function handleSubmitResponse(data) {
  TAF_STATE.isSubmitting = false;
  syncSubmitMode();
  if (!data || data.type !== 'success') {
    toast.error((data && data.message) || 'Unable to submit this TAF. Please try again.');
    return;
  }
  toast.success(data.message || 'Submitted successfully.');
  resetTafForm();
  TAF_STATE.selectedDate = data.taf_date || TAF_STATE.selectedDate;
  let targetUrl = new URL(window.location.href);
  targetUrl.searchParams.set('date', TAF_STATE.selectedDate);
  history.replaceState({ date: TAF_STATE.selectedDate }, '', targetUrl.toString());
  loadFormData();
}

function handleSubmitError(error) {
  console.error(error);
  TAF_STATE.isSubmitting = false;
  syncSubmitMode();
  toast.error('Network error while submitting. Please try again.');
}

function submitTaf() {
  markTafSubmitting();
  let formData = new FormData(formEl);
  fetch(TAF_ROUTES.submit, { method: 'POST', body: formData, credentials: 'same-origin' })
    .then(readJsonResponse)
    .then(handleSubmitResponse)
    .catch(handleSubmitError);
}

function confirmTafSubmit() {
  submitTaf();
}

function findInvalidProductInput() {
  let inputs = tafItemsBodyEl.querySelectorAll('.taf-item-name');
  for (let i = 0; i < inputs.length; i++) {
    if (!validateProductMasterInput(inputs[i], true)) { return inputs[i]; }
  }
  return null;
}

function handleFormSubmit(event) {
  event.preventDefault();
  if (TAF_STATE.isSubmitting) { return; }
  let transactionType = transactionTypeEl.value || '';
  if (!canSubmitType(transactionType)) { return; }

  if (!preparedByEl.value.trim()) {
    preparedByEl.focus();
    return;
  }

  let invalidProductInput = findInvalidProductInput();
  if (invalidProductInput) {
    invalidProductInput.reportValidity();
    invalidProductInput.focus();
    return;
  }

  if (typeof showConfirmationModal !== 'function') {
    if (window.confirm('Are you sure you want to submit?')) { confirmTafSubmit(); }
    return;
  }

  showConfirmationModal({
    title: 'Submit ' + transactionType,
    cancelText: 'No, Go Back',
    confirmText: 'Yes, Submit',
    message: 'Are you sure you want to submit?',
    onConfirm: confirmTafSubmit
  });
}

/* - Supply request cart - */
function supplyItemMatches(itemId, category) {
  for (let i = 0; i < TAF_STATE.supplyItems.length; i++) {
    let item = TAF_STATE.supplyItems[i];
    if (String(item.id) === String(itemId) && (!category || item.category === category)) { return true; }
  }
  return false;
}

function applyCategoryFilter() {
  let category = srCategoryEl.value;
  let selectedItem = srItemEl.value;
  let fragment = document.createDocumentFragment();
  fragment.appendChild(new Option('Select an item', ''));
  for (let i = 0; i < TAF_STATE.supplyItems.length; i++) {
    let item = TAF_STATE.supplyItems[i];
    if (category && item.category !== category) { continue; }
    let option = new Option(item.item_name, String(item.id));
    option.dataset.category = item.category || '';
    option.dataset.stock = String(item.available_stock || 0);
    fragment.appendChild(option);
  }
  srItemEl.replaceChildren(fragment);
  if (selectedItem && supplyItemMatches(selectedItem, category)) { srItemEl.value = selectedItem; }
}

function renderSupplyOptions() {
  let data = TAF_STATE.data;
  TAF_STATE.supplyItems = data.supply_items || [];
  let fragment = document.createDocumentFragment();
  fragment.appendChild(new Option('All Categories', ''));
  let categories = data.supply_categories || [];
  for (let i = 0; i < categories.length; i++) {
    fragment.appendChild(new Option(categories[i], categories[i]));
  }
  srCategoryEl.replaceChildren(fragment);
  applyCategoryFilter();
}

function renderCart() {
  let cart = TAF_STATE.cart;
  if (cart.length === 0) {
    srCartBodyEl.replaceChildren(cloneTemplate('tmpl-sr-cart-empty'));
    return;
  }
  let fragment = document.createDocumentFragment();
  for (let i = 0; i < cart.length; i++) {
    let row = cloneTemplate('tmpl-sr-cart-row');
    setCell(row, 'name', cart[i].name);
    setCell(row, 'category', cart[i].category);
    setCell(row, 'qty', String(cart[i].qty));
    row.querySelector('[data-action="remove-cart-item"]').dataset.index = String(i);
    fragment.appendChild(row);
  }
  srCartBodyEl.replaceChildren(fragment);
}

function handleCartClick(event) {
  let button = event.target.closest('[data-action="remove-cart-item"]');
  if (!button) { return; }
  TAF_STATE.cart.splice(parseInt(button.dataset.index, 10), 1);
  renderCart();
}

function findCartIndex(itemId) {
  for (let i = 0; i < TAF_STATE.cart.length; i++) {
    if (TAF_STATE.cart[i].id === itemId) { return i; }
  }
  return -1;
}

function addSupplyItem() {
  let selected = srItemEl.options[srItemEl.selectedIndex];
  if (!selected || !selected.value) {
    toast.warning('Please select an item first.');
    return;
  }
  let qty = parseInt(srQtyEl.value, 10);
  if (!qty || qty < 1) {
    toast.warning('Enter a quantity greater than zero.');
    return;
  }
  let existingIndex = findCartIndex(selected.value);
  if (existingIndex >= 0) {
    TAF_STATE.cart[existingIndex].qty += qty;
  } else {
    TAF_STATE.cart.push({
      id: selected.value,
      name: selected.textContent,
      category: selected.dataset.category || '',
      stock: parseInt(selected.dataset.stock || '0', 10),
      qty: qty
    });
  }
  srItemEl.value = '';
  srQtyEl.value = '1';
  renderCart();
}

function handleSrQtyKeydown(event) {
  if (event.key === 'Enter') {
    event.preventDefault();
    addSupplyItem();
  }
}

function clearSupplyRequest() {
  TAF_STATE.cart = [];
  srRemarksEl.value = '';
  renderCart();
}

function setSupplySubmitting(isSubmitting) {
  srSubmitBtn.disabled = isSubmitting;
  srSubmitLabelEl.textContent = isSubmitting ? 'Submitting...' : 'Submit Request';
}

function handleSupplyResponse(data) {
  setSupplySubmitting(false);
  if (data && (data.success || data.type === 'success')) {
    toast.success(data.message || 'Request submitted.');
    clearSupplyRequest();
    loadFormData();
    return;
  }
  toast.error((data && (data.error || data.message)) || 'Failed to submit request.');
}

function handleSupplyError(error) {
  console.error(error);
  setSupplySubmitting(false);
  toast.error('Network error while submitting the request.');
}

function submitSupplyRequest() {
  if (TAF_STATE.cart.length === 0) {
    toast.warning('Add at least one item to the request.');
    return;
  }
  let items = [];
  for (let i = 0; i < TAF_STATE.cart.length; i++) {
    items.push({ supply_item_id: parseInt(TAF_STATE.cart[i].id, 10), quantity: TAF_STATE.cart[i].qty });
  }
  let payload = { items: items, remarks: srRemarksEl.value, request_type: 'taf' };
  setSupplySubmitting(true);
  fetch(TAF_ROUTES.supplyRequestCreate, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  })
    .then(readJsonResponse)
    .then(handleSupplyResponse)
    .catch(handleSupplyError);
}

/* - Supply request history - */
function buildRequestSearchText(request) {
  return [request.request_no, request.created_at_label, String(request.items.length), request.status].join(' ').toLowerCase();
}

function buildRequestMeta(request) {
  let text = 'Requested by ' + (request.requester_name || '-');
  if (request.remarks) { text += ' \u00B7 Remarks: ' + request.remarks; }
  if (request.status === 'Approved' && request.approver_name) { text += ' \u00B7 Approved by ' + request.approver_name; }
  if (request.status === 'Rejected' && request.rejecter_name) { text += ' \u00B7 Rejected by ' + request.rejecter_name; }
  return text;
}

function applyRequestSearch(query) {
  let q = String(query || '').toLowerCase().trim();
  let all = TAF_STATE.requests;
  let filtered = [];
  for (let i = 0; i < all.length; i++) {
    if (!q || buildRequestSearchText(all[i]).indexOf(q) !== -1) { filtered.push(all[i]); }
  }
  TAF_STATE.filteredRequests = filtered;
  TAF_STATE.requestPage = 1;
  renderRequestHistory();
}

function buildRequestRows(request) {
  let row = cloneTemplate('tmpl-sr-hist-row');
  setCell(row, 'request_no', request.request_no);
  setCell(row, 'created', request.created_at_label);
  setCell(row, 'items', String(request.items.length));
  let statusEl = setCell(row, 'status', request.status);
  let statusClasses = REQUEST_STATUS_CLASSES[request.status] || REQUEST_STATUS_CLASSES.Other;
  statusEl.classList.add(...statusClasses);

  let detail = cloneTemplate('tmpl-sr-hist-detail');
  setCell(detail, 'meta', buildRequestMeta(request));
  let linesEl = detail.querySelector('[data-cell="lines"]');
  let lines = document.createDocumentFragment();
  for (let i = 0; i < request.items.length; i++) {
    let line = cloneTemplate('tmpl-sr-line-row');
    setCell(line, 'item_name', request.items[i].item_name);
    setCell(line, 'category', request.items[i].category || '-');
    setCell(line, 'quantity', String(request.items[i].quantity));
    lines.appendChild(line);
  }
  linesEl.replaceChildren(lines);
  return [row, detail];
}

function setPageButtonState(button, state) {
  button.classList.remove(...PAGE_BUTTON_ACTIVE, ...PAGE_BUTTON_INACTIVE, ...PAGE_BUTTON_DISABLED);
  if (state === 'active') { button.classList.add(...PAGE_BUTTON_ACTIVE); }
  else if (state === 'disabled') { button.classList.add(...PAGE_BUTTON_DISABLED); button.disabled = true; }
  else { button.classList.add(...PAGE_BUTTON_INACTIVE); }
}

function renderRequestPagination(totalPages) {
  if (totalPages <= 1) {
    srHistPaginationEl.classList.add('hidden');
    srHistPaginationEl.classList.remove('flex');
    srHistPageButtonsEl.replaceChildren();
    return;
  }
  srHistPaginationEl.classList.remove('hidden');
  srHistPaginationEl.classList.add('flex');
  let current = TAF_STATE.requestPage;
  srHistPageLabelEl.textContent = 'Page ' + current + ' of ' + totalPages;

  let pages = [];
  for (let i = 1; i <= totalPages; i++) {
    if (i === 1 || i === totalPages || (i >= current - 2 && i <= current + 2)) { pages.push(i); }
    else if (pages[pages.length - 1] !== '\u2026') { pages.push('\u2026'); }
  }

  let fragment = document.createDocumentFragment();
  let prev = cloneTemplate('tmpl-sr-page-prev');
  setPageButtonState(prev, current === 1 ? 'disabled' : 'inactive');
  fragment.appendChild(prev);
  for (let j = 0; j < pages.length; j++) {
    if (pages[j] === '\u2026') {
      fragment.appendChild(cloneTemplate('tmpl-sr-page-gap'));
      continue;
    }
    let numberButton = cloneTemplate('tmpl-sr-page-number');
    numberButton.dataset.page = String(pages[j]);
    numberButton.textContent = String(pages[j]);
    setPageButtonState(numberButton, pages[j] === current ? 'active' : 'inactive');
    fragment.appendChild(numberButton);
  }
  let next = cloneTemplate('tmpl-sr-page-next');
  setPageButtonState(next, current === totalPages ? 'disabled' : 'inactive');
  fragment.appendChild(next);
  srHistPageButtonsEl.replaceChildren(fragment);
}

function renderRequestHistory() {
  let hasRequests = TAF_STATE.requests.length > 0;
  srHistEmptyEl.classList.toggle('hidden', hasRequests);
  srHistTableWrapEl.classList.toggle('hidden', !hasRequests);
  if (!hasRequests) {
    srHistCountLabelEl.textContent = '';
    return;
  }

  let filtered = TAF_STATE.filteredRequests;
  let total = filtered.length;
  let totalPages = Math.max(1, Math.ceil(total / SR_PER_PAGE));
  if (TAF_STATE.requestPage > totalPages) { TAF_STATE.requestPage = totalPages; }
  let start = (TAF_STATE.requestPage - 1) * SR_PER_PAGE;
  let end = start + SR_PER_PAGE;

  let fragment = document.createDocumentFragment();
  let pageItems = filtered.slice(start, end);
  for (let i = 0; i < pageItems.length; i++) {
    let rows = buildRequestRows(pageItems[i]);
    fragment.appendChild(rows[0]);
    fragment.appendChild(rows[1]);
  }
  srHistBodyEl.replaceChildren(fragment);

  srHistCountLabelEl.textContent = total === 0 ? 'No results' : (start + 1) + '\u2013' + Math.min(end, total) + ' of ' + total;
  renderRequestPagination(totalPages);
}

function handleHistoryClick(event) {
  let button = event.target.closest('[data-action="toggle-detail"]');
  if (!button) { return; }
  let detailRow = button.closest('tr').nextElementSibling;
  if (!detailRow || !detailRow.classList.contains('sr-detail-row')) { return; }
  let isOpening = detailRow.classList.contains('hidden');
  detailRow.classList.toggle('hidden', !isOpening);
  button.querySelector('svg').classList.toggle('rotate-180', isOpening);
}

function handlePageClick(event) {
  let button = event.target.closest('button[data-page]');
  if (!button || button.disabled) { return; }
  let totalPages = Math.max(1, Math.ceil(TAF_STATE.filteredRequests.length / SR_PER_PAGE));
  let page = button.dataset.page;
  if (page === 'prev') { if (TAF_STATE.requestPage > 1) { TAF_STATE.requestPage--; } }
  else if (page === 'next') { if (TAF_STATE.requestPage < totalPages) { TAF_STATE.requestPage++; } }
  else { TAF_STATE.requestPage = parseInt(page, 10); }
  renderRequestHistory();
  let section = srHistBodyEl.closest('section');
  if (section) { section.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
}

function handleHistorySearch() {
  applyRequestSearch(srHistSearchEl.value);
}

function refreshRequestHistory() {
  TAF_STATE.requests = TAF_STATE.data.supply_requests || [];
  applyRequestSearch(srHistSearchEl.value);
}

/* - Guided tour - */
function getTafTourElementGroupRect(elements) {
  let visibleElements = elements.filter(function(el) { return el && el.offsetParent !== null; });
  if (!visibleElements.length) { return null; }
  let rects = visibleElements.map(function(el) { return el.getBoundingClientRect(); });
  let padding = 10;
  return {
    top: Math.max(0, Math.min(...rects.map(function(rect) { return rect.top; })) - padding),
    left: Math.max(0, Math.min(...rects.map(function(rect) { return rect.left; })) - padding),
    right: Math.min(window.innerWidth, Math.max(...rects.map(function(rect) { return rect.right; })) + padding),
    bottom: Math.min(window.innerHeight, Math.max(...rects.map(function(rect) { return rect.bottom; })) + padding)
  };
}

function isVisibleElement(el) {
  return Boolean(el) && el.offsetParent !== null;
}

function getVisibleTransferToTarget() {
  if (suppliesModeEl.value === 'main_office') { return suppliesPanelEl; }
  let candidates = [transferToStoreEl, transferToWastageEl, transferToEl];
  for (let i = 0; i < candidates.length; i++) {
    if (isVisibleElement(candidates[i])) { return candidates[i]; }
  }
  return document.getElementById('taf-transfer-to-guide-target');
}

function getFirstItemTargets() {
  if (suppliesModeEl.value === 'main_office') { return [suppliesPanelEl].filter(Boolean); }
  let firstRow = tafItemsBodyEl.querySelector('.taf-row');
  if (!firstRow) { return []; }
  return [firstRow.querySelector('.taf-item-name'), firstRow.querySelector('.taf-qty')].filter(Boolean);
}

function getPreparedGuideTarget() {
  return suppliesModeEl.value === 'main_office' ? suppliesPanelEl : preparedByEl;
}

function getSubmitGuideTarget() {
  return suppliesModeEl.value === 'main_office' ? document.getElementById('sr-submit') : submitBtnEl;
}

function getSupplyRequestGuideTarget() {
  return isVisibleElement(suppliesToggleWrapEl) ? suppliesToggleWrapEl : document.getElementById('transaction_type_cards');
}

function prepareProductTransferStep() {
  selectTransactionType('Product Transfer');
}

function prepareWastageStep() {
  selectTransactionType('Wastage Transfer');
}

function prepareEgiPlantStep() {
  selectTransactionType('EGI Plant Transfer');
}

function prepareSuppliesRequestStep() {
  selectTransactionType('Supplies Request');
  suppliesModeEl.value = 'other_store';
  syncSuppliesMode();
}

function prepareOtherStoreStep() {
  suppliesModeEl.value = 'other_store';
  syncSuppliesMode();
}

function prepareMainOfficeStep() {
  suppliesModeEl.value = 'main_office';
  syncSuppliesMode();
}

function hasTourElement(step) {
  for (let i = 0; i < step.elements.length; i++) {
    if (step.elements[i]) { return true; }
  }
  return false;
}

function getTafTourStep() {
  let itemTargets = getFirstItemTargets();
  let steps = [
    {
      elements: [controlNoEl],
      text: 'Enter the TAF control number here.',
      placement: 'bottom',
      nextText: 'Next'
    },
    {
      elements: [productTransferCardEl],
      text: 'Product Transfer moves products from this store to another store or location.',
      placement: 'bottom',
      nextText: 'Next',
      prepare: prepareProductTransferStep
    },
    {
      elements: [wastageTransferCardEl],
      text: 'Wastage Transfer records products that were wasted or discarded. Select the Wastage Transfer card when this is the transaction you are recording.',
      placement: 'bottom',
      nextText: 'Next',
      prepare: prepareWastageStep
    },
    {
      elements: [egiPlantTransferCardEl],
      text: 'EGI Plant Transfer records a transfer of products to or from the EGI Plant.',
      placement: 'bottom',
      nextText: 'Next',
      prepare: prepareEgiPlantStep
    },
    {
      elements: [suppliesRequestCardEl],
      text: 'Supplies Request is used to request supply items. Select it to choose whether the request is for another store or for the Main Office.',
      placement: 'bottom',
      nextText: 'Next',
      prepare: prepareSuppliesRequestStep
    },
    {
      elements: [getSupplyRequestGuideTarget()],
      text: 'Choose Other Store when this store is sending a supplies transfer to another store. Select the destination store, add the supply items and quantities, then submit the TAF.',
      placement: 'bottom',
      nextText: 'Next',
      prepare: prepareOtherStoreStep
    },
    {
      elements: [getSupplyRequestGuideTarget()],
      text: 'Choose Main Office when this store needs supplies from the Main Office. Select the supply items and quantities in the request panel, add optional remarks, then submit the Supply Request.',
      placement: 'bottom',
      nextText: 'Next',
      prepare: prepareMainOfficeStep
    },
    {
      elements: [getVisibleTransferToTarget()],
      text: 'Select the destination store or location to transfer to. Supply Requests use the Other Store or Main Office choice shown above.',
      placement: 'bottom',
      nextText: 'Next'
    },
    {
      elements: itemTargets.length ? itemTargets : [document.getElementById('taf-items-guide-target')],
      text: 'Select an item from Product Master, then enter the quantity.',
      placement: 'bottom',
      nextText: 'Next'
    },
    {
      elements: [getPreparedGuideTarget()],
      text: 'Complete the request details, or enter the name of the person who prepared this TAF.',
      placement: 'top',
      nextText: 'Next'
    },
    {
      elements: [getSubmitGuideTarget()],
      text: 'Submit the Supply Request or TAF when the details are complete.',
      placement: 'top',
      nextText: 'Finish'
    }
  ];
  return steps.filter(hasTourElement)[TAF_STATE.tourStepIndex] || null;
}

function removeTafTourPanels() {
  let panels = document.querySelectorAll('.taf-tour-panel');
  for (let i = 0; i < panels.length; i++) { panels[i].remove(); }
  let labels = document.querySelectorAll('.taf-tour-label');
  for (let j = 0; j < labels.length; j++) { labels[j].remove(); }
}

function clearTafTourTargets() {
  let targets = document.querySelectorAll('.taf-tour-target');
  for (let i = 0; i < targets.length; i++) { targets[i].classList.remove('taf-tour-target'); }
}

function clearTafTour() {
  TAF_STATE.tourActive = false;
  TAF_STATE.tourStepIndex = 0;
  removeTafTourPanels();
  clearTafTourTargets();
}

function completeTafTour() {
  try {
    window.localStorage.setItem(getTourCompletionKey(), '1');
  } catch (error) {
    console.warn(error);
  }
  clearTafTour();
}

function applyTafTourTarget() {
  clearTafTourTargets();
  let step = getTafTourStep();
  if (!step) { return; }
  for (let i = 0; i < step.elements.length; i++) {
    if (step.elements[i]) { step.elements[i].classList.add('taf-tour-target'); }
  }
}

function renderTafTourSpotlight() {
  removeTafTourPanels();

  let step = getTafTourStep();
  if (!step) {
    clearTafTour();
    return;
  }

  let rect = getTafTourElementGroupRect(step.elements);
  if (!rect) { return; }

  let panels = [
    { top: 0, left: 0, width: window.innerWidth, height: rect.top },
    { top: rect.bottom, left: 0, width: window.innerWidth, height: window.innerHeight - rect.bottom },
    { top: rect.top, left: 0, width: rect.left, height: rect.bottom - rect.top },
    { top: rect.top, left: rect.right, width: window.innerWidth - rect.right, height: rect.bottom - rect.top }
  ];
  for (let i = 0; i < panels.length; i++) {
    let panelEl = document.createElement('div');
    panelEl.className = 'taf-tour-panel';
    panelEl.style.top = Math.max(0, panels[i].top) + 'px';
    panelEl.style.left = Math.max(0, panels[i].left) + 'px';
    panelEl.style.width = Math.max(0, panels[i].width) + 'px';
    panelEl.style.height = Math.max(0, panels[i].height) + 'px';
    document.body.appendChild(panelEl);
  }

  let label = document.createElement('div');
  label.className = 'taf-tour-label';
  let message = document.createElement('div');
  message.textContent = step.text;
  let nextButton = document.createElement('button');
  nextButton.type = 'button';
  nextButton.textContent = step.nextText;
  nextButton.addEventListener('click', nextTafTourStep);
  label.appendChild(message);
  label.appendChild(nextButton);

  if (step.placement === 'bottom') {
    label.style.left = Math.max(16, Math.min(rect.left, window.innerWidth - 376)) + 'px';
    label.style.top = Math.min(window.innerHeight - 120, rect.bottom + 18) + 'px';
  } else if (step.placement === 'top') {
    label.style.left = Math.max(16, Math.min(rect.left, window.innerWidth - 376)) + 'px';
    label.style.top = Math.max(24, rect.top - 118) + 'px';
  } else if (step.placement === 'left') {
    label.style.left = Math.max(16, rect.left - 380) + 'px';
    label.style.top = Math.max(24, rect.top) + 'px';
  } else {
    let labelLeft = rect.right + 24;
    let hasRightSpace = labelLeft + 320 <= window.innerWidth;
    label.style.left = (hasRightSpace ? labelLeft : Math.max(16, rect.left - 340)) + 'px';
    label.style.top = Math.max(24, rect.top + Math.min(96, Math.max(0, (rect.bottom - rect.top) / 3))) + 'px';
  }
  document.body.appendChild(label);

  let labelRect = label.getBoundingClientRect();
  let viewportMargin = 16;
  let maxTop = Math.max(viewportMargin, window.innerHeight - labelRect.height - viewportMargin);
  let maxLeft = Math.max(viewportMargin, window.innerWidth - labelRect.width - viewportMargin);
  let requestedTop = Number.parseFloat(label.style.top) || viewportMargin;
  let requestedLeft = Number.parseFloat(label.style.left) || viewportMargin;
  label.style.top = Math.min(Math.max(requestedTop, viewportMargin), maxTop) + 'px';
  label.style.left = Math.min(Math.max(requestedLeft, viewportMargin), maxLeft) + 'px';
}

function renderTafTourStepAfterDelay() {
  applyTafTourTarget();
  renderTafTourSpotlight();
}

function showTafTourStep() {
  let step = getTafTourStep();
  if (!step) {
    clearTafTour();
    return;
  }

  if (step.prepare) { step.prepare(); }
  step = getTafTourStep();
  if (!step) {
    clearTafTour();
    return;
  }

  let target = null;
  for (let i = 0; i < step.elements.length; i++) {
    if (isVisibleElement(step.elements[i])) { target = step.elements[i]; break; }
  }
  if (target) {
    target.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' });
  }

  setTimeout(renderTafTourStepAfterDelay, 350);
}

function nextTafTourStep() {
  TAF_STATE.tourStepIndex += 1;
  if (!getTafTourStep()) {
    completeTafTour();
    return;
  }
  showTafTourStep();
}

function startTafTour() {
  if (tafTourStartModal) { tafTourStartModal.remove(); }
  clearTafTour();
  TAF_STATE.tourActive = true;
  TAF_STATE.tourStepIndex = 0;
  showTafTourStep();
}

function handleTourViewportChange() {
  if (TAF_STATE.tourActive) { renderTafTourSpotlight(); }
}

function initTourModal() {
  let data = TAF_STATE.data;
  document.getElementById('tour-store-name').textContent = data.store.name;
  if (data.show_taf_guide || TAF_INIT.guide) {
    tafTourStartModal.classList.remove('hidden');
    tafTourStartModal.classList.add('flex');
  }
  try {
    if (!TAF_INIT.guide && window.localStorage.getItem(getTourCompletionKey()) === '1') {
      tafTourStartModal.remove();
    }
  } catch (error) {
    console.warn(error);
  }
}

/* - Data loading and rendering - */
function renderStaticLists() {
  let data = TAF_STATE.data;

  let optionsFragment = document.createDocumentFragment();
  let productNames = data.product_names || [];
  TAF_STATE.productNameLookup = new Map();
  for (let i = 0; i < productNames.length; i++) {
    let option = document.createElement('option');
    option.value = productNames[i];
    optionsFragment.appendChild(option);
    TAF_STATE.productNameLookup.set(normalizeProductName(productNames[i]), productNames[i]);
  }
  productOptionsEl.replaceChildren(optionsFragment);

  TAF_STATE.productPriceMap = {};
  let priceMap = data.product_price_map || {};
  let priceKeys = Object.keys(priceMap);
  for (let j = 0; j < priceKeys.length; j++) {
    let normalizedKey = String(priceKeys[j] || '').trim().toLowerCase();
    if (!normalizedKey) { continue; }
    let value = Number(priceMap[priceKeys[j]]);
    if (Number.isFinite(value)) { TAF_STATE.productPriceMap[normalizedKey] = value; }
  }

  TAF_STATE.transferToStoreOptions = [{ text: 'Select destination store', value: '', disabled: true, selected: true }];
  let stores = data.stores || [];
  for (let k = 0; k < stores.length; k++) {
    TAF_STATE.transferToStoreOptions.push({ text: stores[k], value: stores[k] });
  }
  setSelectOptions(transferToStoreEl, TAF_STATE.transferToStoreOptions, '');

  renderSupplyOptions();
}

function initFormOnce() {
  let storeName = TAF_STATE.data.store.name;
  transferFromEl.dataset.currentStore = storeName;
  transferFromEl.value = storeName;
  addRow();
  syncAllModes();
  renderCart();
}

function renderAll() {
  let data = TAF_STATE.data;
  document.getElementById('header-store-name').textContent = data.store.name;
  TAF_STATE.selectedDate = data.selected_date;
  tafDateEl.value = data.selected_date;

  if (TAF_STATE.firstLoad) {
    renderStaticLists();
    initFormOnce();
  }
  applyFinalizedState();
  refreshRequestHistory();

  if (TAF_STATE.firstLoad) {
    initTourModal();
    TAF_STATE.firstLoad = false;
  }
}

function handleFormDataResponse(data) {
  if (!data || data.type !== 'success') {
    toast.error((data && data.message) || 'Failed to load the Transaction Activity Form.');
    return;
  }
  TAF_STATE.data = data;
  renderAll();
}

function handleFormDataError(error) {
  console.error(error);
  toast.error('Failed to load the Transaction Activity Form.');
}

function loadFormData() {
  let query = new URLSearchParams();
  if (TAF_STATE.selectedDate) { query.set('date', TAF_STATE.selectedDate); }
  if (TAF_INIT.guide) { query.set('guide', '1'); }
  fetch(TAF_ROUTES.data + '?' + query.toString(), { credentials: 'same-origin' })
    .then(readJsonResponse)
    .then(handleFormDataResponse)
    .catch(handleFormDataError);
}

function bindTransactionCard(card) {
  card.addEventListener('click', handleTransactionCardClick);
}

function bindSuppliesModeButton(button) {
  button.addEventListener('click', handleSuppliesModeClick);
}

/* - Bind events - */
addBtn.addEventListener('click', addRow);
tafDateEl.addEventListener('change', handleDateChange);
transactionTypeCardEls.forEach(bindTransactionCard);
suppliesModeBtnsEl.forEach(bindSuppliesModeButton);
transactionTypeEl.addEventListener('change', handleTransactionTypeChange);
tafItemsBodyEl.addEventListener('input', handleItemsInput);
tafItemsBodyEl.addEventListener('change', handleItemsChange);
tafItemsBodyEl.addEventListener('click', handleItemsClick);
formEl.addEventListener('submit', handleFormSubmit);

srCategoryEl.addEventListener('change', applyCategoryFilter);
srAddBtn.addEventListener('click', addSupplyItem);
srQtyEl.addEventListener('keydown', handleSrQtyKeydown);
srClearBtn.addEventListener('click', clearSupplyRequest);
srSubmitBtn.addEventListener('click', submitSupplyRequest);
srCartBodyEl.addEventListener('click', handleCartClick);
srHistBodyEl.addEventListener('click', handleHistoryClick);
srHistPageButtonsEl.addEventListener('click', handlePageClick);
srHistSearchEl.addEventListener('input', handleHistorySearch);

tafTourStartBtn.addEventListener('click', startTafTour);
tafTourHelpBtn.addEventListener('click', startTafTour);
window.addEventListener('resize', handleTourViewportChange);
window.addEventListener('scroll', handleTourViewportChange, { passive: true });
window.addEventListener('popstate', handlePopState);

/* - Start - */
tafDateEl.value = TAF_INIT.date;
renderCart();
loadFormData();
