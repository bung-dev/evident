<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/wordmark-dark.svg">
    <img src="docs/images/wordmark-light.svg" alt="Evident" width="440">
  </picture>
</p>

<h3 align="center">Your coding agent says the tests pass. Evident makes it prove it.</h3>

<p align="center">A Claude Code plugin for test-driven development with AI coding agents.<br>
A script runs the tests, locks them against the implementer, and pins the result to a commit. Works with Claude and Codex.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Claude_Code-plugin-D97757" alt="Claude Code plugin">
  <img src="https://img.shields.io/badge/implementer-Claude_or_Codex-6E56CF" alt="Implementer: Claude or Codex">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/dependencies-none-2DA44E" alt="No dependencies">
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-555" alt="Windows, macOS, Linux">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license"></a>
  <a href="https://github.com/bung-dev/evident/actions/workflows/tests.yml"><img src="https://github.com/bung-dev/evident/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <a href="https://github.com/bung-dev/evident/stargazers"><img src="https://img.shields.io/github/stars/bung-dev/evident?style=flat" alt="GitHub stars"></a>
</p>

<p align="center">English · <a href="README.ko.md">한국어</a></p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#try-it-without-installing">Try it</a> ·
  <a href="#what-it-catches">What it catches</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#how-it-compares">Compare</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="#status">Status</a>
</p>

Evident is a Claude Code plugin for building real services with an agent. It has one idea: **an agent saying "tests pass" is not evidence. A file written by a script is.** Every claim that matters (the test failed first, the tests were not touched, the checks are green for *this* commit) is settled by a small Python script, not by the agent's own report.

<p align="center">
  <img src="docs/images/demo.svg" alt="Four checks, real output of the Evident scripts" width="920">
</p>

<p align="center"><sub>Output of <code>python examples/demo.py</code>, shortened. It is not a mock-up: <a href="#try-it-without-installing">run it yourself</a>.</sub></p>

| Red first | Tests are locked | Green is pinned | Review is independent |
|---|---|---|---|
| A script runs your new test before any code exists. If it passes, implementation does not start. | The implementer cannot edit tests or commit. A hook blocks it, and a before/after comparison catches the rest. | `check.py --verify` passes only for the exact commit you are about to merge. | A read-only reviewer works from files, not the conversation, and has to read the whole diff. |

## Quick start

**1. Install the plugin**, in Claude Code:

```
/plugin install evident --marketplace bung-dev/evident
```

**2. Set up a project**, once per repository:

```
/evident:init
```

`/evident:init` reads your repository, drafts the config (your test and build commands, protected paths), copies the check scripts into `.claude/evident/`, and adds a short section to `CLAUDE.md`. It shows each change before making it.

**3. Ask for a change:**

```
/evident:change add CSV export to the orders page
```

Claude sizes the work, researches the code, interviews you about the decisions that are yours, and writes a spec. A small fix is finished right there. For a feature, after you approve the spec, open a new session:

```
/evident:build changes/<id>
/evident:finish changes/<id>
```

Everything a change produced (spec, decisions, check output, review, merge record) is in `changes/<id>/`. Your project can be in any language: a check is any command you configure, such as `npm test`, `pytest`, `cargo test`, `go test` or `gradlew check`.

<details>
<summary>Other ways to install</summary>

<br>

From a terminal:

```bash
claude plugin marketplace add bung-dev/evident
claude plugin install evident@evident
```

To try a local clone without installing it:

```bash
claude --plugin-dir /path/to/clone
```

After a plugin update, run `/evident:init` again in each project. It refreshes the copied scripts and leaves your config alone.

</details>

## Try it without installing

You do not need Claude Code to see the checks work. This creates a throwaway repository in a temporary directory, plays out the four situations in the picture above with the real scripts, and deletes the repository. It needs Python and git.

```bash
git clone https://github.com/bung-dev/evident evident
python evident/examples/demo.py
```

## What it catches

| The agent tells you | What can be true instead | What Evident does |
|---|---|---|
| "I wrote a failing test first." | The test already passes, or never ran. | `impl_check.py start --red` runs the test itself. If it passes, or the command did not run, implementation does not start. |
| "The tests pass now." | The implementer changed the test. | Tests are listed as protected paths. The hook blocks the edit, and `impl_check.py end` fails if a protected file changed anyway. |
| "All checks are green." | They were green three commits ago, or on a dirty tree. | `check.py --verify` passes only if the last full check ran on exactly the current HEAD, with a clean tree and the same config. |
| "I reviewed it." | The reviewer shared the implementer's context, or read a third of the diff. | A read-only reviewer subagent gets files, not the conversation, and must list every diff part it read. A partial read is not a pass. |
| "Done. Committed and pushed." | You wanted to do that yourself. | List those git commands under `git_block`. The hook stops the main session and every subagent from running them. |

