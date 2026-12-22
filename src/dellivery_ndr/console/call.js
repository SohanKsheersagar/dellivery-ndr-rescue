import { byId } from "./ui.js";
import { ring } from "./voice.js";
import { record } from "./microphone.js";

export function simulation(url, input) {
  const panel = byId("simulation");
  const status = byId("call-status");
  const answer = byId("answer-call");
  const talk = byId("talk");
  const replay = byId("replay");
  let state = "waiting";
  let latest;
  let cleanup;
  let generation = 0;

  function stop() {
    generation++;
    cleanup?.();
    cleanup = null;
  }

  function end() {
    stop();
    state = "ended";
    panel.hidden = true;
  }

  function show(next, message) {
    state = next;
    status.textContent = message;
    answer.hidden = next !== "ringing";
    byId("end-call").textContent = next === "ringing" ? "Decline" : "Hang up";
    talk.hidden = next === "ringing";
    talk.disabled = !["ready", "listening", "speaking"].includes(next) || input.disabled;
    talk.textContent = next === "listening" ? "Finish speaking" : "Speak";
    replay.hidden = next !== "ready" || !latest;
  }

  function play() {
    stop();
    if (!latest) return show("ready", "Your turn");
    const version = generation;
    const audio = new Audio(url + "/speak?at=" + encodeURIComponent(latest.at));
    cleanup = () => { audio.pause(); audio.removeAttribute("src"); audio.load(); };
    show("loading", "Preparing the assistant’s voice…");
    audio.onplaying = () => version === generation && show("speaking", "Assistant speaking");
    audio.onended = () => version === generation && show("ready", "Your turn");
    audio.onerror = () => version === generation && show("ready", "Audio unavailable. Read the chat below.");
    audio.play().catch(() => {
      if (version === generation) show("ready", "Tap Replay to hear the assistant.");
    });
  }

  async function finish() {
    if (state !== "listening") return;
    const pcm = cleanup();
    const controller = new AbortController();
    cleanup = () => controller.abort();
    const version = generation;
    show("loading", "Transcribing…");
    try {
      const res = await fetch(url + "/listen", {
        method: "POST", body: pcm, headers: { "Content-Type": "audio/pcm" }, signal: controller.signal,
      });
      const data = await res.json();
      if (version !== generation) return;
      if (res.status === 409) return end();
      if (!res.ok) return show("ready", data.detail || "Please try again.");
      input.value = data.text;
      input.focus();
      show("ready", "Review your words below, then tap Send.");
    } catch {
      if (version === generation) show("ready", "Couldn’t transcribe. Try again or type.");
    }
  }

  talk.onclick = async () => {
    if (state === "listening") return finish();
    if (input.value.trim()) return show("ready", "Send or clear your draft first.");
    stop();
    const version = generation;
    show("loading", "Waiting for microphone access…");
    try {
      const close = await record(finish);
      if (version !== generation) return void close();
      cleanup = close;
      show("listening", "Listening · up to 15 seconds");
    } catch {
      if (version === generation) show("ready", "Allow microphone access or type below.");
    }
  };
  answer.onclick = replay.onclick = play;
  byId("end-call").onclick = end;
  window.addEventListener("pagehide", end);
  document.addEventListener("visibilitychange", () => { if (document.hidden) end(); });

  function sync(chat) {
    if (state === "ended") return;
    if (!chat?.call_available || document.hidden) return end();
    const last = chat.messages.at(-1);
    const previous = latest?.at;
    latest = last?.role === "agent" ? last : null;
    if (state === "waiting") {
      panel.hidden = false;
      show("ringing", "Incoming simulated call");
      cleanup = ring();
    } else if (state === "sending" || (latest && latest.at !== previous && state === "ready")) {
      if (latest && latest.at !== previous) play();
      else show("ready", "Your turn");
    }
  }

  return { sync, end, sending() {
    if (state === "ended" || state === "waiting") return;
    stop();
    show("sending", "Waiting for the assistant…");
  } };
}
