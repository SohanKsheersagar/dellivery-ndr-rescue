import { api, byId, element, timestamp } from "./ui.js";
import { label, showDetail, showStatus, status } from "./desk-detail.js";

const PAGE_SIZE = 15;
let chats = [];
let selected = null;
let detail = null;
let loading = false;
let loaded = false;
let authPaused = false;
let actionPending = false;
let detailVersion = 0;
let focusDetail = false;
let page = 0;

function parcelSubtitle(chat) {
  const p = chat.parcel || {};
  const mode = p.payment_mode ? String(p.payment_mode).toUpperCase() : "";
  const cod = typeof p.cod_amount === "number" ? p.cod_amount : null;
  const pay = cod != null && (cod > 0 || mode !== "PREPAID") ? `₹${cod}${mode ? " " + mode : ""}` : mode;
  return [chat.brand, p.items_summary, pay].filter(Boolean).join(" · ") || "—";
}

function renderQueue() {
  if (!loaded) return;
  const query = byId("search").value.trim().toLowerCase();
  const phase = byId("status").value;
  const language = byId("language").value;
  const matching = chats.filter((chat) =>
    (!phase || status(chat) === phase || (phase === "takeover" && chat.takeover && status(chat) === "ready")) &&
    (!language || chat.language === language) &&
    [chat.awb, chat.brand, chat.parcel?.items_summary].some((field) => String(field ?? "").toLowerCase().includes(query))
  );
  page = Math.min(page, Math.max(0, Math.ceil(matching.length / PAGE_SIZE) - 1));
  const first = page * PAGE_SIZE;
  const visible = matching.slice(first, first + PAGE_SIZE);
  const rows = byId("rows");
  const activeId = document.activeElement?.dataset.chat;
  const snapshot = JSON.stringify([visible, selected]);
  if (rows.dataset.snapshot !== snapshot) {
    rows.dataset.snapshot = snapshot;
    rows.replaceChildren(...visible.map((chat) => {
      const row = element("tr");
      row.dataset.chat = chat.id;
      row.classList.toggle("current", chat.id === selected);
      const shipment = element("button", chat.awb, "shipment");
      shipment.type = "button";
      shipment.dataset.chat = chat.id;
      shipment.setAttribute("aria-pressed", chat.id === selected);
      const shipmentCell = element("td");
      shipmentCell.append(shipment, element("small", parcelSubtitle(chat)));
      const reason = element("td", label(chat.reason));
      reason.append(element("small", label(chat.language)));
      const state = element("td");
      state.append(showStatus(element("span", null, "pill"), chat));
      const go = element("td", "Open ›", "row-go");
      go.setAttribute("aria-hidden", "true");
      row.append(shipmentCell, reason, state, element("td", timestamp(chat.updated_at)), go);
      return row;
    }));
    if (activeId) Array.from(rows.querySelectorAll("button")).find((node) => node.dataset.chat === activeId)?.focus();
  }
  byId("queue-count").textContent = matching.length === chats.length
    ? new Intl.NumberFormat("en-IN").format(chats.length) + " conversations"
    : matching.length + " of " + chats.length + " conversations";
  byId("queue-empty").hidden = Boolean(matching.length);
  byId("queue-empty").textContent = chats.length ? "No conversations match these filters." : "No conversations yet.";
  byId("pager").hidden = matching.length <= PAGE_SIZE;
  byId("page-range").textContent = `${first + 1}–${first + visible.length} of ${matching.length}`;
  byId("previous").disabled = page === 0;
  byId("next").disabled = first + PAGE_SIZE >= matching.length;
}

function renderMetrics(metrics) {
  byId("provider").textContent = metrics.provider;
  const usage = metrics.usage;
  const parts = usage ? [`${usage.attempts ?? 0}/${usage.limit ?? 0} calls`, `${usage.reported_tokens ?? 0} tokens`] : [];
  if (usage?.cache_hits) parts.push(`${usage.cache_hits} cached`);
  if (usage?.failed_attempts) parts.push(`${usage.failed_attempts} failed`);
  if (usage?.fallbacks) parts.push(`${usage.fallbacks} fallback`);
  byId("usage").textContent = parts.join(" · ");
  byId("contacted").textContent = metrics.contacted;
  byId("resolved").textContent = metrics.resolved;
  byId("rescued_pct").textContent = metrics.rescued_pct + "%";
  const noun = metrics.rescued === 1 ? "shipment" : "shipments";
  byId("rescued").textContent = `${metrics.rescued} ${noun} rescued`;
  const minutes = metrics.median_minutes;
  byId("median_minutes").textContent = minutes == null ? "—" : minutes < 1 ? "<1 min" : minutes + " min";
  const cost = metrics.cost_per_rescue;
  byId("cost_per_rescue").textContent = cost == null ? "—" : cost < 0.01 ? "<₹0.01" : "₹" + cost.toFixed(2);
  byId("cost-basis").textContent = metrics.inference_only ? "Bedrock estimate only" : "Estimated contact cost";
}

