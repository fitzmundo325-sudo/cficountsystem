let csForm = document.getElementById('charge-slip-form');
let itemsBody = document.getElementById('cs-items-body');
let rowTemplate = document.getElementById('tmpl-cs-row');
let addRowBtn = document.getElementById('add-cs-row-btn');
let presetsBox = document.getElementById('discount-presets-container');
let discountInput = document.getElementById('discount_percent');
let submitBtn = document.getElementById('submit-cs-btn');
let productPrices = {};

function formatPeso(value) {
  return '₱' + value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function rowField(row, name) {
  return row.querySelector('[data-cell="' + name + '"]');
}

function addItemRow(item) {
  let row = rowTemplate.content.firstElementChild.cloneNode(true);
  rowField(row, 'item_name').value = item ? item.item_name : '';
  rowField(row, 'qty').value = item ? item.quantity : 1;
  rowField(row, 'price').value = (item ? item.unit_cost : 0).toFixed(2);
  itemsBody.appendChild(row);
}

function calculateTotals() {
  let subtotal = 0;
  itemsBody.querySelectorAll('tr.cs-row').forEach(function sumRow(row) {
    let qty = parseFloat(rowField(row, 'qty').value) || 0;
    let price = parseFloat(rowField(row, 'price').value) || 0;
    rowField(row, 'amount').value = (qty * price).toFixed(2);
    subtotal += qty * price;
  });

  let discount = parseFloat(discountInput.value) || 0;
  document.getElementById('cs-grand-total').textContent = formatPeso(subtotal);
  document.getElementById('cs-net-charges').textContent = formatPeso(subtotal - subtotal * (discount / 100));
}

function fillProducts(names) {
  let list = document.getElementById('product-catalog-options');
  list.innerHTML = '';
  names.forEach(function addOption(name) {
    let option = document.createElement('option');
    option.value = name;
    list.appendChild(option);
  });
}

function fillSlip(slip) {
  document.getElementById('taf_date').value = slip.date;
  document.getElementById('control_no').value = slip.control_no;
  document.getElementById('customer_name').value = slip.customer_name;
  document.getElementById('slip_remarks').value = slip.remarks;
  document.getElementById('prepared_by_name').value = slip.prepared_by_name;
  document.getElementById('approved_by_name').value = slip.approved_by_name;
  document.getElementById('received_by_name').value = slip.received_by_name;
  discountInput.value = slip.discount_percent;
  csForm.querySelectorAll('input[name="charge_type"]').forEach(function setType(radio) {
    radio.checked = radio.value === slip.charge_type;
  });
}

function setFormReadOnly() {
  csForm.querySelectorAll('input, textarea').forEach(function lockField(field) {
    field.disabled = true;
    field.classList.add('bg-slate-100', 'cursor-not-allowed', 'text-slate-700');
    field.classList.remove('bg-white');
  });
  document.querySelectorAll('.cs-action-col').forEach(function hideCell(cell) {
    cell.classList.add('hidden');
  });
  addRowBtn.classList.add('hidden');
  presetsBox.classList.add('hidden');
  submitBtn.classList.add('hidden');
}

function applyMode(mode, slip) {
  if (slip) {
    document.getElementById('taf-tab-link').classList.add('hidden');
  }
  if (mode === 'edit') {
    document.getElementById('edit_id').value = slip.id;
    document.getElementById('edit-mode-indicator').classList.remove('hidden');
    submitBtn.textContent = 'Update Charge Slip';
  }
  if (mode === 'view') {
    document.getElementById('view-edit-link').href = CS_ROUTES.page + '?edit_id=' + slip.id;
    document.getElementById('view-mode-indicator').classList.remove('hidden');
    setFormReadOnly();
  }
}

async function loadForm() {
  try {
    let response = await fetch(CS_ROUTES.data + window.location.search);
    let data = await response.json();
    if (data.type !== 'success') {
      toast.error(data.message);
      return;
    }

    productPrices = data.product_prices;
    fillProducts(data.product_names);
    document.getElementById('header-store-name').textContent = data.store_name;
    document.getElementById('taf_date').value = data.selected_date;
    document.getElementById('prepared_by_name').value = data.prepared_by_default;

    itemsBody.innerHTML = '';
    if (data.slip) {
      fillSlip(data.slip);
      data.slip.items.forEach(addItemRow);
    }
    if (!itemsBody.children.length) {
      addItemRow();
    }

    calculateTotals();
    applyMode(data.mode, data.slip);
    submitBtn.disabled = data.mode === 'view';

    if (data.warning) {
      toast.warning(data.warning);
    }
  } catch (error) {
    console.error(error);
    toast.error('Unable to load the Charge Slip form.');
  }
}

function goToHistory() {
  window.location.href = CS_ROUTES.history;
}

async function handleSubmit(event) {
  event.preventDefault();
  submitBtn.disabled = true;

  try {
    let response = await fetch(CS_ROUTES.submit, { method: 'POST', body: new FormData(csForm) });
    let data = await response.json();
    if (data.type === 'success') {
      toast.success(data.message);
      setTimeout(goToHistory, 1200);
      return;
    }
    toast.error(data.message);
  } catch (error) {
    console.error(error);
    toast.error('Error saving Charge Slip. Please try again.');
  }
  submitBtn.disabled = false;
}

function handleAddRow() {
  addItemRow();
  calculateTotals();
}

function handleItemChange(event) {
  if (event.target.dataset.cell !== 'item_name') {
    return;
  }
  let name = event.target.value.trim();
  if (Object.prototype.hasOwnProperty.call(productPrices, name)) {
    rowField(event.target.closest('tr'), 'price').value = (productPrices[name] || 0).toFixed(2);
  }
  calculateTotals();
}

function handleItemClick(event) {
  let button = event.target.closest('[data-action="remove-row"]');
  if (!button) {
    return;
  }
  if (itemsBody.querySelectorAll('tr.cs-row').length <= 1) {
    toast.warning('At least one item line is required.');
    return;
  }
  button.closest('tr').remove();
  calculateTotals();
}

function handlePresetClick(event) {
  let button = event.target.closest('[data-discount]');
  if (!button) {
    return;
  }
  discountInput.value = button.dataset.discount;
  calculateTotals();
}

csForm.addEventListener('submit', handleSubmit);
addRowBtn.addEventListener('click', handleAddRow);
itemsBody.addEventListener('input', calculateTotals);
itemsBody.addEventListener('change', handleItemChange);
itemsBody.addEventListener('click', handleItemClick);
discountInput.addEventListener('input', calculateTotals);
presetsBox.addEventListener('click', handlePresetClick);

loadForm();
