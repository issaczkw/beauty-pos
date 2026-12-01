const $ = id => document.getElementById(id);
const money = amount => Number(amount).toLocaleString('en-US') + ' MMK';
const dateLabel = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Yangon', dateStyle: 'short', timeStyle: 'short',
});
const cart = new Map();
let products = [];
let page = 'checkout';
let methodList = [];
let saving = false;
let attempt;
let request = 0;

function el(tag, text = '', css = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (css) node.className = css;
  return node;
}
function control(text, action) {
  const button = el('button', text);
  button.type = 'button';
  button.addEventListener('click', () => void Promise.resolve().then(action).catch(fail));
  return button;
}
function fail(error) { $('status').textContent = error.message; }
async function api(path, data) {
  const response = await fetch(path, data === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw Error(result.error || 'Could not load the sample.');
  return result;
}
function info(title, ...details) {
  const node = el('div');
  node.append(el('strong', title));
  for (const line of details.filter(Boolean)) node.append(el('small', line));
  return node;
}
function row(title, details, ...actions) {
  const node = el('div', '', 'item');
  const tools = el('div', '', 'actions');
  tools.append(...actions);
  node.append(info(title, ...details), tools);
  return node;
}
function list(id, rows, empty) {
  $(id).replaceChildren(...(rows.length ? rows : [el('p', empty, 'empty')]));
}
function setRole(role) {
  $('role').value = role;
  for (const item of document.querySelectorAll('[data-owner]')) item.hidden = role !== 'owner';
}
function productLine(product) {
  return [product.brand, product.variant].filter(Boolean).join(' · ');
}
function renderCart() {
  const items = products.filter(product => cart.get(product.sku));
  const count = items.reduce((sum, product) => sum + cart.get(product.sku), 0);
  const subtotal = items.reduce((sum, product) => sum + product.price * cart.get(product.sku), 0);
  const due = subtotal - Number($('discount').value || 0);
  const cash = $('cash').value;
  const cashMode = $('method').value === 'Cash';
  $('cash-label').hidden = !cashMode;
  $('ref-label').hidden = cashMode;
  $('count').textContent = count + ' items';
  $('subtotal').textContent = money(due);
  $('change').textContent = cashMode && cash ? 'Change · ' + money(Math.max(0, Number(cash) - due))
    : cashMode ? '' : 'This QR payment will be recorded as pending.';
  $('save').disabled = !count || saving || due < 0;
  list('cart', items.map(product => row(product.name, [product.variant],
    el('span', '× ' + cart.get(product.sku)),
    control('Remove one', () => updateCart(product.sku, -1)))), 'Your cart is empty.');
}
function updateCart(sku, change) {
  if (saving) return;
  const stock = products.find(product => product.sku === sku)?.stock || 0;
  const units = Math.max(0, Math.min(stock, (cart.get(sku) || 0) + change));
  if (units) cart.set(sku, units);
  else cart.delete(sku);
  renderCart();
  renderProducts();
}
function matchesProduct(product, query) {
  const text = [product.name, product.brand, product.category, product.variant,
    product.sku, product.barcode].join(' ').toLowerCase();
  return query.trim().toLowerCase().split(/\s+/).every(term => text.includes(term));
}
function renderProducts() {
  const visible = products.filter(p => matchesProduct(p, $('search').value));
  list('catalog', visible.map(product => {
    const add = control('Add', () => updateCart(product.sku, 1));
    add.disabled = (cart.get(product.sku) || 0) >= product.stock;
    add.setAttribute('aria-label', 'Add ' + product.name + ' ' + product.variant);
    return row(product.name, [productLine(product), product.stock + ' in stock'], el('span', money(product.price)), add);
  }), 'No matching products.');
}
async function loadProducts() {
  products = (await api('/api/catalog')).products;
  for (const [sku, qty] of cart) {
    const item = products.find(p => p.sku === sku && p.stock);
    if (item) cart.set(sku, Math.min(qty, item.stock));
    else cart.delete(sku);
  }
}
async function showReceipt(saleId) {
  const result = await api('/api/receipt?id=' + encodeURIComponent(saleId));
  $('receipt-body').textContent = result.receipt;
  $('receipt').showModal();
}
function saleRows(sales) {
  return sales.map(sale => {
    const buttons = [el('span', money(sale.total)), control('Receipt', () => showReceipt(sale.id))];
    if (sale.status === 'Pending') buttons.push(control('Confirm QR', async () => {
      if (window.confirm('Mark this sample QR sale as verified?')) {
        await api('/api/verify', { id: sale.id });
        await openPage(page);
      }
    }));
    return row(sale.method + ' · ' + sale.status,
      [dateLabel.format(new Date(sale.utc)), sale.customer, sale.reference], ...buttons);
  });
}
function openEditor(title, fields, payload, endpoint, label) {
  $('edit-title').textContent = title;
  $('edit-error').textContent = '';
  $('edit-save').textContent = label;
  const inputs = fields.map(([key, caption, type, value, readonly]) => {
    const field = el('label', caption);
    const input = el('input');
    input.type = type;
    input.name = key;
    input.value = value ?? '';
    input.readOnly = Boolean(readonly);
    if (type === 'number') input.step = '1';
    field.append(input);
    return field;
  });
  $('edit-fields').replaceChildren(...inputs);
  $('edit-form').onsubmit = async event => {
    event.preventDefault();
    $('edit-save').disabled = true;
    const values = Object.fromEntries(new FormData(event.currentTarget));
    if (endpoint === '/api/stock') values.delta = Number(values.delta);
    try {
      await api(endpoint, { ...values, ...payload });
      $('edit').close();
      await openPage(page);
    } catch (error) { $('edit-error').textContent = error.message; }
    finally { $('edit-save').disabled = false; }
  };
  $('edit').showModal();
}
function productEditor(product) {
  const fields = [
    ['sku','SKU'], ['name','Name'], ['brand','Brand'], ['category','Category'],
    ['variant','Shade or size'], ['barcode','Barcode'], ['price','Retail price','number'],
    ['cost','Unit cost','number'], ['reorder','Reorder threshold','number'], ['expiry','Earliest expiry','date'],
  ];
  openEditor(product ? 'Edit product' : 'New product',
    fields.map(([key, label, type]) => [key, label, type || 'text', product?.[key], product && key === 'sku']),
    { editing: Boolean(product) }, '/api/product', 'Save product');
}
function renderInventory() {
  const filter = $('stock-filter').value;
  const rows = products.filter(p => matchesProduct(p, $('catalog-search').value)
    && (filter === 'All products' || (filter === 'Low stock' ? p.stock <= p.reorder : p.alert)));
  list('inventory', rows.map(p => row(p.name,
    [productLine(p), p.sku + ' · ' + p.stock + ' in stock · Cost ' + money(p.cost), p.alert && p.alert + ' · ' + p.expiry],
    control('Edit', () => productEditor(p)),
    control('Adjust stock', () => openEditor(p.name, [['delta','Units to add or subtract','number'],['reason','Reason','text']],
      { sku: p.sku }, '/api/stock', 'Save adjustment')))), 'No products match this view.');
}
async function openPage(target) {
  const current = ++request;
  page = target;
  for (const button of document.querySelectorAll('[data-page]')) {
    const key = button.dataset.page;
    button.setAttribute('aria-pressed', String(key === page));
    $(key).hidden = key !== page;
  }
  if (target === 'checkout') {
    await loadProducts();
    if (current !== request) return;
    renderProducts(); renderCart();
    const result = await api('/api/recent');
    if (current === request) list('recent', saleRows(result.sales), 'No sales yet.');
  } else if (target === 'catalog-page') {
    const [, result] = await Promise.all([loadProducts(), api('/api/inventory')]);
    if (current !== request) return;
    renderInventory();
    list('adjustments', result.history.map(change =>
      row(change.sku, [change.reason], el('span', (change.delta > 0 ? '+' : '') + change.delta))), 'No adjustments yet.');
  } else if (target === 'records') {
    if (!$('date').value) return;
    const result = await api('/api/records?date=' + encodeURIComponent($('date').value));
    if (current !== request) return;
    $('record-summary').textContent = result.sales.length + ' sales · '
      + money(result.sales.reduce((sum, sale) => sum + sale.total, 0)) + ' total';
    list('history', saleRows(result.sales), 'No sales on this date.');
  } else if (target === 'reports') {
    const result = await api('/api/reports');
    if (current !== request) return;
    $('totals').replaceChildren(...['Cash today', 'Verified QR today', 'Outstanding QR'].map((title, i) => {
      const tile = el('div', title, 'tile');
      tile.append(el('strong', money(result.totals[i])));
      return tile;
    }));
    list('best', result.best.map(item => row(item.name, [item.units + ' units ordered'], el('span', money(item.value)))), 'No sales yet.');
  } else if (target === 'admin') {
    await loadProducts();
    if (current !== request) return;
    $('delete-sku').replaceChildren(new Option('Select a product', ''), ...products.map(p => new Option(p.name + ' · ' + p.variant, p.sku)));
  }
}
async function doReset(action, sku) {
  let confirmation;
  if (action === 'factory') {
    confirmation = window.prompt('Type RESET to empty your sample store.');
    if (confirmation !== 'RESET') return;
  } else if (!window.confirm('Apply this change to your sample store?')) return;
  await api('/api/reset', { action, sku, confirmation });
  $('status').textContent = 'Sample store updated.';
  await openPage('admin');
}

$('role').addEventListener('change', async () => {
  $('role').disabled = true;
  try {
    const result = await api('/api/role', { role: $('role').value });
    setRole(result.role);
    await openPage('checkout');
  } catch (error) { fail(error); }
  finally { $('role').disabled = false; }
});
for (const button of document.querySelectorAll('[data-page]'))
  button.addEventListener('click', () => openPage(button.dataset.page).catch(fail));
$('close-edit').addEventListener('click', () => $('edit').close());
$('new-product').addEventListener('click', () => productEditor());
$('search').addEventListener('input', renderProducts);
$('stock-filter').addEventListener('change', renderInventory);
$('catalog-search').addEventListener('input', renderInventory);
$('date').addEventListener('change', () => openPage('records').catch(fail));
for (const [id, direction] of [['previous-day', -1], ['next-day', 1]]) {
  $(id).addEventListener('click', () => {
    if (!$('date').value) return;
    const day = new Date($('date').value + 'T00:00:00Z');
    day.setUTCDate(day.getUTCDate() + direction);
    $('date').value = day.toISOString().slice(0, 10);
    openPage('records').catch(fail);
  });
}
for (const id of ['method','discount','cash']) $(id).addEventListener('input', renderCart);
for (const [id, action] of [['delete-all', 'stock'], ['zero', 'zero'], ['clear-sales', 'sales'], ['factory', 'factory']])
  $(id).addEventListener('click', () => doReset(action).catch(fail));
$('delete-one').addEventListener('click', () => {
  const sku = $('delete-sku').value;
  if (sku) doReset('stock', sku).catch(fail);
  else $('status').textContent = 'Choose a stock item first.';
});
$('pay').addEventListener('submit', async event => {
  event.preventDefault();
  if (saving || !cart.size) return;
  const method = $('method').value;
  const order = { cart: Object.fromEntries(cart), method, discount: Number($('discount').value || 0),
    tendered: method === 'Cash' && $('cash').value ? Number($('cash').value) : null,
    customer: $('customer').value.trim(), reference: method === 'Cash' ? '' : $('reference').value.trim() };
  const signature = JSON.stringify(order);
  if (attempt?.signature !== signature) attempt = { signature, id: crypto.randomUUID().replaceAll('-', '') };
  saving = true; renderCart();
  try {
    const result = await api('/api/sale', { ...order, id: attempt.id });
    cart.clear(); attempt = undefined; $('pay').reset();
    $('status').textContent = 'Sale saved · ' + money(result.total);
    $('receipt-body').textContent = result.receipt;
    $('receipt').showModal();
    await openPage('checkout');
  } catch (error) { fail(error); }
  finally { saving = false; renderCart(); }
});
api('/api/session').then(result => {
  setRole(result.role);
  $('role').disabled = false;
  $('date').value = result.day;
  methodList = result.methods;
  for (const value of methodList) $('method').add(new Option(value, value));
  return openPage('checkout');
}).catch(fail);
