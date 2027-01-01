import { env, pipeline } from "https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.1/dist/transformers.min.js";

env.allowLocalModels = false;
env.backends.onnx.wasm.numThreads = 1;

let transcriber;

self.addEventListener("message", async ({ data: samples }) => {
  try {
    if (!transcriber) {
      self.postMessage({ phase: "loading" });
      transcriber = await pipeline("automatic-speech-recognition", "Xenova/whisper-tiny", {
        revision: "886cdcc0ac3be42c545d24403ccb116ff9387d97",
        device: "wasm",
        dtype: "q8",
      });
    }
    self.postMessage({ phase: "transcribing" });
    const result = await transcriber(samples, { language: "en", chunk_length_s: 30, stride_length_s: 5 });
    self.postMessage({ text: result.text.trim() });
  } catch {
    self.postMessage({ error: "Couldn’t transcribe this clip. Check your connection and try again." });
  }
});
