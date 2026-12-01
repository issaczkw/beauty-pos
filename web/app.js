const byId = id => document.getElementById(id);
const catalog = byId('catalog');
const cartPanel = byId('cart');
const statusLine = byId('status');
const save = byId('save');
const method = byId('method');
const search = byId('search');
const date = byId('date');
const cart = new Map();
let products = [];
let busy = false;
let attempt;
let recordsRequest = 0;
const money = value => new Intl.NumberFormat('en-US').format(value) + ' MMK';
const clock = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Yangon', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

function element(tag, text = '', className = '') {
  const item = document.createElement(tag);
  item.textContent = text;
  if (className) item.className = className;
  return item;
}
function button(label, onClick) {
  const control = element('button', label);
  control.type = 'button';
  control.addEventListener('click', onClick);
  return control;
}
async function api(path, options) {
  const response = await fetch(path, options);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || 'Could not load the demo.');
  return body;
}
async function refreshCatalog() {
  const data = await api('/api/catalog');
  products = data.products;
  if (!method.options.length) {
    for (const value of data.methods) method.add(new Option(value, value));
    date.value = data.day;
  }
  render();
}
function update(sku, amount) {
  if (busy) return;
  if (amount > 0) cart.set(sku, amount);
  else cart.delete(sku);
  render();
}
function render() {
  const query = search.value.trim().toLowerCase().split(/\s+/);
  const visible = products.filter(item =>
    query.every(term => [item.sku, item.name, item.brand, item.shade].join(' ').toLowerCase().includes(term)));
  catalog.replaceChildren();
  for (const product of visible) {
    const row = element('div', '', 'item');
    const name = element('div');
    name.append(element('strong', product.name), element('small', product.brand + ' · ' + product.shade),
      element('small', product.stock + ' in demo stock'));
    const actions = element('div', '', 'actions');
    const add = button('Add', () => update(product.sku, (cart.get(product.sku) || 0) + 1));
    add.disabled = busy || (cart.get(product.sku) || 0) >= product.stock;
    add.setAttribute('aria-label', 'Add ' + product.name + ' ' + product.shade);
    actions.append(element('span', money(product.price)), add);
    row.append(name, actions);
    catalog.append(row);
  }
  if (!visible.length) catalog.append(element('p', 'No matching products.', 'empty'));

  cartPanel.replaceChildren();
  let quantity = 0;
  let total = 0;
  for (const product of products) {
    const amount = cart.get(product.sku);
    if (!amount) continue;
    quantity += amount;
    total += amount * product.price;
    const row = element('div', '', 'item');
    const title = element('div');
    title.append(element('strong', product.name), element('small', product.shade));
    const actions = element('div', '', 'actions');
    const remove = button('−', () => update(product.sku, amount - 1));
    remove.disabled = busy;
    remove.setAttribute('aria-label', 'Remove one ' + product.name);
    actions.append(element('span', '× ' + amount), remove);
    row.append(title, actions);
    cartPanel.append(row);
  }
  if (!quantity) cartPanel.append(element('p', 'Your cart is empty.', 'empty'));
  byId('count').textContent = quantity + (quantity === 1 ? ' item' : ' items');
  byId('subtotal').textContent = money(total);
  save.disabled = busy || quantity === 0;
  method.disabled = busy;
}
function showReceipt(text) {
  byId('receipt-body').textContent = text;
  byId('receipt').showModal();
}
function showError(error) {
  statusLine.textContent = error.message;
}
async function loadRecords() {
  const request = ++recordsRequest;
  if (!date.value) return;
  const data = await api('/api/records?date=' + encodeURIComponent(date.value));
  if (request !== recordsRequest) return;
  const history = byId('history');
  history.replaceChildren();
  for (const sale of data.sales) {
    const row = element('div', '', 'item');
    const name = element('div');
    name.append(element('strong', sale.method + ' · ' + sale.status),
      element('small', clock.format(new Date(sale.utc)) + ' · ' + sale.id.slice(0, 8)));
    const actions = element('div', '', 'actions');
    actions.append(element('span', money(sale.total)), button('Receipt', async () => {
      try {
        const result = await api('/api/receipt?id=' + encodeURIComponent(sale.id));
        showReceipt(result.receipt);
      } catch (error) { showError(error); }
    }));
    row.append(name, actions);
    history.append(row);
  }
  if (!data.sales.length) history.append(element('p', 'No demo sales on this date.', 'empty'));
  byId('record-summary').textContent = data.sales.length + ' sales · '
    + money(data.sales.reduce((sum, sale) => sum + sale.total, 0));
}
search.addEventListener('input', render);
date.addEventListener('change', () => loadRecords().catch(showError));
for (const tab of ['checkout', 'records']) {
  byId(tab + '-tab').addEventListener('click', () => {
    for (const page of ['checkout', 'records']) {
      byId(page).hidden = page !== tab;
      byId(page + '-tab').setAttribute('aria-pressed', String(page === tab));
    }
    if (tab === 'records') loadRecords().catch(showError);
    else refreshCatalog().catch(showError);
  });
}
byId('pay').addEventListener('submit', async event => {
  event.preventDefault();
  if (busy || !cart.size) return;
  const order = { cart: Object.fromEntries(cart), method: method.value };
  const signature = JSON.stringify(order);
  if (attempt?.signature !== signature) {
    const random = crypto.getRandomValues(new Uint8Array(16));
    attempt = { signature, id: Array.from(random, byte => byte.toString(16).padStart(2, '0')).join('') };
  }
  busy = true;
  render();
  try {
    const result = await api('/api/sale', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...order, id: attempt.id }),
    });
    cart.clear();
    attempt = undefined;
    statusLine.textContent = 'Demo sale saved · ' + money(result.total);
    showReceipt(result.receipt);
    await refreshCatalog();
  } catch (error) {
    showError(error);
  } finally {
    busy = false;
    render();
  }
});
refreshCatalog().catch(showError);