## How it works

![Overall structure](docs/images/architecture.svg)

Five commands. You stay in charge of the spec, the decisions and the merge.

| Command | What it does |
|---|---|
| `/evident:init` | One-time setup in a project. Run it again after a plugin update to refresh the scripts. |
| `/evident:change <request>` | Sizes the work into a track, researches the code, interviews you about the decisions that are yours, and writes `changes/<id>/spec.md`. Small fixes are finished here. |
| `/evident:build changes/<id>` | Slice by slice: commit a failing test → implementer writes the code → implementation check → read the diff → commit. |
| `/evident:finish changes/<id>` | Full check, independent review, a real run of the app, then a draft of the merge record. You merge. |
| `/evident:service <description>` | A new service from nothing: product alignment, tech decisions, a walking skeleton with checks, a roadmap. |

One standard feature from request to merge:

![S track sequence](docs/images/s-track.svg)

### Tracks

Work is sized first, so small things stay small.

| Track | When | What you type |
|---|---|---|
| **Q** quick fix | Config, docs, chores, a bug with a clear cause | `/evident:change <request>` → merge |
| **S** standard feature | A new feature; a change to screen flow, API or data format | `/evident:change` → (new session) `/evident:build` → `/evident:finish` |
| **E** exploration | Design, a feature whose direction is open | `/evident:change` → pick a prototype → continue as S |
| **N** new service | A new repository, or a repo with no check commands | `/evident:service <description>` → roadmap → S for each item |

## Why

- **Agents grade their own homework.** A prompt that says "be honest about test results" is a request, not a check. Evident moves each claim into a file a script wrote.
- **The author should not be the judge.** The session that writes the tests does not implement. The implementer cannot edit tests or commit. The reviewer never saw the implementation conversation.
- **Evidence belongs to a commit.** A green check on an older commit says nothing about the one you are merging.
- **Boring on purpose.** Standard-library Python, plain files in your repository. The same checks run in CI, or for a teammate who has never installed the plugin.

## Is it for you?

**A good fit** if you build a service with Claude Code that has to keep working: payments, permissions, data migrations, integrations. You have (or want) tests, and you have been told "all tests pass" when they did not.

**Not a fit** for a throwaway script, a prototype you will delete, work without a git repository, or work with nothing a command can check. Evident adds steps, and they only pay for themselves when a wrong merge is expensive.

## How it compares

This compares approaches, not specific projects. Evident borrows a lot from them: spec first, small slices, test-driven development.

| | Plain Claude Code | Prompt-only workflow (skills, CLAUDE.md rules) | Evident |
|---|---|---|---|
| Who says the tests pass | The agent | The agent | A script, in a file tied to the commit |
| "Failing test first" | Not checked | An instruction | The script runs the test and refuses to start if it passes |
| Implementer edits the tests | Possible | Told not to | Blocked by a hook, and fails the check afterwards |
| Review | Same context | Often the same context | Separate read-only subagent that works from files |
| Works without the agent | n/a | No | Yes. The scripts are plain Python in your repo |

## Reference

<details>
<summary><b>Configuration</b> (<code>.claude/evident.json</code>)</summary>

<br>

`/evident:init` drafts this file. The template is `.claude/evident/templates/evident.json`.

| Key | Meaning |
|---|---|
| `check` | Check steps: name, command, optional `cwd`, `services`, `timeout_s`. OS-specific commands as `{"windows": [...], "posix": [...]}` |
| `services` | Apps and stubs to start before a step, with the URL that shows they are ready |
| `protected_paths` | Globs the implementer must not change. `evident.json` itself is always protected |
| `forbidden_strings` | Strings Codex must not use in a command (secret file names, production options). Matched as whole words |
| `git_block` | Git commands reserved for the human. The plugin's hook blocks them |
| `models`, `effort` | Model choices and defaults for the implementer and reviewer. Claude models as aliases (`opus`, `sonnet`, `haiku`, `fable`) |
| `code_review_level` | Level passed to `/code-review` on the Q track |
| `merge_record` | `pr` or `merge_commit` |
| `docs` | Locations of the glossary, ADRs, security notes, product and roadmap documents, and the two wikis. Leave out what you do not use |

</details>

<details>
<summary><b>Models and effort</b></summary>

<br>

The defaults assume Claude Opus as the main model.

| Role | Model | Effort | Why |
|---|---|---|---|
| Main session (spec, tests, reading diffs, judgement) | `opus` | `high` | Most of the judgement happens here |
| Implementer | `opus` | `medium` | A narrow job: the spec and the tests already exist |
| Reviewer | `opus` | `high` | A missed defect is expensive |

