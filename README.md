# daily-brief

A daily work brief, made by Claude Code on your Mac each weekday morning, when you say yes.

The brief reads your Slack, Gmail, GitHub, Notion, Google Drive and Google Calendar. You choose which of them
it uses. It has three sections:

- **Today**: every action that needs you now, checked and ranked. The three most important are under **Do first**.
  The others are in groups: **Reply and confirm**, **Review**, **Pick up** and **Follow up**. The page shows up to 30
  actions, and more than that are behind a count. Each one says why it matters now, and how long a person waits
  ("Waiting since 5 Mar"). Next to them are your meetings. When no meeting is left today, you see those of the
  next working day. **Expand all** opens all groups and projects, and the actions after the first 30. To
  open each page that way, set `BRIEF_VIEW=expanded` (see Settings).
- **My work**: the work that you own and that nobody waits for today, in one group for each project, with
  its state, blocker and next step. Eight projects show, and the others are behind a count. At most three
  projects are open: those with a blocker, a stopped deploy or a change. The others are folded. A merged
  PR shows its deploy: **Deployed** needs a link and a proof that the release contains the PR. Without
  them the page shows **Deploy unknown**.
- **What changed**: at most five items of news from other people, each with the reason that it matters to you.

The top of **Today** shows the time that the brief covers and each source that it could not read.

**Each task is on the page once.** The agent joins the Slack thread, the PR and the ticket of one task into one
item with all its links. The page itself never removes an item. If two items still have the same task name, or two
sections name the same PR or ticket, all of them stay, and the end of the page lists them as a possible repeat.

Each item has its evidence: a link, or the meeting, its date and the transcript time. Each item also has a
button that opens a new Claude chat with a prepared request, for example **Draft the reply with Claude**, and a
**Copy prompt** button. You read the request in the chat before you send it. The button of an update is
**More info**. **Plan meeting** asks Claude to collect the context for a meeting, and shows only for meetings
with other people that you attend.

**Done and Snooze.** Only actions have a check box and a **Snooze** menu. The next brief knows what you clicked:

- **Done**: the action stays out, also when its title, its rank or its links change, and when a board still shows it
  as open. It comes back for new work after the page that you marked, such as a follow-up request or a changed
  deadline. The page then says **Open again** and why.
- **Snooze**: the action stays out until the day that you choose, also when there is news. On that day you see it
  again, or the end of the page says why it is closed.
- The end of the page names what you do not see: a snoozed action until its day, a done action on the first page after
  your click, and each action or piece of work of your last page that is not on this one, for example because it is
  finished or now part of another item. **Show it in the next brief** brings it back.
- If the brief is not sure that two actions are the same, or if a done action still comes back after a week, it shows
  the action with a note.

**The rules follow your role.** Your answers in the setup decide which rules the agent gets:

| Your work | What the brief adds |
| --- | --- |
| You build | Your PRs, checks, deploys, reviews and tasks. Everybody gets these rules. |
| You lead people | Work that you gave to others, what blocks them, and decisions that wait for you (`prompt/lead.md`) |
| You own a product | Launch dates, parts that are late or have no owner, and open decisions (`prompt/product.md`) |

You can have more than one. The brief writes about the work of other people, and never judges a person.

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
2. `bin/run-brief` starts `claude -p` in auto mode. The prompt is `prompt/brief.md`, plus the rules for your role,
   your profile (`config/profile.md`) and the run context (time, scan window, previous brief).
3. The agent reads your sources and joins what is the same task. A second agent (`prompt/verifier.md`) checks
   each action against its newest activity. The agent returns JSON that agrees with `schema/brief.schema.json`.
4. `bin/marks.py` takes out the actions that you marked as done or snoozed. `bin/tasks.py` finds possible
   repeats. `bin/render.py` writes the JSON into `template/brief.html` as one HTML file. It escapes all text and
   accepts only `https` links. It adds a public-domain painting from the Art Institute of Chicago.
5. `bin/run-brief` puts the page, its data and the scan window in `out/YYYY-MM-DD/` in one step, and only
   if all of them are good. A run that fails does not change the last good brief, and the next scan still
   starts where the last good scan ended. If Claude reports an error after the brief is complete, the brief is kept.
6. The page opens in your default browser. You also get a macOS notification.
7. When you click **Done** or **Snooze**, the page sends it to `bin/marks-server` on your Mac, which saves it in
   `out/.marks.json`. launchd starts this program for the first click, and it stops after a quiet minute.

All output stays on your Mac, in `out/YYYY-MM-DD/`:

| File | Content |
| --- | --- |
| `index.html` | The brief |
| `brief.json` | The data from the agent |
| `run.json` | The turns, the cost (in total and for each model) and the refused tools of the run |
| `run.log` | The log of the run |
| `prompt.md` | The exact prompt that the agent received, if `BRIEF_KEEP_RUN_FILES` is `1` |
| `scan.json` | The scan window and the time that the run finished, in epoch seconds, with the model, the effort and the cost. The next brief starts at `until`. `unread` has each source that is not fully read, with its first missed time, and `missing` says which part. `tools` and `notes` say which sources your profile named |
| `failed/` | The files of the last run that failed, until a run is good |

