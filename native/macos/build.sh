#!/bin/zsh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/runtime"
SRC="$ROOT/native/macos"
python3 "$SRC/make_optics.py"
clang++ -std=c++17 -O2 -dynamiclib -fvisibility=hidden \
  -framework CoreText -framework CoreGraphics -framework Foundation \
  -o "$OUT/optics.dylib" "$SRC/optics.mm"
clang++ -std=c++17 -O2 -o "$OUT/voice_dsp" "$ROOT/native/windows/voice_dsp.cpp"
swiftc -O -o "$OUT/screen_ocr" "$SRC/screen_ocr.swift"
chmod +x "$OUT/voice_dsp" "$OUT/screen_ocr"
echo "built $OUT/optics.dylib $OUT/voice_dsp $OUT/screen_ocr"