These are starting points and were not benchmarked. An implementer and a reviewer on the same model can miss the same thing. For important changes, implement with Codex or `sonnet` and review with `opus`.

</details>

<details>
<summary><b>Optional skills from elsewhere</b></summary>

<br>

Evident calls these skills from [`mattpocock/skills`](https://github.com/mattpocock/skills) when they are installed and falls back to a built-in procedure when they are not: `grilling` and `domain-modeling` (the alignment interview), `diagnosing-bugs` (Q-track bugs), `prototype` (E track).

```bash
npx skills add mattpocock/skills -g -y -s grilling -s domain-modeling -s diagnosing-bugs -s prototype
```

Do not install that repository's `code-review` skill alongside Evident: the Q track uses Claude Code's built-in `/code-review`, and the names collide.

</details>

<details>
<summary><b>Repository layout</b></summary>

<br>

```
.claude-plugin/         plugin.json, marketplace.json
skills/                 init, change, build, finish, service
agents/implementer.md   the implementer (evident:implementer)
agents/reviewer.md      the read-only reviewer (evident:reviewer)
hooks/hooks.json        registers the one guard hook
evident/check.py        runs checks, starts and stops services, writes output, --verify
evident/impl_check.py   checks around the implementer call
evident/review_pack.py  material for the reviewer
evident/codex_dev.py    Codex call (usage threshold, forbidden strings, actual model, --resume)
evident/init.py         setup helper used by /evident:init
evident/hooks/          plugin_guard.py and the two rule sets it applies
evident/templates/      evident.json, spec, log, merge record, product, roadmap, wiki pages
evident/tests/          regression tests for the scripts
examples/demo.py        the four checks in a throwaway repository
.github/                CI workflow, issue template
```

`/evident:init` copies `evident/` without `hooks/` and `tests/` into `.claude/evident/` of your project.

</details>

## Requirements

- A git repository with test or build commands. If there are none, `/evident:service` builds that foundation first
- Claude Code 2.1.292 or later
- Python 3.10 or later, as `python` or `python3`. Your project can be in any language; Python only runs the scripts
- On Windows: Git for Windows. The hook runs through bash
- Codex CLI, only if you want Codex as an implementer

## FAQ

**Do I need Codex?**
No. The `evident:implementer` subagent is the default. Codex is a second implementer you can pick per change.

**Does it only work for Python projects?**
No. A check is any command you configure: `npm test`, `cargo test`, `gradlew check`, a linter, an end-to-end run.

**Why are the scripts copied into my repository?**
So the evidence does not depend on the plugin. CI, or a teammate without Claude Code, runs the same `check.py` and gets the same result.

**Does it cost more tokens than just asking Claude?**
Yes, on the S track: a separate session for the spec, an implementer call per slice and one reviewer call. That is the price of an author who is not the judge. Small work goes through the Q track, which is a single session. I have not measured the difference.

**Can the agent get around the hook?**
Yes. The hook does not see git called from inside a script, or a file changed through shell redirection. That is why the hook is only the first line: `impl_check.py end` compares the repository before and after the implementer ran, and that comparison decides.

**What does it not do?**
It does not make your spec right, design your UI, or deploy. It makes sure that what the spec's tests say is what the merged commit does.

**Does it send anything anywhere?**
No telemetry. The scripts make no network requests except polling the service URLs you configure. Codex is called only when you choose it as the implementer.

## Troubleshooting

- **`/evident:init` is not recognized.** The plugin is not enabled in this session. Check `/plugin`.
- **The hook blocks nothing.** It needs `bash` and `python` (or `python3`) on `PATH`; without them it blocks nothing. On Windows, install Git for Windows.
- **`check.py --verify` says `invalid`.** Something changed after the last check: a new commit, an uncommitted file, or the config. Run `check.py` again on the commit you want to merge.
- **`impl_check.py start` refuses to start.** The test you named already passes, the command was not found, or the string given to `--red-expect` is not in the output. Fix the test, not the flag.
- **A script cannot find its config.** Run `/evident:init`. A script run outside a git repository stops with a message saying so.

## Status

I would rather you know this before you rely on it.

- **Script tests**: 81 regression tests pass in CI on Windows, macOS and Linux, with Python 3.10 and 3.12 (first green run 2026-12-15). They run the real scripts in temporary git repositories, and the demo runs in the same job. One test, a repository path with Korean characters, is skipped where the console code page cannot show it; it passes on a Korean Windows machine.
- **The plugin in a real session** (Claude Code 2.1.345, 2026-12-15, loaded with `--plugin-dir` into a throwaway repository, non-interactive):
  - `claude plugin validate` passes.
  - The hook blocked `git -C . push` in the main session.
  - The hook blocked a `git commit` attempted inside the implementer subagent, and no commit was created. This was observed before the plugin got its current name; after the rename the subagent declined to attempt the commit at all, so the hook was re-checked by feeding it the same input directly.
  - `/evident:init` ran and set the repository up.
- **Install from GitHub**: `claude plugin install evident@evident` from the `bung-dev/evident` marketplace installed the current commit (2026-12-15, while the repository was still private).
- **Not done yet**: an interactive session, and a full `/evident:change` → `/evident:build` → `/evident:finish` run with these English texts.
- **Real use**: Evident is the English edition of a workflow I use daily in Korean. That original has been through one real change on a production codebase and through every track in throwaway repositories, including a real Codex call.

### Roadmap

- A measured comparison: planted defects caught with and without Evident
- A full change → build → finish run from a marketplace install

## Contributing

If you can make a check pass without the thing it checks being true, that is the most useful bug report there is. Open an issue with the command and the output. The ground rules are in [CONTRIBUTING.md](CONTRIBUTING.md), and changes are listed in [CHANGELOG.md](CHANGELOG.md).

```bash
python -m unittest discover -s evident/tests
```

The tests take a few minutes; each one creates its own temporary repository.

## Acknowledgements

- [`mattpocock/skills`](https://github.com/mattpocock/skills) for the interview, diagnosis and prototype skills Evident can call.
- Spec-driven and test-driven development, which Evident does not replace. It checks that they happened.

## Spread the word

If Evident caught something for you, a star helps other people find it.

<p>
  <a href="https://github.com/bung-dev/evident/stargazers"><img src="https://img.shields.io/badge/Star_on_GitHub-181717?logo=github&amp;logoColor=white" alt="Star on GitHub"></a>
  <a href="https://twitter.com/intent/tweet?text=Your%20coding%20agent%20says%20the%20tests%20pass.%20Evident%20makes%20it%20prove%20it.&amp;url=https%3A%2F%2Fgithub.com%2Fbung-dev%2Fevident"><img src="https://img.shields.io/badge/Share_on_X-000000?logo=x&amp;logoColor=white" alt="Share on X"></a>
  <a href="https://www.reddit.com/submit?url=https%3A%2F%2Fgithub.com%2Fbung-dev%2Fevident&amp;title=Your%20coding%20agent%20says%20the%20tests%20pass.%20Evident%20makes%20it%20prove%20it."><img src="https://img.shields.io/badge/Share_on_Reddit-FF4500?logo=reddit&amp;logoColor=white" alt="Share on Reddit"></a>
  <a href="https://news.ycombinator.com/submitlink?u=https%3A%2F%2Fgithub.com%2Fbung-dev%2Fevident&amp;t=Your%20coding%20agent%20says%20the%20tests%20pass.%20Evident%20makes%20it%20prove%20it."><img src="https://img.shields.io/badge/Share_on_Hacker_News-F0652F?logo=ycombinator&amp;logoColor=white" alt="Share on Hacker News"></a>
  <a href="https://www.linkedin.com/sharing/share-offsite/?url=https%3A%2F%2Fgithub.com%2Fbung-dev%2Fevident"><img src="https://img.shields.io/badge/Share_on_LinkedIn-0A66C2" alt="Share on LinkedIn"></a>
</p>

<sub><b>Topics:</b> <a href="https://github.com/topics/claude-code">claude-code</a> · <a href="https://github.com/topics/claude-code-plugin">claude-code-plugin</a> · <a href="https://github.com/topics/claude-code-plugins">claude-code-plugins</a> · <a href="https://github.com/topics/claude-code-skills">claude-code-skills</a> · <a href="https://github.com/topics/claude-skills">claude-skills</a> · <a href="https://github.com/topics/claude-code-hooks">claude-code-hooks</a> · <a href="https://github.com/topics/agent-skills">agent-skills</a> · <a href="https://github.com/topics/ai-agents">ai-agents</a> · <a href="https://github.com/topics/coding-agents">coding-agents</a> · <a href="https://github.com/topics/agentic-coding">agentic-coding</a> · <a href="https://github.com/topics/ai-coding">ai-coding</a> · <a href="https://github.com/topics/vibe-coding">vibe-coding</a> · <a href="https://github.com/topics/claude">claude</a> · <a href="https://github.com/topics/anthropic">anthropic</a> · <a href="https://github.com/topics/codex">codex</a> · <a href="https://github.com/topics/tdd">tdd</a> · <a href="https://github.com/topics/test-driven-development">test-driven-development</a> · <a href="https://github.com/topics/spec-driven-development">spec-driven-development</a> · <a href="https://github.com/topics/code-review">code-review</a> · <a href="https://github.com/topics/developer-tools">developer-tools</a></sub>

## License

[MIT](LICENSE)