`out/latest` points to the newest brief. `out/.marks.json` has the actions that you marked as done or snoozed, for 90
days. `out/.marks-server.json` has the port and the token that the page uses to save them.

## Requirements

- macOS, with [Claude Code](https://code.claude.com/docs/en/setup) (`claude`) signed in.
- Each run uses your Claude plan or credit. A run on a busy day can cost more than $10. The end of each page
  shows the cost of its run, and `daily-brief costs` shows the cost of each brief that you have. A run that failed, or
  that a later run of the same day replaced, is not in that list. An attempt that the time limit stopped reports no
  cost, so it is not in the sum.
- The claude.ai connectors for the tools that you use: Slack, Gmail, Google Drive, Notion and Google
  Calendar. Connect them in claude.ai settings, or with `/mcp` in Claude Code.
- `gh`, signed in to GitHub, if you use GitHub.
- Python 3.8 or later (only the standard library). The read-only hook requires Claude Code 2.1.295 or later.

## Set up

1. Get the code. Put the folder outside `~/Documents`, `~/Desktop` and `~/Downloads`: macOS does not let a
   background job read those folders, and it does not ask for permission.

   ```bash
   git clone https://github.com/ksumit-nitp/daily-brief.git ~/work/daily-brief
   cd ~/work/daily-brief
   ```
2. Install the `daily-brief` command, the weekday popup, and the small program that saves **Done** and **Snooze**. The
   popup does not ask before the time that you give (the default is 09:30):

   ```bash
   bin/install 09:30
   ```

   The command goes in `~/.local/bin`. That folder must be in your `PATH`.
3. Answer the setup questions. `bin/install` asks them if you have no profile, and starts the weekday popup
   only after the profile is saved.
   - One screen shows the name, email and time zone that the setup found. Press Enter, or correct them.
   - Six questions ask for your role, sort of work, tools, top projects, people and, if you want, meeting notes.
   - The setup asks for a Slack ID, a GitHub login or a Notion board only when you use that tool.
   - If you say at the second question that you lead people or own a product, the setup asks one more question about
     that. Your title gives the suggestion in `[ ]`, and your answer decides. A list of people or launches that you
     keep there also gives you its rules, and `-` removes them.

   To change an answer later, run `daily-brief setup` again. Enter keeps the current answer, and `-` clears an
   optional one. If you write the profile by hand, put `hands-on work`, `lead people` or `own a product` in `Work`,
   with commas around each of them. To add your team, task boards, duties, Slack channels, the place where deploys are
   confirmed, or things to ignore, run `daily-brief setup --more`.
4. Make a brief now, to test the setup:

   ```bash
   daily-brief new
   ```

To get a new version, run `git pull` in the folder. If the notes of the new version ask for it, run
`bin/install` again. Without a time, it keeps the time that you have.

## Which command to run

Run `daily-brief info` to see this list, and the state of today's brief, the weekday popup and away mode.

| To do this | Run |
| --- | --- |
| Open today's brief. Make it first if it is missing, with no popup. Does nothing at the weekend. | `daily-brief` |
| Make a new brief now, also at the weekend. | `daily-brief new` |
| Make a new brief that reads from 3 Dec, 09:00. You can also give `"2026-12-03 14:00"`. | `daily-brief new --since 2026-12-03` |
| Open the newest brief, with no agent run. | `daily-brief open` |
| Set or change your role, tools, projects and people. | `daily-brief setup` |
| Add your team, task boards, duties, channels, deploys and things to ignore. | `daily-brief setup --more` |
| Render today's `brief.json` again, after you change the template or after a render failed. | `daily-brief render` |
| Find why a brief failed. Shows the newest `run.log` and `out/launchd.log`. | `daily-brief logs` |
| Show the cost and the time of each brief, with the averages of quiet and crowded days. | `daily-brief costs` |
| Stop the popup up to and including 24 Dec. | `daily-brief away 2026-12-24` |
| Cancel away mode. With no argument, `daily-brief away` shows the state. | `daily-brief away off` |
| Install the popup and the program that saves Done and Snooze, or change the time that the popup asks from. | `daily-brief install 09:30` |
| Remove both of them. The `daily-brief` command stays. | `daily-brief uninstall` |
| Show the commands and the state. | `daily-brief info` |
| Render the sample data, with no agent run. | `python3 bin/render.py examples/sample-brief.json /tmp/sample` |

Add `--no-open` to `daily-brief` or `daily-brief new` to keep the browser closed.

`daily-brief` calls the scripts in `bin/`: `run-brief`, `away`, `install` and `uninstall`. The popup is
`bin/ask`. You can run them directly. To remove the command, delete `~/.local/bin/daily-brief`.

## What a brief reads

- **Messages, mail, docs and meetings:** all from the end of the previous good scan to now.
- **Your open PRs:** those that changed in the last two weeks. An older PR is in the brief only when it is
  approved, needs changes, or a person or a ticket names it.
- **PRs for your review:** first those that a person sent you in a direct message or with your name, then those
  that tag your team. Run `daily-brief setup --more` and add this line to the Slack channels:
  `Review channel: #team-x-prs, team tag @team-x-backend`. Then a request that is only on GitHub is not an
  action: the end of the page shows how many there are.
- **Long lists:** it reads all pages, up to 500 rows of one list.
- **Your tasks:** a task that waits for your review or decision counts, even when nothing in it changed. The
  less urgent ones are together in one action, with a link to each.
- **What it could not read:** the top of **Today** names a source that failed, or a list that it did not finish.
  An action from that source stays on the page, and says that it was not checked. Each next brief reads the missing
  part again, until a brief confirms that nothing is missing. If that takes longer than 14 days
  (`BRIEF_MAX_LOOKBACK_DAYS`), the page says which days are in no brief. If you do not need a channel or a board, add
  it to the things to ignore with `daily-brief setup --more`.

## Weekends and leave

Each brief reads everything from the end of the previous good scan to now. The agent knows that you have
not seen anything from that time. The top of **Today** shows the window.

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
| `BRIEF_VIEW` | `compact` | Set to `expanded` to open each page with all groups and projects open |
| `BRIEF_MAX_LOOKBACK_DAYS` | `14` | The longest window, in days, after a gap |
| `BRIEF_LATER_MIN` | `60` | The minutes to wait before the popup asks again after **Later** |
| `BRIEF_KEEP_RUN_FILES` | `0` | Set to `1` to keep the prompt, the full result and the Claude session of each run |

## Improve the brief

| To change | Edit |
| --- | --- |
| What the agent looks for, and how it chooses items | `prompt/brief.md` |
| The extra rules for people who lead others, and for product managers | `prompt/lead.md`, `prompt/product.md` |
| Which role gets these rules | `bin/profiles.py` |
| How an action is checked | `prompt/verifier.md` |
| How repeats are found | `bin/tasks.py` |
| How a source that failed is read again | `bin/unread.py` |
| What the agent gets from the previous brief | `bin/previous.py` |
| How Done and Snooze work | `bin/marks.py`, `bin/marks-server` |
| What the agent knows about you | `daily-brief setup`, or edit `config/profile.md` |
| The fields of the brief | `schema/brief.schema.json`, then `bin/render.py` |
| The design | `template/brief.css`, `template/brief.html`, `template/brief.js` |
| The paintings | `paintings/catalog.json` |
| Tools that the agent can use | `config/allow-tools.txt` |

After a change to the prompt, run `daily-brief new` and compare the new brief with the old one.
To see the exact prompt of each run in `out/YYYY-MM-DD/prompt.md`, set `BRIEF_KEEP_RUN_FILES=1`.

Tests, with no cost:

```bash
python3 -m unittest discover -s tests
node --test tests/*.test.js
```

The `tests/live_*.py` files, except `live_claude.py`, run the real Claude on
made-up data. They cost money, and those with a made-up `gh` need `jq`.

## Safety

- The agent runs in auto mode: a classifier checks each tool call and refuses risky actions, for example
  sending a message.
- A hook, `bin/guard.py`, sees each tool call before it runs, also the calls of the second agent. It
  refuses each tool that is not in `config/allow-tools.txt`, so a new connector is blocked until you add its
  read tools. Bash accepts one read-only `gh` or `date` command at a time. `gh` may contact only github.com and
  the servers where you are signed in. Before gathering data, the runner checks that Claude Code loads the local
  hooks. If the hook does not work, there is no run.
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
- `bin/marks-server` listens only on `127.0.0.1`, so no other computer can reach it. It accepts only a request with
  the token of your pages, so a web site cannot use it. It can only save Done and Snooze for an action of a brief.
- If you give a folder for your meeting notes, the agent reads the transcripts and summaries in it, and
  their text goes to Claude. To keep them out, type `-` at that question.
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
| **Meetings** says the calendar is not connected | Connect the Google Calendar connector in claude.ai, then run `daily-brief new`. |
| **Today** says that a source was not checked | Read the `Guard refused` lines in `run.log`. Add a missing read tool to `config/allow-tools.local.txt`. |
| **Today** says that a task board was not read | Run `daily-brief setup --more` and add the link of the board. |
| You skipped today, and now you want the brief | Run `daily-brief`. |
| A tick says that it is saved only on this page, or there is no **Snooze** menu | Run `daily-brief install`. Pages that you made before that keep their ticks only in the browser. |
| The painting does not show | The download failed. The page shows a gradient. The next run tries again. |

Paintings: Art Institute of Chicago open access, public domain (CC0). https://www.artic.edu/open-access