function connection(text, state) {
  const node = byId("connection");
  if (node.textContent !== text) node.textContent = text;
  node.className = "connection " + state;
}

async function loadDetail(id) {
  const version = ++detailVersion;
  const result = await api("/api/conversations/" + encodeURIComponent(id));
  if (selected !== id || actionPending || version !== detailVersion) return;
  detail = result;
  showDetail(detail, false);
  if (focusDetail) {
    focusDetail = false;
    byId("detail-awb").focus();
  }
}

async function refresh() {
  if (loading) return;
  loading = true;
  byId("refresh").disabled = true;
  try {
    chats = (await api("/api/conversations")).sort((a, b) => b.updated_at.localeCompare(a.updated_at));
    loaded = true;
    if (!selected && chats.length) selected = chats[0].id;
    renderQueue();
    renderMetrics(await api("/api/metrics"));
    if (selected && !actionPending) await loadDetail(selected);
    connection("Live", "live");
  } catch (error) {
    authPaused = error.status === 401;
    connection(error.status === 401 ? "Sign-in required" : "Connection interrupted", "offline");
    if (!loaded) byId("queue-count").textContent = "Unable to load conversations.";
  } finally {
    loading = false;
    byId("refresh").disabled = false;
  }
}

async function runAction(path, body, onSuccess) {
  if (!selected || !detail || actionPending) return;
  const id = selected;
  actionPending = true;
  detailVersion++;
  byId("action-error").hidden = true;
  showDetail(detail, true);
  try {
    await api("/api/conversations/" + encodeURIComponent(id) + path, body);
    onSuccess?.();
  } catch (error) {
    byId("action-error").textContent = error.status ? error.message : "Connection interrupted. Check the conversation before trying again.";
    byId("action-error").hidden = false;
  } finally {
    actionPending = false;
    try {
      await loadDetail(id);
    } catch {
      if (selected === id && detail) showDetail(detail, false);
    }
    await refresh();
  }
}

byId("rows").addEventListener("click", async (event) => {
  const id = event.target.closest("tr[data-chat], button[data-chat]")?.dataset.chat;
  if (!id || id === selected || actionPending) return;
  selected = id;
  detail = null;
  focusDetail = true;
  byId("selected").hidden = true;
  byId("detail-empty").hidden = false;
  byId("detail-empty").querySelector("h2").textContent = "Opening conversation…";
  byId("detail-empty").querySelector("p").hidden = true;
  byId("action-error").hidden = true;
  renderQueue();
  try {
    await loadDetail(id);
  } catch {
    if (selected === id) byId("detail-empty").querySelector("h2").textContent = "Unable to open conversation";
  }
});
byId("refresh").addEventListener("click", () => {
  authPaused = false;
  refresh();
});
byId("toggle-owner").addEventListener("click", (event) => runAction("/takeover", { action: event.target.value }));
byId("retry").addEventListener("click", () => runAction("/takeover", { action: "retry" }));
byId("reset")?.addEventListener("click", () => runAction("/reset", {}, () => {
  const frame = byId("customer-frame");
  if (frame) frame.dataset.chatId = "";
}));
byId("approved").addEventListener("submit", (event) => {
  event.preventDefault();
  runAction("/takeover", { action: byId("reply").value });
});
for (const field of ["search", "status", "language"]) {
  byId(field).addEventListener("input", () => {
    page = 0;
    renderQueue();
  });
}
byId("previous").addEventListener("click", () => { page--; renderQueue(); });
byId("next").addEventListener("click", () => { page++; renderQueue(); });
refresh();
setInterval(() => { if (!document.hidden && !authPaused) refresh(); }, 4000);
