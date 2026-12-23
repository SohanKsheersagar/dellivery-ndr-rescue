import { api, byId, element, showMessages, terminal, timestamp } from "./ui.js";

const names = {
  CUSTOMER_NOT_REACHABLE: "Customer unreachable", ADDRESS_ISSUE: "Address issue",
  FUTURE_DELIVERY_REQUESTED: "Future delivery requested", CUSTOMER_REFUSED: "Customer refused",
  COD_NOT_READY: "COD not ready", en: "English", hi: "Hindi", hinglish: "Hinglish", ta: "Tamil",
  active: "Active", ready: "TMS pending", takeover: "With ops", done: "Resolved",
  closed: "Closed", opted_out: "Opted out", reattempt: "Re-attempt",
  address_update: "Address updated", prepaid: "Prepaid", rto: "Return to origin",
  opt_out: "Opt-out", reply: "Manual reply",
};

export const label = (name) => names[name] ?? name;
export const status = (c) => c.blocked ? "opted_out" : (terminal(c.phase) || c.phase === "ready") ? c.phase : c.takeover ? "takeover" : "active";

export function showStatus(node, chat) {
  node.dataset.status = status(chat);
  node.textContent = label(node.dataset.status);
  return node;
}

let wired = false, copyTimer = 0;

function setTab(name) {
  const customer = name === "customer";
  byId("tab-ops")?.setAttribute("aria-selected", String(!customer));
  byId("tab-customer")?.setAttribute("aria-selected", String(customer));
  if (byId("ops-pane")) byId("ops-pane").hidden = customer;
  if (byId("customer-pane")) byId("customer-pane").hidden = !customer;
}

function wireControls() {
  if (wired) return;
  wired = true;
  byId("tab-ops")?.addEventListener("click", () => setTab("ops"));
  byId("tab-customer")?.addEventListener("click", () => setTab("customer"));
  byId("copy-link")?.addEventListener("click", async () => {
    const btn = byId("copy-link"), href = byId("customer-link")?.getAttribute("href");
    if (!btn || !href) return;
    const text = new URL(href, location.origin).href;
    try {
      if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(text);
      else { const b = Object.assign(element("textarea"), { value: text }); document.body.append(b); b.select(); try { document.execCommand("copy"); } finally { b.remove(); } }
      btn.textContent = "Copied";
      clearTimeout(copyTimer);
      copyTimer = setTimeout(() => { btn.textContent = "Copy link"; }, 1500);
    } catch {}
  });
}

function renderParcel(p = {}) {
  const card = byId("parcel-card");
  if (!card) return;
  p = p || {};
  const mode = p.payment_mode ? String(p.payment_mode).toUpperCase() : null;
  const amt = typeof p.cod_amount === "number" && (p.cod_amount > 0 || mode !== "PREPAID") ? `₹${p.cod_amount}` : null;
  const items = Array.isArray(p.items) && p.items.length ? p.items.join(", ") : null;
  const attempt = p.attempt_no != null ? `Attempt ${p.attempt_no}` : null;
  const next = p.next_attempt && (p.next_attempt.date || p.next_attempt.slot) ? [p.next_attempt.date, p.next_attempt.slot].filter(Boolean).join(" ") : null;
  const rows = [
    ["Product", items], ["Payment", [mode, amt].filter(Boolean).join(" · ")],
    ["Failure", [attempt, p.courier_remark].filter(Boolean).join(" · ")], ["City", p.city],
    ["Next attempt / status", [next, p.status].filter(Boolean).join(" · ")],
  ];
  card.replaceChildren(...rows.map(([term, val]) => {
    const wrap = element("div", null, "parcel-item");
    wrap.append(element("dt", term), element("dd", val || "Not provided"));
    return wrap;
  }));
}

