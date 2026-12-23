// Capture a single 16 kHz utterance with RMS VAD. Never open a microphone on page load.
export function createVad(onDone, options = {}) {
  const {
    maxMs = 15000, silenceMs = 1200, noSpeechMs = 10000,
    threshold = 0.018, minAudioMs = 400,
    onSpeech = () => {}, onSilence = () => {}, now = () => Date.now(),
  } = options;
  const minSamples = Math.round((minAudioMs / 1000) * 16000);
  const startedAt = now();
  let hasSpoken = false;
  let lastVoiceAt = startedAt;
  let stopped = false;

  function fire(callback) {
    if (stopped) return false;
    stopped = true;
    callback?.();
    return true;
  }

  function push(samples, totalSamples) {
    if (stopped) return;
    const current = now();
    let sumSq = 0;
    for (let i = 0; i < samples.length; i++) sumSq += samples[i] * samples[i];
    const rms = samples.length ? Math.sqrt(sumSq / samples.length) : 0;
    if (rms >= threshold) {
      const firstSpeech = !hasSpoken;
      hasSpoken = true;
      lastVoiceAt = current;
      if (firstSpeech) onSpeech();
    }
    if (hasSpoken && totalSamples >= minSamples && current - lastVoiceAt >= silenceMs) {
      fire(onDone);
    } else if (!hasSpoken && current - startedAt >= noSpeechMs) {
      fire(onSilence);
    } else if (current - startedAt >= maxMs) {
      fire(hasSpoken ? onDone : onSilence);
    }
  }

  return {
    push,
    timeout: () => fire(hasSpoken ? onDone : onSilence),
    noSpeechTimeout: () => { if (!hasSpoken) fire(onSilence); },
    stop: () => { stopped = true; },
    isStopped: () => stopped,
  };
}

export async function record(onDone, options = {}) {
  const maxMs = options.maxMs ?? 15000;
  const noSpeechMs = options.noSpeechMs ?? 10000;
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
  });
  let context, recorder, maxTimer, noSpeechTimer;
  let closed = false;

  function close() {
    if (closed) return;
    closed = true;
    vad.stop();
    clearTimeout(maxTimer);
    clearTimeout(noSpeechTimer);
    try { recorder?.disconnect(); } catch {}
    stream.getTracks().forEach((track) => track.stop());
    context?.close().catch(() => {});
  }

  function finish(callback) {
    close();
    callback?.();
  }

  const vad = createVad(() => finish(onDone), {
    ...options,
    onSilence: () => finish(options.onSilence),
  });

  try {
    context = new AudioContext({ sampleRate: 16000 });
    await context.resume();
    const source = context.createMediaStreamSource(stream);
    recorder = context.createScriptProcessor(2048, 1, 1);
    const pcm = new Int16Array(Math.ceil((maxMs / 1000) * 16000));
    let size = 0;
    recorder.onaudioprocess = (event) => {
      if (vad.isStopped()) return;
      const samples = event.inputBuffer.getChannelData(0);
      for (let i = 0; i < samples.length && size < pcm.length; i++) {
        pcm[size++] = Math.round(Math.max(-1, Math.min(1, samples[i])) * 32767);
      }
      vad.push(samples, size);
      if (!vad.isStopped() && size >= pcm.length) vad.timeout();
    };
    source.connect(recorder);
    recorder.connect(context.destination);
    maxTimer = setTimeout(() => vad.timeout(), maxMs);
    if (noSpeechMs < maxMs) noSpeechTimer = setTimeout(() => vad.noSpeechTimeout(), noSpeechMs);
    return () => {
      close();
      return pcm.slice(0, size);
    };
  } catch (error) {
    close();
    throw error;
  }
}
