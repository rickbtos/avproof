# GitHub Actions

Status: prepared, not yet run on GitHub runners.

```yaml
- uses: actions/checkout@v6
- run: ./render.sh            # produces out/video.mp4
- uses: OWNER/avproof@v0.1    # placeholder until the repository is published
  with:
    media: out/video.mp4
    spec: avproof.yaml
```

Upload `out/video.mp4.avproof.json` with the video in your artifact step, so
they travel together.

To sign the receipt, add a keyless cosign step after the check (cosign is an
external tool; avproof has no cryptography of its own):
`cosign sign-blob --bundle video.avproof.bundle out/video.mp4.avproof.json`.
