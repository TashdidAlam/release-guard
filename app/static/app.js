const $ = (selector, root = document) => root.querySelector(selector);

const STATUSES = ["new", "packed", "shipped", "cancelled"];
const ACTIONS = {
  new: [["packed", "Mark as packed"], ["cancelled", "Cancel order"]],
  packed: [["shipped", "Mark as shipped"], ["cancelled", "Cancel order"]],
  shipped: [],
  cancelled: [],
};
const LOW_STOCK = 5;

const state = { orders: [], products: [], status: "all", search: "" };

const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const money = (cents) => usd.format(cents / 100);
const dateTime = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });
const weekday = new Intl.DateTimeFormat("en-GB", { weekday: "short", timeZone: "UTC" });
const when = (iso) => dateTime.format(new Date(iso));
const number = (order) => order.id.slice(0, 8).toUpperCase();
const capitalize = (text) => text[0].toUpperCase() + text.slice(1);

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function api(path, body) {
  const options = body && {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (response.ok) return data;
  if (typeof data.detail === "string") throw new Error(data.detail);
  throw new Error(response.status === 422 ? "Please check the values" : `Request failed (${response.status})`);
}

let toastTimer;
function toast(text) {
  const node = $("#toast");
  node.textContent = text;
  node.classList.add("visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.remove("visible"), 3500);
}

const badge = (status) => el("span", { className: `badge ${status}` }, capitalize(status));

// Today

async function loadToday() {
  const summary = await api("/summary");
  const today = summary.days.at(-1);
  const figures = [
    ["Orders today", today.orders],
    ["Revenue today", money(today.revenue_cents)],
    ["To pack", summary.to_pack],
    ["To ship", summary.to_ship],
  ];
  $("#figures").replaceChildren(
    ...figures.map(([name, value]) => el("div", {}, el("dt", {}, name), el("dd", {}, String(value)))),
  );

  const highest = Math.max(...summary.days.map((day) => day.revenue_cents), 1);
  $("#chart").replaceChildren(
    ...summary.days.map((day) => {
      const bar = el("span", { className: "bar" });
      bar.style.height = `${(day.revenue_cents / highest) * 100}%`;
      return el(
        "li",
        { title: `${day.date}: ${day.orders} orders, ${money(day.revenue_cents)}` },
        el("span", { className: "value" }, day.revenue_cents ? usd.format(Math.round(day.revenue_cents / 100)).replace(".00", "") : ""),
        el("span", { className: "track" }, bar),
        el("span", {}, day === today ? "Today" : weekday.format(new Date(day.date))),
      );
    }),
  );

  const low = summary.low_stock.map((product) =>
    el("li", {}, el("span", {}, product.name), el("strong", {}, `${product.stock} left`), restockButton(product)),
  );
  $("#low-stock").replaceChildren(...(low.length ? low : [el("li", { className: "empty" }, "Nothing is running low.")]));
}

// Orders

async function loadOrders() {
  state.orders = await api("/orders");
  showOrders();
}

function showOrders() {
  const search = state.search.trim().toLowerCase();
  const found = state.orders.filter(
    (order) => !search || order.customer.toLowerCase().includes(search) || order.id.startsWith(search),
  );
  $("#status-filter").replaceChildren(
    ...["all", ...STATUSES].map((status) => {
      const count = status === "all" ? found.length : found.filter((order) => order.status === status).length;
      const button = el("button", { type: "button" }, `${capitalize(status)} `, el("span", {}, String(count)));
      button.setAttribute("aria-pressed", String(state.status === status));
      button.addEventListener("click", () => {
        state.status = status;
        showOrders();
      });
      return button;
    }),
  );

  const visible = found.filter((order) => state.status === "all" || order.status === state.status);
  $("#order-rows").replaceChildren(
    ...visible.map((order) => {
      const open = el("button", { type: "button", className: "link" }, number(order));
      open.addEventListener("click", () => showDetail(order));
      const items = order.lines.reduce((sum, line) => sum + line.quantity, 0);
      return el(
        "tr",
        {},
        el("td", {}, open),
        el("td", { className: "name" }, order.customer),
        el("td", { className: "wide" }, String(items)),
        el("td", { className: "wide" }, when(order.created_at)),
        el("td", {}, badge(order.status)),
        el("td", { className: "number" }, money(order.total_cents)),
      );
    }),
  );
  const empty = $("#orders-empty");
  empty.hidden = visible.length > 0;
  empty.textContent = state.orders.length ? "No orders match." : "No orders yet. Place the first one with New order.";
  $("#orders table").hidden = visible.length === 0;
}

function showDetail(order) {
  const error = el("p", { className: "error" });
  error.setAttribute("role", "alert");
  const actions = ACTIONS[order.status].map(([status, label]) => {
    const button = el("button", { type: "button", className: status === "cancelled" ? "danger" : "primary" }, label);
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const changed = await api(`/orders/${order.id}/status`, { status });
        showDetail(changed);
        toast(`Order ${number(order)} is ${status}`);
        await refresh();
      } catch (problem) {
        error.textContent = problem.message;
        button.disabled = false;
      }
    });
    return button;
  });
  const close = el("button", { type: "button" }, "Close");
  close.addEventListener("click", () => $("#detail-dialog").close());

  $("#detail").replaceChildren(
    el("h2", { id: "detail-title" }, `Order ${number(order)} `, badge(order.status)),
    el("p", { className: "name" }, order.customer),
    el(
      "table",
      {},
      el(
        "tbody",
        {},
        ...order.lines.map((line) =>
          el(
            "tr",
            {},
            el("td", {}, `${line.quantity} × ${line.name}`),
            el("td", { className: "number" }, money(line.quantity * line.price_cents)),
          ),
        ),
      ),
      el("tfoot", {}, el("tr", {}, el("th", {}, "Total"), el("td", { className: "number" }, money(order.total_cents)))),
    ),
    el(
      "ol",
      { className: "history" },
      ...order.history.map((event) =>
        el("li", { className: event.status }, el("strong", {}, capitalize(event.status)), ` ${when(event.at)}`),
      ),
    ),
    error,
    el("footer", {}, close, ...actions.reverse()),
  );
  if (!$("#detail-dialog").open) $("#detail-dialog").showModal();
}

