# Research: mapping head motion to the cursor

Collected 2026-12-25 before building the M1 candidates. Behaviour and parameters only; no code was copied. Items marked "not verified" could not be read from the source.

## Existing projects

- **Project Gameface, Windows** (Apache-2.0). Tracks the image position of one face landmark. Relative: frame-to-frame change of the smoothed position, sent as relative mouse moves. Per-direction gain, moving-average smoothing, optional sigmoid acceleration (off by default), no dead zone. A face gesture toggles control; a "reset" gesture jumps to the screen centre. No handling of the physical mouse found. [1][2]
- **Project Gameface, Android** (Apache-2.0). Same idea: frame delta times per-direction gain, running-average smoothing, no dead zone, no acceleration. [3]
- **Tracky Mouse** (MIT). Optical flow on face points (relative), optionally blended with head tilt from the face mesh (absolute; default blend 0%). Acceleration: delta times (5 x |delta|)^0.5. Tilt range 60 degrees yaw and 25 degrees pitch edge to edge, smoothed with a One Euro filter. Physical mouse: if the real cursor is more than 10 px from every position sent in the last 5 s, head control pauses and resumes after 2 s of stillness. [4][5]
- **eViacam** (GPL-3.0, behaviour only). Mean optical-flow displacement of face features. Relative. Pipeline: speed, low-pass, acceleration table, per-axis dead zone in pixels, rounding without sub-pixel carry. The pointer stops after 5 s without a face. [6][7]
- **Camera Mouse.** Tracks a user-chosen facial feature. Details not verified. [8]
- **PolyMouse** (GPLv3). Gaze for coarse jumps, head for fine positioning: the same idea as this project. Copyleft, so nothing is taken from it. [9]

## Literature

- No head-specific comparison of relative against rate (joystick) control was found. In a tilt-input study, position control beat velocity control, 3.3 against 1.2 bits/s. [10] Evans et al. report that disabled users informally preferred a head joystick with a dead band because it needed less precise head control. [11]
- Throughput: Camera Mouse 0.85 bits/s with tap and 0.65 with a 2 s dwell, against 2.30 for a touchpad. [12] Mobile nose tracking 1.42 to 1.68. [13] A mouse is typically 4 to 5.
- One Euro filter tuning (Casiez et al. 2012): set beta to 0 and the minimum cutoff near 1 Hz; hold still and lower the cutoff until jitter is acceptable; move fast and raise beta until the lag goes. Beta depends on the units. [14]

## Windows facts (Microsoft Learn)

- Raw Input: a device handle of zero is documented only for precision touchpads. That injected input has no handle is folklore, so we test it ourselves and keep a second check. [15]
- SendInput: "fails when it is blocked by UIPI", and neither the return value nor GetLastError shows that this was the cause. So a refused click on an administrator window cannot be detected from the call; we check the foreground window instead. [16]
- SendInput absolute coordinates are normalised to 0..65535 with no documented rounding rule. [17]
- A low-level mouse hook is removed silently if its callback is slow (limit 1000 ms), and it sits in the path of every real mouse event. [18]

## What is worth trying, and what was built

1. **Relative, mouse-like** (candidate "relative"). The pattern used by Gameface, eViacam and Tracky's flow mode. Change in filtered yaw and pitch, times a gain that grows with speed, with a small dead band and sub-pixel carry. Fits "slow movement must allow pixel-level control". It can drift, so it needs recentre.
2. **Absolute tilt** (candidate "absolute"). Head angle maps to position with one fixed gain. As built it is the relative mapping with a constant gain, so the head-to-screen relation shifts after an edge clamp, a lost face or a gap in frames; it is not a true absolute mapping with a calibrated neutral. Head-pose noise of 0.05 degrees is about 3 px at 64 px per degree, so precision depends entirely on the filter.
3. **Joystick, rate control** (candidate "joystick"). Weakest evidence for speed, but the one study with disabled users preferred it, and it needs the smallest range of head movement.

Decisions taken from this research: physical-mouse detection uses Raw Input plus a Tracky-style position check; the cursor is placed with exact pixel coordinates, never relative moves (which Windows pointer acceleration would distort); no low-level hook.

## Sources

1. https://github.com/google/project-gameface (Windows/src/controllers/mouse_controller.py, Windows/configs/default/cursor.json)
2. https://github.com/google/project-gameface/blob/main/Windows/README.md
3. https://github.com/google/project-gameface (Android CursorController.java, CursorMovementConfig.java)
4. https://github.com/1j01/tracky-mouse (core/src/settings.js, core/src/tracky-mouse.js)
5. https://github.com/1j01/tracky-mouse (desktop-app/src/electron-main/electron-main.js)
6. https://github.com/cmauri/eviacam (src/visionpipeline.cpp, src/pointeraction.cpp)
7. https://github.com/cmauri/eviacam (wxutil/mousecontrol.cpp)
8. https://www.cgl.ucsf.edu/Outreach/technotes/headtrack_cameramouse.html
9. https://github.com/trishume/PolyMouse
10. https://www.yorku.ca/mack/gi2014.html
11. https://www.dinf.ne.jp/doc/english/Us_Eu/conf/csun_99/session0019.html
12. https://www.yorku.ca/mack/hcii2019.html
13. https://yorku.ca/mack/ijhcs2018.html
14. https://gery.casiez.net/publications/CHI2012-casiez.pdf
15. https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-rawinputheader
16. https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput
17. https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-mouseinput
18. https://learn.microsoft.com/en-us/windows/win32/winmsg/lowlevelmouseproc
