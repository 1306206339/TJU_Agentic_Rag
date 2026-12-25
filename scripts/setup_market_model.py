"""Install the pinned browser inference assets locally, without a runtime CDN."""

import hashlib
import io
import tarfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1] / "data/market_model"
MODEL = "https://huggingface.co/Xenova/bge-small-zh-v1.5/resolve/75c43b069aac4d136ba6bc1122f995fedcfd2781/"
RUNTIME = "https://registry.npmjs.org/@huggingface/transformers/-/transformers-3.7.6.tgz"
FILES = {
    "config.json": "d4193ead3a810fd694fa8a31d7fc72fbaebc0668b603e398734bf2f6538ff42f",
    "tokenizer.json": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
    "tokenizer_config.json": "e6f3b96db926a37d4039995fbf5ad17de158dfb8f6343d607e4dbaad18d75f5a",
    "onnx/model_quantized.onnx": "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc",
}


def fetch(url: str, digest: str) -> bytes:
    with urlopen(url, timeout=120) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch for {url}")
    return data


def install(name, data):
    target = ROOT / name
    target.parent.mkdir(exist_ok=True, parents=True)
    tmp = target.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(target)
    print("Installed", name)


if __name__ == "__main__":
    package = fetch(RUNTIME, "0b03136a48827faf23397821e313694cf6f28863f749f85a1a67cfb8086de9dd")
    with tarfile.open(fileobj=io.BytesIO(package)) as archive:
        for name in [
            "transformers.min.js",
            "ort-wasm-simd-threaded.jsep.mjs",
            "ort-wasm-simd-threaded.jsep.wasm",
        ]:
            install(name, archive.extractfile("package/dist/" + name).read())
    for name, digest in FILES.items():
        install("model/" + name, fetch(MODEL + name, digest))