// New order

const productOf = (row) => state.products.find((product) => product.id === $("select", row).value);

function addLine() {
  const rows = $("#lines").children;
  const used = [...rows].map((row) => $("select", row).value);
  const next = state.products.find((product) => product.stock > 0 && !used.includes(product.id));
  if (!next || rows.length === 10) return;

  const select = el(
    "select",
    { required: true },
    ...state.products.map((product) =>
      el(
        "option",
        { value: product.id, disabled: product.stock === 0, selected: product === next },
        `${product.name}, ${money(product.price_cents)}${product.stock ? "" : " (out of stock)"}`,
      ),
    ),
  );
  select.setAttribute("aria-label", "Product");
  const quantity = el("input", { type: "number", min: 1, value: 1, required: true });
  quantity.setAttribute("aria-label", "Quantity");
  const remove = el("button", { type: "button" }, "Remove");
  const row = el("div", { className: "line" }, select, quantity, remove);
  remove.addEventListener("click", () => {
    row.remove();
    updateTotal();
  });
  $("#lines").append(row);
  updateTotal();
}

function updateTotal() {
  const rows = [...$("#lines").children];
  let total = 0;
  for (const row of rows) {
    const product = productOf(row);
    const quantity = $("input", row);
    quantity.max = Math.min(product.stock, 1000);
    total += product.price_cents * quantity.value;
    $("button", row).disabled = rows.length === 1;
  }
  $("#order-total").textContent = `Total ${money(total)}`;
}

