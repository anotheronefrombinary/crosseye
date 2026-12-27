# Third-party notices

Eye Mouse itself is MIT licensed. It uses and, in a packaged build, redistributes these components. The list covers the direct dependencies and the bundled model; their own dependencies are recorded with exact versions in `uv.lock`.

| Component | Used for | Licence |
|---|---|---|
| [MediaPipe](https://github.com/google-ai-edge/mediapipe) 0.10.21 | Face landmarks, blink scores, head pose | Apache License 2.0 |
| MediaPipe Face Landmarker model (`src/eyemouse/assets/face_landmarker.task`) | The bundled model file | Apache License 2.0 |
| [OpenCV](https://github.com/opencv/opencv) (opencv-contrib-python) | Camera capture | Apache License 2.0 |
| [NumPy](https://numpy.org/) | Numeric arrays | BSD 3-Clause |

Development only: pytest (MIT), ruff (MIT), mypy (MIT), psutil (BSD 3-Clause), PyInstaller (GPL 2.0 with a bootloader exception that allows distributing built applications under any licence).

No source code from these projects is copied into this repository.
