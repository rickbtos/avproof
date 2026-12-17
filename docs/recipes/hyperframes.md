# HyperFrames

Status: prepared, not yet run against a HyperFrames project.

HyperFrames maintainers have documented renders that exit 0 with a wrong
video (for example heygen-com/hyperframes#3352: a 10 s example with two
unique frames). avproof checks the MP4 itself, so that kind of output fails
on `detect.freeze`.

```bash
npx hyperframes render
avproof check <the MP4 the render wrote> --spec avproof.yaml
```

The output path depends on the project; see `npx hyperframes render --help`.

For agents using the HyperFrames skill, install the avproof skill too
(`integrations/agent-skill/SKILL.md`), so the agent checks the file before
reporting the video as done.
