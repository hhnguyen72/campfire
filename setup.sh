#!/bin/bash
# Installs or removes Campfire in windows, without typing. Double-click it and choose Execute.
# It never replaces a file: if one of its files is already there and is different, it stops.
set -u
title="Campfire setup"
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd) || exit 1
made=$(mktemp -d) || exit 1
trap 'rm -rf "$made"' EXIT

command -v kdialog >/dev/null || { echo "This needs kdialog. You can also use the steps in README.md."; exit 1; }
# Campfire's colors and the fire, only for these windows: kdialog gets its own settings folder.
# If that fails, the words still show in the desktop's own colors.
mkdir -p "$made/config" "$made/share/icons/campfire/apps"
{
    for part in Window View Button Selection Tooltip Complementary Header; do
        back=34,26,23 text=243,231,218
        [[ $part == Button ]] && back=74,54,44
        [[ $part == Selection ]] && back=240,163,94 text=34,26,23
        printf '[Colors:%s]\nBackgroundNormal=%s\nBackgroundAlternate=%s\nForegroundNormal=%s\nForegroundActive=%s\nForegroundInactive=205,184,168\nDecorationFocus=240,163,94\nDecorationHover=240,163,94\n\n' \
            $part $back $back $text $text
    done
    printf '[General]\nColorScheme=Campfire\n\n[Icons]\nTheme=campfire\n\n[KDE]\nwidgetStyle=Breeze\nShowIconsOnPushButtons=false\n'
} >"$made/config/kdeglobals"
printf '[Icon Theme]\nName=campfire\nInherits=breeze,hicolor\nDirectories=apps\n\n[apps]\nSize=64\nMinSize=16\nMaxSize=256\nType=Scalable\n' >"$made/share/icons/campfire/index.theme"
for icon in question information error warning; do
    cp "$here/theme/campfire.svg" "$made/share/icons/campfire/apps/dialog-$icon.svg" 2>/dev/null
done

window() {
    XDG_CONFIG_HOME="$made/config" XDG_DATA_DIRS="$made/share:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}" \
        kdialog --title "$title" "$@"
}
# $1 = color of the heading, $2 = heading, $3 = short lines under it.
words() { printf '<p><span style="font-size:17pt; font-weight:bold; color:%s">%s</span></p><p>%s</p>' "$1" "$2" "${3//$'\n'/<br>}"; }
say() { window --msgbox "$(words '#f0a35e' "$1" "$2")"; }
stop() { window --error "$(words '#f0a35e' "$1" "$2")"; exit 1; }
ask() { window --yes-label "$3" --no-label "$4" --yesno "$(words '#f0a35e' "$1" "$2")"; }

# What goes where. The profile needs the real home folder in it.
names=(claude-autostart.sh Campfire.colorscheme Campfire.profile)
from=("$here/claude-autostart.sh" "$here/theme/Campfire.colorscheme" "$made/Campfire.profile")
to=("$HOME/.local/bin/claude-autostart.sh" "$HOME/.local/share/konsole/Campfire.colorscheme"
    "$HOME/.local/share/konsole/Campfire.profile")
profile=$(<"$here/theme/Campfire.profile") && printf '%s\n' "${profile//HOME_FOLDER/"$HOME"}" >"$made/Campfire.profile"
for file in "${from[@]}"; do
    [[ -s "$file" ]] || stop "Files are missing" "Download the whole folder again.
Nothing was changed."
done

present=0 own=""
for i in "${!to[@]}"; do
    [[ -e "${to[i]}" || -L "${to[i]}" ]] || continue
    (( present++ ))
    cmp -s "${from[i]}" "${to[i]}" || own+="
${to[i]/#"$HOME"/\~}"
done

if [[ -n "$own" ]]; then
    stop "Stopped" "You already have your own version.
Nothing was changed.
$own"
fi

if (( present == ${#to[@]} )); then
    ask "Remove Campfire?" "It's installed now.
Your agents and chats stay." "Remove" "Keep it" || exit 0
    if grep -qsx 'DefaultProfile=Campfire.profile' "${XDG_CONFIG_HOME:-$HOME/.config}/konsolerc"; then
        stop "Campfire is still the default" "In Konsole: Settings, Manage Profiles.
Pick another default, then run this again.
Nothing was changed."
    fi
    rm -f "${to[@]}" || stop "Not everything was removed" "Run this again to finish."
    say "Campfire is removed" "Your agents and chats are still here."
    exit 0
fi

missing=""
for tool in konsole claude tmux python3; do
    PATH="$HOME/.local/bin:$PATH" command -v "$tool" >/dev/null || missing+="
$tool"
done
[[ -z "$missing" ]] || stop "Something is missing" "Install this first, then run this again:$missing

Nothing was changed."

ask "Install Campfire?" "An agent list and warm colors for Konsole.
Your own files are never replaced.
To remove it, run this again." "Install" "Cancel" || exit 0

for i in "${!to[@]}"; do
    # Written next to its place first, then linked in, which fails if a file is there by now.
    folder=${to[i]%/*} new=""
    mkdir -p "$folder" && new=$(mktemp "$folder/.campfire-XXXXXX") && cat "${from[i]}" >"$new" \
        && { [[ "${names[i]}" == *.sh ]] && chmod 755 "$new" || chmod 644 "$new"; } \
        && { [[ -e "${to[i]}" ]] && cmp -s "$new" "${to[i]}" || ln -T "$new" "${to[i]}"; }
    status=$?
    [[ -n "$new" ]] && rm -f "$new"
    (( status == 0 )) || stop "Not finished" "${names[i]} could not be added.
Run this again to finish."
done

agent="$HOME/.claude/agents/notetaker.md"
if [[ ! -e "$agent" ]] && ask "Add an example agent?" "Notetaker turns rough notes into tidy ones." "Add it" "No thanks"; then
    mkdir -p "${agent%/*}" && (set -C; cat "$here/agents/notetaker.md" >"$agent") || say "The example agent was not added" "Campfire still works without it."
fi

if ask "Campfire is ready" "To always start with it, in Konsole:
Settings, Manage Profiles, make Campfire the default." "Open Campfire" "Close"; then
    setsid konsole --profile Campfire >/dev/null 2>&1 &
fi
exit 0
