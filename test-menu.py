#!/usr/bin/env python3
"""Tests for claude-autostart.sh. Uses a stand-in home and claude, and its own tmux
sockets (menutest-outer = the "terminal", menutest-inner = the sessions the menu makes).
Usage: test-menu.py [script [part ...]]   Never touches the default tmux socket.
The parts (layout start sizes paste session state tap clip clip-shell swipe swipe-chat shell-logo extra commands commands-split end) can run side by side. TMUX_BIN = another tmux."""
import json, os, re, shutil, socket, subprocess, sys, tempfile, threading, time
SCRIPT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__)) + "/claude-autostart.sh")
REAL = os.path.expanduser("~")
T = tempfile.mkdtemp(prefix="mt-")
TMUX = os.environ.get("TMUX_BIN", "/usr/bin/tmux"); SOCK = os.path.basename(T) + "-"   # own sockets, so that runs do not meet
H = T + "/home"; B = H + "/.local/bin"
# A fixed set of agents, so that changes to the real registry don't break the tests.
AGENTS = {
    "pm": ("System", "Front desk: routes requests, runs multi-agent jobs, tracks issues; no domain work"),
    "agent-inspector": ("System", "Quality check: runs the validation pipeline; checks, migrates and creates agents"),
    "device-helper": ("Deck upkeep", "Everyday device upkeep: storage, updates, performance, backups, cleanup; settings, apps and plugins"),
    "notetaker": ("Coding", "Turns rough notes into short, tidy ones"),
    "dev-buddy": ("Coding", "Coding: editors, containers (Podman, Docker), git, tests, your projects")}
fails = 0
# Stand-in for Claude's server; NET is what the script under test sees: up, down or hang.
NET = "up"; server = socket.create_server(("127.0.0.1", 0), backlog=50); seen_net = []
def serve():
    while True:
        c, _ = server.accept(); c.settimeout(2)
        try: seen_net.append(c.recv(100))
        except OSError as e: seen_net.append(e)
        c.close()
threading.Thread(target=serve, daemon=True).start()
def install():
    s = open(SCRIPT, encoding="utf-8").read(); port = {"up": server.getsockname()[1]}.get(NET, 1)
    for a, b in (("HOST=api.anthropic.com", "HOST=127.0.0.1"), (", 443)", ", %d)" % port), ('/443"', '/%d"' % port)): s = s.replace(a, b)
    if NET == "hang": s = s.replace("socket.create_connection(", "time.sleep(60) or socket.create_connection(").replace("'exec 3<>", "'sleep 60; exec 3<>")
    wfile(B + "/claude-autostart.sh", s, True)

def tm(sock, *a):
    return subprocess.run([TMUX, "-L", SOCK + sock, *a], capture_output=True, text=True, env={**os.environ, "HOME": H, "TMUX": ""})
def wfile(p, s, x=False):
    os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(s)
    if x: os.chmod(p, 0o755)
def reset():
    tm("outer", "kill-server"); tm("inner", "kill-server"); time.sleep(.1)
    shutil.rmtree(H, ignore_errors=True); os.makedirs(B)
    wfile(H + "/.claude/agent-registry.json", json.dumps({"agents": {n: {"group": g, "definition": "~/.claude/agents/%s.md" % n, "purpose": p} for n, (g, p) in AGENTS.items()}}))
    for n in AGENTS: wfile(H + "/.claude/agents/%s.md" % n, "---\nname: %s\n---\n" % n)
    install()
    wfile(B + "/claude", '#!/bin/bash\n[[ $1 == agents ]] && { echo x >>~/asked; cat ~/chats 2>/dev/null; exit; }\necho "FAKECLAUDE args=[$*] pwd=[$PWD]"; [[ -f ~/mode ]] && . ~/mode; read -r x; echo "GOT[$x]"; sleep 600\n', True)
    wfile(B + "/tmux", '#!/bin/bash\nexec %s -L %sinner "$@"\n' % (TMUX, SOCK), True)
    wfile(H + "/.bashrc", '[[ $- != *i* ]] && return\nunset PROMPT_COMMAND; PS1="SHELL> "\nclaudetmux() { CLAUDE_AUTOSTART_NOASK=1 "$HOME/.local/bin/claude-autostart.sh"; }\n'
          'if [[ -z "$TMUX" && -z "$CLAUDE_AUTOSTART_SKIP" ]]; then exec "$HOME/.local/bin/claude-autostart.sh"; fi\n')
def term(w=100, h=30, env=(), cmd=("bash",), path=None):
    tm("outer", "kill-server"); time.sleep(.05)
    e = ["env", "-i", "HOME=" + H, "PATH=" + (path or B + ":/usr/bin"), "LANG=en_US.UTF-8", "TERM=xterm-256color", *env]
    tm("outer", "-f", "/dev/null", "new-session", "-d", "-x", str(w), "-y", str(h), "-s", "t", "sleep 600")
    tm("outer", "set", "-g", "remain-on-exit", "on"); tm("outer", "set", "-g", "status", "off")
    tm("outer", "resize-window", "-t", "t", "-x", str(w), "-y", str(h))
    tm("outer", "respawn-pane", "-k", "-t", "t", *e, *cmd)
def scr(color=False): return tm("outer", "capture-pane", "-p", "-J", "-t", "t", *(["-e"] if color else [])).stdout
def keys(*k): tm("outer", "send-keys", "-t", "t", *k); time.sleep(.12)
def raw(s): tm("outer", "send-keys", "-t", "t", "-H", *["%02x" % b for b in s.encode()]); time.sleep(.15)
def wait(text, t=4):
    end = time.time() + t
    while time.time() < end:
        if text in scr(): return True
        time.sleep(.04)
    return False
def dead(): return tm("outer", "display", "-p", "-t", "t", "#{pane_dead}").stdout.strip() == "1"
def inner(): return sorted(tm("inner", "list-sessions", "-F", "#{session_name}").stdout.split())
def mode(): return tm("outer", "display", "-p", "-t", "t", "alt=#{alternate_on} mouse=#{mouse_any_flag} cur=#{cursor_flag} wrap=#{wrap_flag}").stdout.strip()
def ok(name, cond, extra=""):
    global fails
    fails += not cond
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else "\n" + str(extra) + "\n" + scr()))
def shell(name):
    """A usable shell with a clean terminal."""
    good = wait("SHELL>"); time.sleep(.3)   # an old prompt may be visible while leftover input is still being dropped
    keys("echo A$((40+2))", "Enter")
    ok(name, good and wait("A42") and not dead() and mode() == ("alt=1 mouse=1 cur=1 wrap=1" if re.search("agents|Agents +Copy +Paste", scr().split("SHELL>")[-1]) else "alt=0 mouse=0 cur=1 wrap=1"), mode())
def menu(**k):
    term(**k)
    return wait("Choose an agent")
def claude(name, sess, args, pwd=None):
    good = wait("FAKECLAUDE args=[%s] pwd=[%s]" % (args, pwd or H))
    ok(name, good and sess in inner(), inner())
def click(row, col=10): raw("\x1b[<0;%d;%dM" % (col, row)); raw("\x1b[<0;%d;%dm" % (col, row))
def row_of(t):
    s = tm("outer", "capture-pane", "-p", "-t", "t").stdout
    return next((i for i, l in enumerate(s.split("\n"), 1) if t in l), None) or sys.exit("no row %r in:\n%s" % (t, s))

def sel(): return next((l.split(" > ", 1)[1].split()[0] for l in scr().split("\n") if " > " in l), None)
def bar():
    """The highlighted part of the screen: [(row, text)]."""
    return [(i, m[1]) for i, l in enumerate(scr(True).split("\n"), 1) for m in re.finditer("\x1b\\[[0-9;]*(?:30;43|30m\x1b\\[43|\\b7)m(?:\x1b\\[[0-9;]*m)*([^\x1b]*)", l)]
def top(): return " ".join(scr().split("\n")[:4])
def used(): return len(scr().rstrip().split("\n"))
def rows(): return {n: row_of(" %s  %s" % (n, t)) for n, t in zip("1p2345a0un", ("pm", "Past chats", "device-he", "notetaker", "dev-buddy", "agent-ins", "Add an agent", "Plain Claude", "Updates", "Normal shell"))}
GROUPS = ("Start here", "My Deck", "Code", "Agents", "No agent")
SPEC = """\
 Start here  > 1  pm               not sure who to ask
               p  Past chats       open an old one

 My Deck       2  device-helper    storage, speed, backups
               3  notetaker        tidy up notes            running

 Code          4  dev-buddy        code, containers, git

 Agents        5  agent-inspector  check or create agents
               a  Add an agent     make a new one

 No agent      0  Plain Claude     just Claude
               u  Updates          approve, push
               n  Normal shell     type commands
"""
FULL = {"1": "pm: Sends your request to the right agent, runs jobs that need several agents, and tracks issues. It doesn't do the work itself.",
        "2": "device-helper: Storage, updates, performance, backups, cleanup, settings, apps and plugins.",
        "3": "notetaker: Turns rough notes into short, tidy ones.",
        "4": "dev-buddy: Editors, containers (Podman, Docker), git, tests and help with your projects.",
        "5": "agent-inspector: Runs the validation pipeline. Checks, migrates and creates agents.",
        "p": "Past chats: Choose", "a": "Add an agent: agent-inspector asks", "0": "Plain Claude: ", "u": "Updates: Tap", "n": "Normal shell: "}

def paste(text, brackets=True):
    """Paste as a terminal does: newlines become CR; brackets only if the program asked for them."""
    wfile(T + "/paste", text); r = tm("outer", "load-buffer", "-b", "p", T + "/paste"); r.returncode and sys.exit(r.stderr); tm("outer", "paste-buffer", *(["-p"] if brackets else []), "-b", "p", "-t", "t"); time.sleep(.5)
def pieces(*parts, gap=.03):
    for s in parts: tm("outer", "send-keys", "-t", "t", "-H", *["%02x" % b for b in s.encode()]); time.sleep(gap)
    time.sleep(.4)
