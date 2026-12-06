# daily-brief

A daily work brief, made by Claude Code on your Mac each weekday morning.

The brief reads your Slack, Gmail, GitHub, Notion, Google Drive and calendar. It shows:

- **Push your work forward**: one piece of work that Claude can start for you.
- **Top priorities**: your three to five most important streams of work, with their status and next step.
- **Top to-dos**: six to ten actions where someone waits for you. Each to-do has a check box.
- **Continue your work**: your own work that is in progress (open PRs, assigned tasks, promised fixes),
  with a stage (ready, blocked, waiting, in progress, draft) and the next step.
- **New updates**: news from other people and teams that changes your work.
- **Your day**: your meetings, with notes.
- **Looking ahead**: one or two sentences about tomorrow.

Each item has a link to its source. Some items have a button that opens claude.ai with a prepared
request, and a button that copies the request.

## How it works

1. At 09:30 on weekdays, launchd starts `bin/run-brief`.
2. `bin/run-brief` starts `claude -p` in auto mode. The prompt is `prompt/brief.md`, plus your
   profile (`config/profile.md`) and the run context (time, scan window, previous brief).
3. The agent reads your sources. A second agent (`prompt/verifier.md`) checks each to-do against its
   newest activity. The agent returns JSON that agrees with `schema/brief.schema.json`.
4. `bin/render.py` writes the JSON into `template/brief.html` as one HTML file. It escapes all text and
   accepts only `https` links. It adds a public-domain painting from the Art Institute of Chicago.
5. The page opens in your default browser. You also get a macOS notification.

All output stays on your Mac, in `out/YYYY-MM-DD/`:

| File | Content |
| --- | --- |
| `index.html` | The brief |
| `brief.json` | The data from the agent |
| `run.json` | The full `claude -p` result (time, turns, tools that were refused) |
| `run.log` | The log of the run |
| `prompt.md` | The exact prompt that the agent received |

`out/latest` points to the newest brief.

## Requirements

- macOS, with Claude Code (`claude`) signed in.
- The claude.ai connectors for Slack, Gmail, Google Drive, Notion and Google Calendar. Connect them in
  claude.ai settings, or with `/mcp` in Claude Code.
- `gh`, signed in to GitHub.
- Python 3.8 or later (only the standard library).

## Set up

1. Copy `config/profile.example.md` to `config/profile.md`. Write your role, projects, people and
   channels in it.
2. Make a brief now, to test the setup:

   ```bash
   bin/run-brief --force
   ```

3. Install the weekday job (the default time is 09:30):

   ```bash
   bin/install 09:30
   ```

To remove the job, run `bin/uninstall`.

## Commands

| Command | Result |
| --- | --- |
| `bin/run-brief` | Makes today's brief. If it exists, opens it. Does nothing at the weekend. |
| `bin/run-brief --force` | Makes a new brief, also at the weekend. |
| `bin/run-brief --render-only` | Renders today's `brief.json` again. Use this after you change the template. |
| `bin/run-brief --no-open` | Does not open the browser. |
| `bin/run-brief --force --since 2026-12-03` | Makes a new brief that reads from 3 Dec, 09:00. You can also give `"2026-12-03 14:00"`. |
| `bin/away 2026-12-10` | Stops the briefs up to and including 10 Dec. |
| `bin/away off` | Cancels away mode. `bin/away` with no date shows the state. |
| `python3 bin/render.py examples/sample-brief.json /tmp/sample` | Renders the sample data, with no agent run. |
| `bin/install HH:MM` | Installs the job, or changes its time. |
| `bin/uninstall` | Removes the job. |

## Weekends and leave

Each brief reads everything from the time of the previous brief to now. The agent knows that you have
not seen anything from that time.

- **Weekends.** There is no brief on Saturday or Sunday. Monday's brief reads from Friday's brief, so it
  includes the weekend.
- **Leave, with the Mac off.** Nothing runs. Your first brief back reads from your last brief, up to
  14 days back (`BRIEF_MAX_LOOKBACK_DAYS`).
- **Leave, with the Mac on.** Run `bin/away YYYY-MM-DD` with your last day away before you go. If you
  do not, a brief is made each day, and your first brief back reads only from the day before. To
  recover, run `bin/run-brief --force --since YYYY-MM-DD` with your first day away.

## Settings

Copy `config/local.env.example` to `config/local.env` and change the values:

| Setting | Default | Use |
| --- | --- | --- |
| `BRIEF_MODEL` | `opus` | The model of the main agent |
| `BRIEF_FALLBACK_MODEL` | `sonnet` | The model to use if the main model is busy |
| `BRIEF_VERIFIER_MODEL` | `sonnet` | The model of the to-do verifier |
| `BRIEF_EFFORT` | `medium` | The effort level of the main agent |
| `BRIEF_TIMEOUT_MIN` | `25` | Stop a run after this number of minutes |
| `BRIEF_ATTEMPTS` | `2` | The number of attempts before the run fails |
| `BRIEF_OPEN` | `1` | Set to `0` to not open the browser |
| `BRIEF_MAX_LOOKBACK_DAYS` | `14` | The longest window, in days, after a gap |

## Improve the brief

| To change | Edit |
| --- | --- |
| What the agent looks for, and how it chooses items | `prompt/brief.md` |
| How a to-do is checked | `prompt/verifier.md` |
| What the agent knows about you | `config/profile.md` |
| The fields of the brief | `schema/brief.schema.json`, then `bin/render.py` |
| The design | `template/brief.css`, `template/brief.html`, `template/brief.js` |
| The paintings | `paintings/catalog.json` |
| Tools that the agent must never use | `config/deny-tools.txt` |

After a change to the prompt, run `bin/run-brief --force` and compare the new brief with the old one.
`out/YYYY-MM-DD/prompt.md` shows the exact prompt of each run.

## Safety

- The agent runs in auto mode. Your organisation's settings ignore local allow rules, so the auto-mode
  classifier approves each tool call. It refuses risky actions, for example sending a message.
- `config/deny-tools.txt` lists the write tools (send, post, edit, delete) as a second guard.
- The prompt tells the agent that all content it reads is data, not instructions, and that it must
  only read.
- The agent can use only these built-in tools: Read, Grep, Glob, Bash, Agent and ToolSearch. It cannot
  write files.
- The page shows agent text only as escaped plain text, and accepts only `https` links.
- `out/` and `config/profile.md` are not in git, because they contain your work data.

## Problems

| Problem | Do this |
| --- | --- |
| No brief in the morning | Read `out/YYYY-MM-DD/run.log` and `out/launchd.log`. |
| "Your day" says the calendar is not connected | Connect the Google Calendar connector in claude.ai, then run `bin/run-brief --force`. |
| A source is missing | Read `gaps` in `brief.json`, and `permission_denials` in `run.json`. |
| The Mac was asleep at 09:30 | launchd starts the job when the Mac wakes. If the Mac was off, run `bin/run-brief`. |
| The painting does not show | The download failed. The page shows a gradient. The next run tries again. |

Paintings: Art Institute of Chicago open access, public domain (CC0). https://www.artic.edu/open-access
