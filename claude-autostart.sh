#!/bin/bash
# TEMPLATE: the agents in this file are made up. Put your own in the table below.
#
# Lists the agents on shell start (Enter = pm, n = normal shell), opens the chosen one in
# Claude Code, and comes back to the list when Claude closes. Each agent has its own tmux
# session, so picking a running agent returns to its chat.
#
# ~/.bashrc and the Konsole profile exec this script, so if it just exits, the terminal
# closes. Every failure must therefore end in to_shell or back at the list.
# When you change it while it runs, write a new file and mv it into place.

# Claude Code's own server; the "offline" check only opens a connection to it.
HOST=api.anthropic.com

# The agents with a fixed place in the list, one per line: name|group|short text|model|full text.
# The number in the menu is the line number. Both menus read this table. The model is for new
# chats; empty means Claude Code's own default. Agents that are not in it are added with the
# group and the purpose from the registry, or under "Other".
IFS= read -r -d '' known_agents <<'END'
pm|Start here|not sure who to ask|sonnet|Sends your request to the right agent, runs jobs that need several agents, and tracks issues. It doesn't do the work itself.
device-helper|My Deck|storage, speed, backups|sonnet|Storage, updates, performance, backups, cleanup, settings, apps and plugins.
notetaker|My Deck|tidy up notes||Turns rough notes into short, tidy ones.
dev-buddy|Code|code, containers, git||Editors, containers (Podman, Docker), git, tests and help with your projects.
agent-inspector|Agents|check or create agents||Runs the validation pipeline. Checks, migrates and creates agents.
END

# What "Add an agent" says to agent-inspector, as the first message of its own chat.
IFS= read -r -d '' new_agent <<'END'
I want to add an agent to my Konsole list. First ask me these three questions in one short message:
1. What is its job?
2. Which of my agents is closest today, and why is that one not enough?
3. Which group does it go in: My Deck, Code, Agents, or a new one?
If a skill for an agent I already have would do, say so before you make anything.
Then create and check the agent your usual way, and show me everything before you save it.
Put the group from my answer in the agent's "group" in the registry: the Konsole list shows it there.
END

# Konsole starts this script without the PATH from ~/.bashrc.
[[ ":$PATH:" == *":$HOME/.local/bin:"* ]] || export PATH="$HOME/.local/bin:$PATH"

# "+ New agent tab" in the bar under a chat: a Konsole tab with the same profile, so it opens
# the list. The bar passes Konsole's addresses of the window it belongs to.
if [[ "$1" == --new-tab ]]; then
    konsole() { busctl --user --timeout=3 call "$KONSOLE_DBUS_SERVICE" "$@" 2>/dev/null; }
    profile=$(konsole "$KONSOLE_DBUS_SESSION" org.kde.konsole.Session profile)
    profile="${profile#s \"}"; profile="${profile%\"}"
    [[ -n "$profile" ]] && konsole "$KONSOLE_DBUS_WINDOW" org.kde.konsole.Window newSession ss "$profile" "$HOME" >/dev/null \
        || tmux display-message -d 4000 "For a new agent tab, press Ctrl+Shift+T"
    exit 0
fi

# A tap in a chat, on a question that Claude Code shows without mouse support of its own, such
# as "Trust this folder?". The bar's key table passes the pane, the tapped row and the pane's
# process. This only does what the arrow keys and Enter would: it moves Claude's own marker to
# the tapped answer and presses Enter once the marker is there. When in doubt it does nothing.
IFS= read -r -d '' tap_py <<'PY'
import json, re, subprocess, sys, time

pane, row, pid = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])


def run(*command):
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=5).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return ""


def question():
    """Read the question on the screen: (marker row, {row: (first row of its answer, text)}, hint).
    None if there is no question at the bottom of the screen."""
    lines = run("tmux", "capture-pane", "-p", "-t", pane).split("\n")
    filled = [n for n, line in enumerate(lines) if line.strip()]
    hint = next((n for n in filled[-3:] if "esc to cancel" in lines[n].lower()), None)
    if hint is None:
        return None
    # The marker, its column, and the block of answers around it. An answer starts two columns
    # to the right of the marker; deeper lines belong to the answer above them.
    marker = next((n for n in range(hint - 1, -1, -1) if re.match(r" *\u276f \S| *\u276f +\S", lines[n])), None)
    if marker is None:
        return None
    column = lines[marker].index("\u276f")
    inside = lambda n: lines[n].strip() and not lines[n][:column + 2].strip(" \u276f")
    first = last = marker
    while first > 0 and inside(first - 1):
        first -= 1
    while last < hint - 1 and inside(last + 1):
        last += 1
    answers, start = {}, None
    for n in range(first, last + 1):
        text = lines[n][column + 2:]
        # "Next" and "Submit" under a list with check boxes are indented, but stand alone.
        if text[:1] != " " or n == marker or text.strip() in ("Next", "Submit"):
            start = n
        if start is not None:
            answers[n] = (start, lines[start].replace("\u276f", " ").strip())
    return marker, answers, lines[hint].lower()


def main():
    seen = question()
    if not seen or row not in seen[1]:
        return
    # Claude Code itself says whether this chat waits for an answer. Only the questions from
    # before a chat starts are not known to it; those say "enter to confirm".
    try:
        chats = json.loads(run("claude", "agents", "--json"))
        status = next((c.get("status") for c in chats if c.get("pid") == pid), None)
    except (ValueError, AttributeError, TypeError):
        status = None
    if status != "waiting" and (status or "enter to confirm" not in seen[2]):
        return
    answer = seen[1][row][1]
    for _ in range(len(seen[1]) + 1):
        # By its text, because the question can move up a line while the marker moves.
        now = question()
        rows = {start for start, text in now[1].values() if text == answer} if now else ()
        if len(rows) != 1:
            return   # another question, or none, or two answers that look the same
        target = rows.pop()
        if now[0] == target:
            run("tmux", "send-keys", "-t", pane, "Enter")
            time.sleep(1)   # a double tap must not answer the next question; see the lock
            return
        run("tmux", "send-keys", "-t", pane, "Up" if now[0] > target else "Down")
        for _ in range(20):
            time.sleep(0.05)
            after = question()
            if not after or after[0] != now[0]:
                break


main()
PY
if [[ "$1" == --tap ]]; then
    # One tap at a time: a second one while the first is being handled is dropped.
    lock="${XDG_RUNTIME_DIR:-$HOME/.cache}"
    mkdir -p "$lock" && exec 9>"$lock/claude-autostart-tap.lock" && flock -n 9 || exit 0
    python3 -I -S -c "$tap_py" "$2" "$3" "$4" >/dev/null 2>&1
    exit 0
fi

# The Copy button under a chat, and the Copy and Paste buttons under Normal shell. In a chat, Copy
# takes the last command in Claude's answers, and another tap soon after the one before it. In
# the shell it takes what the last command printed, then any commands in that. Paste types what
# was copied at the cursor and never presses Enter. $1 = copy, output or paste, $2 = the pane.
IFS= read -r -d '' clip_py <<'PY'
import glob, json, os, re, shutil, subprocess, sys, time

KLIPPER = ("org.kde.klipper", "/klipper", "org.kde.klipper.klipper")   # the desktop's clipboard
AGAIN = 15         # seconds in which another tap goes one command further back
MOST = 20          # commands to go back to
TAIL = 4 << 20     # bytes of the chat to read, from its end
SHELLS = ("", "bash", "sh", "shell", "zsh", "console", "fish")

action, pane = sys.argv[1:]


def run(*command):
    """The output, or None if it failed."""
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=5)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return None if done.returncode else done.stdout.decode("utf-8", "replace")


def about(what):
    return (run("tmux", "display-message", "-p", "-t", pane, "#{%s}" % what) or "").strip()


def say(text):
    """In the bar of the window that shows this chat. Literal, so that nothing in it is run."""
    clients = (run("tmux", "list-clients", "-t", about("session_id"), "-F", "#{client_name}") or "").split("\n")
    for client in filter(None, clients):
        run("tmux", "display-message", "-l", "-d", "4000", "-c", client, text)


