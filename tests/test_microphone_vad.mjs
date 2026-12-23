import test from "node:test";
import assert from "node:assert/strict";
import { createVad, record } from "../src/dellivery_ndr/console/microphone.js";

function chunk(amplitude, length = 2048) {
  return Float32Array.from({ length }, () => amplitude);
}

test("silence before speech triggers onSilence at noSpeechMs", () => {
  let clock = 0;
  let done = 0;
  let speech = 0;
  let silence = 0;
  const vad = createVad(() => { done++; }, {
    onSpeech: () => { speech++; },
    onSilence: () => { silence++; },
    now: () => clock,
  });

  for (let i = 1; i <= 78; i++) {
    clock += 128;
    vad.push(chunk(0.002), i * 2048);
  }
  assert.equal(silence, 0); // 9984ms < 10000ms
  clock += 128;
  vad.push(chunk(0.002), 79 * 2048); // 10112ms >= 10000ms
  assert.equal(speech, 0);
  assert.equal(done, 0);
  assert.equal(silence, 1);

  // Double-fire prevention after onSilence
  clock += 5000;
  vad.push(chunk(0.1), 80 * 2048);
  vad.timeout();
  vad.noSpeechTimeout();
  assert.equal(speech, 0);
  assert.equal(done, 0);
  assert.equal(silence, 1);
});

test("speech followed by 1.2s silence triggers onSpeech once and onDone automatically", () => {
  let clock = 0;
  let done = 0;
  let speech = 0;
  let silence = 0;
  const vad = createVad(() => { done++; }, {
    onSpeech: () => { speech++; },
    onSilence: () => { silence++; },
    now: () => clock,
  });

  // Two speech chunks -> onSpeech fires once on transition
  clock += 128;
  vad.push(chunk(0.05), 2048);
  clock += 128;
  vad.push(chunk(0.06), 4096);
  assert.equal(speech, 1);
  assert.equal(done, 0);

  // Brief 500ms pause, then resume speaking -> should not trigger onDone
  for (let i = 3; i <= 6; i++) {
    clock += 128;
    vad.push(chunk(0.001), i * 2048);
  }
  assert.equal(done, 0);
  clock += 128;
  vad.push(chunk(0.05), 7 * 2048);
  assert.equal(speech, 1);

  // 1.2s silence after last speech -> triggers onDone automatically
  for (let i = 8; i <= 16; i++) {
    clock += 128;
    vad.push(chunk(0.001), i * 2048);
  }
  assert.equal(done, 0); // 9 * 128 = 1152ms < 1200ms
  clock += 128;
  vad.push(chunk(0.001), 17 * 2048); // 1280ms >= 1200ms
  assert.equal(done, 1);
  assert.equal(silence, 0);

  // Subsequent chunks or timeouts never fire again
  clock += 2000;
  vad.push(chunk(0.001), 18 * 2048);
  vad.timeout();
  assert.equal(done, 1);
});

test("requires at least ~400ms captured audio before silence completes", () => {
  let clock = 0;
  let done = 0;
  const vad = createVad(() => { done++; }, { silenceMs: 200, now: () => clock });

  clock = 100;
  vad.push(chunk(0.05), 2048); // 128ms
  clock = 400;
  vad.push(chunk(0.001), 4096); // 256ms < 400ms (6400 samples)
  assert.equal(done, 0);

  clock = 500;
  vad.push(chunk(0.001), 6400); // 400ms reached
  assert.equal(done, 1);
});

test("maxMs cap triggers onDone if spoken or onSilence if not spoken", () => {
  let clock = 0;
  let done = 0;
  let silence = 0;
  const spoken = createVad(() => { done++; }, {
    maxMs: 15000, onSilence: () => { silence++; }, now: () => clock,
  });
  clock = 100;
  spoken.push(chunk(0.05), 2048);
  clock = 15000;
  spoken.push(chunk(0.05), 15 * 16000);
  assert.equal(done, 1);
  assert.equal(silence, 0);

  clock = 0;
  let silentDone = 0;
  let silentCount = 0;
  const quiet = createVad(() => { silentDone++; }, {
    maxMs: 5000, noSpeechMs: 10000, onSilence: () => { silentCount++; }, now: () => clock,
  });
  clock = 5000;
  quiet.push(chunk(0.001), 5 * 16000);
  assert.equal(silentDone, 0);
  assert.equal(silentCount, 1);
});

test("record() cleans up tracks/context and prevents double firing", async () => {
  let stoppedTracks = 0;
  let closedContext = 0;
  let disconnected = 0;
  let recorderNode;
  const origNav = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  const origCtx = globalThis.AudioContext;

  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: {
      mediaDevices: {
        getUserMedia: async () => ({ getTracks: () => [{ stop: () => { stoppedTracks++; } }] }),
      },
    },
  });
  globalThis.AudioContext = class {
    async resume() {}
    createMediaStreamSource() { return { connect() {} }; }
    createScriptProcessor() {
      recorderNode = { connect() {}, disconnect() { disconnected++; }, onaudioprocess: null };
      return recorderNode;
    }
    async close() { closedContext++; }
  };

  try {
    let doneCount = 0;
    let silenceCount = 0;
    const stop = await record(() => { doneCount++; }, {
      maxMs: 200, noSpeechMs: 80, onSilence: () => { silenceCount++; },
    });
    recorderNode.onaudioprocess({ inputBuffer: { getChannelData: () => chunk(0.25, 2048) } });
    const pcm = stop();
    assert.ok(pcm instanceof Int16Array);
    assert.equal(pcm.length, 2048);
    assert.equal(stoppedTracks, 1);
    assert.equal(closedContext, 1);
    assert.equal(disconnected, 1);

    await new Promise((resolve) => setTimeout(resolve, 250));
    assert.equal(doneCount, 0);
    assert.equal(silenceCount, 0);
  } finally {
    if (origNav) Object.defineProperty(globalThis, "navigator", origNav);
    else delete globalThis.navigator;
    globalThis.AudioContext = origCtx;
  }
});
