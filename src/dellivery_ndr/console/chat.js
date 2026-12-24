import { addressCard } from "./address-card.js";
import { simulation } from "./call.js";
import { api, byId, showMessages, terminal } from "./ui.js";
import { voiceReminder } from "./voice.js";

const id = location.hash.slice(1);
const url = /^[A-Za-z0-9_-]{32}$/.test(id) ? "/api/chat/" + id : null;
const input = byId("text");
const notice = byId("notice");
const history = byId("history");
const voice = voiceReminder(input);
const call = url && new URLSearchParams(location.search).get("call") === "1"
  ? simulation(url, input, send) : null;
let chat = null;
let busy = false;
let refreshing = false;
let refreshSeq = 0;
let missing = !url;
let version = 0;
const card = url ? addressCard(url, {
  onBefore: () => { busy = true; version++; paint(); },
  onAfter: (result) => {
    if (chat && result) {
      chat.needs_address = Boolean(result.needs_address);
      chat.phase = result.phase;
    }
    version++;
    busy = false;
    paint();
  },
  onRefresh: refresh,
}) : null;

function paint() {
  const blocked = chat?.blocked || chat?.phase === "opted_out";
  const closed = chat && terminal(chat.phase);
  byId("composer").hidden = !chat || missing || blocked || closed;
  byId("stop").hidden = !closed || blocked;
  byId("hint").hidden = !chat || blocked || missing;
  input.disabled = busy;
  byId("send").disabled = busy;
  byId("stop").disabled = busy;
  card?.sync(missing ? null : chat, busy);
  if (!chat) return;
  if (chat.takeover || terminal(chat.phase) || chat.blocked) call?.end();
  const atBottom = history.scrollHeight - history.scrollTop - history.clientHeight < 40;
  showMessages(byId("transcript"), chat.messages, true);
  if (atBottom) history.scrollTop = history.scrollHeight;
  notice.hidden = !blocked && !closed;
  if (blocked) notice.textContent = "You’ve opted out of delivery chat messages.";
  else if (closed) notice.textContent = "This conversation has ended.";
}

async function refresh(force = false) {
  if ((refreshing && !force) || missing) return;
  refreshing = true;
  const seq = ++refreshSeq;
  const startVersion = version;
  try {
    const result = await api(url);
    if (version !== startVersion) return;
    chat = result;
    paint();
    const unavailable = document.hidden || chat.blocked || chat.takeover || terminal(chat.phase);
    if (call) (unavailable || !chat.call_available ? call.end : () => call.sync(chat))();
    else voice.sync(unavailable ? null : chat.voice_reminder);
  } catch (error) {
    if (version !== startVersion) return;
    voice.sync(null);
    call?.end();
    notice.hidden = false;
    if (error.status === 404) {
      missing = true;
      paint();
      notice.hidden = false;
      notice.textContent = "This conversation link is unavailable.";
    } else {
      notice.textContent = "Connection interrupted. Reconnecting…";
    }
  } finally {
    if (seq === refreshSeq) refreshing = false;
  }
}

async function send(text, fromVoice = false) {
  if (!text || !chat || busy || missing) return false;
  busy = true;
  call?.sending();
  version++;
  voice.sync(null);
  paint();
  byId("send-error").hidden = true;
  let ok = false;
  try {
    await api(url + "/messages", { text });
    ok = true;
    if (!fromVoice) input.value = "";
  } catch (error) {
    byId("send-error").textContent = error.status ? error.message : "Connection interrupted. Check your chat before sending again.";
    byId("send-error").hidden = false;
  } finally {
    version++;
    busy = false;
    paint();
    await refresh(true);
    if (!fromVoice && !byId("composer").hidden) input.focus({ preventScroll: true });
  }
  return ok;
}

byId("composer").addEventListener("submit", (event) => {
  event.preventDefault();
  send(input.value.trim());
});
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    send(input.value.trim());
  }
});
byId("stop").addEventListener("click", () => send("STOP"));
if (url) {
  refresh();
  setInterval(() => { if (!document.hidden && !busy) refresh(); }, 3000);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) voice.sync(null);
    else if (!busy) refresh();
  });
  window.addEventListener("pagehide", () => voice.sync(null));
} else {
  notice.textContent = "Open the conversation link from Dellivery to use this chat.";
}