function ensureReplyForm(chat) {
  let form = byId("ops-reply-form");
  if (!form) {
    form = Object.assign(element("form"), { id: "ops-reply-form" });
    const input = Object.assign(element("input"), { id: "ops-reply-text", type: "text", maxLength: 1000, placeholder: "Write reply…" });
    input.setAttribute("aria-label", "Manual reply");
    const submit = Object.assign(element("button", "Send reply", "primary"), { type: "submit" });
    form.append(input, submit);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const id = form.dataset.chatId, text = input.value.trim();
      if (!id || !text) return;
      byId("action-error").hidden = true;
      input.disabled = submit.disabled = true;
      try {
        await api("/api/conversations/" + encodeURIComponent(id) + "/takeover", { action: "reply", text });
        input.value = "";
        showDetail(await api("/api/conversations/" + encodeURIComponent(id)), false);
      } catch (error) {
        byId("action-error").textContent = error.status ? error.message : "Connection interrupted.";
        byId("action-error").hidden = false;
      } finally {
        input.disabled = submit.disabled = false;
      }
    });
    byId("approved")?.parentNode?.append(form);
  }
  form.dataset.chatId = chat.id;
  return form;
}

export function showDetail(chat, busy) {
  wireControls();
  byId("detail-empty").hidden = true;
  byId("selected").hidden = false;
  byId("detail-brand").textContent = chat.brand || "Shipment";
  byId("detail-awb").textContent = chat.awb;
  byId("detail-meta").textContent = [label(chat.reason), label(chat.language), label(chat.outcome)].filter(Boolean).join(" · ");
  byId("customer-link").href = "/chat#" + encodeURIComponent(chat.id);
  const frame = byId("customer-frame");
  if (frame && frame.dataset.chatId !== chat.id) {
    const target = "/chat#" + encodeURIComponent(chat.id);
    const hadPrevious = Boolean(frame.getAttribute("src"));
    frame.dataset.chatId = chat.id;
    if (hadPrevious) {
      frame.src = "about:blank";
      setTimeout(() => { if (frame.dataset.chatId === chat.id) frame.src = target; }, 0);
    } else {
      frame.src = target;
    }
    setTab("ops");
  }
  renderParcel(chat.parcel);
  showStatus(byId("detail-status"), chat);

  const closed = terminal(chat.phase) || chat.blocked;
  const pending = chat.phase === "ready";
  byId("owner").textContent = closed ? "Conversation ended" : chat.takeover ? "NDR desk in control" : "Assistant in control";
  byId("simulate").hidden = !chat.simulate || closed || pending || chat.takeover;
  byId("simulate").href = "/chat?call=1#" + encodeURIComponent(chat.id);
  const toggle = byId("toggle-owner");
  toggle.hidden = closed || chat.manual_only || (pending && chat.takeover);
  toggle.textContent = chat.takeover ? "Resume assistant" : "Take over";
  toggle.value = chat.takeover ? "resume" : "takeover";
  byId("approved").hidden = closed || pending || !chat.takeover;
  ensureReplyForm(chat).hidden = closed || pending || !chat.takeover;
  byId("retry").hidden = closed || chat.manual_only || !pending || !chat.takeover;
  const reset = byId("reset");
  if (reset) reset.hidden = !Boolean(chat.reset_available);
  for (const control of (byId("ops-pane") || byId("selected")).querySelectorAll("button, select, input")) control.disabled = busy;

  showMessages(byId("messages"), chat.messages);
  const timeline = byId("events");
  const snapshot = JSON.stringify(chat.timeline);
  if (timeline.dataset.snapshot === snapshot) return;
  timeline.dataset.snapshot = snapshot;
  timeline.replaceChildren(...chat.timeline.map((entry) => {
    const event = element("li", entry.event.split(" · ").map(label).join(" · "));
    event.append(element("time", timestamp(entry.at)));
    return event;
  }));
  timeline.scrollTop = timeline.scrollHeight;
  if (!chat.timeline.length) timeline.append(element("li", "No events yet."));
}
