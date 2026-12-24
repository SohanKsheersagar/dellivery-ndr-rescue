// A single bounded utterance. No remote models, transcripts on disk or audio logs.
const {createRequire} = require("node:module");
const path = require("node:path");
const fs = require("node:fs");
const local = createRequire(path.resolve("package.json"));
const {env, pipeline} = local("@huggingface/transformers");
env.allowRemoteModels = false;
env.useFSCache = false;
env.localModelPath = path.resolve("models") + "/";

async function main() {
  const data = fs.readFileSync(0);
  if (process.argv[2] === "listen") {
    const transcribe = await pipeline("automatic-speech-recognition",
      "onnx-community/whisper-small_timestamped", {dtype: "q8", device: "cpu"});
    const pcm = new Int16Array(data.buffer, data.byteOffset, data.length / 2);
    const audio = Float32Array.from(pcm, x => x / 32768);
    const result = await transcribe(audio, {
      language: process.argv[3], task: "transcribe", max_new_tokens: 96,
    });
    process.stdout.write(result.text.trim());
  } else {
    const {KokoroTTS} = local("kokoro-js");
    const tts = await KokoroTTS.from_pretrained("onnx-community/Kokoro-82M-v1.0-ONNX",
      {dtype: "fp32", device: "cpu"});
    const sound = await tts.generate(data.toString("utf8"), {voice: "af_heart"});
    process.stdout.write(Buffer.from(sound.toWav()));
  }
}
main().catch(() => { process.exitCode = 1; });
