#!/usr/bin/env python3
"""Generates an animated Pac-Man SVG from a GitHub contribution calendar.

Pac-Man travels across the grid and eats every day that has contributions,
while ghosts chase him. Only the Python standard library is used.

Usage:
  GITHUB_TOKEN=... GITHUB_USER=name python3 pacman/generate.py [out_dir]
"""
import json
import os
import sys
import urllib.request

CELL = 12          # size of one day square
GAP = 3            # gap between squares
PAD = 16           # outer padding
STEP_TIME = 0.07   # seconds Pac-Man needs to move one square
END_PAUSE = 1.5    # pause after the last pellet before the loop restarts

THEMES = {
    "light": {
        "bg": "#ffffff",
        "levels": ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"],
        "pacman": "#f5c400",
    },
    "dark": {
        "bg": "#0d1117",
        "levels": ["#151b23", "#033a16", "#196c2e", "#2ea043", "#56d364"],
        "pacman": "#ffd60a",
    },
}
GHOSTS = [("#ff4d4d", 6), ("#ff9de1", 12), ("#3fd8ff", 18)]  # colour, lag in steps

LEVEL_MAP = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}


def fetch_calendar(user, token):
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            weeks { contributionDays { contributionLevel weekday } }
          }
        }
      }
    }"""
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": {"login": user}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:
        data = json.load(resp)
    weeks = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    grid = []  # grid[col][row] -> level (None = no day in that slot)
    for week in weeks:
        col = [None] * 7
        for day in week["contributionDays"]:
            col[day["weekday"]] = LEVEL_MAP.get(day["contributionLevel"], 0)
        grid.append(col)
    return grid


def plan_route(grid):
    """Greedy nearest-pellet route. Returns the list of grid steps and when each pellet is eaten."""
    pellets = {(c, r) for c, col in enumerate(grid) for r, lv in enumerate(col) if lv}
    pos = (0, 3)
    steps = [pos]
    eaten = {}
    while pellets:
        target = min(pellets, key=lambda p: (abs(p[0] - pos[0]) + abs(p[1] - pos[1]), p))
        # move vertically first, then horizontally (looks like a maze walk)
        while pos[1] != target[1]:
            pos = (pos[0], pos[1] + (1 if target[1] > pos[1] else -1))
            steps.append(pos)
            if pos in pellets:
                pellets.discard(pos)
                eaten[pos] = len(steps) - 1
        while pos[0] != target[0]:
            pos = (pos[0] + (1 if target[0] > pos[0] else -1), pos[1])
            steps.append(pos)
            if pos in pellets:
                pellets.discard(pos)
                eaten[pos] = len(steps) - 1
        if pos in pellets:
            pellets.discard(pos)
            eaten[pos] = len(steps) - 1
    # walk off to the right edge so the loop ends cleanly
    last_col = len(grid)
    while pos[0] < last_col:
        pos = (pos[0] + 1, pos[1])
        steps.append(pos)
    return steps, eaten


def xy(cell):
    c, r = cell
    return PAD + c * (CELL + GAP), PAD + r * (CELL + GAP)


def pct(t, total):
    return f"{100 * t / total:.4f}%"


def direction(a, b):
    if b[0] > a[0]:
        return 0
    if b[0] < a[0]:
        return 180
    if b[1] > a[1]:
        return 90
    return 270


def move_keyframes(name, steps, total, lag=0):
    """Translate keyframes following the route, delayed by `lag` steps."""
    frames = []
    n = len(steps)
    for i in range(n):
        src = steps[max(0, i - lag)]
        x, y = xy(src)
        frames.append(f"{pct(i * STEP_TIME, total)}{{transform:translate({x}px,{y}px)}}")
    x, y = xy(steps[max(0, n - 1 - lag)])
    frames.append(f"100%{{transform:translate({x}px,{y}px)}}")
    return f"@keyframes {name}{{{''.join(frames)}}}"


def rotate_keyframes(steps, total):
    frames = []
    prev = None
    for i in range(1, len(steps)):
        d = direction(steps[i - 1], steps[i])
        if d != prev:
            t = (i - 1) * STEP_TIME
            if prev is not None:
                frames.append(f"{pct(max(t - 0.001, 0), total)}{{transform:rotate({prev}deg)}}")
            frames.append(f"{pct(t, total)}{{transform:rotate({d}deg)}}")
            prev = d
    frames.append(f"100%{{transform:rotate({prev}deg)}}")
    return f"@keyframes pac-dir{{{''.join(frames)}}}"


def render(grid, theme):
    colours = THEMES[theme]
    steps, eaten = plan_route(grid)
    total = (len(steps) - 1) * STEP_TIME + END_PAUSE
    width = PAD * 2 + len(grid) * (CELL + GAP) - GAP
    height = PAD * 2 + 7 * (CELL + GAP) - GAP
    half = CELL / 2

    css = [
        f"svg{{background:{colours['bg']}}}",
        f".a{{animation-duration:{total:.2f}s;animation-iteration-count:infinite;animation-timing-function:linear;animation-fill-mode:both}}",
        move_keyframes("pac-move", steps, total),
        rotate_keyframes(steps, total),
        "@keyframes jaw-top{0%,100%{transform:rotate(0)}50%{transform:rotate(-35deg)}}",
        "@keyframes jaw-bot{0%,100%{transform:rotate(0)}50%{transform:rotate(35deg)}}",
        f".jt{{animation:jaw-top .25s infinite;transform-origin:{half}px {half}px}}",
        f".jb{{animation:jaw-bot .25s infinite;transform-origin:{half}px {half}px}}",
        f".dir{{transform-origin:{half}px {half}px}}",
    ]
    for idx, (_, lag) in enumerate(GHOSTS):
        css.append(move_keyframes(f"ghost{idx}", steps, total, lag))

    cells = []
    for c, col in enumerate(grid):
        for r, lv in enumerate(col):
            if lv is None:
                continue
            x, y = xy((c, r))
            base = f'x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="2"'
            cells.append(f'<rect {base} fill="{colours["levels"][0]}"/>')
            if lv and (c, r) in eaten:
                name = f"e{c}_{r}"
                t = eaten[(c, r)] * STEP_TIME
                css.append(
                    f"@keyframes {name}{{0%,{pct(t, total)}{{opacity:1}}"
                    f"{pct(t + 0.02, total)},99.9%{{opacity:0}}100%{{opacity:1}}}}"
                )
                cells.append(
                    f'<rect {base} fill="{colours["levels"][lv]}" class="a" style="animation-name:{name}"/>'
                )

    pacman = (
        f'<g class="a" style="animation-name:pac-move">'
        f'<g class="a dir" style="animation-name:pac-dir">'
        f'<path class="jt" d="M{half},{half} L{CELL},{half} A{half},{half} 0 0 0 0,{half} Z" fill="{colours["pacman"]}"/>'
        f'<path class="jb" d="M{half},{half} L{CELL},{half} A{half},{half} 0 0 1 0,{half} Z" fill="{colours["pacman"]}"/>'
        f"</g></g>"
    )

    ghost_body = (
        f"M0,{CELL} L0,{half} A{half},{half} 0 0 1 {CELL},{half} L{CELL},{CELL} "
        f"L{CELL * 5 / 6},{CELL * 5 / 6} L{CELL * 4 / 6},{CELL} L{half},{CELL * 5 / 6} "
        f"L{CELL * 2 / 6},{CELL} L{CELL / 6},{CELL * 5 / 6} Z"
    )
    ghosts = []
    for idx, (colour, _) in enumerate(GHOSTS):
        ghosts.append(
            f'<g class="a" style="animation-name:ghost{idx}">'
            f'<path d="{ghost_body}" fill="{colour}"/>'
            f'<circle cx="{CELL * 0.33}" cy="{CELL * 0.45}" r="{CELL * 0.14}" fill="#fff"/>'
            f'<circle cx="{CELL * 0.67}" cy="{CELL * 0.45}" r="{CELL * 0.14}" fill="#fff"/>'
            f'<circle cx="{CELL * 0.37}" cy="{CELL * 0.47}" r="{CELL * 0.07}" fill="#1b2a6b"/>'
            f'<circle cx="{CELL * 0.71}" cy="{CELL * 0.47}" r="{CELL * 0.07}" fill="#1b2a6b"/>'
            f"</g>"
        )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">'
        f"<style>{''.join(css)}</style>"
        f"{''.join(cells)}{''.join(reversed(ghosts))}{pacman}</svg>"
    )


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "dist"
    os.makedirs(out_dir, exist_ok=True)
    grid = fetch_calendar(os.environ["GITHUB_USER"], os.environ["GITHUB_TOKEN"])
    for theme, filename in (("light", "pacman-contribution-graph.svg"),
                            ("dark", "pacman-contribution-graph-dark.svg")):
        with open(os.path.join(out_dir, filename), "w", encoding="utf-8") as f:
            f.write(render(grid, theme))
    print("done")


if __name__ == "__main__":
    main()
