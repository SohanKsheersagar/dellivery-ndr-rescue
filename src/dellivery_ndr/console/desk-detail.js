import { byId, element, showMessages, terminal, timestamp } from "./ui.js";

const names = {
  CUSTOMER_NOT_REACHABLE: "Customer unreachable",
  ADDRESS_ISSUE: "Address issue",
  FUTURE_DELIVERY_REQUESTED: "Future delivery requested",
  CUSTOMER_REFUSED: "Customer refused",
  COD_NOT_READY: "COD not ready",
  en: "English", hi: "Hindi", hinglish: "Hinglish", ta: "Tamil",
  active: "Active", ready: "TMS pending", takeover: "With ops",
  done: "Resolved", closed: "Closed", opted_out: "Opted out",
  reattempt: "Re-attempt", address_update: "Address updated", prepaid: "Prepaid",
  rto: "Return to origin", opt_out: "Opt-out",
};

export const label = (name) => names[name] ?? name;
export const status = (chat) => {
  if (chat.blocked) return "opted_out";
  if (terminal(chat.phase) || chat.phase === "ready") return chat.phase;
  return chat.takeover ? "takeover" : "active";
};

export function showStatus(node, chat) {
  node.dataset.status = status(chat);
  node.textContent = label(node.dataset.status);
  return node;
}

export function showDetail(chat, busy) {
  byId("detail-empty").hidden = true;
  byId("selected").hidden = false;
  byId("detail-brand").textContent = chat.brand || "Shipment";
  byId("detail-awb").textContent = chat.awb;
  byId("detail-meta").textContent = [label(chat.reason), label(chat.language), label(chat.outcome)].filter(Boolean).join(" · ");
  byId("customer-link").href = "/chat#" + encodeURIComponent(chat.id);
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
  byId("retry").hidden = closed || chat.manual_only || !pending || !chat.takeover;
  for (const control of byId("selected").querySelectorAll("button, select")) control.disabled = busy;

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
