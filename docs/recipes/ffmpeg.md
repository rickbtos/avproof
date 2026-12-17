# FFmpeg pipeline

```bash
ffmpeg -i master.mov -c:v libx264 -c:a aac -movflags +faststart delivery.mp4
avproof check delivery.mp4 --spec web-1080p-landscape.yaml
```

Fail the script on anything but a pass:

```bash
avproof check delivery.mp4 --spec web-1080p-landscape.yaml || exit $?
```

Hand the file and its receipt (`delivery.mp4.avproof.json`) on together. The
receiving side runs:

```bash
avproof gate delivery.mp4 --spec web-1080p-landscape.yaml --receipt delivery.mp4.avproof.json
```

`examples/demo/run_demo.py` runs this flow on synthetic clips.
