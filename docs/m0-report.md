# M0 feasibility report

2026-12-25. One person, one session, ASUS Vivobook S Flip TN3604YA, built-in "USB2.0 FHD UVC WebCam" at 1280x720, about 41 cm from the screen. Glasses and lighting type: not recorded. Screen size 34.5 x 21.5 cm from the panel specification, not confirmed by ruler. Raw reports are in `docs/evidence/`.

**Both stop rules fired.** Gaze fails after the user moves; winks overlap with non-winks under the rule fixed in advance.

## 1. Gaze error (primary model: ridge regression on eye and head features)

Error = distance between the target and the mean prediction over a 300 ms fixation window. 12 validation points per round, never used for fitting.

- Round A, straight after calibration: median 1.01 cm, p90 2.15 cm (54 windows). Passes.
- Round B, after moving: median 17.44 cm, p90 25.81 cm (54 windows). **Fails.** The user was sitting 23 cm farther from the screen than during calibration (64 cm against 41 cm), so this round measured "different sitting distance", which is harsher than "move and return".
- Round C, 10 minutes later: median 2.95 cm, p90 7.23 cm (52 windows). **Fails the 6 cm rule.** Head had changed by about 4 degrees of pitch and 2 cm in height; distance was back within 1.4 cm.
- "Eyes only" model, for information: p90 7.05 / 10.48 / 10.25 cm in A / B / C.

Correction added after a second look at the recording: the head pose changed part-way through calibration. For the first four calibration points yaw was about -1 degree and pitch 6 to 14 degrees; for the last five yaw was 5.5 to 10 degrees and pitch about 6 to 7, whatever the target. Three of the first four targets were on the right side, so in this calibration head pose was partly confounded with target position. Two numbers fit that: leaving one calibration point out gave 8.39 cm against 1.01 cm in round A, and round B's error is almost entirely an 18.8 cm horizontal offset. So this session does not separate "the method cannot handle posture change" from "this calibration taught the model a wrong head-pose effect". Nothing was re-tuned on this data.

Reading: gaze is accurate while posture matches calibration and degrades when it does not. During calibration the head moved a little (3.7 degrees yaw spread, 4.5 cm distance spread), which is why head features helped in round A; it was not enough to cover a 23 cm change.

Exploratory only (variants tried on the validation data after seeing it, so not evidence): no variant of feature set or ridge strength passed round B; the best reached about median 6, p90 9 cm in B and p90 6.4 to 7.6 cm in C.

## 2. Winks and blinks

Run 2, 22 fps during the test. Rule: a wink's own-side left/right difference, held 150 ms, must exceed every non-wink.

- Blendshape difference: weakest wink 0.020, strongest non-wink 0.054. 2 of 40 winks at or below the strongest non-wink. **Overlap.**
- Eyelid opening from landmarks: weakest wink 0.057, strongest non-wink 0.102. 5 of 40 winks at or below. **Overlap.**
- At a threshold of 0.06 on the blendshape difference: 18 of 20 left winks and 19 of 20 right winks detected; 0 false detections in 20 blinks, 25 rest segments (60 s) and 20 mouth or eyebrow trials. That is 37 of 40 (92.5%), below the 95% target, with the threshold only 0.006 above the strongest non-wink.
- The weakest winks are trials where both eyes closed equally (peak scores within 0.03 of each other). The camera cannot tell those from blinks.
- Normal blinks never looked like winks: largest difference 0.046 in 20 blinks.
- Left and right labels are correct for the user's own eyes (checked live, twice).

Alternative gestures, 10 trials each, scored against 95 other segments:

- Mouth open: weakest 0.695, strongest other 0.051. Separates cleanly.
- Eyebrow raise: weakest 0.887, strongest other 0.052. Separates cleanly.

Run 1 (10 fps) is not counted; see `docs/decisions.md`.

## 3. Frame rate and processing time

- DirectShow at 720p: 10 fps in good light and in poor light. Media Foundation at 720p: 29.1 fps (60 s, 1747 frames, good light).
- Frame interval at 29 fps: median 32.1 ms, p95 52.1 ms, 136 gaps longer than 1.5 times the median in 60 s.
- MediaPipe per frame: median 16.4 ms, p95 25.0 ms. Own Python feature code: median 0.05 ms, p95 0.10 ms.
- Face found in 100% of frames, also in poor light (brightness 32 of 255).
- Frame rate in poor light with Media Foundation: not measured.

## 4. Network

- mediapipe 1.5.0: one connection to 172.217.119.4:443 at 62 s (1 run, synthetic frames).
- mediapipe 0.10.21: no sockets in 240 s on synthetic frames and in 180 s on camera frames (4955 frames with a face).

## What limits the result

- Gaze: most likely the calibration procedure and method together (see the correction in section 1). Camera and light were not the limit in round A. Whether a calibration that deliberately varies posture fixes it is not measured.
- Winks: the user. Both eyes close together in a share of attempts. A better detector cannot recover trials where the two eyes did the same thing.

## Not measured

Other people, glasses, other lighting, other cameras, poor-light frame rate in the working capture mode, round B as specified (move and return to the same position).
