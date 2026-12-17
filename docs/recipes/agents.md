# Codex and Claude Code

Status: skill file prepared, not yet tried in a live agent session.

`integrations/agent-skill/SKILL.md` follows the Agent Skills layout (a folder
with `SKILL.md` and YAML front matter). Copy the folder into the agent's
skills directory (for Claude Code, `.claude/skills/avproof/` in a project or
`~/.claude/skills/avproof/`). The skill tells the agent to check the
rendered file, read the exit code honestly and never edit specs, waivers or
receipts to reach a pass.
