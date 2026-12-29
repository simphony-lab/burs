#!/bin/bash
# Prepares a machine for rendering the film: Blender as a Python module + ffmpeg. All models and textures are in assets/.
set -e
W=${1:-$HOME/lmfilm}
mkdir -p "$W"
if [ ! -x "$W/venv/bin/python" ] || ! "$W/venv/bin/python" -c "import bpy, numpy, PIL" 2>/dev/null; then
  PYB=$(command -v python3.13 || true)
  if [ -n "$PYB" ]; then "$PYB" -m venv "$W/venv"; "$W/venv/bin/pip" install -q "bpy==5.2.3" numpy pillow \
      --extra-index-url https://download.blender.org/pypi/
  else
    command -v uv >/dev/null || pip install -q uv || pip install -q --break-system-packages uv
    uv venv -q --python 3.13 "$W/venv"
    uv pip install -q --python "$W/venv/bin/python" "bpy==5.2.3" numpy pillow --extra-index-url https://download.blender.org/pypi/
  fi
fi
if ! command -v ffmpeg >/dev/null; then
  (apt-get update -qq && apt-get install -y -qq ffmpeg) >/dev/null 2>&1 || true
fi
if ! command -v ffmpeg >/dev/null; then
  "$W/venv/bin/python" -m pip install -q imageio-ffmpeg 2>/dev/null || uv pip install -q --python "$W/venv/bin/python" imageio-ffmpeg
  mkdir -p "$W/bin"; ln -sf "$("$W/venv/bin/python" -c 'import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())')" "$W/bin/ffmpeg"
fi
cat > "$W/env.sh" <<E
export LM_PY="$W/venv/bin/python"
export LM_FRAMES="$W/frames"
export PATH="$W/bin:\$PATH"
export PYTHONHASHSEED=0
E
"$W/venv/bin/python" -c "import bpy; print('READY blender', bpy.app.version_string)"
