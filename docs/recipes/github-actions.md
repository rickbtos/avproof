# GitHub Actions

Status: the composite Action ran on GitHub's Linux runners for 0.1.4
(`check`, then `gate --recheck`). It has not been run on macOS or Windows
runners yet.

```yaml
- uses: actions/checkout@v6
- run: ./render.sh            # produces out/video.mp4
- uses: rickbtos/avproof@v0.1.5   # or a full commit SHA
  with:
    media: out/video.mp4
    spec: avproof.yaml
```

The Action sets up Python 3.12, installs FFmpeg if it is missing
(`install-ffmpeg: "false"` to skip), and installs avproof in its own
virtual environment. See `action.yml` for every input and output
(`command`, `receipt`, `waivers`, `import`, `require-checker`, `recheck`,
`accept-waivers-from`, `decision-out`, `json`).

Upload `out/video.mp4.avproof.json` with the video in your artifact step, so
they travel together.

To sign the receipt, add a keyless cosign step after the check (cosign is an
external tool; avproof has no cryptography of its own):
`cosign sign-blob --bundle video.avproof.bundle out/video.mp4.avproof.json`.
