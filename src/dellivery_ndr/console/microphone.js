// Capture a single 16 kHz utterance. Never open a microphone on page load.
export async function record(onLimit) {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
  });
  let context, timer;
  function close() {
    clearTimeout(timer);
    stream.getTracks().forEach(track => track.stop());
    context?.close().catch(() => {});
  }
  try {
    context = new AudioContext({ sampleRate: 16000 });
    await context.resume();
    const source = context.createMediaStreamSource(stream);
    const recorder = context.createScriptProcessor(2048, 1, 1);
    const pcm = new Int16Array(15 * 16000);
    let size = 0;
    recorder.onaudioprocess = event => {
      for (const value of event.inputBuffer.getChannelData(0)) {
        if (size === pcm.length) break;
        pcm[size++] = Math.round(Math.max(-1, Math.min(1, value)) * 32767);
      }
    };
    source.connect(recorder);
    recorder.connect(context.destination);
    timer = setTimeout(onLimit, 15000);
    return () => {
      recorder.disconnect();
      close();
      return pcm.slice(0, size);
    };
  } catch (error) {
    close();
    throw error;
  }
}
