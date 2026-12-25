# Rough packaged build (milestone 1). Run from the repository root:  .\packaging\build.ps1
uv run pyinstaller --noconfirm --clean --onedir --console --name eyemouse `
  --distpath build\dist --workpath build\work --specpath build `
  --collect-all mediapipe `
  --add-data "..\src\eyemouse\assets\face_landmarker.task;eyemouse\assets" `
  --exclude-module jax --exclude-module jaxlib --exclude-module scipy --exclude-module sentencepiece `
  --exclude-module pytest --exclude-module mypy `
  packaging\entry.py
