# Recipes

avproof checks the file a pipeline produces, whatever produced it. Each
recipe is the same three steps: render, `avproof check` on the output, and
`avproof gate` wherever the file is handed over.

| Recipe | Status in 0.1 |
|---|---|
| [FFmpeg pipeline](ffmpeg.md) | Run end to end with the synthetic demo clips |
| [Remotion](remotion.md) | Prepared; not run against a Remotion project yet |
| [HyperFrames](hyperframes.md) | Prepared; not run against a HyperFrames project yet |
| [GitHub Actions](github-actions.md) | Prepared; not run on GitHub runners yet |
| [Codex and Claude Code](agents.md) | Skill file prepared; not yet tried in a live agent session |
