# Security policy

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Use GitHub's private reporting: on the repository page open **Security**, then **Report a vulnerability**. You will get an answer there.

## What counts

This app sees a camera and controls the mouse, so these are treated as security problems:

- Any network connection made by the running app.
- Any image or video data written to disk, or sent anywhere.
- A way to make the app click or move without the user's input, for example through a crafted file.
- A held mouse button that is not released when the app crashes or hangs.
- Anything that bypasses an operating-system protection.

## Supported versions

There is no release yet. Fixes go to the `main` branch.
