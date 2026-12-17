# Running CI in a private fork or copy

`.github/workflows/ci.yml` and the composite Action (`action.yml`) ran on
GitHub for 0.1.4 (17 of 17 jobs; see `test-report.md`). This page lists the
steps the maintainers followed for the first run in a private repository,
before publication, and still applies if you run CI in a private fork or
copy. Nothing here publishes a package or creates a release.

## Before you push

1. Create an empty **private** repository. Do not enable GitHub Pages,
   releases or package publishing.
2. Push only the contents of the `avproof/` folder (this project), not the
   surrounding workspace: the workspace holds build pins, provenance notes,
   reports and historical files that are not part of the project.
3. Check the tree you are about to push:
   - no `release/`, `dist/`, `build/`, `*.egg-info`, virtual environments
     or media files;
   - `git grep -nI -e password -e secret -e token -e "BEGIN .*PRIVATE KEY"`
     finds only documentation and test fixtures;
   - no personal paths, user names or internal project names.
4. Keep the workflow's `permissions: contents: read`. The workflow needs no
   secrets; do not add any.

## What the first run should show

The workflow runs on every push and pull request:

| Job | Runs on | What passes looks like |
|---|---|---|
| `test` | Linux, macOS, Windows x Python 3.10, 3.11, 3.12, 3.13 (12 jobs) | the suite reports OK (skips allowed: real checkers, and symbolic links where the OS refuses them), then the demo reports every scenario as documented |
| `package` | Linux x Python 3.10-3.13 | isolated build, a build without isolation using `setuptools==84.1.0` (the declared floor), and `avproof --version` from a clean venv |
| `action` | Linux, Python 3.12 | the Action runs `check` and then `gate --recheck` with `json: "true"`; both JSON results exist and are different files |

Hosted runners consume GitHub Actions minutes. On a private repository the
free allowance depends on the account's plan; a full run is 17 jobs (12 test, 4 package, 1 action), most
of them a few minutes long, with macOS minutes counted at a higher rate.
Check the account's billing page before pushing repeatedly.

## If something fails

- FFmpeg install steps depend on the runner images (apt, Homebrew,
  Chocolatey). A failure there is an environment problem, not an avproof
  defect; re-run the job once before changing anything.
- `actions/checkout@v6` and `actions/setup-python@v6` are pinned by major
  version. If a major version is not available, pin the newest one that
  is, and record the change in the changelog.
- A test failure on Linux or macOS that does not occur on Windows (or the
  reverse) should be reproduced locally before it is fixed, and recorded in
  `docs/testing/test-report.md`.

## Recording the result

A platform counts as tested only after this workflow has run there. Add
the run's date, commit and per-job result to `docs/testing/test-report.md`
under "Executed", and update the `STATUS` comment at the top of `ci.yml`
and `action.yml` only once every job has passed.