def attached(sess="claude-pm"): return tm("inner", "list-clients", "-t", "=" + sess, "-F", "#{client_flags}").stdout.split()
def mode_file(s): wfile(H + "/mode", s)
def session_tests():
    global NET
    M = "Choose an agent"
    # Claude closes -> back to the list, again and again; n still works
    for what, how in (("Claude ends", "exit 0"), ("Claude ends after a while", "sleep 2.5; exit 0")):
        reset(); mode_file(how); menu()
        for i in range(3): keys("Enter"); time.sleep(3 if "sleep" in how else .6); ok("%s: back to the list (%d)" % (what, i + 1), wait(M) and sel() == "1" and not inner() and " running" not in scr(), inner())
        keys("n"); shell(what + ", n -> shell")
    for what, how, code in (("fails at once", "echo OOPS >&2; exit 3", "code 3"), ("fails later", "sleep 2; echo OOPS; exit 1", "code 1"), ("is killed", "echo OOPS; kill -9 $$", "signal 9")):
        reset(); mode_file(how); menu(); keys("Enter"); ok("Claude %s: its error stays readable" % what, wait("Press a key to go back") and "OOPS" in scr() and code in scr()); print(scr().rstrip())
        time.sleep(1.7); ok("Claude %s: no fast loop" % what, "OOPS" in scr() and inner() == ["claude-pm"]); keys("Enter"); ok("Claude %s: a key goes back to the list" % what, wait(M) and not inner()); keys("n"); shell("Claude %s, n -> shell" % what)
    # detach and return to the same chat
    reset(); menu(); keys("Enter"); wait("FAKECLAUDE"); time.sleep(1.8); keys("hello", "Enter"); ok("typing reaches claude", wait("GOT[hello]")); keys("C-b"); keys("d")
    ok("detach: back to the list, pm shown as running", wait(M) and re.search("pm .* running", scr())); keys("Enter"); ok("picking a running agent goes back to that chat", wait("GOT[hello]") and inner() == ["claude-pm"])
    tm("inner", "kill-session", "-t", "=claude-pm"); ok("session killed from outside: back to the list", wait(M) and " running" not in scr())
    # the same chat open in a second window
    keys("Enter"); wait("FAKECLAUDE"); time.sleep(1.8)
    tm("outer", "new-window", "-d", "-n", "two", "env", "-i", "HOME=" + H, "PATH=" + B + ":/usr/bin", "LANG=en_US.UTF-8", "TERM=xterm-256color", B + "/claude-autostart.sh"); time.sleep(.8)
    tm("outer", "send-keys", "-t", "t:two", "Enter"); time.sleep(.6); fl = attached(); ok("open in another window: same chat in both, the first stays usable", inner() == ["claude-pm"] and len(fl) == 2 and sum("read-only" in f for f in fl) == 1, fl)
    tm("outer", "kill-window", "-t", "t:two"); time.sleep(1.8); ok("second window closed early: the first is not locked", len(attached()) == 1 and "read-only" not in attached()[0], attached()); keys("still", "Enter"); ok("and still takes input", wait("GOT[still]"))
    # the bar under a chat
    reset(); wfile(B + "/busctl", '#!/bin/bash\necho "$*" >>~/tabs; [[ $* == *profile ]] && echo \'s "Campfire"\'; exit 0\n', True)
    def bottom(): return scr().rstrip().split("\n")[-2]
    def press(text, row=29): line = bottom(); click(row, line.index(text) + 3); time.sleep(.6)
    menu(w=76, env=["KONSOLE_DBUS_SERVICE=:1.5", "KONSOLE_DBUS_SESSION=/Sessions/1", "KONSOLE_DBUS_WINDOW=/Windows/1"]); keys("Enter"); wait("FAKECLAUDE"); time.sleep(1.8)
    ok("bar: three buttons, a third of the width each, names in the middle", re.fullmatch(r" {5}≡ Switch agent {13}Copy command {12}\+ New agent tab *", bottom()) and scr().rstrip().split("\n")[27::2] == ["  ".join([c * 24] * 3) for c in "▀▄"] and all("\x1b[7m" in l or ";7m" in l or "\x1b[7;" in l for l in scr(True).split("\n")[27:30:2]), scr(True).split("\n")[27:])
    names = scr(True).split("\n")[28]; ok("bar: bold names in fixed colors", len(re.findall(r"\x1b\[(?:0;)?1m", names)) == 3 and not re.search(r"\x1b\[(?:3[0-7]|4[0-7]|9[0-7]|10[0-7])m", names), repr(names))
    s = tm("inner", "show-options", "-t", "claude-pm").stdout; ok("bar: nothing runs while idle", "status-interval 0" in s and "#(" not in s, s)
    press("New agent tab", 30); ok("bar: last row, new tab with the same profile", open(H + "/tabs").read().rstrip().endswith("/Windows/1 org.kde.konsole.Window newSession ss Campfire " + H), open(H + "/tabs").read())
    wfile(B + "/busctl", "#!/bin/bash\nexit 1\n", True); press("New agent tab"); ok("bar: without D-Bus the key is shown", wait("press Ctrl+Shift+T"))
    keys("still", "Enter"); ok("bar: typing still reaches claude", wait("GOT[still]")); press("Switch agent", 28); ok("bar: first row, switch goes to the list, the chat keeps running", wait(M) and re.search("pm .* running", scr()) and inner() == ["claude-pm"])
    ok("bar: other tmux sessions keep their own", "claude" not in tm("inner", "show-options", "-g", "key-table").stdout and "off" in tm("inner", "show-options", "-g", "mouse").stdout)
    click(1, 1); keys("Enter"); time.sleep(2); click(30, 24); ok("bar: last row, far end of the left button", wait(M)); keys("n"); menu(w=40); keys("Enter"); time.sleep(2); ok("bar: narrow and outside Konsole", "Switch agent" in bottom() and "New agent" not in bottom(), bottom())
    # session gone or started between showing the list and Enter
    reset(); tm("inner", "new-session", "-d", "-s", "claude-pm", "sleep 600"); menu(); tm("inner", "kill-server"); time.sleep(.1); keys("Enter"); claude("session gone meanwhile: started new", "claude-pm", "--agent pm --model sonnet")
    reset(); menu(); tm("inner", "new-session", "-d", "-s", "claude-pm", "echo OTHER; sleep 600"); keys("Enter"); ok("session started elsewhere meanwhile: joined", wait("OTHER") and inner() == ["claude-pm"])
    # extra Enter
    for what in ("new", "running"):
        reset()
        if what == "running": tm("inner", "new-session", "-d", "-s", "claude-pm", B + "/claude")
        menu(); keys("Enter")
        for i in range(8): keys("Enter")
        ok("%s agent: 8 more Enters in the first second ignored" % what, wait("FAKECLAUDE") and "GOT[" not in scr()); time.sleep(1.2); ok("%s agent: unlocked afterwards" % what, len(attached()) == 1 and "read-only" not in attached()[0], attached()); ok("%s agent: none arrived late" % what, "GOT[" not in scr()); keys("hi", "Enter"); ok("%s agent: then input works" % what, wait("GOT[hi]"))
    # window closed: nothing may keep running except the chat
    for what, k in (("in the list", ()), ("in Claude", ("Enter",)), ("in the simple menu", None)):
        reset(); menu(**({"env": ["TERM=dumb"]} if k is None else {})); [keys(x) for x in k or ()]; time.sleep(.8); tm("outer", "kill-server"); time.sleep(.8)
        left = [l for l in subprocess.run(["pgrep", "-af", "claude-autostart.sh|" + SOCK + "inner"], capture_output=True, text=True).stdout.split("\n") if T in l and not re.search("tmux -L " + SOCK + "inner new-session", l)]   # that one is the server with the chat
        ok("window closed %s: script ends, no loop" % what, not left and not attached() and inner() == (["claude-pm"] if k else []), (left, inner()))
    # a tmux that always fails, and PATH without ~/.local/bin
    reset(); wfile(B + "/tmux", "#!/bin/bash\n[[ $1 == *-session ]] || exit 1\n[[ $1 == has* ]] && exit 1\necho RUN >> ~/count; echo BADTMUX >&2; exit 1\n", True); menu(); keys("Enter"); ok("tmux fails at once: error readable", wait("BADTMUX") and wait("back to the list")); time.sleep(1); ok("tmux fails at once: tried once, no loop", open(H + "/count").read() == "RUN\n"); keys("Enter"); ok("then Enter: back to the list", wait(M)); keys("Enter"); time.sleep(.6); keys("n", "Enter"); shell("tmux fails, n -> shell")
    reset(); term(path="/usr/bin", cmd=(B + "/claude-autostart.sh",)); ok("PATH without ~/.local/bin: opens", wait(M)); keys("Enter"); claude("PATH without ~/.local/bin: claude found", "claude-pm", "--agent pm --model sonnet")
    # claudetmux
    reset(); mode_file("exit 0"); term(env=["CLAUDE_AUTOSTART_SKIP=1"]); wait("SHELL>"); keys("claudetmux", "Enter"); wait(M); keys("Enter"); time.sleep(.8); ok("claudetmux: back to the list after Claude", wait(M)); keys("n"); shell("claudetmux: then n returns to the calling shell"); keys("echo L$SHLVL", "Enter"); ok("claudetmux: no nested shell", wait("L1"))
    # offline
    for NET, first, later in (("up", False, False), ("down", None, True), ("hang", False, True)):
        reset(); t = time.time(); menu(w=76, h=44); shown = time.time() - t; now = "offline" in top(); ok("network %s: list shown without waiting (%.2f s)" % (NET, shown), shown < .7 and (first is None or now == first))
        keys("Down"); ok("network %s: keys work at once" % NET, sel() == "p"); at = rows(); time.sleep(max(0, 1.35 - (time.time() - t))); ok("network %s: after 1 second %s" % (NET, "offline at the top" if later else "nothing shown"), ("offline" in top()) == later and scr().count("offline") == later and rows() == at)
        if later: print(scr().rstrip())
        t = time.time(); keys("n"); shell("network %s: n -> shell" % NET); ok("network %s: n is quick" % NET, time.time() - t < 1.2, time.time() - t)
        t = time.time(); term(env=["TERM=dumb"]); wait("Choice [Enter"); t = time.time() - t; ok("network %s: simple menu within about 1 second (%.2f s), offline %s" % (NET, t, later), t < 1.6 and ("offline" in scr()) == later); keys("n", "Enter"); shell("network %s: simple menu n -> shell" % NET)
    NET = "down"; reset(); menu(); time.sleep(.3); a = "offline" in scr(); n = server.getsockname()[1]
    keys("Enter"); claude("offline: an agent can still be opened", "claude-pm", "--agent pm --model sonnet"); ok("offline was shown", a); NET = "up"; reset()
    ok("network check sent no data", seen_net and not any(isinstance(x, bytes) and x for x in seen_net), seen_net[:5])
