# Remotion

Status: prepared, not yet run against a Remotion project.

Render with the Remotion CLI (`npx remotion render <entry-point> <composition-id> <output>`),
then check the output file:

```bash
npx remotion render src/index.ts MyComposition out/video.mp4
avproof check out/video.mp4 --spec avproof.yaml
```

In `package.json`:

```json
{
  "scripts": {
    "render": "remotion render src/index.ts MyComposition out/video.mp4",
    "render:checked": "npm run render && avproof check out/video.mp4 --spec avproof.yaml"
  }
}
```

Programmatic renders (`renderMedia()`) write a file too: run avproof on
`outputLocation` after the promise resolves, and treat a non-zero exit as a
failed render.
