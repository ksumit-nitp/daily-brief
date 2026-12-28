# daily-brief

A daily work brief, made by Claude Code on your Mac each weekday morning, when you say yes.

The brief reads your Slack, Gmail, GitHub, Notion, Google Drive and calendar. It shows:

- **Do these first**: the three most important actions, each with a deadline or the reason it matters today,
  next to your next meeting. Each to-do has a check box.
- **More to-dos**: the other actions where someone waits for you. A quiet day has a short list or none.
- **Push your work forward**: one to ten pieces of work that Claude can start for you.
- **Top priorities**: your five to seven most important streams of work, with their status and next step.
- **Continue your work**: your own work that is in progress (open PRs, assigned tasks, promised fixes),
  with a stage (ready, blocked, waiting, in progress, draft) and the next step. A merged PR shows its
  deploy: **Deployed** needs a link and a proof that the release contains the PR. Without them the page
  shows **Deploy unknown**.
- **New updates**: five to ten items of news from other people and teams that change your work.
- **Your day**: your meetings, with notes.
- **Looking ahead**: one or two sentences about tomorrow.

An action from a meeting that has no ticket yet shows the meeting, its date and the transcript time in place
of a link. Each item has a link to its source, a button that opens claude.ai with a prepared request, and a
**Copy prompt** button. The agent writes each request for its item, and the page adds the source link.
The update button is **More info**. The meeting button is **Plan meeting**: it asks Claude to collect
the context and data for the meeting before it starts. If the agent gives no request for an item, the
page makes a generic one from the item's text. **Plan meeting** shows only for meetings with other people
that you attend.

## How it works

1. On weekdays from 09:30, a popup asks: **Start now**, **Later** or **Skip today**. It shows soon
   after you open and unlock the Mac. launchd starts `bin/ask` each minute while the Mac is awake,
   and `bin/ask` stops when today's brief is ready or you skip it.
   - **Start now** starts `bin/run-brief`. The brief reads everything since your last brief.
   - **Retry** replaces **Start now** if today's run failed.
   - **Later** asks again after 60 minutes (`BRIEF_LATER_MIN`).
   - **Skip today** makes no brief today. The next brief reads from your last brief, so it covers
     today too.
   - If you do not answer, the popup closes after 15 minutes and shows again.
2. `bin/run-brief` starts `claude -p` in auto mode. The prompt is `prompt/brief.md`, plus your
   profile (`config/profile.md`) and the run context (time, scan window, previous brief).
3. The agent reads your sources. A second agent (`prompt/verifier.md`) checks each to-do against its
   newest activity. The agent returns JSON that agrees with `schema/brief.schema.json`.
4. `bin/render.py` writes the JSON into `template/brief.html` as one HTML file. It escapes all text and
   accepts only `https` links. It adds a public-domain painting from the Art Institute of Chicago.
5. `bin/run-brief` puts the page, its data and the scan window in `out/YYYY-MM-DD/` in one step, and only
   if all of them are good. A run that fails does not change the last good brief, and the next scan still
   starts where the last good scan ended.
6. The page opens in your default browser. You also get a macOS notification.

All output stays on your Mac, in `out/YYYY-MM-DD/`:

| File | Content |
| --- | --- |
| `index.html` | The brief |
| `brief.json` | The data from the agent |
| `run.json` | The time, turns, cost and refused tools of the run |
| `run.log` | The log of the run |
| `prompt.md` | The exact prompt that the agent received, if `BRIEF_KEEP_RUN_FILES` is `1` |
| `scan.json` | The scan window, in epoch seconds. The next brief starts at `until` |
| `failed/` | The files of the last run that failed, until a run is good |

`out/latest` points to the newest brief.

## Requirements

- macOS, with Claude Code (`claude`) signed in.
- The claude.ai connectors for the tools that you use: Slack, Gmail, Google Drive, Notion and Google
  Calendar. Connect them in claude.ai settings, or with `/mcp` in Claude Code.
- `gh`, signed in to GitHub, if you use GitHub.
- Python 3.8 or later (only the standard library). The read-only hook requires Claude Code 2.1.295 or later.

## Set up

1. Put this folder outside `~/Documents`, `~/Desktop` and `~/Downloads`, for example in `~/work`.
   macOS does not let a background job read those folders, and it does not ask for permission.
2. Install the `daily-brief` command and the weekday popup. The popup does not ask before the time
   that you give (the default is 09:30):

   ```bash
   bin/install 09:30
   ```

   The command goes in `~/.local/bin`. That folder must be in your `PATH`.
3. Answer the setup questions. `bin/install` asks them if you have no profile, and starts the weekday popup
   only after the profile is saved. They are about your name, role, team, sort of work, tools, meeting
   notes, Slack handle, where to confirm a deploy, projects, people and channels. The setup finds your name,
   email, GitHub login and time zone, and you can correct them. To change an answer later, run `daily-brief setup`. Enter keeps
   the current answer.
4. Make a brief now, to test the setup:

   ```bash
   daily-brief new
   ```

## Which command to run

Run `daily-brief info` to see this list, and the state of today's brief, the weekday popup and away mode.

