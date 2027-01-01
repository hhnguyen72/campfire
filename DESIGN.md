# Campfire design

**Goal:** a minimalist start screen. Konsole is often at half screen beside the browser, and the pain point is too much text.

## The list

Short gray text on each row, full text for the selected agent. The agents here are made-up examples.

| Group | Rows |
|---|---|
| Start here | 1 pm, p Past chats |
| My Deck | 2 device-helper, 3 notetaker |
| Code | 4 dev-buddy |
| Agents | 5 agent-inspector, a Add an agent |
| No agent | 0 Plain Claude, u Updates, n Normal shell |

- There is no "Use Claude?" question. Picking a running agent goes back to its chat, and closing Claude returns to the list.
- **"needs you"** replaces "running" when an agent waits for an answer. **"ready"** means the chat is waiting for the next message. Both come from `claude agents --json`, without hooks or settings.
- It shows when you are offline.
- Pasted text is ignored, so a paste can't start anything.
- Simple agents start on a lighter model. The list sets it, so no agent file changes.

## Touch

- **Swipe to scroll** in the list, the chats and the shell. A swipe never opens or presses anything. After scrolling, one tap goes back to the end. Shift and drag selects text.
- **Tap to answer:** a tap on an answer picks it. It never answers by itself, and ignores double taps and the first 1.5 seconds.
- **Buttons at the bottom:** switch agent, new tab and copy command in a chat; copy output and paste in the shell. Paste never presses Enter. The names get shorter in a narrow window.
- **One keyboard:** on the Deck, the desktop's own keyboard opened on top of Steam's. This desktop setting stops that, and `i 1` brings it back: `busctl --user set-property org.kde.KWin /VirtualKeyboard org.kde.kwin.VirtualKeyboard mode i 0`

## Safe by default

- Updates shows what it would do first. Cancel is selected, and nothing runs without a second tap.
- A push is scanned for passwords and keys first, and stops if any are found.
- Commands with sudo stay out.
- If something breaks, you get a normal shell, not a closed window.

## Theme

| Part | Color |
|---|---|
| Background | `#221A17` |
| Text | `#F3E7DA` |
| Gray | `#CDB8A8` |
| Selected row and buttons | `#F0A35E`, dark text |
| Running | `#CBD67C` |

It must stay readable with night light on. Green and brown buttons were tried, but both blended into the orange.

The logo is a sleepy fire with headphones, a music note and a mug of cocoa. In a small window it makes room for the agents.
