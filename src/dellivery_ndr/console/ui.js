export const byId = (id) => document.getElementById(id);
export const terminal = (phase) => ["done", "closed", "opted_out"].includes(phase);

export function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

export async function api(url, body) {
  const options = { cache: "no-store" };
  if (body) {
    options.method = "POST";
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const response = await fetch(url, options);
  if (!response.ok) {
    const details = await response.json().catch(() => ({}));
    const error = new Error(typeof details.detail === "string" ? details.detail : "Request failed.");
    error.status = response.status;
    throw error;
  }
  return response.json();
}

const dateTime = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "numeric", minute: "2-digit",
});

export function timestamp(value) {
  const date = new Date(value);
  return value && Number.isFinite(date.getTime()) ? dateTime.format(date) + " IST" : "—";
}

const roles = { agent: "Dellivery assistant", customer: "Customer", ops: "NDR desk" };

export function showMessages(container, messages, customerView = false) {
  const snapshot = JSON.stringify(messages);
  if (container.dataset.snapshot === snapshot) return;
  container.dataset.snapshot = snapshot;
  const atBottom = container.scrollHeight - container.scrollTop - container.clientHeight < 35;
  container.replaceChildren(...messages.map((item) => {
    const bubble = element("div", null, item.role === "customer" ? "bubble customer" : "bubble");
    const author = customerView && item.role === "customer" ? "You" : roles[item.role] ?? "Dellivery";
    bubble.append(element("small", author + " · " + timestamp(item.at)), element("p", item.text));
    return bubble;
  }));
  if (!messages.length) container.append(element("p", "No messages yet.", "empty"));
  if (atBottom) container.scrollTop = container.scrollHeight;
}