def paste_tests():
    leak = H + "/LEAK"; hit = "touch " + leak
    one = "echo running a long command quietly 3 && " + hit
    many = "cd /tmp\n3\n\n%s\nn\n%s\n1\n" % (hit, hit)
    big = "\n".join("echo line %d n q; %s" % (i, hit) for i in range(300)) + "\n"
    def clean(name, prompt, note=True):
        """Still in the menu with pm selected, nothing started or run."""
        ok(name, prompt in scr() and not dead() and not os.path.exists(leak) and not inner() and "GOT[" not in scr()
           and (prompt != "Choose an agent" or sel() == "1") and (not note or "Paste ignored" in scr()), (inner(), os.path.exists(leak)))
    def leaves(name):
        keys("n", "Enter"); shell(name + ", then n -> shell"); time.sleep(.2); ok(name + ": nothing leaked into the shell", not os.path.exists(leak))
    M = "Choose an agent"
    for br in (True, False):
        for what, text in (("one line", one), ("one line + newline", one + "\n"), ("several lines", many), ("%d bytes" % len(big), big), ("starts with n", "n\n" + hit + "\n"), ("starts with 5", "5\n" + hit + "\n"), ("starts with a newline", "\n" + hit + "\n")):
            name = "paste %s, %s" % ("with brackets" if br else "without brackets", what)
            reset(); menu(); paste(text, br); clean(name, M); leaves(name)
    for text in ("n", "5\n", "\n", "q\n"): reset(); menu(); paste(text); clean("short bracketed paste %r" % text, M)
    reset(); menu(); paste(one); keys("Enter"); claude("paste, then Enter starts pm", "claude-pm", "--agent pm --model sonnet"); ok("and nothing reached claude", "GOT[" not in scr() and not os.path.exists(leak))
    reset(); menu(); paste(one); keys("4"); ok("message goes away on the next key", "Paste ignored" not in scr() and sel() == "4"); keys("Enter"); claude("paste, then 4 Enter", "claude-dev-buddy", "--agent dev-buddy")
    reset(); menu(); pieces("\x1b[20", "0~echo n", "q\r5\r", hit + "\r", "n", "\x1b[2", "01~"); clean("bracketed paste and its markers split across reads", M); leaves("split paste")
    reset(); menu(); pieces("\x1b[200~echo", "n", "\r", "q", hit + "\r\x1b[201~", gap=.6); clean("bracketed paste with 0.6 s pauses", M); leaves("slow paste")
    reset(); menu(); pieces("echo a", "n", "5", "\r", hit + "\r"); clean("paste without brackets split across reads", M); leaves("split paste without brackets")
    reset(); menu(); pieces("\x1b[200~abc\x1b[201~n\r" + hit + "\r"); clean("end marker hidden inside the paste", M); leaves("hidden end marker")
    reset(); menu(); pieces("\x1b[200~never closed"); time.sleep(2.5); clean("paste that never ends doesn't lock the menu", M); leaves("unfinished paste")
    # before the menu is ready: python made slow, so that the paste certainly comes first
    for what, text in (("one line", one + "\n"), ("several lines", many), ("%d bytes" % len(big), big), ("n first", "n\n" + hit + "\n"), ("with Ctrl+D", "\x04\n\x04" + hit + "\n")):
        reset(); wfile(B + "/python3", '#!/bin/bash\nsleep .5\nexec /usr/bin/python3 "$@"\n', True)
        term(cmd=(B + "/claude-autostart.sh",)); time.sleep(.15); paste(text); wait(M); time.sleep(.2); clean("paste during startup, " + what, M, False); leaves("startup paste, " + what)
    reset()
    for d in (0, .03, .06, .09, .12, .15, .2): term(); time.sleep(d); paste(many); wait(M); time.sleep(.2); clean("paste %.2f s after opening" % d, M, False)
    # crash, and the simple menu
    C = "Choice [Enter"
    reset(); wfile(B + "/python3", "#!/bin/bash\nprintf '\\e[?1049h\\e[?2004h' >/dev/tty; stty raw -echo </dev/tty; sleep .8; kill -9 $$\n", True)
    term(); time.sleep(.3); paste(many); wait(C); time.sleep(.2); clean("paste while python crashes", C, False); leaves("crash paste")
    for what, text in (("one line", one), ("one line + newline", one + "\n"), ("several lines", many), ("%d bytes" % len(big), big), ("n first", "n\n" + hit + "\n"), ("5 first", "5\n" + hit + "\n"), ("Ctrl+D first", "\x04" + hit + "\n"), ("Ctrl+D inside", "abc\x04\x04")):
        reset(); term(env=["TERM=dumb"]); wait(C); paste(text); clean("simple menu paste, " + what, C, False)
        if not text.endswith("\n"): keys("Enter")
        leaves("simple menu paste, " + what)
    reset(); term(w=28, h=30); wait(C); keys("C-d"); tm("outer", "resize-window", "-t", "t", "-x", "100", "-y", "30"); claude("simple menu Ctrl+D = Enter", "claude-pm", "--agent pm --model sonnet")
    reset(); term(w=28, h=30); wait(C); paste(many); keys("4", "Enter"); tm("outer", "resize-window", "-t", "t", "-x", "100", "-y", "30"); claude("simple menu: paste, then 4 Enter", "claude-dev-buddy", "--agent dev-buddy"); ok("and nothing reached claude", "GOT[" not in scr() and not os.path.exists(leak))

def state_tests():
    def chats(**status):   # what Claude Code says about the running chats
        pids = dict(l.split() for l in tm("inner", "list-panes", "-a", "-F", "#{session_name} #{pane_pid}").stdout.splitlines())
        wfile(H + "/chats", json.dumps([{"pid": int(pids["claude-" + n.replace("_", "-")]), "kind": "interactive", "status": s} for n, s in status.items()]))
    def line(t): return next(l for l in scr().split("\n") if t in l)
    def runs(n, what="sleep 600"): tm("inner", "new-session", "-d", "-s", "claude-" + n, what)
    def start(): reset(); runs("pm"); runs("dev-buddy"); runs("notetaker")
    for w, h in ((68, 40), (68, 30), (55, 24), (55, 55), (40, 14), (76, 17)):   # half and square windows first
        start(); chats(pm="busy", dev_buddy="waiting", notetaker="idle"); good = menu(w=w, h=h) and wait("needs you", 2)
        ok("%dx%d: needs you and ready only beside the right agents" % (w, h), good and "needs you" in line("dev-buddy") and scr().count("needs you") == 1 and "running" in line(" pm  ") and scr().count(" running") == 1 and " ready" in line("notetaker") and scr().count(" ready ") == 1)
        before = [l.replace(" needs you", "  running ").rstrip() for l in scr().split("\n")]; keys("4"); ok("%dx%d: also when selected" % (w, h), "> 4" in line("dev-buddy") and "needs you" in line("dev-buddy"))
        if (w, h) == (68, 30):
            keys("1"); at = rows(); chats(pm="busy", dev_buddy="busy", notetaker="idle"); end = time.time() + 8
            while "needs you" in scr() and time.time() < end: time.sleep(.1)
            ok("answered: back to running, nothing jumps", rows() == at and [l.rstrip() for l in scr().split("\n")] == before, [x for x in zip(before, scr().split("\n")) if x[0] != x[1].rstrip()]); print(scr())
            tm("inner", "kill-session", "-t", "=claude-dev-buddy"); end = time.time() + 8
            while line("dev-buddy").rstrip().endswith("running") and time.time() < end: time.sleep(.1)
            ok("ended meanwhile: no longer running", not line("dev-buddy").rstrip().endswith("running") and scr().count(" running") == 1)
    start(); menu(); time.sleep(.6); ok("no answer from claude: says running", scr().count(" running") == 3 and "needs you" not in scr())
    for bad in ("{oops", "[1]", '{"a": 1}', "[]"): wfile(H + "/chats", bad); menu(); time.sleep(.4); ok("odd answer %s: says running" % bad, scr().count(" running") == 3 and "needs you" not in scr())
    reset(); runs("pm", "printf ' Trust this folder?\\n > No, exit\\n   Yes, I trust\\n enter to confirm'; sleep 600"); wfile(H + "/chats", "[]"); menu(); ok("trust question of a new chat: needs you", wait("needs you", 2) and "needs you" in line(" pm "))
    keys("Enter"); ok("and Enter opens it without answering", wait("Trust this folder?") and "claude-pm" in inner())
    reset(); menu(); time.sleep(.5); ok("nothing running: claude is not asked", not os.path.exists(H + "/asked"))
    # the logo
    def logo(): return "\u2580" in scr()
    for w, h, want in ((68, 40, 1), (68, 23, 1), (68, 22, 0), (55, 55, 1), (55, 23, 1), (55, 14, 0), (45, 45, 1), (42, 40, 1), (41, 40, 0), (30, 40, 0)):
        good = menu(w=w, h=h); s = scr(); ok("%dx%d: %s, every agent visible" % (w, h, "logo" if want else "no logo"), good and logo() == want and len(rows()) == 10 and "KONSOLE" in s and (not want or not s.split("\n")[0].strip() and "\u2584" in s.split("\n")[1]) and all(len(l) <= w for l in s.split("\n")))
    menu(w=68, h=30); s = scr(True); ok("logo in its own colors", "38;2;240;163;94" in s and "38;2;243;231;218" in s)
    menu(w=68, h=30, env=["NO_COLOR=1"]); ok("NO_COLOR: no logo", not logo() and "KONSOLE" in scr())
    menu(w=68, h=40); tm("outer", "resize-window", "-t", "t", "-x", "68", "-y", "14"); time.sleep(.3); a = logo(); tm("outer", "resize-window", "-t", "t", "-x", "68", "-y", "40"); time.sleep(.3); ok("resize: logo goes and comes back", not a and logo() and scr().count("KONSOLE") == 1)
    # tap: the line shows it, also when press and release arrive together
    reset(); wfile(B + "/tmux", '#!/bin/bash\n[[ $1 == has-session ]] && sleep 1\nexec %s -L %sinner "$@"\n' % (TMUX, SOCK), True)
    for w in (68, 40):
        menu(w=w, h=30); r = row_of("dev-buddy"); tm("outer", "pipe-pane", "-t", "t", "cat >" + T + "/out"); raw("\x1b[<0;9;%dM\x1b[<0;9;%dm" % (r, r)); time.sleep(.3)
        out = open(T + "/out", encoding="utf-8", errors="replace").read(); ok("%d wide: a quick tap marks the line as opening" % w, re.search("> 4  (dev-buddy *)?opening\u2026", out), repr(re.findall(".{60}dev-buddy.{60}", out))); tm("inner", "kill-server")

