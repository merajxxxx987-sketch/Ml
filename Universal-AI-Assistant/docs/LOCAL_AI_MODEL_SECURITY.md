# Local AI model integrity

## Supported pinned models

The mobile app downloads only these GGUF files over HTTPS from immutable Hugging Face revisions. It verifies the full file with Android's streaming SHA-256 implementation before registering or loading the model.

| Model | Repository revision | File | Expected SHA-256 |
|---|---|---|---|
| Qwen3 0.6B Q4_K_M | `f2d6f9c` | `Qwen3-0.6B-Q4_K_M.gguf` | `ac2d97712095a558e31573f62f466a3f9d93990898b0ec79d7c974c1780d524a` |
| Qwen3 1.7B Q4_K_M | `daeb8e2d528a760970442092f6bf1e55c3b659eb` | `Qwen3-1.7B-Q4_K_M.gguf` | `d2387ca2dbfee2ffabce7120d3770dadca0b293052bc2f0e138fdc940d9bc7b5` |

Hash values are the SHA-256 values published in the corresponding Hugging Face Xet file details. The 0.6B repository page identifies revision `f2d6f9c`; the 1.7B page identifies the pinned `daeb8e2` revision.

## Runtime checks

- SHA-256 is computed by streaming 1 MiB blocks; the model is never loaded into JS memory for hashing.
- The native Android method accepts only `file://` paths whose canonical file is inside the app's private `filesDir`.
- Hashing rejects missing/non-file paths, zero-byte files and files larger than 2 GiB.
- A downloaded model is not registered until its SHA-256 matches and llama.rn accepts its GGUF metadata.
- Existing files are rechecked before reuse and again before model loading.
- A mismatch is fail-closed: the file is deleted and is not passed to llama.cpp.
- The local model index stores file paths only; it is not trusted as proof of integrity.
- Local inference does not need a network connection. Network access is used only to download the pinned model file.

## Platform and verification notes

The streaming hash method is currently implemented in the Android Expo native module. This is an Android-first feature; iOS support needs a matching native implementation before claiming model-integrity parity there. CI can compile the Android module, but actual large-file hashing and inference still require physical-device verification.