def clean(text):
    """Without control characters, which could act as keys, and without an Enter at the end."""
    return re.sub(r"[^\S\n\t ]|[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text.replace("\r\n", "\n")).strip("\n")


def commands(text):
    """The commands in one answer: code blocks, and short ones inside a sentence."""
    found = []
    for lang, block, short in re.findall(r"(?ms)^[ >]*```[ ]*([\w+-]*)[^\n]*\n(.*?)^[ >]*```|(?<!`)`([^`\n]+)`(?!`)", text):
        if short:
            if is_command(short):
                found.append(short.strip())
        elif lang.lower() in SHELLS and block.strip():
            lines = block.rstrip().split("\n")
            if any(l.lstrip().startswith("$ ") for l in lines):   # the rest is output
                lines = [l.lstrip()[2:] for l in lines if l.lstrip().startswith("$ ")]
            indent = min(len(l) - len(l.lstrip(" ")) for l in lines if l.strip())
            found.append("\n".join(l[indent:] for l in lines))
    return [c for c in map(clean, found) if c]


def given():
    """Claude's commands in this chat, the last one first. None if the chat can't be read."""
    try:
        chats = json.loads(run("claude", "agents", "--json") or "")
        name = next(c["sessionId"] for c in chats if str(c.get("pid")) == about("pane_pid"))
        home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
        with open(glob.glob("%s/projects/*/%s.jsonl" % (glob.escape(home), glob.escape(name)))[0], "rb") as f:
            f.seek(max(os.fstat(f.fileno()).st_size - TAIL, 0))
            lines = f.read().decode("utf-8", "replace").split("\n")
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration, IndexError, OSError):
        return None
    found = []
    for line in reversed(lines):
        try:
            entry = json.loads(line)
            if entry["type"] != "assistant" or entry.get("isSidechain"):
                continue
            text = "\n\n".join(part["text"] for part in entry["message"]["content"] if part["type"] == "text")
        except (ValueError, KeyError, TypeError):
            continue
        found += [c for c in reversed(commands(text)) if c not in found]
        if len(found) >= MOST:
            break
    return found[:MOST]


def printed():
    """What the last command in the shell printed, then the commands in it, the last one first.
    None if it isn't known where that starts: PS0 marks it, see open_shell."""
    screen = run("tmux", "capture-pane", "-p", "-F", "-N", "-S", "-", "-t", pane)
    try:
        at = int(about("history_size")) + int(about("cursor_y"))
    except ValueError:
        return None
    lines, start = [""], None   # the lines as they were printed, without the breaks of the window
    for row, text in enumerate((screen or "").split("\n")[:at + 1]):
        flags, _, text = text.partition(" ")
        if "O" in flags:
            start = len(lines) - 1
        lines[-1] += text
        if "W" not in flags:
            lines.append("")
    if start is None:
        return None
    lines = [line.rstrip() for line in lines[start:]]
    if not lines[-1]:
        lines.pop()
    if about("pane_current_command") == "bash" and lines:   # waiting: the last line is the prompt
        prompt = lines.pop()
        while lines and lines[-1] and prompt.startswith(lines[-1]):
            lines.pop()   # Enter on an empty line
    text = clean("\n".join(lines))
    found = [re.sub(r"^\$ ", "", line.strip()) for line in reversed(text.split("\n"))]
    return [text] * bool(text.strip()) + [c for c in found if c != text and is_command(c)][:MOST]


def is_command(text):
    first = (text.split() or [""])[0]
    return " " in text.strip() and bool(re.match(r"[~./\w-]+$", first)) and (
        first[0] in "~./" and "/" in first or bool(shutil.which(first)))


def copy():
    shell = action == "output"
    found = printed() if shell else given()
    if not found:
        return say("Nothing to copy yet" if shell else "No command to copy yet" if found == [] else
                   "This chat can't be read. Type /copy instead")
    before, place = (about("@copied").split(" ") + ["", ""])[:2]
    place = int(place) + 1 if before.isdigit() and time.time() - int(before) < AGAIN else 0
    place %= len(found)
    text = found[place]
    if run("busctl", "--user", "--timeout=3", "--", "call", *KLIPPER, "setClipboardContents", "s", text) is None:
        return say("The desktop's clipboard didn't answer. " + ("Use Shift and drag" if shell else "Type /copy instead"))
    run("tmux", "set-option", "-p", "-t", pane, "@copied", "%d %d" % (time.time(), place))
    line = " ".join(text.split())
    if shell and "\n" in text:
        line = "%d lines of output" % (text.count("\n") + 1)
    more = "  (tap again: %s)" % ("the command in it" if shell and not place else "the one before") if len(found) > 1 else ""
    room = int(about("window_width") or 80) - 8
    if room - len(more) < 30:
        more = ""
    room -= len(more)
    say("Copied: " + (line if len(line) <= room else line[:room - 1] + "\u2026") + more)


def paste():
    try:
        text = clean(json.loads(run("busctl", "--user", "--timeout=3", "--json=short", "call", *KLIPPER,
                                    "getClipboardContents") or "")["data"][0])
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        return say("The desktop's clipboard didn't answer. Press Ctrl+Shift+V")
    if not text:
        return say("Nothing to paste. Copy something first")
    # Without marked pastes, a program would take the end of each line for Enter.
    if "\n" in text and about("bracket_paste_flag") != "1":
        return say("Several lines can't be pasted here safely")
    if about("pane_in_mode") == "1":
        run("tmux", "send-keys", "-t", pane, "-X", "cancel")
    run("tmux", "set-buffer", "-b", "paste-button", "--", text)
    run("tmux", "paste-buffer", "-p", "-r", "-d", "-b", "paste-button", "-t", pane)


paste() if action == "paste" else copy()
PY
if [[ "$1" == --copy || "$1" == --output || "$1" == --paste ]]; then
    lock="${XDG_RUNTIME_DIR:-$HOME/.cache}"   # one at a time, like a tap
    mkdir -p "$lock" && exec 9>"$lock/claude-autostart-clip.lock" && flock -n 9 || exit 0
    python3 -I -S -c "$clip_py" "${1#--}" "$2" >/dev/null 2>&1
    exit 0
fi

# Throw away unread terminal input, until it has been quiet for a moment. Otherwise the rest
# of a paste would be run by whatever opens next. Sets dropped=1 if there was any.
drain() {
    local junk i
    dropped=
    [[ -t 0 ]] || return 0
    for (( i = 0; i < 200; i++ )); do
        junk=
        IFS= read -rs -t 0.05 -d '' -n 4096 junk 2>/dev/null || [[ -n "$junk" ]] || break
        dropped=1
    done
}

# A normal shell, chosen in the list. The button under it, "exit" and Ctrl+D come back to the
# list. It runs in its own tmux session, which ends with the shell or the window. Without tmux
# it is a plain shell, with a line that says how to go back.
open_shell() {
    local bar session="shell-$$"
    [[ -n "$CLAUDE_AUTOSTART_NOASK" ]] && to_shell
    trap '' INT
    drain
    trap 'echo; to_shell' INT
    [[ -n "$tty_state" ]] && stty "$tty_state" 2>/dev/null
    # A tap must not end a command that is still running, also in the background.
    make_bar '≡ Go to agents|≡ Agents|Agents' claude-shell "if-shell 'pgrep -P #{pane_pid}' {
        display-message -d 4000 'Something is still running here. Stop it first, or type exit.' } kill-session" 'output|Copy output|Copy|Copy' 'paste|Paste|Paste|Paste'
    # tmux would pass on the environment of its first session, so take that of this window.
    if ! tmux new-session -s "$session" -c "$PWD" bash -c '"$3" --logo; mapfile -d "" -t vars <"/proc/$1/environ"
            exec env -i "${vars[@]}" PATH="$2" TERM="$TERM" CLAUDE_AUTOSTART_SKIP=1 PS0="\e]133;C\e\\\\" bash' _ "$$" "$PATH" "$self" \
            "${bar[@]}" ';' set-option destroy-unattached on 2>/dev/null; then
        "$self" --logo
        printf '\e[2mType exit to go back to your agents\e[0m\n'
        CLAUDE_AUTOSTART_SKIP=1 bash
    fi
    reset_tty 0
    drain
}

# Leave for a normal shell for good, when something is wrong. $1 = optional message.
to_shell() {
    trap '' INT   # Ctrl+C while draining must not end the script
    drain
    trap - INT
    [[ -n "$tty_state" ]] && stty "$tty_state" 2>/dev/null
    [[ -n "$1" ]] && echo "$1" >&2
    # claudetmux was typed in a shell that is still there; just return to it.
    [[ -n "$CLAUDE_AUTOSTART_NOASK" ]] && exit 0
    export CLAUDE_AUTOSTART_SKIP=1
    exec bash
}
trap 'echo; to_shell' INT
tty_state=$(stty -g 2>/dev/null)
self=$(realpath "$0")

[[ -t 0 && -t 1 ]] || to_shell

