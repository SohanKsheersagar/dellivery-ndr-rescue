import { byId } from "./ui.js";

const languages = new Map([
  ["en", "en-IN"], ["hi", "hi-IN"], ["ta", "ta-IN"], ["hinglish", "hi-IN"],
]);
const storagePrefix = "dellivery:voice:";

export function ring() {
  if (!window.AudioContext || !navigator.userActivation?.hasBeenActive) return;
  let context;
  try {
    context = new AudioContext();
  } catch {
    return;
  }
  const oscillator = context.createOscillator();
  const gain = context.createGain();
  const start = context.currentTime;
  oscillator.frequency.value = 450;
  gain.gain.value = 0;
  for (const beat of [start, start + 0.3]) {
    gain.gain.setValueAtTime(0.06, beat);
    gain.gain.setValueAtTime(0, beat + 0.16);
  }
  oscillator.connect(gain).connect(context.destination);
  const stop = () => {
    clearTimeout(timeout);
    if (context.state !== "closed") context.close().catch(() => {});
  };
  const timeout = setTimeout(stop, 650);
  oscillator.onended = stop;
  oscillator.start(start);
  oscillator.stop(start + 0.46);
  return stop;
}

function speak(reminder, onEnd) {
  const synth = window.speechSynthesis;
  const lang = languages.get(reminder.language);
  const local = synth?.getVoices().filter((voice) => voice.localService === true) ?? [];
  const voice = local.find((voice) => voice.lang === lang)
    ?? local.find((voice) => voice.lang.split("-")[0] === lang.split("-")[0]);
  if (!voice) {
    onEnd("Voice audio is unavailable on this device.");
    return;
  }
  const utterance = new SpeechSynthesisUtterance(reminder.text);
  utterance.voice = voice;
  utterance.lang = lang;
  utterance.onend = () => onEnd("Voice reminder ended.");
  utterance.onerror = () => onEnd("Voice audio is unavailable on this device.");
  synth.speak(utterance);
  return () => {
    utterance.onend = null;
    utterance.onerror = null;
    synth.cancel();
  };
}

function play(reminder, onEnd) {
  if (reminder.audio_url !== "/static/voice-" + reminder.language + ".wav") {
    return speak(reminder, onEnd);
  }
  const audio = new Audio(reminder.audio_url);
  let fallback = false;
  let canceled = false;
  let stopSpeech;
  function onError() {
    if (fallback || canceled) return;
    fallback = true;
    audio.pause();
    stopSpeech = speak(reminder, onEnd);
  }
  audio.onended = () => onEnd("Voice reminder ended.");
  audio.onerror = onError;
  audio.play().catch(onError);
  return () => {
    canceled = true;
    audio.onended = null;
    audio.onerror = null;
    audio.pause();
    stopSpeech?.();
  };
}

export function voiceReminder(focusTarget) {
  const panel = byId("voice");
  const status = byId("voice-status");
  const caption = byId("voice-caption");
  const answer = byId("voice-answer");
  const decline = byId("voice-decline");
  const end = byId("voice-end");
  let current = null;
  let lastRang;
  let lastHandled;
  let stopAudio;

  window.speechSynthesis?.getVoices();

  function handled(id) {
    if (lastHandled === id) return true;
    try {
      return localStorage.getItem(storagePrefix + id) === "1";
    } catch {
      return false;
    }
  }

  function remember(id) {
    lastHandled = id;
    try {
      localStorage.setItem(storagePrefix + id, "1");
    } catch {
      // In-memory state still prevents repeat calls in this page.
    }
  }

  function hide() {
    const focused = panel.contains(document.activeElement);
    current = null;
    stopAudio?.();
    stopAudio = undefined;
    panel.hidden = true;
    if (focused && !focusTarget.disabled && focusTarget.getClientRects().length) {
      focusTarget.focus({ preventScroll: true });
    }
  }

  function sync(reminder) {
    if (!reminder?.id || !reminder.text || !languages.has(reminder.language)) {
      hide();
      return;
    }
    if (current?.id === reminder.id) return;
    hide();
    if (handled(reminder.id)) return;
    current = reminder;
    panel.hidden = false;
    status.textContent = "Incoming voice call";
    caption.hidden = true;
    answer.hidden = false;
    decline.hidden = false;
    end.hidden = true;
    if (lastRang !== reminder.id) {
      lastRang = reminder.id;
      stopAudio = ring();
    }
  }

  answer.addEventListener("click", () => {
    if (!current || handled(current.id)) {
      hide();
      return;
    }
    remember(current.id);
    stopAudio?.();
    answer.hidden = true;
    decline.hidden = true;
    end.hidden = false;
    end.textContent = "Hang up";
    end.focus();
    status.textContent = "Playing voice reminder…";
    caption.lang = languages.get(current.language);
    caption.textContent = current.text;
    caption.hidden = false;
    stopAudio = play(current, (message) => {
      status.textContent = message;
      end.textContent = "Done";
    });
  });
  decline.addEventListener("click", () => {
    if (current) remember(current.id);
    hide();
  });
  end.addEventListener("click", hide);
  window.addEventListener("storage", (event) => {
    if (current && event.key === storagePrefix + current.id && event.newValue === "1") hide();
  });
  return { sync };
}