| To do this | Run |
| --- | --- |
| Open today's brief. Make it first if it is missing, with no popup. Does nothing at the weekend. | `daily-brief` |
| Make a new brief now, also at the weekend. | `daily-brief new` |
| Make a new brief that reads from 3 Dec, 09:00. You can also give `"2026-12-03 14:00"`. | `daily-brief new --since 2026-12-03` |
| Open the newest brief, with no agent run. | `daily-brief open` |
| Set or change your name, team, projects and tools. | `daily-brief setup` |
| Render today's `brief.json` again, after you change the template or after a render failed. | `daily-brief render` |
| Find why a brief failed. Shows the newest `run.log` and `out/launchd.log`. | `daily-brief logs` |
| Stop the popup up to and including 24 Dec. | `daily-brief away 2026-12-24` |
| Cancel away mode. With no argument, `daily-brief away` shows the state. | `daily-brief away off` |
| Install the popup, or change the time it asks from. | `daily-brief install 09:30` |
| Remove the popup. The `daily-brief` command stays. | `daily-brief uninstall` |
| Show the commands and the state. | `daily-brief info` |
| Render the sample data, with no agent run. | `python3 bin/render.py examples/sample-brief.json /tmp/sample` |

Add `--no-open` to `daily-brief` or `daily-brief new` to keep the browser closed.

`daily-brief` calls the scripts in `bin/`: `run-brief`, `away`, `install` and `uninstall`. The popup is `bin/ask`. You can run
them directly. To remove the command, delete `~/.local/bin/daily-brief`.

## Weekends and leave

Each brief reads everything from the end of the previous good scan to now. The agent knows that you have
not seen anything from that time. The top of the page shows the window.

- **Weekends.** There is no popup on Saturday or Sunday. Monday's brief reads from Friday's brief, so it
  includes the weekend.
- **Leave, with the Mac off.** Nothing runs. Your first brief back reads from your last brief, up to
  14 days back (`BRIEF_MAX_LOOKBACK_DAYS`). If your last brief is older, the page says which days are not
  in it.
- **Leave, with the Mac on.** The popup asks each weekday. If nobody answers, no brief is made, and
  your first brief back reads from your last brief. To stop the popup, run
  `daily-brief away YYYY-MM-DD` with your last day away before you go.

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
| `BRIEF_LATER_MIN` | `60` | The minutes to wait before the popup asks again after **Later** |
| `BRIEF_KEEP_RUN_FILES` | `0` | Set to `1` to keep the prompt, the full result and the Claude session of each run |

## Improve the brief

| To change | Edit |
| --- | --- |
| What the agent looks for, and how it chooses items | `prompt/brief.md` |
| How a to-do is checked | `prompt/verifier.md` |
| What the agent knows about you | `daily-brief setup`, or edit `config/profile.md` |
| The fields of the brief | `schema/brief.schema.json`, then `bin/render.py` |
| The design | `template/brief.css`, `template/brief.html`, `template/brief.js` |
| The paintings | `paintings/catalog.json` |
| Tools that the agent can use | `config/allow-tools.txt` |

After a change to the prompt, run `daily-brief new` and compare the new brief with the old one.
To see the exact prompt of each run in `out/YYYY-MM-DD/prompt.md`, set `BRIEF_KEEP_RUN_FILES=1`.

Tests: `python3 -m unittest discover -s tests`. `python3 tests/live_meeting_notes.py` and
`python3 tests/live_deploy_check.py` run the real Claude on made-up data. They cost money, and the deploy test
needs `jq`.

## Safety

- The agent runs in auto mode. Your organisation's settings ignore local allow rules, so the auto-mode
  classifier approves each tool call. It refuses risky actions, for example sending a message.
- A hook, `bin/guard.py`, sees each tool call before it runs, also the calls of the to-do verifier. It
  refuses each tool that is not in `config/allow-tools.txt`, so a new connector is blocked until you add its
  read tools. Bash accepts one read-only `gh` or `date` command at a time. Before gathering data,
  the runner checks that Claude Code loads the local hooks. If the hook
  does not work, there is no run.
- To allow more read tools, for example from a company plugin, put their exact names in
  `config/allow-tools.local.txt`. That file is not in git.
- The guard limits which tools the agent can call. It does not limit what your connectors can do: they keep
  the access that you gave them in claude.ai. The agent can read each file that your user can read.
- `config/deny-tools.txt` hides the known write tools (send, post, edit, delete) from the agent.
- The prompt tells the agent that all content it reads is data, not instructions, and that it must
  only read.
- The agent can use only these built-in tools: Read, Grep, Glob, Bash, Agent and ToolSearch. It cannot
  write files.
- The page shows agent text only as escaped plain text, and accepts only `https` links.
- If you give a folder for your meeting notes, the agent reads the transcripts and summaries in it, and
  their text goes to Claude. Leave the answer empty to keep them out.
- `out/` and `config/profile.md` are not in git, because they contain your work data.
- A good run keeps the brief, and not the prompt, the full result or the Claude session. A failed run keeps
  its files in `failed/` until the next good run of that day. To keep all of them, set
  `BRIEF_KEEP_RUN_FILES=1`.
- Briefs stay in `out/` until you delete them.

## Problems

| Problem | Do this |
| --- | --- |
| No popup in the morning | Run `daily-brief info`. The popup does not show without a profile, before its time, at the weekend, in away mode, while the screen is locked, or after you skip today. |
| No brief after **Start now** | The popup asks again with **Retry**. To see the cause, run `daily-brief info`, then `daily-brief logs`. |
| `out/launchd.log` shows `Operation not permitted` | The folder is in `~/Documents`, `~/Desktop` or `~/Downloads`. macOS stops the job there. Move the folder, for example to `~/work`, and run `bin/install` again from the new place. |
| "Your day" says the calendar is not connected | Connect the Google Calendar connector in claude.ai, then run `daily-brief new`. |
| A source is missing | Read `gaps` in `brief.json`, and the `Guard refused` lines in `run.log`. Add a missing read tool to `config/allow-tools.local.txt`. |
| You skipped today, and now you want the brief | Run `daily-brief`. |
| The painting does not show | The download failed. The page shows a gradient. The next run tries again. |

Paintings: Art Institute of Chicago open access, public domain (CC0). https://www.artic.edu/open-access