# The full-screen menu. Draws on /dev/tty and prints the choice on stdout as three lines:
# agent name (empty = plain Claude), start folder and task ("new", "past", "commands" or empty).
# Exit codes: 0 = chosen, 10 = normal shell, anything else = use the simple menu.
IFS= read -r -d '' menu_py <<'PY'
import glob, json, os, re, select, signal, socket, subprocess, sys, termios, threading, time, tty, unicodedata

HOME = os.path.expanduser("~")
RUNNING = set(sys.argv[1].split())
HOST = sys.argv[2]
KNOWN = [line.split("|", 4) for line in sys.argv[3].splitlines() if line]   # the table known_agents
COLOR = not os.environ.get("NO_COLOR")
SHELL = 10
# The logo: a fire with headphones, a music note and a mug of cocoa. One character is one pixel;
# two rows of pixels make one line of text, with half blocks.
LOGO = """
.......r.......yy..v...
......rr.r.....y....v..
....hhhhhhhh..yy...v...
...hrrooorrrh....bbbb..
..HHroooooorHH...mmmmm.
..HHreeooeerHH...mmmm.m
....rpoyyopr.....mmmmm.
...bbbbbbbbbbbbbbbbbbb.
""".split()
LOGO_COLORS = {   # red, green and blue, as in the escape sequence
    "H": "205;184;168",
    "b": "138;90;60",
    "e": "58;33;26",
    "h": "243;231;218",
    "m": "243;231;218",
    "o": "240;163;94",
    "p": "232;139;122",
    "r": "217;96;63",
    "v": "138;128;120",
    "y": "255;217;138",
}
PASTE, PASTE_END = b"\x1b[200~", b"\x1b[201~"
# Escape sequences, whole or cut off at the end; what is left of a read is typed text.
ESCAPES = re.compile(rb"\x1b(?:[\[O][0-?]*[ -/]*(?:[@-~]|\Z)|.|\Z)", re.S)
# What fast typing can put in one read. More text than this at once is a paste.
TYPED = re.compile(rb"(?:\d{0,2}|[nNqQaApPuU])[\r\n\x04]*|([nNqQ\x03])\1*|.", re.S)
# One whole escape sequence: its arguments and its last character.
SEQUENCE = re.compile(rb"\x1b[\[O]([0-?]*)[ -/]*([@-~])")
# What a key can ask for, besides changing the selection.
START, LEAVE = "start", "leave"
NAME_OK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")


def clean(value):
    """Plain printable text only: registry text must not be able to drive the terminal."""
    if not isinstance(value, str):
        return ""
    text = "".join(" " if c.isspace() else c for c in value)
    return " ".join("".join(c for c in text if unicodedata.category(c)[0] != "C").split())