# A stand-in question: arrows move the marker, Enter answers. The first argument is the hint line.
QUESTION = r"""
import os, sys, termios, tty
hint, mouse = sys.argv[1], len(sys.argv) > 2
answers, at = ["No, exit", "Yes, I trust this folder", "Yes, and a longer answer\n     on a second line"], 0
tty.setraw(0); mouse and sys.stdout.write("\x1b[?1000h\x1b[?1006h")
while True:
    sys.stdout.write("\x1b[H\x1b[2J" + "\r\n".join(["Trust this folder?", "", " \u276f not a marker, just chat text", ""] + [" %s %s" % ("\u276f" if i == at else " ", a.replace("\n", "\r\n")) for i, a in enumerate(answers)] + ["", " " + hint])); sys.stdout.flush()
    k = os.read(0, 100)
    open(os.path.expanduser("~/typed"), "a").write(repr(k) + "\n")
    if k == b"\x1b[B": at = min(at + 1, 2)
    if k == b"\x1b[A": at = max(at - 1, 0)
"""
def tap_tests():
    START, CHAT = "enter to confirm \u00b7 esc to cancel", "tab to amend \u00b7 esc to cancel"
    def typed(): return open(H + "/typed").read().split() if os.path.exists(H + "/typed") else []
    def ask(hint, status=None, more="", w=68):
        reset(); wfile(H + "/q.py", QUESTION); mode_file("exec python3 ~/q.py '%s' %s" % (hint, more)); wfile(H + "/chats", "[]")
        menu(w=w, h=30); keys("Enter"); wait("Trust this folder?")
        if status: wfile(H + "/chats", json.dumps([{"pid": int(tm("inner", "list-panes", "-a", "-F", "#{pane_pid}").stdout), "status": status}]))
    def tap(text, times=1):
        r = row_of(text)
        for _ in range(times): raw("\x1b[<0;9;%dM\x1b[<0;9;%dm" % (r, r))
        time.sleep(1)
    D, E = r"b'\x1b[B'", r"b'\r'"
    ask(START); tap("Yes, I trust"); ok("tap in the first 1.5 s does nothing", not typed(), typed()); time.sleep(1)
    for text in ("Trust this", "not a marker", "esc to cancel"): tap(text)
    ok("taps beside the answers do nothing", not typed(), typed()); tap("Yes, I trust"); ok("tap on Yes: marker moved, then Enter once", typed() == [D, E], typed())
    for w in (68, 40):
        ask(START, w=w); time.sleep(1.8); tap("No, exit"); ok("%d wide: tap on the marked answer" % w, typed() == [E], typed())
        ask(START, w=w); time.sleep(1.8); tap("on a second line"); ok("%d wide: tap on an answer's second line" % w, typed() == [D, D, E], typed())
    ask(START); time.sleep(1.8); tap("Yes, I trust", 3); ok("triple tap answers once", typed() == [D, E], typed())
    for status, want in (("waiting", [D, E]), ("busy", []), ("idle", []), (None, [])):
        ask(CHAT, status); time.sleep(1.8); tap("Yes, I trust"); ok("question in a chat, Claude says %s: %s" % (status, "answered" if want else "nothing happens"), typed() == want, typed())
    ask(START, "idle"); time.sleep(1.8); tap("Yes, I trust"); ok("text that looks like a question in an idle chat: nothing happens", not typed(), typed())
    ask(START, more="mouse"); time.sleep(1.8); tap("Yes, I trust"); ok("a program that reads the mouse gets the tap itself", len(typed()) in (1, 2) and all("[<0;9;" in k for k in typed()), typed())

def swipe_tests(chat=False):
    def swipe(a, b, step=1, lift=True, col=10):
        way = step if b > a else -step
        raw("\x1b[<0;%d;%dM" % (col, a))
        for y in [*range(a + way, b, way), b]: raw("\x1b[<32;%d;%dM" % (col, y))
        if lift: raw("\x1b[<0;%d;%dm" % (col, b))
    def pos(sess="0"): return tm("inner", "display", "-p", "-t", inner()[0], "#{pane_in_mode} #{scroll_position}").stdout.strip()
    def got():
        try: return open(H + "/got").read()
        except OSError: return ""
    for w, h in () if chat else ((68, 30), (36, 24)):
        size = "%dx%d: " % (w, h); reset(); menu(w=w, h=h); first = sel()
        swipe(14, 11); ok(size + "list: swipe up by 3 selects 3 further", sel() == "3" and "FAKECLAUDE" not in scr(), sel())
        swipe(10, 12); ok(size + "list: swipe down by 2 goes back 2", sel() == "p", sel())
        swipe(4, 20, 4); ok(size + "list: it stops at the first", sel() == "1", sel()); swipe(20, 4, 4); swipe(20, 4, 4); ok(size + "list: and at the last", sel() == "n", sel())
        r = row_of("dev-buddy"); swipe(r, r + 1, lift=False); raw("\x1b[<32;10;%dM\x1b[<0;10;%dm" % (r, r)); time.sleep(.4); ok(size + "list: back on the same row starts nothing", "Choose an agent" in scr() and not inner(), inner())
        raw("\x1b[<0;10;%dM\x1b[<32;14;%dM\x1b[<0;14;%dm" % (r, r, r)); ok(size + "list: a tap that slides sideways still starts", wait("FAKECLAUDE args=[--agent dev-buddy"))
        reset(); menu(w=w, h=h); keys("n"); wait("SHELL>"); keys("clear; seq 1 90", "Enter"); time.sleep(.3)
        swipe(5, 13); ok(size + "shell: swipe down by 8 scrolls back 8 and stays", pos() == "1 8", pos())
        swipe(13, 10); ok(size + "shell: swipe up by 3", pos() == "1 5", pos()); swipe(3, 15, 6); ok(size + "shell: fast swipe of 12 rows in two steps", pos() == "1 17", pos())
        raw("\x1b[<0;9;9M\x1b[<0;9;9m"); ok(size + "shell: a tap while scrolled back goes to the end", pos() == "0", pos()); keys("echo T$((40+2))", "Enter"); ok(size + "shell: and typing works at once", wait("T42")); swipe(3, 9)
        swipe(18, 1, 3); ok(size + "shell: swipe to the end leaves scrolling", pos() == "0", pos()); keys("echo A$((40+2))", "Enter"); ok(size + "shell: typing works again", wait("A42"))
        swipe(5, 8); raw("\x1b[<65;5;5M"); ok(size + "shell: wheel after a swipe", pos() == "0", pos())
    if not chat: return
    APP = "stty raw -echo; printf '\\e[?1049h\\e[?%sh\\e[?1006h'; echo READY; exec cat >>~/got"
    for m in (1000, 1002, 1003):
        reset(); mode_file(APP % m); menu(w=68, h=30); keys("Enter"); wait("READY"); time.sleep(1.8)
        swipe(5, 8); ok("Claude with mouse mode %d: swipe down is the wheel, no press" % m, got() == "".join("\x1b[<64;10;%dM" % y for y in (6, 7, 8)), repr(got()))
        wfile(H + "/got", ""); swipe(12, 4, 4); ok("and swipe up, fast", got().count("\x1b[<65;10;") == 8 and "[<0;" not in got(), repr(got()))
        wfile(H + "/got", ""); click(9); ok("and a tap is one press and one release", got() == "\x1b[<0;10;9M\x1b[<0;10;9m", repr(got()))
        wfile(H + "/got", ""); click(9); click(9); time.sleep(.5); ok("and two quick taps are two", got() == "\x1b[<0;10;9M\x1b[<0;10;9m" * 2, repr(got()))
        wfile(H + "/got", ""); raw("\x1b[<64;5;5M"); ok("and the wheel still works", got() == "\x1b[<64;5;5M", repr(got()))
    # Claude's classic screen: no mouse, the text scrolls in tmux
    reset(); mode_file("seq 1 90; echo READY"); menu(w=68, h=30); keys("Enter"); wait("READY"); time.sleep(1.8); swipe(5, 12); ok("classic chat: swipe scrolls back 7", pos() == "1 7", pos())
    # a tmux session of someone's own keeps tmux's actions in copy mode
    tm("inner", "new-session", "-d", "-s", "zz", "-x", "60", "-y", "20", "seq 1 90; sleep 600"); tm("inner", "set", "-g", "mouse", "on")
    tm("outer", "respawn-pane", "-k", "-t", "t", "env", "-u", "TMUX", "TERM=xterm-256color", TMUX, "-L", SOCK + "inner", "attach", "-t", "zz"); time.sleep(.6)
    swipe(5, 9, lift=False); r = tm("inner", "display", "-p", "-t", "zz", "#{pane_in_mode} #{selection_present} #{scroll_position}").stdout.strip(); raw("\x1b[<0;10;9m")
    ok("another tmux session: dragging still selects", r == "1 1 0", r)

