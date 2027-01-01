<p align="center"><img src="pictures/logo.png" width="230" alt="A sleepy fire with headphones, a music note and a mug of cocoa"></p>

# Campfire

A cozy, touch-friendly home for Claude Code agents, inside Konsole.

I made it for my Steam Deck, where Konsole often sits in half a screen beside the browser and I mostly use touch.

- **One list** of agents, with "running", "ready" and "needs you"
- **Touch:** swipe to scroll, tap to answer, and Copy and Paste buttons
- **Switch agents** without closing a chat
- **A warm theme**, and a line with your Claude usage

## How it looks

| Pick an agent | Tap to answer |
|---|---|
| ![The list of agents. One is running and one needs you.](pictures/list.png) | ![A chat with a question, two answers and three buttons.](pictures/chat.png) |

The agents and the chat are made up. The pictures show the real list and buttons in Konsole, with a stand-in for Claude.

## How it was made

I decided what it should do and how it should look, and tried it on my Deck. Claude Code wrote the code and the tests. The choices and the reasons are in [DESIGN.md](DESIGN.md).

## What you need

- SteamOS in Desktop Mode, or another Linux with Konsole
- [Claude Code](https://code.claude.com/docs), signed in
- `tmux`, `python3`, and `jq` for the usage line

**Good to know:** it runs on one Steam Deck, with tmux 3.7b. Other computers and older tmux versions are untested. The setup below was only tested in a test folder, not on a second computer.

## Pick your level

| Level | For you if | You do |
|---|---|---|
| [1. Spark](#1-spark-just-click) | You don't want to type commands | Click Install |
| [2. Flame](#2-flame-add-your-own-agents) | You can copy a file and edit a setting | Add your own agents |
| [3. Bonfire](#3-bonfire-change-how-it-works) | You are fine with a terminal and a script | Change how it works |

Start with Spark. Each level adds to the one before, and you can stop at any of them.

### 1. Spark: just click

1. Download this repo (the green **Code** button, then **Download ZIP**) and unpack it.
2. Open the folder, double-click `setup.sh` and choose **Execute**. If that isn't offered, right-click the file, open **Properties**, **Permissions**, and allow it to run as a program.
3. Choose **Install**, then **Add it** for an example agent.

<img src="pictures/setup.png" width="380" alt="The setup window: Install Campfire? with the buttons Install and Cancel">

It never replaces your files. If you already have your own version, it stops and changes nothing. To remove Campfire, run it again.

To always start with it, make "Campfire" the default in Konsole under Settings, Manage Profiles. To go back, pick your old profile there.

### 2. Flame: add your own agents

- **Agents:** put them in `~/.claude/agents/`, one file each. They show up in the list by themselves. Use `agents/notetaker.md` as a pattern.
- **Usage line:** in Claude Code's `settings.json`, add a `statusLine` with `type` set to `command` and the line from `usage-line.sh` as its `command`.
- **Icon:** `theme/campfire.svg`

### 3. Bonfire: change how it works

The agents in this repo are made-up examples. Only agents you really have show up in the list. To give one a fixed place, edit the table at the top of `~/.local/bin/claude-autostart.sh`. Each line is one agent:

    name|group|short text|model|full text

Leave the model empty to use Claude Code's default.

Two rows need more setup. Without it, they change nothing:

- **Updates** approves a checksum of agent files and pushes one project to GitHub, after a scan for passwords and keys with `gitleaks`. Its two paths are in the line that starts with `BASELINE=`. The checksum tool isn't included.
- **Add an agent** only shows up if you have an agent called `agent-inspector`.

To install without the window, from this folder. These commands do replace files, so save a copy first:

    mkdir -p ~/.local/bin ~/.local/share/konsole
    cp claude-autostart.sh ~/.local/bin/
    cp theme/Campfire.colorscheme theme/Campfire.profile ~/.local/share/konsole/
    sed -i "s#HOME_FOLDER#$HOME#" ~/.local/share/konsole/Campfire.profile

If you share your version, keep private agent names, home paths and keys out of it.

## Test

    python3 test-menu.py claude-autostart.sh

It uses a stand-in for Claude, so it costs no usage. It needs tmux 3.7 or newer.

## License

[MIT](LICENSE). Unofficial: not made or endorsed by Anthropic, Valve or KDE.
