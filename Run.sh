#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/opt/ffmpeg-full/bin:/usr/local/opt/ffmpeg-full/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
export PYTHONUTF8=1
export PYTHONNOUSERSITE=1
if [[ -x .venv/bin/python ]]; then
  PY=.venv/bin/python
elif command -v python3.12 >/dev/null && python3.12 -c 'import tomllib' >/dev/null 2>&1; then
  PY=python3.12
elif python3 -c 'import tomllib' >/dev/null 2>&1; then
  PY=python3
else
  echo "Install Python 3.11 or 3.12, then retry."
  exit 1
fi
if [[ "${1:-}" != disconnect ]]; then
  for f in runtime/optics.dylib runtime/screen_ocr runtime/voice_dsp; do
    if [[ ! -f "$f" ]] || ! "$PY" -c 'import platform,sys,struct; h=open(sys.argv[1],"rb").read(8); sys.exit(h!=struct.pack("<II",0xfeedfacf,{"arm64":0x100000c,"x86_64":0x1000007}[platform.machine()]))' "$f"; then
      /bin/zsh native/macos/build.sh
      break
    fi
    [[ -x "$f" ]] || chmod u+x "$f"
  done
fi
case "${1:-}" in
  batch-projects) exec "$PY" -B -u runtime/batch_proof.py "${2:-}" ;;
  batch-proofs) exec "$PY" -B -u runtime/batch_proof.py "${2:-}" --rerender ;;
  batch-scan) exec "$PY" -B -u runtime/batch_media.py "${2:-}" ;;
  batch-repair) exec "$PY" -B -u runtime/batch_media.py "${2:-}" --repair ;;
  verify-export) exec "$PY" -B -u runtime/verify_jy_export.py "${2:-}" "${3:-}" ;;
  install-local) [[ $# == 3 ]] || { echo "请指定可编辑草稿及目标草稿根目录"; exit 1; }; exec "$PY" -B runtime/jy_client.py "$2" --root "$3" ;;
  verify) exec .ai/bin/python -B verify_platform.py ;;
  doubao) exec "$PY" -B -u setup_doubao.py ;;
  demo) exec "$PY" -B -u runtime/demo_client.py ;;
  sdk)
    [[ -x .venv/bin/python ]] || "$PY" -m venv .venv
    .venv/bin/python -m pip install -r runtime/requirements.txt
    .venv/bin/python -c "import pyJianYingDraft as jy; assert hasattr(jy,'TrackSpec'); print('SDK ready.')"
    ;;
  ai)
    [[ -x .ai/bin/python ]] || "$PY" -m venv .ai
    .ai/bin/python -m pip install -r runtime/requirements-ai.txt
    .ai/bin/python -c "import av; from faster_whisper import WhisperModel; from rapidocr_onnxruntime import RapidOCR; print('AI modules ready.')"
    ;;
  flash-report) exec "$PY" -B flash_report.py ;;
  rebuild-draft) exec "$PY" -B runtime/build_draft.py ;;
  *) exec "$PY" -B setup_live.py "${1:-config}" ;;
esac