def clip_tests(shells=False):
    K = ["KONSOLE_DBUS_SERVICE=:1.5", "KONSOLE_DBUS_SESSION=/Sessions/1", "KONSOLE_DBUS_WINDOW=/Windows/1"]
    BUS = """#!/usr/bin/python3
import json, os, sys
c = os.path.expanduser("~/clip"); a = sys.argv[1:]
if "setClipboardContents" in a: assert a[-2] == "s"; open(c, "w").write(a[-1])
elif "getClipboardContents" in a: print(json.dumps({"type": "s", "data": [open(c).read() if os.path.exists(c) else ""]}))
"""
    def clip(text=None):
        if text is not None: wfile(H + "/clip", text); return
        try: return open(H + "/clip").read()
        except OSError: return None
    def press(text):
        line = scr().rstrip().split("\n")[-2]; text in line or print("NO BUTTON", text, scr()); click(len(scr().rstrip().split("\n")) - 1, line.index(text) + 2); time.sleep(.9)
    def chat(*answers, w=68, bus=BUS, known=True):
        reset(); wfile(B + "/busctl", bus, True); menu(w=w, h=30, env=K); keys("Enter"); wait("FAKECLAUDE"); time.sleep(1.8)
        pid = int(tm("inner", "list-panes", "-a", "-F", "#{pane_pid}").stdout); wfile(H + "/chats", json.dumps([{"pid": 1, "sessionId": "other"}] + [{"pid": pid, "sessionId": "abc-1", "status": "idle"}] * known))
        said = [{"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": "```\nno\n```"}, {"type": "text", "text": a}]}} for a in answers]
        wfile(H + "/.claude/projects/-p/abc-1.jsonl", "\n".join(map(json.dumps, [{"type": "user", "message": {"content": "```\nmine\n```"}}, *said, {"type": "assistant", "isSidechain": True, "message": {"content": [{"type": "text", "text": "```\nside\n```"}]}}, {"type": "mode"}])) + "\n{broken")
    LONG = "git -C ~/my-repo fetch -q origin some-long-branch && git -C ~/my-repo show FETCH_HEAD:a/b/install.sh > ~/x.sh && bash ~/x.sh"
    if not shells:
        for w in (68, 36):
            size = "%d wide: " % w; chat("Old:\n```bash\nls -la\n```", "First:\n\n```bash\n%s\n```\n\nThen run `git push origin main` and see `config.toml` or `not a command`." % LONG, w=w)
            line = scr().rstrip().split("\n")[-2]; ok(size + "three names fit", all(x in line for x in (("Switch agent", "Copy command", "New agent tab") if w > 50 else ("Switch", "Copy", "New tab"))), line)
            press("Copy"); ok(size + "Copy takes the last command", clip() == "git push origin main" and "Copied: git push" in scr(), (clip(), scr()))
            press("Copy") if "Copy" in scr().rstrip().split("\n")[-2] else (click(29, w // 2), time.sleep(.9)); ok(size + "tap again: the one before, whole", clip() == LONG, clip()); ok(size + "nothing was typed in the chat", "GOT[" not in scr() and "push" not in scr().split("Copied")[0], scr())
            click(29, w // 2); time.sleep(.9); ok(size + "and again: from an older answer", clip() == "ls -la", clip()); click(29, w // 2); time.sleep(.9); ok(size + "then round to the last", clip() == "git push origin main", clip())
        chat("```console\n$ echo '#(touch ~/LEAK) #{pane_id} %H'\nout\n```\n```json\n{}\n```"); press("Copy"); ok("a prompt and its output are left out, and nothing in the text is run", clip() == "echo '#(touch ~/LEAK) #{pane_id} %H'" and "#(touch ~/LEAK) #{pane_id} %H" in scr() and not os.path.exists(H + "/LEAK"), (clip(), scr()))
        chat("1. Do\n   ```sh\n   cd a\n     ls\n   ```"); press("Copy"); ok("block in a list, two lines", clip() == "cd a\n  ls", repr(clip()))
        chat("```bash\n-v --help \x1b[201~\n```"); press("Copy"); ok("control characters are dropped", clip() == "-v --help [201~", repr(clip()))
        chat("Just words."); press("Copy"); ok("no command yet: says so", clip() is None and "No command to copy yet" in scr(), scr())
        chat("```\nls\n```", known=False); press("Copy"); ok("unknown chat: says so", clip() is None and "can't be read" in scr(), scr())
        chat("```\nls\n```", bus="#!/bin/bash\nexit 1\n"); press("Copy"); ok("no clipboard: says so", "didn't answer" in scr() and "Copied" not in scr(), scr())
        return
    for w in (68, 36):
        size = "%d wide: " % w; reset(); wfile(B + "/busctl", BUS, True); menu(w=w, h=30, env=K); keys("n"); wait("SHELL>"); press("Paste"); ok(size + "Paste: empty clipboard says so", "Nothing to paste" in scr(), scr()); time.sleep(4)
        clip("echo B$((40+2))\n"); press("Paste"); ok(size + "Paste types it and doesn't press Enter", "SHELL> echo B$((40+2))" in scr() and "B42" not in scr(), scr()); keys("Enter"); ok(size + "Enter runs it", wait("B42"))
        clip("echo C$((40+2))\necho D$((40+2))\r\n"); press("Paste"); ok(size + "two lines: nothing runs before Enter", "D$((40" in scr() and "C42" not in scr(), scr()); keys("Enter"); ok(size + "then both run", wait("D42") and "C42" in scr())
        clip("touch ~/LEAK\x1b[201~\ntouch ~/LEAK\n"); press("Paste"); time.sleep(.3); ok(size + "an end marker in the text can't run anything", not os.path.exists(H + "/LEAK"), scr()); keys("C-c")
        keys("clear; seq 1 90", "Enter"); time.sleep(.3); raw("\x1b[<64;5;5M" * 3); clip("echo E$((40+2))"); press("Paste"); keys("Enter"); ok(size + "Paste while scrolled back", wait("E42"))
        keys("clear", "Enter"); keys("seq 1 40", "Enter"); time.sleep(.4); press("Copy"); ok(size + "Copy: everything the last command printed", clip() == "\n".join(map(str, range(1, 41))) and ("40 lines of output" in scr()), repr(clip()))
        keys("Enter"); keys("Enter"); keys("half ty"); time.sleep(15.5 if w < 50 else .1); w < 50 and (press("Copy"), ok(size + "Copy: not the prompts, nor what is typed", clip() == "\n".join(map(str, range(1, 41))), repr(clip()))); keys("C-u")
        wfile(H + "/say", "Review these files first.\nTo approve:\n  python3 -I ~/agent-inspector/baseline.py approve --code 0123456789ab\n"); keys("clear", "Enter"); keys("cat ~/say", "Enter"); time.sleep(4.5)
        tm("inner", "set", "-p", "-t", inner()[0], "-u", "@copied"); press("Copy"); ok(size + "Copy: three lines", clip().count("\n") == 2 and "3 lines of output" in scr(), (clip(), scr()))
        time.sleep(4.2); press("Copy"); ok(size + "Copy again: the command in it, whole though it wraps", clip() == "python3 -I ~/agent-inspector/baseline.py approve --code 0123456789ab", clip())
        time.sleep(4.2); press("Paste"); ok(size + "and Paste puts it at the prompt", "--code 0123456789ab" in "".join(scr().split("SHELL>")[-1].split("\n")) if w > 50 else True, scr()); keys("C-c")
        keys("clear", "Enter"); keys("true", "Enter"); time.sleep(.4); tm("inner", "set", "-p", "-t", inner()[0], "-u", "@copied"); press("Copy"); ok(size + "Copy: a command that printed nothing", "Nothing to copy yet" in scr(), scr()); time.sleep(4.2)
        keys("cat", "Enter"); clip("one\ntwo"); press("Paste"); ok(size + "a program without marked pastes: several lines refused", "can't be pasted here" in scr() and "two" not in scr(), scr()); keys("C-c")
        press("Agents" if w < 68 else "Go to agents"); ok(size + "the left button still goes to the list", wait("Choose an agent"))

def logo_shell_tests():
    for w, h, want in ((68, 40, 1), (55, 24, 1), (36, 40, 1), (33, 40, 0), (68, 14, 0)):
        reset(); menu(w=w, h=h); keys("n"); good = wait("SHELL>"); s = scr(); ok("%dx%d: %s above the normal shell" % (w, h, "logo" if want else "one line"), good and ("\u2580\u2580" in s.split("SHELL>")[0]) == want and s.count("KONSOLE") == 1 and re.search(r"Normal\s.*\bshell" if want else "Normal shell", s, re.S) and (not want or not s.split("\n")[0].strip() and "\u2584" in s.split("\n")[1]), s)
        if (w, h) == (68, 40): print(s); keys("echo A$((40+2))", "Enter"); ok("and the shell works", wait("A42")); keys("exit", "Enter"); ok("exit goes back to the list", wait("Choose an agent"))
    # split view after the shell has opened: the logo stays whole, and so does what was typed
    reset(); menu(w=82, h=40); keys("n"); wait("SHELL>"); keys("echo A$((40+2))", "Enter"); wait("A42"); keys("half typed"); before = [l.rstrip() for l in scr().split("\n")][:12]
    for w in (41, 36, 34, 82): tm("outer", "resize-window", "-t", "t", "-x", str(w), "-y", "40"); time.sleep(.4); now = [l.rstrip() for l in scr().split("\n")][:12]; ok("split to %d columns: logo and typed text unchanged" % w, now == before and "SHELL> half typed" in now, now)
    print(scr()); reset(); menu(env=["NO_COLOR=1"]); keys("n"); wait("SHELL>"); ok("NO_COLOR: one line above the shell", ">_ KONSOLE  Normal shell" in scr() and "\u2580\u2580" not in scr().split("SHELL>")[0])

def layout_tests():
    # no question first, and the old question's keys do no harm
    reset(); term(); ok("opens directly, without a question", wait("Choose an agent") and "Use Claude" not in scr())
    keys("y"); ok("y (old answer) is ignored", sel() == "1" and not dead())
    # layout
    reset(); tm("inner", "new-session", "-d", "-s", "claude-notetaker", "sleep 600")
    for w, h, high in ((160, 45, 25), (76, 44, 25), (80, 25, 25), (70, 22, 22), (70, 21, 21), (60, 25, 24), (76, 20, 19), (76, 18, 18), (76, 17, 14), (76, 14, 14), (76, 12, 12)):
        good = menu(w=w, h=h); s = scr(); print("--- %dx%d\n%s---" % (w, h, s.rstrip() + "\n"))
        ok("%dx%d: %d lines, all entries and groups" % (w, h, high), good and used() == high and len(rows()) == 10 and all(s.count(" %s  " % g) == 1 for g in GROUPS), used())
        ok("%dx%d: running marker only on notetaker" % (w, h), re.search(r"  3  notetaker .* running", s) and s.count(" running") == 1)
        ok("%dx%d: pm selected, one highlight" % (w, h), sel() == "1" and len(bar()) == 1 and "pm" in bar()[0][1], bar())
        if w >= 70 and h >= 18: ok("%dx%d: exactly the list the user asked for" % (w, h), "\n".join(l.rstrip() for l in SPEC.split("\n")) in "\n".join(l.rstrip() for l in s.split("\n")))
    for w, h in ((40, 45), (30, 45)): good = menu(w=w, h=h); s = scr(); print("--- %dx%d\n%s---" % (w, h, s.rstrip() + "\n")); ok("%dx%d narrow: group names left out, entries kept" % (w, h), good and len(rows()) == 10 and "My Deck" not in s and sel() == "1")
    menu(w=76, h=44); at = rows(); place = row_of("pm: Sends"); got = []
    for n, text in ((n, FULL[n]) for n in "1p2345a0un"):
        s = scr(); got.append(sel() == n and rows() == at and used() <= 25 and row_of(text.split(":")[0] + ":") == place and text in " ".join(s.split())
                              and not any(t.split(":")[0] + ":" in s for t in FULL.values() if t != text)); keys("Down")
    ok("only the selected full text, in a fixed place; nothing jumps", all(got), got)
    term(w=76, h=44, env=["NO_COLOR=1"]); wait("Choose an agent"); ok("NO_COLOR: selection still marked", sel() == "1" and len(bar()) == 1 and "\x1b[3" not in scr(True), repr(scr(True))[:600])
    # navigation
    def path(name, *steps):
        menu(); got = []
        for k, want in steps: keys(k); got.append((k, sel(), want))
        ok(name, all(g == w for _, g, w in got), got)
    path("Down visits every entry and wraps", *[("Down", n) for n in "p2345a0un1"])
    path("Up visits every entry and wraps", *[("Up", n) for n in "nu0a5432p1"])
    path("Left and Right step too", ("Right", "p"), ("Right", "2"), ("Left", "p"), ("Left", "1"), ("Left", "n"), ("Right", "1"))
    path("number then arrows", ("5", "5"), ("Up", "4"), ("End", "n"), ("Home", "1"))
    # mouse: the whole line can be clicked; blank lines, title, description and hint can't
    menu(w=76, h=44); at = rows()
    for col in (1, 30, 76):
        tm("inner", "kill-session", "-t", "=claude-dev-buddy"); menu(w=76, h=44); click(at["4"], col); claude("click on dev-buddy at column %d" % col, "claude-dev-buddy", "--agent dev-buddy")
    menu(w=76, h=44)
    for r in set(range(1, 45)) - set(at.values()): click(r)
    ok("clicks on every other line do nothing", sel() == "1" and not dead())
    raw("\x1b[<0;9;%dM" % at["5"]); ok("press selects", sel() == "5"); raw("\x1b[<0;9;%dm" % at["4"]); ok("release on another line does nothing", sel() == "5" and wait("Choose an agent", .5))
    raw("\x1b[<2;9;%dM\x1b[<2;9;%dm" % (at["4"], at["4"])); ok("right click does nothing", sel() == "5")
    menu(); raw("\x1b[<65;9;9M"); ok("wheel down", sel() == "p"); raw("\x1b[<64;9;9M"); ok("wheel up", sel() == "1"); raw("\x1b[<0;9M\x1b[<0;9;9;9M"); ok("malformed mouse report ignored", sel() == "1")
    # live resize
    menu(); keys("5"); tm("outer", "resize-window", "-t", "t", "-x", "40", "-y", "8"); time.sleep(.3); ok("resize keeps the selection", sel() == "5" and "more " in scr()); keys("Up"); ok("Up after resize", sel() == "4")
    tm("outer", "resize-window", "-t", "t", "-x", "100", "-y", "30"); time.sleep(.3); ok("back to full size", used() == 25 and sel() == "4"); click(row_of("dev-buddy")); claude("click after resize", "claude-dev-buddy", "--agent dev-buddy")
    menu(); keys("5"); bad = []; count = 0
    for w in (31, 33, 40, 41, 42, 43, 45, 51, 52, 53, 54, 60, 67, 68, 69, 76, 100, 200):
        for h in (6, 9, 11, 14, 17, 18, 34):
            tm("outer", "resize-window", "-t", "t", "-x", str(w), "-y", str(h)); time.sleep(.35); s = scr(); count += 1
            if "Choose an agent" not in s or sel() != "5" or "agent-in" not in s or [l for l in tm("outer", "capture-pane", "-p", "-t", "t").stdout.split("\n") if re.match(" *(just|type|priv|stor|code|check|runn)", l)] or len(bar()) != 1 or not s.rstrip().endswith("shell"): bad.append((w, h))
    ok("%d window sizes: selection, title and hint visible, no row wraps" % count, not bad, bad)
    # agents added and removed
    def registry(n):
        reset(); q = H + "/.claude/agent-registry.json"; reg = json.load(open(q))
        for i in range(1, n + 1): reg["agents"]["y%d" % i] = {"group": "Many", "definition": "~/.claude/agents/y%d.md" % i, "purpose": "purpose %d" % i}; wfile(H + "/.claude/agents/y%d.md" % i, "---\nname: y%d\n---\n" % i)
        json.dump(reg, open(q, "w"))
    registry(20); menu(w=100, h=24); s = scr(); print(s); ok("many agents: list scrolls, says so, keeps the description", sel() == "1" and "(more below)" in s and "pm: Sends" in s)
    seen = []
    for i in range(30): seen.append(sel()); keys("Down")
    ok("every entry reachable while scrolling", sorted(seen) == sorted([str(i) for i in range(1, 26)] + list("pa0un")), seen)
    keys(*"15"); s = scr(); ok("scrolled: the group is still named", sel() == "15" and "(more above and below)" in s and "Many" in s)
    keys("End"); ok("more above", "(more above)" in scr()); click(row_of("25  y20")); claude("click while scrolled", "claude-y20", "--agent y20")
    reset(); reg = json.load(open(H + "/.claude/agent-registry.json")); del reg["agents"]["dev-buddy"]; json.dump(reg, open(H + "/.claude/agent-registry.json", "w")); os.remove(H + "/.claude/agents/dev-buddy.md")
    menu(); ok("agent removed: line gone", "dev-buddy" not in scr() and " 4  " not in scr() and "5  agent-inspector" in scr() and "Code" not in scr())
    # your own registry (read only), if there is one
    if not os.path.exists(REAL + "/.claude/agent-registry.json"): print("skipped: no agent registry of your own"); return
    reset(); shutil.copy(REAL + "/.claude/agent-registry.json", H + "/.claude/"); real = json.load(open(REAL + "/.claude/agent-registry.json"))["agents"]
    for n in real: wfile(H + "/.claude/agents/%s.md" % n, "---\nname: %s\n---\n" % n)
    ok("real registry: every agent listed", menu(w=140, h=45) and all(n in scr() for n in real)); print(scr())

def start_tests():
    # starting and leaving
    reset(); ok("menu opens", menu()); print(scr())
    keys("Enter"); claude("Enter starts pm", "claude-pm", "--agent pm --model sonnet")
    ok("no stray input reached claude", "GOT[" not in scr())
    tm("inner", "new-session", "-d", "-s", "claude-dev-buddy-old", "sleep 600")
    menu(); ok("pm shown as running", any("pm" in l and "running" in l for l in scr().split("\n")))
    ok("prefix session not taken for dev-buddy", not any(" dev-buddy " in l and "running" in l for l in scr().split("\n")))
    keys("Enter"); ok("Enter resumes pm", wait("FAKECLAUDE args=[--agent pm --model sonnet]") and inner().count("claude-pm") == 1 and len(inner()) == 2, inner())
    menu(); keys("0"); keys("Enter"); claude("0 Enter starts plain Claude although claude-pm exists", "claude", "--agent claude")
    menu(); keys("4"); keys("Enter"); claude("4 Enter starts dev-buddy, not dev-buddy-old", "claude-dev-buddy", "--agent dev-buddy")
    menu(); keys("Down", "Down", "Enter"); claude("arrows", "claude-device-helper", "--agent device-helper --model sonnet")
    menu(); raw("\x1bOB\x1bOB\r"); claude("application-mode arrow + Enter in one burst", "claude-device-helper", "--agent device-helper --model sonnet")
    reset(); menu(); keys("Up", "Up"); keys("Up", "Up", "Up"); keys("Enter"); ok("Up wraps round", wait("FAKECLAUDE args=[--agent agent-inspector]"))
    reset(); menu(); raw("\r\r"); ok("double Enter: the second one does not reach claude", wait("FAKECLAUDE args=[--agent pm --model sonnet]") and (time.sleep(.5), "GOT[" not in scr())[1])
    menu(); keys("9"); ok("unknown number explained", wait("no number 9")); keys("2", "1", "Enter"); ok("last number wins", wait("FAKECLAUDE args=[--agent pm --model sonnet]"))
    menu(); raw("\x1b["); time.sleep(.3); raw("\x1b[99~\x1b[1;5Cxyz"); ok("unknown keys ignored", "Choose an agent" in scr() and not dead())
    reset(); menu(); click(row_of("notetaker")); claude("click starts", "claude-notetaker", "--agent notetaker")
    menu(); r = row_of("notetaker"); raw("\x1b[<0;9;%dM" % r); raw("\x1b[<0;9;%dm" % (r - 1)); ok("press and release on different lines does nothing", "Choose an agent" in scr())
    click(row_of("Normal shell")); shell("click Normal shell")
    for k in ("n", "q", "Escape", "C-c"): menu(); keys(k); shell("menu %s -> shell" % k)
    # out of the shell and back
    def back(): return wait("> 1") and (time.sleep(.6), sel() == "1" and not inner())[1]
    def tap(text): click(28, scr().split("\n")[28].index(text) + 3); time.sleep(.6)
    K = ["KONSOLE_DBUS_SERVICE=:1.5", "KONSOLE_DBUS_SESSION=/Sessions/1", "KONSOLE_DBUS_WINDOW=/Windows/1", "MINE=a b"]
    reset(); tm("inner", "new-session", "-d", "-s", "other", "sleep 600"); menu(env=K); tm("inner", "set-environment", "-g", "MINE", "old"); tm("inner", "kill-session", "-t", "none"); keys("n"); shell("shell: opens"); ok("shell: the two buttons", "≡ Go to agents" in scr() and "+ New agent tab" in scr() and "Type exit" not in scr(), scr())
    keys("echo \"[$MINE|$TMUX|$PWD]\"", "Enter"); ok("shell: environment and folder of the window", wait("[a b||%s]" % os.getcwd()), scr()); tm("inner", "kill-session", "-t", "other")
    tap("Go to agents"); ok("shell: the button goes back to the list", back(), scr())
    keys("n"); shell("shell: a second time"); keys("sleep 60", "Enter"); time.sleep(.3); tap("Go to agents"); ok("shell: the button does not end a running command", "still running" in scr() and len(inner()) == 1, scr())
    keys("C-c"); keys("echo B$((40+2))", "Enter"); ok("shell: Ctrl+C stops only the command", wait("B42"))
    keys("sleep 60 &", "Enter"); time.sleep(.3); tap("Go to agents"); ok("shell: nor one in the background", len(inner()) == 1); keys("kill %1; wait", "Enter")
    keys("clear; seq 1 90", "Enter"); time.sleep(.3); raw("\x1b[<64;5;5M" * 8); ok("shell: the wheel scrolls back", "\n50" in scr(), scr()); keys("q")
    tm("outer", "set", "-g", "set-clipboard", "on"); keys("clear; echo; echo COPYTHIS", "Enter"); time.sleep(.3); r = row_of("COPYTHIS"); [raw("\x1b[<%s" % (e % r)) for e in ("0;1;%dM", "32;5;%dM", "32;8;%dM", "0;8;%dm")]; time.sleep(.4); ok("shell: dragging sideways copies nothing, as a drag is a swipe now", "COPYTHI" not in tm("outer", "show-buffer").stdout and "mode0" == "mode" + tm("inner", "display", "-p", "-t", inner()[0], "#{pane_in_mode}").stdout.strip(), tm("outer", "show-buffer").stdout)
    raw("exit\r\r"); ok("shell: exit goes back too, a second Enter does nothing", back(), scr())
    keys("n"); shell("shell: a third time"); keys("C-d"); ok("shell: so does Ctrl+D", back())
    keys("n"); shell("shell: before closing the window"); tm("outer", "kill-server"); time.sleep(.6); ok("shell: closes with the window", not inner(), inner())
    reset(); wfile(B + "/tmux", "#!/bin/bash\nexit 1\n", True); menu(); keys("n"); shell("shell: plain without tmux"); ok("shell: says how to go back", "Type exit to go back to your agents" in scr()); keys("exit", "Enter"); ok("shell: plain, exit goes back", wait("> 1")); reset()
    menu(); keys("C-d"); ok("Ctrl+D = Enter", wait("FAKECLAUDE args=[--agent pm --model sonnet]"))
    menu(); keys("n", "Enter"); shell("n Enter (as at the old question) -> shell")
    # Before about 0.05 s bash itself is still starting, and Ctrl+C ends it whatever this script does.
    for d in (.08, .1, .12, .15): term(); time.sleep(d); tm("outer", "send-keys", "-t", "t", "C-c"); shell("Ctrl+C %.2f s after opening -> shell" % d)
    term(env=["CLAUDE_AUTOSTART_SKIP=1"]); wait("SHELL>"); keys("claudetmux", "Enter"); ok("claudetmux opens the menu", wait("Choose an agent")); keys("n"); shell("claudetmux n returns to the shell")
    keys("echo L$SHLVL", "Enter"); ok("claudetmux leaves no nested shell", wait("L1"))
    # konsole-style: script started directly
    ok("Konsole profile start", (term(cmd=(B + "/claude-autostart.sh",)), wait("Choose an agent"))[-1]); keys("n"); shell("Konsole profile start, n -> shell")
def size_tests():
    p = H + "/.claude/agent-registry.json"
    # sizes
    for w, h in ((160, 45), (80, 24), (60, 24), (40, 18), (30, 10), (30, 6)):
        reset(); tm("inner", "new-session", "-d", "-s", "claude-pm", "sleep 600"); good = menu(w=w, h=h); s = scr(); print("--- %dx%d\n%s---" % (w, h, s.rstrip("\n") + "\n"))
        ok("%dx%d opens with pm visible" % (w, h), good and "pm" in s)
        keys("5"); ok("%dx%d selected line stays visible" % (w, h), "> 5" in scr()); keys("n"); shell("%dx%d -> shell" % (w, h))
    reset(); menu(); tm("outer", "resize-window", "-t", "t", "-x", "50", "-y", "15"); time.sleep(.3); ok("live resize redraws", "Choose an agent" in scr() and "> 1" in scr()); 
    tm("outer", "resize-window", "-t", "t", "-x", "10", "-y", "2"); time.sleep(.3); tm("outer", "resize-window", "-t", "t", "-x", "100", "-y", "30"); time.sleep(.3)
    ok("survives a tiny resize", "Normal shell" in scr()); keys("Enter"); ok("starts after resize", wait("FAKECLAUDE"))
    # fallback menu
    def simple(name, **k):
        term(**k); ok(name + ": simple menu", wait("Choice [Enter"))
    reset(); simple("tiny terminal", w=28, h=30); keys("Enter"); ok("simple Enter = pm", wait("args=[--agent") and "claude-pm" in inner(), inner())
    simple("TERM=dumb", env=["TERM=dumb"]); ok("simple shows running", "pm (running)" in scr()); keys("n", "Enter"); shell("simple n -> shell")
    keys("exit", "Enter"); ok("simple: exit goes back to the list", wait("Choice [Enter"))
    simple("TERM=dumb", env=["TERM=dumb"]); keys("C-c"); shell("simple Ctrl+C -> shell")
    simple("TERM=dumb", env=["TERM=dumb"]); keys("77", "Enter"); ok("simple invalid asks again", wait("Invalid choice")); keys("0", "Enter"); ok("0 with TERM=dumb: tmux error is shown", wait("open terminal failed") and wait("back to the list")); keys("Enter"); ok("and Enter goes back to the list", (time.sleep(.5), scr().count("Which agent") == 2)[1]); keys("0", "Enter"); time.sleep(.5); keys("n", "Enter"); shell("tmux error, n -> shell")
    P = T + "/nopy"; os.makedirs(P)
    for c in ("bash", "stty", "env", "sleep", "cat"): os.symlink("/usr/bin/" + c, P + "/" + c)
    reset(); simple("no python3", path=B + ":" + P); keys("0", "Enter"); claude("no python3: 0", "claude", "--agent claude")
    os.remove(B + "/tmux"); simple("no tmux", path=B + ":" + P); keys("Enter"); wait("tmux was not found"); shell("no tmux -> shell")
    reset(); wfile(P + "/python3", "#!/bin/bash\nprintf '\\e[?1049h\\e[?1000h\\e[?25l' >/dev/tty; stty raw -echo </dev/tty; kill -9 $$\n", True)
    simple("python killed mid-menu", path=B + ":" + P); keys("n", "Enter"); good = wait("SHELL>"); keys("echo A$((40+2))", "Enter"); ok("killed mid-menu -> usable shell", good and wait("A42") and "cur=1" in mode(), mode())
    reset(); wfile(P + "/claude", "x"); os.remove(P + "/claude"); os.remove(B + "/claude"); menu(); keys("Enter"); wait("claude was not found"); shell("no claude -> shell")
    # registry
    for name, text in (("missing", None), ("broken JSON", "{oops"), ("wrong shape", '{"agents": [1]}'), ("binary", "\udcff"), ("bad entry", '{"agents": {"pm": 5}}')):
        reset(); p = H + "/.claude/agent-registry.json"; os.remove(p)
        if text is not None: open(p, "w", errors="surrogateescape").write(text)
        ok("registry %s: menu%s" % (name, " with notice" if text else ", no notice"), menu() and ("can't be read" in scr()) == bool(text) and "dev-buddy" in scr()); keys("Enter"); ok("registry %s: Enter = pm" % name, wait("args=[--agent pm --model sonnet]"))
    reset(); reg = json.load(open(p)); ag = reg["agents"]
    ag["odd"] = {"definition": "~/.claude/agents/odd.md", "group": "x", "purpose": "\x1b[31m\x1b]0;PWNED\x07 $(touch %s/pwn) `touch %s/pwn` \u202eevil\n\ttext" % (T, T)}
    ag["wide"] = {"definition": "~/.claude/agents/wide.md", "purpose": "\u8868" * 200}; ag["bare"] = {"definition": "~/.claude/agents/bare.md"}
    ag["$(touch %s/pwn)" % T] = dict(ag["pm"]); ag["-x"] = dict(ag["pm"]); ag["gone"] = {"definition": "~/.claude/agents/gone.md", "purpose": "z"}
    for n in ("odd", "wide", "bare"): wfile(H + "/.claude/agents/%s.md" % n, "---\nname: %s\n---\n" % n)
    json.dump(reg, open(p, "w")); wfile(H + "/proj/.claude/agents/pa.md", "---\nname: pa\n---\n"); os.remove(H + "/.claude/agents/notetaker.md")
    menu(w=120); keys("6"); s = scr(True); ok("unknown agents listed as Other with their purpose; odd names and missing definitions left out", all(x in scr() for x in ("Other", "6  odd", "7  wide", "8  bare", "9  pa", "[31m]0;PWNED $(touch")) and "\u202e" not in s and "gone" not in s and "-x" not in s and "notetaker" not in s, repr(s)); print(scr())
    keys("Enter"); ok("nothing from the registry was run", wait("--agent odd") and not os.path.exists(T + "/pwn"))
    menu(); r = row_of("9  pa"); click(r); claude("project agent starts in its folder", "claude-pa", "--agent pa", H + "/proj")
    # many agents
    reset(); reg = json.load(open(p))
    for i in range(1, 15): reg["agents"]["x%d" % i] = {"group": "Many", "definition": "~/.claude/agents/x%d.md" % i, "purpose": "p"}; wfile(H + "/.claude/agents/x%d.md" % i, "---\nname: x%d\n---\n" % i)
    json.dump(reg, open(p, "w")); menu(h=16); keys("1"); keys("2"); ok("two-digit number", "> 12" in scr()); keys("Enter"); claude("12 Enter", "claude-x7", "--agent x7")
    reset(); shutil.rmtree(H + "/.claude"); ok("no agents at all: plain Claude selected", menu() and "> 0" in scr()); keys("Enter"); claude("no agents: Enter = plain", "claude", "--agent claude")
def extra_tests():
    """Models, Add an agent, Past chats, groups from the registry."""
    M = "Choose an agent"
    def asked(): return " ".join(scr().split())
    for key, name, model in (("1", "pm", " --model sonnet"), ("2", "device-helper", " --model sonnet"), ("3", "notetaker", ""), ("4", "dev-buddy", ""), ("5", "agent-inspector", "")):
        reset(); menu(); keys(key, "Enter"); claude("model of " + name, "claude-" + name, "--agent " + name + model)
    for how in (("a", "Enter"), ("A", "C-m")):
        reset(); menu(w=100, h=40); keys(*how); ok("Add an agent: agent-inspector gets the three questions", wait("args=[--agent agent-inspector I want to add an agent") and all("%d. W" % n in asked() for n in (1, 2, 3)) and inner() == ["new-agent"], inner())
    keys("C-b"); keys("d"); ok("and it is shown as running", wait(M) and re.search("Add an agent .* running", scr()) and scr().count(" running") == 1); keys("5", "Enter"); ok("agent-inspector itself still has its own chat", wait("args=[--agent agent-inspector]") and inner() == ["claude-agent-inspector", "new-agent"], inner())
    reset(); menu(w=68, h=30); raw("a\r"); ok("a and Enter in one read are not a paste", wait("I want to add an agent"))
    P = """--settings {"agent":""} --resume"""
    reset(); menu(); keys("p", "Enter"); claude("Past chats: Claude's own list, each chat with its own agent", "past-chats", P)
    for code in (0, 1): reset(); mode_file("exit %d" % code); menu(); keys("p", "Enter"); time.sleep(.6); ok("Past chats, closed with code %d: back to the list" % code, wait(M) and not inner() and "error" not in scr(), inner())
    reset(); mode_file("echo OOPS; exit 2"); menu(); keys("p", "Enter"); ok("Past chats: a real error stays readable", wait("Press a key to go back") and "OOPS" in scr())
    reset(); mode_file("exit 1"); menu(); keys("Enter"); ok("exit 1 of an agent is still an error", wait("Press a key to go back"))
    reset(); menu(); click(row_of("Past chats")); ok("a tap opens Past chats", wait("--resume")); reset(); menu(); click(row_of("Add an agent")); ok("a tap opens Add an agent", wait("I want to add"))
    # a new agent goes in the group from the registry
    reset(); q = H + "/.claude/agent-registry.json"; reg = json.load(open(q))
    for n, g in (("mail", "Code"), ("garden", "Home"), ("odd", "\x1b[31m"), ("none", None)):
        reg["agents"][n] = {"definition": "~/.claude/agents/%s.md" % n, "purpose": "does " + n, **({"group": g} if g else {})}; wfile(H + "/.claude/agents/%s.md" % n, "---\nname: %s\n---\n" % n)
    json.dump(reg, open(q, "w")); menu(w=76, h=44); s = scr(); print(s); L = s.split("\n"); at = row_of("dev-buddy") - 1
    ok("new agent under its group, with a new number; the others keep theirs", "6  mail" in L[at + 1] and "5  agent-inspector" in s and re.search(r"^ Home +7  garden", s, re.M) and re.search(r"^ Other +9  none", s, re.M))
    # without agent-inspector there is nobody to add one
    reset(); reg = json.load(open(q)); del reg["agents"]["agent-inspector"]; json.dump(reg, open(q, "w")); os.remove(H + "/.claude/agents/agent-inspector.md"); menu(); keys("a"); ok("no agent-inspector: no Add an agent, a does nothing", "Add an agent" not in scr() and sel() == "1")
    # the simple list
    S = {"env": ["TERM=dumb"]}; P2 = T + "/nopy2"; os.makedirs(P2)
    for c in ("bash", "stty", "env", "sleep", "cat"): os.symlink("/usr/bin/" + c, P2 + "/" + c)
    for key, want, sess in (("a", "--agent agent-inspector I want", "new-agent"), ("p", "--resume", "past-chats"), ("2", "--model sonnet", None)):
        reset(); term(path=B + ":" + P2); wait("Choice [Enter"); good = "a) Add an agent" in scr() and "p) Past chats" in scr(); keys(key, "Enter"); ok("simple list: " + key, good and wait(want) and (not sess or sess in inner()), inner())

# Stand-ins for the approval tool and the scanner, with the answers the real ones give.
BASELINE = """import hashlib, json, os, sys
H = os.path.expanduser("~"); F = H + "/.claude/CLAUDE.md"; B = H + "/agent-inspector/baseline.json"
now = hashlib.sha256(open(F).read().encode()).hexdigest(); old = json.load(open(B)) if os.path.exists(B) else None
if "--code" in sys.argv:
    if sys.argv[-1] != now[:12]: sys.exit("NOT approved: the code doesn't match the current files. Run 'approve' and review again.")
    json.dump(now, open(B, "w")); print("Baseline approved: 1 files -> ~/x"); sys.exit()
print("Baseline approved 2026: 1 files; %d difference(s)" % (now != old))
if now != old: print("WARN CHANGED ~/.claude/CLAUDE.md")
print("Review these files first (x). To approve:\\n  python3 -I ~/agent-inspector/baseline.py approve --code " + now[:12]); sys.exit(3 * (now != old))
"""
SCAN = """#!/bin/bash
git -C "${@: -1}" log -p "${@: -2:1}" | grep -q FINDME || exit 0
echo "Secret: REDACTED"; echo "Fingerprint: 0123abc:key:some-rule:1"; exit 9
"""
def commands_tests(SIZES=((76, 19),)):
    """Updates, with real git and stand-ins for the approval tool and the scanner."""
    V = H + "/agent-inspector"; R = H + "/my-repo"; O = H + "/origin.git"; NOTE = H + "/.claude/CLAUDE.md"
    def sh(c): return subprocess.run(["bash", "-ec", c], capture_output=True, text=True, env={"HOME": H, "PATH": "/usr/bin", "GIT_CONFIG_NOSYSTEM": "1"}).stdout.strip()
    def head(): return sh("git -C %s rev-parse main" % O)
    def commit(name, text="x"): wfile(R + "/" + name, text); sh("cd %s; git add -A; git commit -qm 'add %s'" % (R, name))
    def setup():
        reset(); wfile(V + "/baseline.py", BASELINE); wfile(NOTE, "first"); wfile(B + "/gitleaks", SCAN, True)
        sh("git config --global user.name t; git config --global user.email t@t; git init -q --bare -b main %s; git init -q -b main %s; cd %s; echo a >a; git add a; git commit -qm first; git remote add origin %s; git push -q origin main" % (O, R, R, O))
        sh("c=$(python3 -I %s/baseline.py approve | tail -1); eval $c" % V)
    def go(name): menu(w=w, h=h); keys("u", "Enter"); wait("Approve checksum"); time.sleep(.9); click(row_of(name))
    def see(text, t=15): good = wait(text, t); time.sleep(.9); return good
    def yes(): click(row_of("Cancel") - (4 if h > 16 else 1))
    def base(): return open(V + "/baseline.json").read()
    for w, h in SIZES:
        z = "%dx%d: " % (w, h); setup(); was = base()
        go("Approve"); ok(z + "approve: nothing changed", see("Nothing to approve")); click(row_of("Back")); ok(z + "back to the commands", wait("Push my project")); time.sleep(.9); keys("q"); ok(z + "q: back to the list", wait("Choose an agent"))
        wfile(NOTE, "changed"); go("Approve"); ok(z + "approve: shows the changed file", see("CHANGED ~/.claude/CLAUDE.md") and "Cancel" in scr()); ok(z + "looking approves nothing", base() == was)
        keys("Enter"); ok(z + "Enter alone is Cancel", wait("Push my project") and base() == was)
        go("Approve"); see("Cancel"); raw("\x1b[200~\r\r\x1b[201~"); time.sleep(.9); ok(z + "a paste answers nothing", base() == was and "Cancel" in scr())
        wfile(NOTE, "changed again"); yes(); ok(z + "a file that changes before yes: refused", see("It did NOT work") and base() == was)
        go("Approve"); see("Cancel"); yes(); ok(z + "approve: done", see("Done.") and base() != was)
        first = head(); go("Push"); ok(z + "push: nothing to push", see("Nothing to push"))
        for i in range(25): commit("f%d" % i)
        go("Push"); ok(z + "push: shows the commits and the scan", see("25 commit(s)") and "found nothing" in " ".join(scr().split())); print(scr())
        raw("\x1b[<0;5;6M"); raw("\x1b[<32;5;3M"); raw("\x1b[<0;5;3m"); ok(z + "push: a swipe scrolls and answers nothing", "25 commit(s)" not in scr() and "Cancel" in scr()); ok(z + "looking pushes nothing", head() == first)
        want = sh("git -C %s rev-parse main" % R); commit("late"); yes(); ok(z + "push: done, exactly what was shown", see("Done.") and head() == want)
        commit("key", "FINDME"); go("Push"); ok(z + "push: a secret stops it", see("STOPPED") and "key, line 1" in scr() and "Cancel" not in scr() and head() == want)
        sh("cd %s; git reset -q --hard HEAD~1" % R); os.remove(B + "/gitleaks"); go("Push"); ok(z + "push: no scanner, no push", see("The scan for") and "keys failed" in " ".join(scr().split()) and "Cancel" not in scr()); wfile(B + "/gitleaks", SCAN, True)
        sh("git clone -q %s %s/o; cd %s/o; echo b >b; git add b; git commit -qm other; git push -q" % (O, H, H)); go("Push"); ok(z + "push: GitHub is ahead, no push", see("GitHub has 1 commit") and "Cancel" not in scr())
        shutil.move(O, O + "x"); go("Push"); ok(z + "push: no connection", see("can't be reached")); keys("q"); wait("Updates"); time.sleep(.9); keys("Escape"); ok(z + "Esc: back to the list", wait("Choose an agent")); keys("n"); shell(z + "then a usable shell")
    def line(): return next(l for l in scr().split("\n") if re.match(r"(.* )?[ >] u  Upd", l))
    for w, h in SIZES:   # the reminder in the list
        z = "%dx%d: " % (w, h); wide = w > 45; setup(); menu(w=w, h=h); time.sleep(1); ok(z + "reminder: quiet when nothing waits", "to do" not in scr() and ("approve, push" in line()) == wide, line())
        was = base(); commit("one"); commit("two"); menu(w=w, h=h); time.sleep(1); at = rows(); ok(z + "reminder: commits to push", "to do" not in scr() and ("2 to push" in line()) == wide, line()); keys("u"); ok(z + "and in the description", h < 16 or "Updates: 2 to push." in " ".join(scr().split()), scr())
        wfile(NOTE, "changed"); menu(w=w, h=h); ok(z + "reminder: a file to approve too", (wait("1 to approve") and "to do" not in scr() if wide else wait("!") and line().rstrip().endswith("!")) and rows() == at, scr()); print(scr()); keys("u"); ok(z + "nothing was approved or pushed by looking", (h < 16 or "1 to approve, 2 to push" in " ".join(scr().split())) and base() == was and sh("git -C %s rev-list --count main" % O) == "1")
        tm("inner", "new-session", "-d", "-s", "claude-pm", "sleep 600"); wfile(H + "/chats", "[]"); menu(w=w, h=h); time.sleep(1.2); ok(z + "beside a running agent", ("1 to approve" in line() if wide else "to do" in line()) and scr().count(" running") == 1, scr()); tm("inner", "kill-server")
    setup(); w, h = 76, 19; wfile(NOTE, "changed"); was = base(); menu(w=w, h=h); keys("u", "Enter"); wait("Approve checksum"); time.sleep(.9); r = row_of("Approve"); [click(r) for _ in range(5)]; see("Cancel"); ok("five quick taps approve nothing", base() == was)

def end_tests():
    # odds and ends
    reset(); menu(); print(repr(scr(True))[:900]); tm("outer", "kill-server"); time.sleep(.3)
    left = subprocess.run(["pgrep", "-af", H], capture_output=True, text=True).stdout; ok("closing the window leaves nothing behind", not left, left)
    r = subprocess.run([B + "/claude-autostart.sh"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, env={"HOME": H, "PATH": B + ":/usr/bin"}); ok("not a terminal: exits quietly, no session", r.returncode == 0 and not r.stdout and not inner(), r)
    t = time.time(); term(env=["CLAUDE_AUTOSTART_NOASK=1"], cmd=(B + "/claude-autostart.sh",)); wait("Choose an agent"); print("menu visible after ~%.2f s including test overhead" % (time.time() - t))

PARTS = {"layout": layout_tests, "start": start_tests, "sizes": size_tests, "paste": paste_tests, "session": session_tests, "state": state_tests, "tap": tap_tests, "clip": clip_tests, "clip-shell": lambda: clip_tests(True), "swipe": swipe_tests, "swipe-chat": lambda: swipe_tests(True), "shell-logo": logo_shell_tests, "extra": extra_tests, "commands": commands_tests, "commands-split": lambda: commands_tests(((36, 24), (60, 12))), "end": end_tests}
try:
    for part in sys.argv[2:] or PARTS: PARTS[part]()
finally:
    tm("outer", "kill-server"); tm("inner", "kill-server"); shutil.rmtree(T, ignore_errors=True)
print("FAILED: %d" % fails if fails else "ALL PASSED"); sys.exit(bool(fails))
