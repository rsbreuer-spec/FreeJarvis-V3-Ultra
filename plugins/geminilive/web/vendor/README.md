# Third-party files of the wake word ("Hey Jarvis")

All of this runs in the browser on this PC. Nothing is loaded from the internet at runtime. Fetched on 2026-11-30.
Checksums: `PRUEFSUMMEN.txt` (SHA-256, checked by `tests/test_geminilive_weckwort.py`). The repository's
`.gitattributes` keeps Git from changing line endings in this folder.

## openwakeword/

Source: GitHub release **v0.5.1** of <https://github.com/dscripka/openWakeWord>
(`https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/<file>`), files unchanged:

| File | Bytes | What it does |
|---|---|---|
| `melspectrogram.onnx` | 1087958 | audio -> mel spectrogram |
| `embedding_model.onnx` | 1326578 | mel frames -> speech embedding (Google speech_embedding, re-implemented) |
| `hey_jarvis_v0.1.onnx` | 1271370 | embeddings -> score for "hey jarvis" |

The release publishes no checksums. The sums here are those of the downloaded files (sizes match the release).

Licences:
- Code of openWakeWord (the pipeline in `../weckwort-pipeline.js` follows its `utils.py`): Apache-2.0,
  `LIZENZ-openwakeword-code-Apache-2.0.txt`.
- **Pretrained models: CC BY-NC-SA 4.0** ("All of the included pre-trained models are licensed under the Creative
  Commons Attribution-NonCommercial-ShareAlike 4.0 International license", openWakeWord README), by David Scripka,
  `LIZENZ-modelle-CC-BY-NC-SA-4.0.txt`. **Non-commercial use only.**

## onnxruntime/

Source: npm package **onnxruntime-web 1.31.1** (<https://registry.npmjs.org/onnxruntime-web/-/onnxruntime-web-1.31.1.tgz>),
tarball checked against the registry's integrity value
`sha512-5GeH+bWQ+HxM10z7erGlsWqryrwMbSvm/1tkIsKTT48g0fI19VXVVC435t4t7VsPdSQeS7NmuZPXrQ73k82URw==`.

| File here | File in the package | Change |
|---|---|---|
| `ort.wasm.bundle.min.js` | `dist/ort.wasm.bundle.min.mjs` | renamed only (plugins serve `.js`, not `.mjs`) |
| `ort-wasm-simd-threaded.wasm` | `dist/ort-wasm-simd-threaded.wasm` | none |

Licence: MIT, `LIZENZ-onnxruntime-MIT.txt` (the package ships no licence file, see the note in it).