async function openOrderDialog() {
  state.products = await api("/products");
  if (!state.products.some((product) => product.stock > 0)) {
    location.hash = "products";
    toast("Add products with stock first");
    return;
  }
  $("#order-form").reset();
  $("#order-form .error").textContent = "";
  $("#lines").replaceChildren();
  addLine();
  $("#order-dialog").showModal();
}

function onSubmit(form, send) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = $("button.primary", form);
    const error = $(".error", form);
    button.disabled = true;
    error.textContent = "";
    try {
      toast(await send(new FormData(form)));
      form.closest("dialog").close();
      await refresh();
    } catch (problem) {
      error.textContent = problem.message;
    } finally {
      button.disabled = false;
    }
  });
}

onSubmit($("#order-form"), async (data) => {
  const lines = [...$("#lines").children].map((row) => ({
    product_id: $("select", row).value,
    quantity: Number($("input", row).value),
  }));
  if (new Set(lines.map((line) => line.product_id)).size < lines.length) {
    throw new Error("The same product is listed twice");
  }
  const order = await api("/orders", { customer: data.get("customer"), lines });
  return `Order ${number(order)} placed`;
});

// Products

function restockButton(product) {
  const button = el("button", { type: "button" }, "Add 10");
  button.setAttribute("aria-label", `Add 10 to the stock of ${product.name}`);
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      const changed = await api(`/products/${product.id}/restock`, { quantity: 10 });
      toast(`${changed.name}: ${changed.stock} in stock`);
      await refresh();
    } catch (problem) {
      toast(problem.message);
      button.disabled = false;
    }
  });
  return button;
}

async function loadProducts() {
  state.products = await api("/products");
  $("#product-rows").replaceChildren(
    ...state.products.map((product) =>
      el(
        "tr",
        {},
        el("td", { className: "name" }, product.name),
        el("td", { className: "wide sku" }, product.id),
        el("td", { className: "number" }, money(product.price_cents)),
        el("td", { className: product.stock <= LOW_STOCK ? "number low" : "number" }, String(product.stock)),
        el("td", { className: "number" }, restockButton(product)),
      ),
    ),
  );
  $("#products-empty").hidden = state.products.length > 0;
  $("#products table").hidden = state.products.length === 0;
}

onSubmit($("#product-form"), async (data) => {
  const product = await api("/products", {
    id: data.get("id").trim().toUpperCase(),
    name: data.get("name"),
    price_cents: Math.round(Number(data.get("price")) * 100),
    stock: Number(data.get("stock")),
  });
  return `${product.name} added`;
});

// Page

const VIEWS = { today: loadToday, orders: loadOrders, products: loadProducts };
const currentView = () => (location.hash.slice(1) in VIEWS ? location.hash.slice(1) : "today");

async function refresh() {
  const view = currentView();
  for (const name of Object.keys(VIEWS)) $(`#${name}`).hidden = name !== view;
  for (const link of document.querySelectorAll("nav a")) {
    if (link.hash === `#${view}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  try {
    await VIEWS[view]();
  } catch (problem) {
    toast(problem.message);
  }
}

const COMMANDS = {
  "new-order": openOrderDialog,
  "new-product": () => {
    $("#product-form").reset();
    $("#product-form .error").textContent = "";
    $("#product-dialog").showModal();
  },
  "add-line": addLine,
  close: (button) => button.closest("dialog").close(),
  samples: async () => {
    await api("/products/samples", {});
    await refresh();
  },
};

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (button) Promise.resolve(COMMANDS[button.dataset.action](button)).catch((problem) => toast(problem.message));
});
$("#lines").addEventListener("input", updateTotal);
$("#order-search").addEventListener("input", (event) => {
  state.search = event.target.value;
  showOrders();
});
addEventListener("hashchange", () => {
  scrollTo(0, 0);
  refresh();
});

refresh();
api("/version").then(({ commit, environment }) => {
  $("#version").textContent = `${environment} · ${commit.slice(0, 7)}`;
});