def width(text):
    return sum(0 if unicodedata.combining(c) else
               2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def fit(text, cells):
    """Cut text to at most `cells` columns, with an ellipsis if it was cut."""
    if width(text) <= cells:
        return text
    while text and width(text) > cells - 1:
        text = text[:-1]
    return text.rstrip() + "\u2026" if cells > 0 else ""


def pad(text, cells):
    text = fit(text, cells)
    return text + " " * (cells - width(text))


def wrap(text, cells):
    """Split text into lines of at most `cells` columns, by width rather than length."""
    lines, line = [], ""
    for word in text.split():
        if line and width(line) + 1 + width(word) <= cells:
            line += " " + word
            continue
        if line:
            lines.append(line)
        while width(word) > cells:
            k = 1
            while width(word[:k + 1]) <= cells:
                k += 1
            lines.append(word[:k])
            word = word[k:]
        line = word
    return lines + [line] if line else lines


def logo(title, *extra):
    """The logo with the name and a title beside it: lines of (text, style)."""
    lines = []
    for upper, lower in zip(LOGO[::2], LOGO[1::2]):
        parts = [(" ", "")]
        for a, b in zip(upper, lower):
            if a != "." and b != ".":
                parts.append(("\u2580", "38;2;%s;48;2;%s" % (LOGO_COLORS[a], LOGO_COLORS[b])))
            elif a != "." or b != ".":
                parts.append(("\u2580" if a != "." else "\u2584", "38;2;" + LOGO_COLORS[max(a, b)]))
            else:
                parts.append((" ", ""))
        lines.append(parts)
    lines[1] += [("  KONSOLE", "1"), *extra]
    lines[2].append(("  " + title, ""))
    return lines


def small_logo(title, *extra):
    return [[(" >_", "33"), (" KONSOLE", "1"), ("  " + title, ""), *extra]]


def cells(parts):
    return sum(width(text) for text, _ in parts)


def paint(parts, cols):
    """The escape sequences for one line of at most `cols` columns."""
    out = []
    for text, style in parts:
        text = fit(text, cols)
        cols -= width(text)
        if not COLOR:
            style = ";".join(s for s in style.split(";") if s in ("1", "2", "7"))
        out.append("\x1b[%sm%s\x1b[0m" % (style, text))
    return "".join(out)


def print_logo(title):
    """Above a normal shell: the logo, or its name on one line in a small window."""
    size = os.get_terminal_size()
    # One word per line: a split view can narrow the shell afterwards, and the terminal would
    # then wrap lines that are wider than its half.
    first, _, rest = title.partition(" ")
    lines = logo(first)
    lines[3].append(("  " + rest, ""))
    if not COLOR or max(map(cells, lines)) >= size.columns or size.lines < 17:
        lines = small_logo(title)
    else:
        lines.insert(0, [])   # the same blank line above the flame as in the list
    print("\n".join(paint(line, size.columns - 1) for line in lines) + "\n")


def start_dir(definition):
    """~/<project>/.claude/agents/x.md starts in ~/<project>, a global agent in ~."""
    return os.path.dirname(os.path.dirname(os.path.dirname(definition)))


class Item:
    def __init__(self, key, name, short, full, session=None, agent="", folder=HOME, task=""):
        self.key, self.name, self.short = key, name, short
        self.full = name + ": " + full
        self.agent, self.folder, self.task = agent, folder, task
        self.session = session
        self.state = "running" if session in RUNNING else ""
        self.due = False   # stands out, because something is waiting


def past_chats():
    return Item("p", "Past chats", "open an old one", "Choose an earlier chat to go on with.",
                "past-chats", task="past")


def load():
    """Return ([(heading, [Item])], notice)."""
    found, notice = {}, ""   # name -> (purpose, start folder, group)

    def add(name, purpose, definition, group=""):
        if name in found or not NAME_OK.match(name) or not os.path.isfile(definition):
            return
        if "\n" not in definition:
            found[name] = (purpose, start_dir(definition), group)

    try:
        with open(HOME + "/.claude/agent-registry.json", encoding="utf-8") as f:
            for name, info in json.load(f)["agents"].items():
                path = info.get("definition")
                if not isinstance(path, str):
                    path = "~/.claude/agents/%s.md" % name
                add(name, clean(info.get("purpose")), os.path.expanduser(path), clean(info.get("group")))
    except FileNotFoundError:
        pass   # it's optional: without one, the agent files are listed
    except Exception:
        found.clear()
        notice = "The agent registry can't be read; listing the agent files instead."

    # Agent files that the registry doesn't list still belong in the menu.
    for path in sorted(glob.glob(HOME + "/.claude/agents/*.md")
                       + glob.glob(HOME + "/*/.claude/agents/*.md")):
        name = os.path.basename(path)[:-3]
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = re.search(r"^name:[ \t]*(\S+)", f.read(4096), re.M)
            name = text.group(1).strip("\"'") if text else name
        except OSError:
            continue
        add(name, "", path)

    groups = {}
    for number, (name, group, short, _, full) in enumerate(KNOWN, 1):
        if name in found:
            groups.setdefault(group, []).append(
                Item(str(number), name, short, full, "claude-" + name, name, found.pop(name)[1]))
            if name == "pm":
                groups[group].append(past_chats())
    for number, (name, (purpose, folder, group)) in enumerate(found.items(), len(KNOWN) + 1):
        purpose = purpose or "no description"
        groups.setdefault(group or "Other", []).append(
            Item(str(number), name, purpose, purpose, "claude-" + name, name, folder))
    for items in groups.values():   # last in the group of the agent that does it
        for item in items:
            if item.agent == "agent-inspector":
                items.append(Item("a", "Add an agent", "make a new one", "agent-inspector asks three "
                                  "questions, then makes and checks the new agent.", "new-agent",
                                  item.agent, item.folder, "new"))
                break
    groups["No agent"] = [
        Item("0", "Plain Claude", "just Claude", "Claude Code without a custom agent.", "claude"),
        Item("u", "Updates", "approve, push", "Tap to approve the checksum or push my project. You see what happens first.", task="commands"),
        Item("n", "Normal shell", "type commands", "A normal command line, without Claude.")]
    return list(groups.items()), notice


class Menu:
    TITLE = "Choose an agent"
    PASTED = "Paste ignored. Pick an agent first."

    def __init__(self, fd):
        self.fd = fd
        self.groups, self.notice = load()
        self.items = [i for _, items in self.groups for i in items]
        self.sel = next((n for n, i in enumerate(self.items) if i.agent == "pm"),
                        next(n for n, i in enumerate(self.items) if i.key == "0"))
        self.typed = self.message = ""
        self.areas = {}   # what can be clicked: screen row -> item
        self.pressed = self.finger = None
        self.online = None   # not known yet
        self.opening = False

    def check_online(self, wake):
        """Find out in the background whether Claude's server can be reached. After one second
        without an answer it counts as offline; it is tried again until it answers."""
        def result(online):
            if online == self.online:
                return   # nothing new to draw
            self.online = online
            try:
                os.write(wake, b"\0")
            except OSError:
                pass

        def check():
            while True:
                try:
                    socket.create_connection((HOST, 443), 1).close()
                    return result(True)
                except Exception:
                    result(False)
                time.sleep(5)

        def too_late():
            if self.online is None:
                result(False)

        for thread in (threading.Thread(target=check), threading.Timer(1, too_late)):
            thread.daemon = True
            thread.start()

    def check_waiting(self, wake):
        """Find out in the background which running agents wait for an answer ("needs you") or for
        the next message ("ready"). Claude Code tells this itself; nothing is asked if no agent is running."""
        def output(*command):
            return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, timeout=5).stdout.decode("utf-8", "replace")

        def waits(pane, pid, chats):
            if pid in chats:
                return chats[pid] == "waiting"
            # A question from before the chat starts, such as "Trust this folder?".
            end = output("tmux", "capture-pane", "-p", "-t", pane).split("\n")
            return any("enter to confirm" in line.lower() for line in [l for l in end if l.strip()][-3:])

        def check():
            while True:
                try:
                    chats = {c.get("pid"): c.get("status")
                             for c in json.loads(output("claude", "agents", "--json"))}
                    states = {}
                    for line in output("tmux", "list-panes", "-a", "-F",
                                       "#{pane_id} #{pane_pid} #{session_name}").splitlines():
                        pane, pid, session = line.split(" ", 2)
                        if session in RUNNING:
                            states[session] = ("needs you" if waits(pane, int(pid), chats) else
                                               "ready" if chats.get(int(pid)) == "idle" else "running")
                    if states != {i.session: i.state for i in self.items if i.session and i.state}:
                        for i in self.items:
                            if i.session:
                                i.state = states.get(i.session, "")
                        os.write(wake, b"\0")
                except Exception:
                    pass   # the list then keeps saying "running"
                time.sleep(5)

        if any(i.state for i in self.items):
            threading.Thread(target=check, daemon=True).start()

    def check_due(self, wake):
        """Find out in the background if Updates has something waiting. Changed files to approve
        stand out; commits to push are only mentioned. Only looks, and doesn't use the network."""
        item = next(i for i in self.items if i.task == "commands")
        quiet = item.short, item.full

        def output(*command):
            done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, timeout=30)
            return done.returncode, done.stdout.decode("utf-8", "replace")

        def count(what):
            try:
                if what == "approve":
                    status, text = output("python3", "-I", os.environ["BASELINE"], "check")
                    return len(re.findall("^WARN ", text, re.M)) if status == 3 else 0
                status, text = output("git", "-C", os.environ["PROJECT"], "rev-list", "--count",
                                      "refs/remotes/origin/main..refs/heads/main")
                return int(text) if status == 0 else 0
            except Exception:
                return 0   # the list then says nothing; the command itself shows what is wrong

        def check():
            while True:
                due = [(n, what) for what in ("approve", "push") for n in [count(what)] if n]
                text = ", ".join("%d to %s" % d for d in due)
                brief = re.sub("(,.*) to ", r"\1 ", text)   # "1 to approve, 21 push" fits the column
                now = (brief, "%s: %s. You see what happens first." % (item.name, text)) if due else quiet
                urgent = bool(due) and due[0][1] == "approve"
                if (item.short, item.full, item.due) != (*now, urgent):
                    (item.short, item.full), item.due = now, urgent
                    try:
                        os.write(wake, b"\0")
                    except OSError:
                        return
                time.sleep(60)

        threading.Thread(target=check, daemon=True).start()

    def item_parts(self, n, names, shorts, runs):
        item, on = self.items[n], n == self.sel
        keys = max(len(i.key) for i in self.items)
        parts = [("%s %s  " % (" >" if on else "  ", item.key.rjust(keys)), "")]
        if on and self.opening:
            room = names + (shorts + 2 if shorts else 0) + (10 if runs else 1)
            text = pad(item.name, names) + "  opening\u2026"
            parts.append((pad(text if width(text) <= room else "opening\u2026", room), ""))
        else:
            parts.append((pad(item.name, names), "1;33" if item.due and not shorts else ""))
            if shorts:
                parts.append(("  " + pad(item.short, shorts), "1;33" if item.due else "90"))
            if runs:   # "needs you" is as wide as "running" with the spaces around it
                needs = item.state == "needs you"
                state = "to do" if item.due and not shorts else item.state
                parts.append((" needs you" if needs else "  " + pad(state, 8), "1;33" if needs or item.due else "" if item.state == "ready" else "32"))
            else:   # no room for the text: a mark in the blank column
                parts.append(("!" if item.due and not shorts else " ", "1;33"))
        if on:
            # Black on yellow from the terminal's palette. Not bold: Konsole would turn the black
            # into its intense version, a gray. Without color, reversed.
            return [("".join(t for t, _ in parts), "30;43" if COLOR else "1;7")]
        return parts

    def layout(self, cols, free):
        """Pick the roomiest layout for `free` lines between title and hint.
        Returns (rows, detail, spaced); a row is an item number or None for a gap.
        detail = the selected description, padded so that every item takes equally many lines."""
        cells = max(min(cols - 2, 76), 10)
        texts = []
        for item in self.items:
            text = wrap(item.full, cells - 2)
            texts.append(text[:1] + ["  " + line for line in text[1:]])
        high = min(max(map(len, texts)), 5)
        text = texts[self.sel]
        if len(text) > high:
            text = text[:high - 1] + [fit(text[high - 1] + "\u2026" * cells, cells)]
        detail = text + [""] * (high - len(text))

        plain = list(range(len(self.items)))
        gaps, n = [], 0
        for _, items in self.groups:
            gaps += [None] * bool(gaps) + plain[n:n + len(items)]
            n += len(items)
        # Blank lines: between the groups, and under the title and around the description.
        if len(gaps) + high + 3 <= free:
            return gaps, detail, True
        if len(gaps) + high <= free:
            return gaps, detail, False
        # Too low: drop the blank lines, then the description. A list that has to scroll
        # anyway keeps the description if several entries stay visible.
        if len(plain) + high <= free or (len(plain) > free and free - high >= 6):
            return plain, detail, False
        return plain, [], False

    def draw(self):
        size = os.get_terminal_size(self.fd)
        cols, lines = max(size.columns - 1, 1), size.lines
        offline = [("   offline", "1;33")] if self.online is False else []
        notice = [[(" " + self.notice, "33")]] if self.notice else []
        # The logo is only there if the list, its groups and the description fit under it.
        # Otherwise its name on one line, and in the narrowest windows only the title.
        head = [[]] + logo(self.TITLE, *offline) + notice   # a blank line above the flame
        rows, detail, spaced = self.layout(cols, lines - len(head) - 1)
        if not COLOR or None not in rows or max(map(cells, head[:5])) > cols:
            head = small_logo(self.TITLE, *offline) + notice
            rows, detail, spaced = self.layout(cols, lines - len(head) - 1)

        hints = ["Enter: start   Arrows, number or click: choose   n: normal shell",
                 "Enter: start   n: normal shell", "Enter: start, n: shell"]
        hint = next((h for h in hints if width(h) < cols), hints[-1])
        foot = [[(" " + d, "")] for d in detail]
        foot.append([(" " + (self.message or hint), "33" if self.message else "90")])
        if spaced:
            head.append([])
            foot = [[]] + foot[:-1] + [[]] + foot[-1:]
        else:
            room = max(lines - len(head) - len(foot), 1)
            if None in rows and len(rows) < room:
                head.append([])   # one line to spare
            if len(rows) > room:
                top = min(max(self.sel - room // 2, 0), len(rows) - room)
                hidden = [w for w, yes in (("above", top), ("below", top + room < len(rows))) if yes]
                head[0].append(("  (more %s)" % " and ".join(hidden), "90"))
                rows = rows[top:top + room]

        if len(head[0]) > 1 and cells(head[0]) > cols:
            head[0][:3] = [(" " + self.TITLE, "1")]

        # In a narrow window the short texts are cut or left out, then the group names.
        runs = any(i.state for i in self.items)
        names = max(width(i.name) for i in self.items)
        label = min(max(width(h) for h, _ in self.groups), 24)
        rest = cols - 6 - max(len(i.key) for i in self.items) - (9 if runs else 0)
        if label + 2 + names > rest:
            label = 0
            names = max(min(names, rest), 1)
        shorts = rest - names - (label + 2 if label else 0) - 2
        # The text of Updates changes, so it doesn't count: nothing may move.
        shorts = 0 if shorts < 10 else min(shorts, 24, max(width(i.short) for i in self.items if i.task != "commands"))
        group_of = [h for h, items in self.groups for _ in items]
        body, last = [], None
        self.areas = {}
        for n in rows:
            if n is None:
                body.append([])
                continue
            parts = self.item_parts(n, names, shorts, runs)
            if label:
                group = group_of[n]
                parts.insert(0, (" " + pad(group if group != last else "", label) + " ", "90"))
                last = group
            body.append(parts)
            self.areas[len(head) + len(body)] = n

        out = []
        screen = (head + body + foot)[:lines]
        for y, parts in enumerate(screen, 1):
            out.append("\x1b[%d;1H\x1b[0m\x1b[2K" % y + paint(parts, cols))
        out.append("\x1b[J" if len(screen) < lines else "")
        self.write("".join(out))

    def write(self, text):
        data = text.encode("utf-8", "replace")
        while data:
            data = data[os.write(self.fd, data):]

    def move(self, step):
        """Previous or next entry, wrapping round."""
        self.sel = (self.sel + step) % len(self.items)

    def digit(self, d):
        """A number selects an entry; Enter starts it. Two digits work with 10+ agents."""
        keys = [i.key for i in self.items]
        for typed in (self.typed + d, d):
            if typed in keys:
                self.typed = typed
                self.sel = keys.index(typed)
                return
        self.typed, self.message = "", "There is no number %s in the list." % d

    def mouse(self, button, col, row, down):
        """Press selects, release on the same line starts. A swipe scrolls: the list follows the
        finger, so a swipe up selects later entries, and it never starts one."""
        if button in (64, 65) and down:
            self.move(-1 if button == 64 else 1)
        elif button == 32 and self.finger is not None:
            if row != self.finger:
                if not self.swiped:
                    self.swiped, self.pressed, self.sel = True, None, self.before
                self.sel = min(max(self.sel + self.finger - row, 0), len(self.items) - 1)
                self.finger = row
        elif button == 0:
            hit = self.areas.get(row)
            if down:
                self.finger, self.before, self.swiped = row, self.sel, False
                self.pressed = hit
                if hit is not None:
                    self.sel = hit
            else:
                started = hit is not None and hit == self.pressed
                self.pressed = self.finger = None
                return started
        return False

    def readable(self, seconds):
        return bool(select.select([self.fd], [], [], seconds)[0])

    def swallow(self, quiet, data=b""):
        """Read and drop input until `quiet` seconds of silence; returns the first bytes of it.
        An open bracketed paste may pause for longer, but not forever."""
        first, inside = data[:10], False
        while True:
            begin, end = data.rfind(PASTE), data.rfind(PASTE_END)
            if begin != end:
                inside = begin > end
            if not self.readable(2 if inside else quiet):
                return first
            more = os.read(self.fd, 65536)
            if not more:
                return first
            first = (first + more)[:10]
            data = data[-5:] + more   # a marker can be split over two reads

    def is_paste(self, data):
        text = ESCAPES.sub(b"", data).decode("utf-8", "ignore").encode("utf-8")
        return PASTE in data or not (TYPED.fullmatch(text) or len(text.decode()) == 1)

    def run(self, wake):
        # Input from before the menu was visible can't be meant for it.
        early = self.swallow(0.05)
        if early and not early.strip(b"\x03"):   # except Ctrl+C
            return None
        if len(early) > 2:
            self.message = self.PASTED
        buf = b""
        while True:
            self.draw()
            # A lone Esc is only told apart from an arrow key by what follows it.
            ready, _, _ = select.select([self.fd, wake], [], [], 0.1 if buf else None)
            if wake in ready:
                os.read(wake, 1024)
            if self.fd in ready:
                data = os.read(self.fd, 65536)
                if not data:
                    return None
                if self.readable(0.02):   # the first read can hold just one key of a paste
                    data += os.read(self.fd, 65536)
                buf += data
                if self.is_paste(buf):
                    self.swallow(0.1, buf)
                    buf, self.typed, self.pressed, self.finger = b"", "", None, None
                    self.message = self.PASTED
            elif buf and not ready:
                if buf == b"\x1b":
                    return None
                buf = b""
            buf, action = self.handle(buf)
            if action == START:
                self.opening = True   # a quick tap is over before its line was ever marked
                self.draw()
            if action:
                return self.items[self.sel] if action == START else None

    def handle(self, buf):
        """Act on the input in buf. Returns what is not complete yet, and START, LEAVE or None."""
        while buf:
            self.message = ""
            action = None
            if buf[:1] != b"\x1b":
                action, buf = self.key(buf[:1]), buf[1:]
            elif buf[:2] == b"\x1b\x1b":
                action = LEAVE
            elif seq := SEQUENCE.match(buf):
                action, buf = self.sequence(*seq.groups()), buf[seq.end():]
            elif len(buf) == 1 or (buf[1:2] in (b"[", b"O") and len(buf) < 32):
                break   # not complete yet
            else:
                buf = buf[2:]
            if action:
                return buf, action
        return buf, None

    def key(self, key):
        """One typed character."""
        if key in b"\r\n\x04":   # Enter, or Ctrl+D as before
            return START
        if key in b"nNqQ\x03":
            return LEAVE
        if key.isdigit():
            self.digit(key.decode())
        elif key in b"aApPuU":   # Add an agent, Past chats and Updates: select, like a number
            self.typed = ""
            self.sel = next((n for n, i in enumerate(self.items) if i.key == key.decode().lower()), self.sel)
        else:
            self.typed = ""

    def sequence(self, args, final):
        """An arrow key, Home, End or a mouse report; anything else is ignored."""
        self.typed = ""
        if args[:1] == b"<":
            nums = args[1:].split(b";")
            if final in b"Mm" and len(nums) == 3 and all(x.isdigit() for x in nums):
                if self.mouse(*map(int, nums), final == b"M"):
                    return START
        elif final in b"ABCD":
            self.move(-1 if final in b"AD" else 1)
        elif final == b"H" or (final == b"~" and args in (b"1", b"7")):
            self.sel = 0
        elif final == b"F" or (final == b"~" and args in (b"4", b"8")):
            self.sel = len(self.items) - 1


def main():
    if len(sys.argv) > 4:
        return print_logo(sys.argv[4])
    if os.environ.get("TERM", "dumb") in ("", "dumb", "unknown"):
        return 3
    fd = os.open("/dev/tty", os.O_RDWR)
    size = os.get_terminal_size(fd)
    if size.columns < 30 or size.lines < 6:
        return 3
    menu = Menu(fd)
    wake, wake_w = os.pipe()
    os.set_blocking(wake_w, False)
    menu.check_online(wake_w)
    menu.check_waiting(wake_w)
    menu.check_due(wake_w)
    signal.set_wakeup_fd(wake_w)
    signal.signal(signal.SIGWINCH, lambda *a: None)
    for s in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(s, lambda *a: sys.exit(3))
    before = termios.tcgetattr(fd)
    choice = None
    try:
        # Own screen, no cursor, no auto-wrap, click reports, marked pastes.
        menu.write("\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[?1002h\x1b[?1006h\x1b[?2004h")
        tty.setraw(fd, termios.TCSADRAIN)
        choice = menu.run(wake)
    finally:
        # Keys typed ahead must not reach what opens next: a second Enter could answer a
        # prompt that is waiting in a resumed session, and a paste would be run by the shell.
        try:
            menu.swallow(0.05)
            menu.write("\x1b[?2004l\x1b[?1006l\x1b[?1002l\x1b[?7h\x1b[?25h\x1b[0m\x1b[?1049l")
        finally:
            termios.tcsetattr(fd, termios.TCSAFLUSH, before)
    if choice is None or choice.key == "n":
        return SHELL
    print(choice.agent)
    print(choice.folder)
    print(choice.task)
    return 0


sys.exit(main())
PY
if [[ "$1" == --logo ]]; then
    [[ "${TERM:-dumb}" == dumb ]] || python3 -I -S -c "$menu_py" "" "" "" "Normal shell" 2>/dev/null
    exit 0
fi

# What "Updates" work on, also for the reminder in the list.
BASELINE="$HOME/agent-inspector/baseline.py" PROJECT="$HOME/my-repo"

# "Updates" in the list: fixed commands to tap instead of copy. Each first shows what it would
# do, and only runs after a yes. They are in this file so that the checksum baseline covers them.
IFS= read -r -d '' commands_py <<'PY'
import os, re, select, signal, subprocess, sys, termios, textwrap, time, tty

HOME = os.path.expanduser("~")
COLOR = not os.environ.get("NO_COLOR")
# What the commands work on. Nothing else can be run from here.
BASELINE = os.environ["BASELINE"]
REPO, REMOTE, BRANCH = os.environ["PROJECT"], "origin", "main"
GITLEAKS = HOME + "/.local/bin/gitleaks"
SETTLE = 0.7   # seconds without taps after a new screen, so that a double tap can't say yes
SEQUENCE = re.compile(rb"\x1b[\[O]([0-?]*)[ -/]*([@-~])")
BACK = ("Back", None)


def run(*command, seconds=60):
    """Exit code and output, as plain text: output must not be able to drive the terminal."""
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=seconds,
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C.UTF-8"})
    except subprocess.TimeoutExpired:
        return -1, "No answer after %d seconds: %s" % (seconds, command[0])
    except OSError as error:
        return -1, str(error)
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", done.stdout.decode("utf-8", "replace"))
    return done.returncode, "".join(c for c in text if c == "\n" or c.isprintable()).strip()


def git(*args, seconds=60):
    return run("git", "-C", REPO, *args, seconds=seconds)


# Each command returns (text, label of the yes button or None, what yes does). Looking changes
# nothing; yes runs exactly what was shown.
def approve():
    status, text = run("python3", "-I", BASELINE, "approve")
    code = re.search(r"approve --code ([0-9a-f]{12})$", text, re.M)
    files = [line[5:] for line in text.split("\n") if line.startswith("WARN ")]
    if status == 0:
        return "Nothing to approve. All files are as you approved them.", None, None
    if status != 3 or not code:
        return "This can't be approved here.\n\n" + text, None, None
    # The code only fits the files as they are now: if one changes before yes, it is refused.
    return ("Changed since your last approval:\n\n" + "\n".join(files)
            + "\n\nApprove only if you know why each one changed."), "Approve", \
        lambda: run("python3", "-I", BASELINE, "approve", "--code", code[1])


def push():
    status, text = git("fetch", "-q", REMOTE, "+refs/heads/%s:refs/remotes/%s/%s" % (BRANCH, REMOTE, BRANCH))
    if status:
        return "GitHub can't be reached, so nothing can be pushed.\n\n" + text, None, None
    there = "refs/remotes/%s/%s" % (REMOTE, BRANCH)
    status, commit = git("rev-parse", "--verify", "refs/heads/" + BRANCH)
    status2, behind = git("rev-list", "--count", "%s..%s" % (commit, there))
    status3, commits = git("log", "--format=%h %s", "%s..%s" % (there, commit))
    if status or status2 or status3:
        return "Git gave an error. Nothing can be pushed.\n\n" + "\n".join((commit, behind, commits)), None, None
    if behind != "0":
        return "GitHub has %s commit(s) that this Deck doesn't have. Ask Claude to sort that out first." % behind, None, None
    if not commits:
        return "Nothing to push. GitHub already has everything.", None, None
    status, text = run(GITLEAKS, "git", "--redact", "--no-banner", "--no-color", "--exit-code", "9", "-v",
                       "--log-opts", commit, REPO, seconds=300)
    if status == 9:
        found = re.findall(r"^Fingerprint: *[0-9a-f]+:(.+):(.+):(\d+)$", text, re.M)
        return ("STOPPED: gitleaks found what looks like a password or key. Nothing was pushed.\n\n"
                + "\n".join("%s, line %s (%s)" % (file, line, rule) for file, rule, line in found)), None, None
    if status:
        return "The scan for passwords and keys failed, so nothing can be pushed.\n\n" + text, None, None
    lines = commits.split("\n")
    return ("%d commit(s) go to GitHub, branch %s. The scan for passwords and keys found nothing.\n\n"
            % (len(lines), BRANCH) + commits), "Push", \
        lambda: git("push", REMOTE, "%s:refs/heads/%s" % (commit, BRANCH), seconds=180)


COMMANDS = [("Approve checksum", approve), ("Push my project", push)]


class Screen:
    def __init__(self, fd):
        self.fd, self.top = fd, 0

    def write(self, text):
        data = text.encode("utf-8", "replace")
        while data:
            data = data[os.write(self.fd, data):]

    def draw(self, title, text, buttons, sel):
        """Title, text and the buttons under it, three lines each (one in a low window)."""
        size = os.get_terminal_size(self.fd)
        cols, lines = max(size.columns - 1, 10), size.lines
        high = 3 if lines >= 4 * len(buttons) + 8 else 1
        room = max(lines - 3 - len(buttons) * (high + (high > 1)), 1)
        body = [part for line in text.split("\n") for part in textwrap.wrap(line, cols - 2) or [""]]
        self.most = max(len(body) - room, 0)
        self.top = min(max(self.top, 0), self.most)
        out, self.areas = ["\x1b[0m\x1b[H\x1b[2J"], {}
        more = "   swipe for more" if self.most else ""
        out.append("\x1b[1;1H\x1b[1m %s\x1b[0m%s" % (title[:cols - 1], more[:max(cols - len(title) - 1, 0)]))
        for n, line in enumerate(body[self.top:self.top + room]):
            out.append("\x1b[%d;1H %s" % (3 + n, line))
        y = 3 + (min(len(body), room) + 1 if text else 0)
        y = min(y, lines - len(buttons) * (high + (high > 1)) + 1)
        for n, (label, _) in enumerate(buttons):
            style = ("30;43" if n == sel else "30;47") if COLOR else ("1;7" if n == sel else "7")
            for k in range(high):
                name = ("  " + label if k == high // 2 else "")[:cols - 2]
                out.append("\x1b[%d;2H\x1b[%sm%s\x1b[0m" % (y, style, name.ljust(cols - 2)))
                self.areas[y] = n
                y += 1
            y += high > 1
        self.write("".join(out))

    def settle(self):
        end = time.time() + SETTLE
        while (left := end - time.time()) > 0:
            if select.select([self.fd], [], [], left)[0] and not os.read(self.fd, 65536):
                return

    def ask(self, title, text, buttons, sel=0):
        """Show a screen and return what belongs to the chosen button; None for back."""
        self.top, pressed, finger, buf = 0, None, None, b""
        self.draw(title, text, buttons, sel)
        self.settle()
        while True:
            self.draw(title, text, buttons, sel)
            try:
                ready = select.select([self.fd, wake], [], [], 0.1 if buf else None)[0]
            except InterruptedError:
                continue
            if wake in ready:
                os.read(wake, 1024)
            if self.fd not in ready:
                if buf == b"\x1b":
                    return None
                if not ready:
                    buf = b""
                continue
            data = os.read(self.fd, 65536)
            if not data:
                return None
            buf += data
            if b"\x1b[200~" in buf:   # a paste never answers
                self.settle()
                buf = b""
            while buf:
                match = SEQUENCE.match(buf)
                if match:
                    (args, final), buf = match.groups(), buf[match.end():]
                elif buf[:1] == b"\x1b":
                    if len(buf) > 32:
                        buf = b""
                    break
                else:
                    key, buf = buf[:1], buf[1:]
                    if key in b"\r\n":
                        return buttons[sel][1]
                    if key in b"qQ\x03\x04":
                        return None
                    continue
                mouse = re.fullmatch(rb"<(\d+);(\d+);(\d+)", args)
                if mouse and final in b"Mm":
                    button, _, row = map(int, mouse.groups())
                    if button in (64, 65):
                        self.top += -3 if button == 64 else 3
                    elif button == 32 and finger is not None and row != finger:
                        self.top, finger, pressed = self.top + finger - row, row, None
                    elif button == 0 and final == b"M":
                        finger, pressed = row, self.areas.get(row)
                        sel = sel if pressed is None else pressed
                    elif button == 0:
                        hit, was, finger, pressed = self.areas.get(row), pressed, None, None
                        if hit is not None and hit == was:
                            return buttons[hit][1]
                elif final in b"AB":
                    sel = (sel + (1 if final == b"B" else -1)) % len(buttons)
                elif final == b"~" and args in (b"5", b"6"):
                    self.top += -5 if args == b"5" else 5

    def wait(self, title, text):
        self.draw(title, text, [], 0)


def main(screen):
    while True:
        choice = screen.ask("Updates", "", [(name, (name, look)) for name, look in COMMANDS] + [BACK])
        if choice is None:
            return
        name, look = choice
        screen.wait(name, "Checking\u2026 Nothing changes yet.")
        text, label, act = look()
        # Cancel is selected, so Enter alone never says yes.
        if label is None:
            screen.ask(name, text, [BACK])
        elif screen.ask(name, text, [(label, act), ("Cancel", None)], 1):
            screen.wait(name, "Working\u2026")
            status, text = act()
            screen.ask(name, ("Done.\n\n" if status == 0 else "It did NOT work.\n\n") + text, [BACK])


fd = os.open("/dev/tty", os.O_RDWR)
wake, wake_w = os.pipe()
os.set_blocking(wake_w, False)
signal.set_wakeup_fd(wake_w)
signal.signal(signal.SIGWINCH, lambda *a: None)
for s in (signal.SIGTERM, signal.SIGHUP):
    signal.signal(s, lambda *a: sys.exit(3))
before = termios.tcgetattr(fd)
screen = Screen(fd)
try:
    screen.write("\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[?1002h\x1b[?1006h\x1b[?2004h")
    tty.setraw(fd, termios.TCSADRAIN)
    main(screen)
finally:
    try:
        screen.write("\x1b[?2004l\x1b[?1006l\x1b[?1002l\x1b[?7h\x1b[?25h\x1b[0m\x1b[?1049l")
    finally:
        termios.tcsetattr(fd, termios.TCSAFLUSH, before)
PY

# " (running)" if the tmux session $1 is in the list $sessions.
running() { [[ $'\n'"$sessions"$'\n' == *$'\n'"$1"$'\n'* ]] && echo " (running)"; }

# Plain numbered list with the same numbers, for when the full-screen menu can't run.
# Needs only bash. Sets agent, dir and task; returns 1 after a normal shell.
simple_menu() {
    local -A place=()   # name -> line in known_agents
    local agents=() dirs=() f name i choice next=1 default=0 default_name="plain Claude"
    while IFS='|' read -r name _; do
        [[ -n "$name" ]] && place[$name]=$(( next++ ))
    done <<<"$known_agents"
    for f in "$HOME"/.claude/agents/*.md "$HOME"/*/.claude/agents/*.md; do
        [[ -f "$f" ]] || continue
        name="${f##*/}"; name="${name%.md}"
        [[ "$name" =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] || continue
        [[ " ${agents[*]} " == *" $name "* ]] && continue
        i="${place[$name]:-$(( next++ ))}"
        agents[i]="$name" dirs[i]="${f%/.claude/agents/*}"
    done
    [[ "${agents[1]}" == pm ]] && default=1 default_name=pm

    if command -v timeout >/dev/null \
        && ! timeout 1 bash -c 'exec 3<>"/dev/tcp/$1/443"' _ "$HOST" 2>/dev/null; then
        echo "offline"
    fi
    drain
    echo "Which agent do you plan to use?"
    for i in "${!agents[@]}"; do
        echo "  $i) ${agents[i]}$(running "claude-${agents[i]}")"
    done
    echo "  0) Plain Claude, no custom agent$(running claude)"
    [[ " ${agents[*]} " == *" agent-inspector "* ]] && echo "  a) Add an agent$(running new-agent)"
    echo "  p) Past chats$(running past-chats)"
    echo "  n) Normal shell"
    while true; do
        read -rp "Choice [Enter = $default, $default_name]: " choice
        [[ -t 0 ]] || exit 0
        # A typed line has nothing right behind it; a paste of several lines does.
        drain
        [[ -n "$dropped" ]] && echo "Paste ignored. Pick an agent first." && continue
        choice="${choice:-$default}"
        [[ "$choice" == [nNqQ] ]] && open_shell && return 1
        [[ "$choice" == [pP] ]] && agent="" dir="$HOME" task=past && return 0
        if [[ "$choice" == [aA] ]]; then
            for i in "${!agents[@]}"; do
                [[ "${agents[i]}" == agent-inspector ]] && agent="${agents[i]}" dir="${dirs[i]}" task=new && return 0
            done
        fi
        [[ "$choice" =~ ^(0|[1-9][0-9]?)$ ]] && [[ "$choice" == 0 || -n "${agents[choice]}" ]] && break
        echo "Invalid choice; enter a number or letter from the list."
    done
    agent="" dir="$HOME" task=""
    (( choice > 0 )) && agent="${agents[choice]}" dir="${dirs[choice]}"
    return 0
}

# Undo what a program that crashed may have left behind. $1 = its exit code; over 128 means
# it was killed, so it couldn't switch back from its own screen either.
reset_tty() {
    (( $1 > 128 )) && printf '\e[?1049l'
    [[ -n "$tty_state" ]] && stty "$tty_state" 2>/dev/null
    printf '\e[?2004l\e[?1006l\e[?1003l\e[?1002l\e[?1000l\e[?1l\e>\e[?7h\e[?25h\e[0m'
}

# One row of a button, for make_bar: $1 = its range, $2 = its names, from long to short. The
# first name that fits is used.
button() {
    local long short tiny
    if [[ -n "$row" ]]; then
        printf '%s' "#[range=user|$1,fg=#f0a35e,reverse]#{=|$width:#{$row}}#[norange,default]"
    else
        IFS='|' read -r long short tiny <<<"$2"
        printf '%s' "#[range=user|$1,bold,fg=#221a17,bg=#f0a35e]#{?#{e|>=:$width,15},$(centered "$long"),#{?#{e|>=:$width,9},$(centered "$short"),$(centered "$tiny")}}#[norange,default]"
    fi
}
centered() { printf '%s' "#{p|$width:#{p|-#{e|/:#{e|+:$width,#{w:#{l:$1}}},2}:#{l:$1}}}"; }

# The buttons under a chat or shell, instead of tmux's own bar. $1 = the first button's name,
# $2 = the key table, $3 = what a tap on it does, and the rest = the buttons beside it, each as
# "copy|its names", where copy, output or paste is what a tap on it does. Only for this session:
# the key table keeps the mouse actions away from other tmux sessions. A tap in the chat goes to Claude if it reads the
# mouse, and to --tap above if not. A swipe scrolls, see swipe below; Shift and drag selects text.
# Sets bar, to be added to a tmux command.
make_bar() {
    local target="=$session:" first="$1" table="$2" switch="$3" name row fill line n=0 width='#{E:@wide}' count
    shift 3
    # The interval is 0, because nothing in the bar changes with time.
    bar=(';' set-option -t "$target" status 3 ';' set-option -t "$target" status-interval 0
        ';' set-option -t "$target" status-style default)
    if [[ -n "$KONSOLE_DBUS_WINDOW" ]]; then
        for name in KONSOLE_DBUS_SERVICE KONSOLE_DBUS_SESSION KONSOLE_DBUS_WINDOW; do
            bar+=(';' set-environment -t "$target" "$name" "${!name}")
        done
    fi
    # Three rows that look like two, so that the names are in the middle: half blocks, the names,
    # half blocks. Fixed colors, so that the names are readable in every profile. The half blocks
    # are the dark part (reversed) and the orange is background, which always fills the row up to
    # its edge, so that no line can show between the rows.
    count=$(( 1 + $# )) && [[ -n "$KONSOLE_DBUS_WINDOW" ]] && (( count++ ))
    printf -v fill '%400s' ''
    # In options of the session, because tmux takes no more than 16 KB in one go.
    bar+=(';' set-option -t "$target" @wide "#{e|/:#{e|-:#{client_width},$(( 2 * count - 2 ))},$count}"   # with gaps of two
        ';' set-option -t "$target" @upper "${fill// /▀}" ';' set-option -t "$target" @lower "${fill// /▄}")
    for row in @upper '' @lower; do
        line="#[align=left]$(button switch "$first")"
        for name in "$@"; do line+="  $(button "${name%%|*}" "${name#*|}")"; done
        [[ -n "$KONSOLE_DBUS_WINDOW" ]] && line+="  $(button newtab '+ New agent tab|+ New tab|+ Tab')"
        bar+=(';' set-option -t "$target" "status-format[$((n++))]" "$line")
    done
    bar+=(
        ';' set-option -t "$target" key-table "$table"
        ';' set-option -t "$target" mouse on
        ';' bind-key -T "$table" MouseUp1Status if-shell -F '#{==:#{mouse_status_range},switch}' "$switch"
            "if-shell -F '#{==:#{mouse_status_range},newtab}' { run-shell -b \"'$self' --new-tab\" }
             if-shell -F '#{m/r:^(copy|output|paste)\$,#{mouse_status_range}}' {
                 run-shell -b \"'$self' --#{mouse_status_range} #{pane_id}\" }"
        ';' bind-key -T "$table" MouseUp1Pane if-shell -F '#{||:#{pane_in_mode},#{mouse_any_flag}}' "$release"
            "run-shell -b \"'$self' --tap #{pane_id} #{mouse_y} #{pane_pid}\""
        ';' bind-key -T "$table" WheelUpPane if-shell -F '#{||:#{pane_in_mode},#{mouse_any_flag}}' 'send-keys -M' 'copy-mode -e')
    for name in MouseDown1Pane SecondClick1Pane DoubleClick1Pane TripleClick1Pane; do
        bar+=(';' bind-key -T "$table" "$name" "$press")
    done
    bar+=(';' bind-key -T "$table" MouseDrag1Pane "$swipe" ';' bind-key -T "$table" MouseDragEnd1Pane "$lift")
    # While text is scrolled back, tmux reads the keys of its copy mode, which all tmux sessions
    # share. In sessions that aren't from this list, tmux's own actions stay. A tap goes back to
    # the end, where typing works.
    for name in copy-mode copy-mode-vi; do
        bar+=(
            ';' bind-key -T "$name" MouseUp1Pane if-shell -F "$ours" 'send-keys -X cancel'
            ';' bind-key -T "$name" MouseDown1Pane if-shell -F "$ours" "$press" select-pane
            ';' bind-key -T "$name" MouseDrag1Pane if-shell -F "$ours" "$swipe" 'select-pane ; send-keys -X begin-selection'
            ';' bind-key -T "$name" MouseDragEnd1Pane if-shell -F "$ours" "$lift" 'send-keys -X copy-pipe-and-cancel')
    done
}

# Swipe to scroll, as tmux commands. Konsole reports a finger that moves as a mouse drag. @swipe
# is the row where the finger was last; every row it moves scrolls one line. Claude and other
# programs that read the mouse get turns of the wheel, and the rest scrolls in tmux's history.
# A program only hears of a press when it ends without a swipe, so a swipe never presses anything.
ours='#{m:claude*,#{key-table}}'
sgr='#{&&:#{mouse_any_flag},#{mouse_sgr_flag}}'   # reads the mouse, in the usual format
at='#{e|+:#{mouse_x},1};#{e|+:#{mouse_y},1}'
older='#{e|-:#{mouse_y},#{@swipe}}' newer='#{e|-:#{@swipe},#{mouse_y}}'   # rows moved down, up
press="set-option -pF @swipe '#{mouse_y}' ; if-shell -F '#{&&:#{mouse_any_flag},#{!:#{mouse_sgr_flag}}}' 'send-keys -M'"
lift="set-option -pu @swipe"
release="if-shell -F '$sgr' { run-shell -C \"send-keys -l '\\e[<0;${at}M'\" } ; send-keys -M"
swipe="if-shell -F '#{==:#{@swipe},}' {} {
    if-shell -F '#{e|>:#{mouse_y},#{@swipe}}' {
        if-shell -F '#{pane_in_mode}' { run-shell -C 'send-keys -X -N $older scroll-up' } {
            if-shell -F '$sgr' { run-shell -C \"send-keys -N $older -l '\\e[<64;${at}M'\" } {
                copy-mode -e ; run-shell -C 'send-keys -X -N $older scroll-up' } } }
    if-shell -F '#{e|<:#{mouse_y},#{@swipe}}' {
        if-shell -F '#{pane_in_mode}' { run-shell -C 'send-keys -X -N $newer scroll-down' } {
            if-shell -F '$sgr' { run-shell -C \"send-keys -N $newer -l '\\e[<65;${at}M'\" } } } }
    set-option -pF @swipe '#{mouse_y}'"

# The model in known_agents for the agent $1.
model_of() {
    local name group short model full
    while IFS='|' read -r name group short model full; do
        [[ "$name" == "$1" ]] && echo "$model" && return
    done <<<"$known_agents"
}

# Open the tmux session of $agent (or $task) and return when Claude or the session is closed.
open_agent() {
    local bar session cmd args err status answer model closed=0   # closed = the exit code of a normal end
    if [[ -n "$agent" ]]; then
        session="claude-$agent"
        cmd=(claude --agent "$agent")
        model=$(model_of "$agent")
        [[ -n "$model" ]] && cmd+=(--model "$model")
        [[ "$task" == new ]] && session=new-agent cmd+=("$new_agent")
    elif [[ "$task" == past ]]; then
        # Claude Code's own list of chats; Esc there comes back here, with
        # exit code 1; a chat that ends normally has 0, so both count as normal.
        # Without the "agent" from settings.json, each chat goes on with its own agent.
        session=past-chats closed=01
        cmd=(claude --settings '{"agent":""}' --resume)
    else
        session="claude"
        # settings.json sets "agent": "pm"; the built-in "claude" agent overrides it.
        cmd=(claude --agent claude)
    fi
    command -v tmux >/dev/null || to_shell "tmux was not found, so Claude can't be started here. This is a normal shell."

    # The window starts read-only and tmux unlocks it after 1.5 s: a second Enter must not
    # answer a prompt that is waiting in the chat. Unlocking comes first, because tmux skips
    # the rest after an error. "=name" matches a session name exactly instead of by prefix.
    local unlock=(';' run-shell -b -d 1.5 -C 'if-shell -F "#{client_readonly}" "switch-client -r"')
    make_bar '≡ Switch agent|≡ Switch|Switch' claude detach-client 'copy|Copy command|Copy|Copy'
    if tmux has-session -t "=$session" 2>/dev/null; then
        args=(attach-session -f read-only -t "=$session" "${unlock[@]}" "${bar[@]}")
    else
        command -v claude >/dev/null || to_shell "claude was not found. This is a normal shell."
        [[ -d "$dir" && -x "$dir" ]] || to_shell "Can't open the folder $dir. This is a normal shell."
        # If Claude ends with an error, its last output stays until a key is pressed.
        args=(new-session -A -f read-only -s "$session" -c "$dir" "${cmd[@]}" "${unlock[@]}"
            ';' set-option -p remain-on-exit key
            ';' set-option -p remain-on-exit-format 'Claude stopped with an error (#{?pane_dead_signal,signal #{pane_dead_signal},code #{pane_dead_status}}). Press a key to go back to the list.'
            ';' set-hook -p pane-died "if-shell -F '#{m/r:^[$closed]\$,#{pane_dead_status}}' kill-pane"
            "${bar[@]}")
    fi
    drain
    { err=$(tmux "${args[@]}" 2>&1 >&3 3>&-); status=$?; } 3>&1
    [[ -t 0 ]] || exit 0   # the window was closed
    (( status == 0 )) && return

    reset_tty "$status"
    echo "tmux could not open the session $session, or it stopped with an error (code $status)."
    [[ -n "$err" ]] && printf '%s\n' "$err"
    drain
    read -rp "Enter: back to the list. n: normal shell. " answer
    [[ "$answer" == [nNqQ] ]] && open_shell
}

main() {
    local sessions result status agent dir task
    while [[ -t 0 && -t 1 ]]; do
        # Names of the running tmux sessions, one per line.
        sessions=$(tmux list-sessions -F '#{session_name}' 2>/dev/null)
        result=$(BASELINE="$BASELINE" PROJECT="$PROJECT" python3 -I -S -c "$menu_py" "$sessions" "$HOST" "$known_agents" 2>/dev/null)
        status=$?
        [[ -t 0 ]] || break
        case "$status" in
            0)
                { IFS= read -r agent; IFS= read -r dir; IFS= read -r task; } <<<"$result"
                ;;
            10)
                open_shell
                continue
                ;;
            *)
                # 3 = refused before drawing (tiny or basic terminal).
                (( status != 3 )) && reset_tty "$status"
                simple_menu || continue
                ;;
        esac
        if [[ "$task" == commands ]]; then
            drain
            BASELINE="$BASELINE" PROJECT="$PROJECT" python3 -I -S -c "$commands_py" 2>/dev/null || reset_tty $?
            continue
        fi
        open_agent
    done
}

# On one line, so that bash has read everything before the long wait starts.
main; exit 0
