# 口令识别模型

`sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20` 的 chunk-16 版本，原样取自 [k2-fsa/sherpa-onnx 的 kws-models 发布](https://github.com/k2-fsa/sherpa-onnx/releases/tag/kws-models)，只改了文件名。许可：Apache-2.0。

| 文件           | 发布包里的名字                                      | sha256                                                             |
| -------------- | --------------------------------------------------- | ------------------------------------------------------------------ |
| `encoder.onnx` | `encoder-epoch-13-avg-2-chunk-16-left-64.int8.onnx` | `408bbd740838c42d5bf6d1c5b80b3c88b616c7860b92d980328b5b068c76ae48` |
| `decoder.onnx` | `decoder-epoch-13-avg-2-chunk-16-left-64.onnx`      | `63a22dd60f40fff082ac3e09afa507f6787da36df76ded2fbe145fa233e22c21` |
| `joiner.onnx`  | `joiner-epoch-13-avg-2-chunk-16-left-64.int8.onnx`  | `190d4067b4cc20b72a42a1916e69d92052000fb7051a427ebb1bc72a69207dc1` |
| `tokens.txt`   | `tokens.txt`                                        | `2d3f32311f9b692b964da3c90e830258d3e78e013cb0c992dbfb15cd5a1a71b0` |
