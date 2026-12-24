import { byId, terminal } from "./ui.js";
import { ring } from "./voice.js";
import { record } from "./microphone.js";

export function simulation(url, input, onSend) {
  const panel = byId("simulation");
  const status = byId("call-status");
  const answer = byId("answer-call");
  const talk = byId("talk");
  const replay = byId("replay");
  const endBtn = byId("end-call");
  let state = "waiting";
  let latest;
  let cleanup;
  let generation = 0;
  let silentRetries = 0;

  function stop() {
    generation++;
    cleanup?.();
    cleanup = null;
  }

  function end() {
    if (state === "ended") return;
    stop();
    state = "ended";
    panel.hidden = true;
  }

  function show(next, message) {
    state = next;
    status.textContent = message;
    answer.hidden = next !== "ringing";
    endBtn.textContent = next === "ringing" ? "Decline" : "Hang up";
    talk.hidden = next === "ringing";
    talk.disabled = !["ready", "listening", "speaking"].includes(next) || input.disabled;
    talk.textContent = next === "listening" ? "Stop" : next === "speaking" ? "Interrupt" : "Speak";
    replay.hidden = next !== "ready" || !latest;
  }

  function play() {
    stop();
    if (state === "ended" || document.hidden) return;
    if (!latest) return input.value.trim() ? show("ready", "Send or clear your draft first.") : listen();
    const version = generation;
    const audio = new Audio(url + "/speak?at=" + encodeURIComponent(latest.at));
    cleanup = () => { audio.pause(); audio.removeAttribute("src"); audio.load(); };
    show("loading", "Preparing the assistant’s voice…");
    audio.onplaying = () => version === generation && show("speaking", "Assistant speaking");
    audio.onended = () => {
      if (version !== generation || state === "ended" || document.hidden) return;
      if (input.value.trim()) return show("ready", "Send or clear your draft first.");
      listen();
    };
    audio.onerror = () => version === generation && show("ready", "Audio unavailable. Read the chat below.");
    audio.play().catch(() => {
      if (version === generation) show("ready", "Tap Replay to hear the assistant.");
    });
  }

  function handleSilence(version) {
    if (version !== generation || state !== "listening") return;
    cleanup?.();
    cleanup = null;
    if (silentRetries++ < 1) return void listen("Still there? Listening…");
    show("ready", "Paused — tap Speak to continue.");
  }

  async function listen(message = "Listening…") {
    if (state === "ended" || document.hidden || input.disabled) return;
    if (input.value.trim()) return show("ready", "Send or clear your draft first.");
    stop();
    const version = generation;
    show("loading", "Waiting for microphone access…");
    try {
      const close = await record(() => finish(version), {
        onSpeech: () => {
          if (version === generation && state === "listening") show("listening", "Hearing you…");
        },
        onSilence: () => handleSilence(version),
      });
      if (version !== generation || state === "ended" || document.hidden) return void close();
      cleanup = close;
      show("listening", message);
    } catch {
      if (version === generation) show("ready", "Allow microphone access or type below.");
    }
  }

  async function finish(version) {
    if (version !== generation || state !== "listening") return;
    const pcm = cleanup();
    const controller = new AbortController();
    cleanup = () => controller.abort();
    show("loading", "Transcribing…");
    try {
      const res = await fetch(url + "/listen", {
        method: "POST", body: pcm, headers: { "Content-Type": "audio/pcm" }, signal: controller.signal,
      });
      const data = await res.json().catch(() => ({}));
      if (version !== generation || state === "ended") return;
      if (res.status === 409) return end();
      if (res.status === 422 || (res.ok && !data.text?.trim())) {
        if (++silentRetries < 2) return void listen("Didn’t catch that — listening again…");
        return show("ready", "Tap Speak when you’re ready.");
      }
      if (!res.ok) return show("ready", data.detail || "Please try again.");
      if (input.value.trim()) return show("ready", "Send or clear your draft first.");
      silentRetries = 0;
      cleanup = null;
      show("sending", "Sending what you said…");
      const sent = await onSend(data.text.trim(), true);
      if (version === generation && state === "sending" && !sent) show("ready", "Tap Speak to try again.");
    } catch {
      if (version === generation) show("ready", "Couldn’t transcribe. Try again or type.");
    }
  }

  talk.onclick = () => {
    if (state === "listening") return (stop(), show("ready", "Paused — tap Speak to continue."));
    silentRetries = 0;
    listen();
  };
  answer.onclick = replay.onclick = () => { silentRetries = 0; play(); };
  endBtn.onclick = end;
  input.addEventListener("input", () => {
    if (state === "listening" && input.value.trim()) (stop(), show("ready", "Send or clear your draft first."));
  });
  window.addEventListener("pagehide", end);
  document.addEventListener("visibilitychange", () => { if (document.hidden) end(); });

  function sync(chat) {
    if (state === "ended") return;
    if (!chat?.call_available || chat.takeover || chat.blocked || terminal(chat.phase) || document.hidden) return end();
    const last = chat.messages.at(-1);
    const previous = latest?.at;
    latest = last?.role === "agent" ? last : null;
    if (state === "waiting") {
      panel.hidden = false;
      show("ringing", "Incoming simulated call");
      cleanup = ring();
    } else if (state === "sending" || (latest && latest.at !== previous && ["ready", "listening"].includes(state))) {
      if (latest && latest.at !== previous) play();
      else show("ready", "Your turn");
    }
  }

  return { sync, end, sending() {
    if (state === "ended" || state === "waiting") return;
    const message = state === "sending" ? status.textContent : "Waiting for the assistant…";
    stop();
    show("sending", message);
  } };
}
