// Run the encoder off the UI thread. The only network requests are for local assets.
import { env, pipeline } from "./transformers.min.js";

const root = new URL("./", self.location.href).href;
env.allowRemoteModels = false;
env.allowLocalModels = true;
env.localModelPath = root;
env.backends.onnx.wasm.wasmPaths = root;
env.backends.onnx.wasm.numThreads = 1;
let encoder;
const modelID = "bge-small-zh-v1.5-75c43b0-q8-cls";

async function embed(text) {
  const output = await encoder(text, { pooling: "cls", normalize: true });
  return output.data;
}

self.onmessage = async ({ data: { packs, query } }) => {
  try {
    encoder ??= await pipeline("feature-extraction", "model", {
      device: "wasm",
      dtype: "q8",
      local_files_only: true,
    });
    const q = await embed("为这个句子生成表示以用于检索相关文章：" + query);
    const scores = [];
    for (const p of packs) {
      const cached = p.modelID === modelID && p.vectors?.length === p.facts.length;
      const vectors = cached ? p.vectors : [];
      for (const [index, f] of p.facts.entries()) {
        if (!cached) vectors.push(await embed(f.text));
        const score = q.reduce((sum, item, j) => sum + item * vectors[index][j], 0);
        scores.push({ id: p.id, index, score });
        if (!cached && index % 10 === 0)
          self.postMessage({ progress: p.title + " · " + (index + 1) + "/" + p.facts.length });
      }
      if (!cached) self.postMessage({ cache: { id: p.id, version: p.version, modelID, vectors } });
    }
    self.postMessage({ scores });
  } catch (error) {
    self.postMessage({ error: String(error) });
  }
};
