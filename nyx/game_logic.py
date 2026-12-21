"""Pure board decisions. Coordinates are (row, column), never screen pixels."""
from collections import deque
from functools import lru_cache
from itertools import product
import math
import os
from pathlib import Path
import re
import subprocess
import time

DIR = {"up": (-1, 0), "left": (0, -1), "right": (0, 1), "down": (1, 0)}


def neighbours(p, h, w):
    for key, (dr, dc) in DIR.items():
        y, x = p[0]+dr, p[1]+dc
        if 0 <= y < h and 0 <= x < w:
            yield key, (y, x)


LINES = [(0, 4, 8), (2, 4, 6)] + [(i, i+3, i+6) for i in range(3)] + [(i, i+1, i+2) for i in (0, 3, 6)]


@lru_cache(maxsize=20000)
def minimax(s):
    if len(s) != 9 or set(s) - set("XO.") or s.count("X")-s.count("O") not in (0, 1):
        raise ValueError("Invalid X/O board")
    if any(s[i] != "." and s[i] == s[j] == s[k] for i, j, k in LINES):
        return -1-s.count("."), None
    player = "X" if s.count("X") == s.count("O") else "O"
    return max(((-minimax(s[:i]+player+s[i+1:])[0], i) for i, v in enumerate(s) if v == "."),
               default=(0, None))


def slide(board, key):
    a = [list(row) for row in board]
    vertical = key in ("up", "down")
    reverse = key in ("right", "down")
    if vertical:
        a = list(zip(*a))
    result, reward = [], 0
    for row in a:
        values = deque(v for v in (row[::-1] if reverse else row) if v)
        out = []
        while values:
            n = values.popleft()
            if values and values[0] == n:
                n += values.popleft()
                reward += n
            out.append(n)
        out.extend([0]*(len(row)-len(out)))
        result.append(tuple(out[::-1] if reverse else out))
    return tuple(zip(*result) if vertical else result), reward


def expectimax(board, depth=2):
    if len(board) != 4 or any(len(row) != 4 or any(v < 0 or v == 1 or v & (v-1) for v in row) for row in board):
        raise ValueError("Invalid 2048 grid")

    @lru_cache(maxsize=4096)
    def best(b, d):
        if not d:
            vals = sum(b, ())
            corner = max(b[i][j] for i in (0, -1) for j in (0, -1))
            return 240*vals.count(0) + 2*corner, None
        choices = []
        for k in DIR:
            moved, score = slide(b, k)
            if moved == b:
                continue
            empty = [(i, j) for i, row in enumerate(moved) for j, v in enumerate(row) if not v]
            for i, j in empty:
                for tile, weight in ((2, .9), (4, .1)):
                    row = moved[i][:j]+(tile,)+moved[i][j+1:]
                    score += weight * best(moved[:i]+(row,)+moved[i+1:], d-1)[0]/len(empty)
            choices.append((score, k))
        return max(choices, default=(-100000, None))
    return best(tuple(map(tuple, board)), depth)[1]


def cycle(h, w):
    if min(h, w) < 2 or h % 2 and w % 2:
        return []
    if h % 2:
        return [(c, r) for r, c in cycle(w, h)]
    return ([(0, 0)] + [(r, c) for r in range(h)
            for c in (range(1, w) if r % 2 == 0 else range(w-1, 0, -1))]
            + [(r, 0) for r in range(h-1, 0, -1)])


def snake(grid):
    h, w = len(grid), len(grid[0])
    points = lambda s: [(i, j) for i, row in enumerate(grid) for j, c in enumerate(row) if c == s]
    head, = points("H")
    food, = points("F")
    free = set(points(".") + [food])
    ring = cycle(h, w)
    choices = []
    for key, cell in neighbours(head, h, w):
        if cell not in free:
            continue
        q, seen, distance = deque([(cell, 0)]), {cell}, math.inf
        while q:
            cur, d = q.popleft()
            if cur == food:
                distance = d
            for _, nxt in neighbours(cur, h, w):
                if nxt in free and nxt not in seen:
                    q.append((nxt, d+1))
                    seen.add(nxt)
        follows = bool(ring) and ring[(ring.index(head)+1) % len(ring)] == cell
        choices.append((len(seen), follows if len(points("B")) >= h*w//4 else False,
                        -distance, follows, key))
    return max(choices)[-1] if choices else None


def mines(grid, limit=15):
    h, w = len(grid), len(grid[0])
    rules, frontier = [], set()
    for r, row in enumerate(grid):
        for c, v in enumerate(row):
            if v in ("?", "F"):
                continue
            cells = {(y, x) for y in range(max(0, r-1), min(h, r+2))
                     for x in range(max(0, c-1), min(w, c+2))}
            left = int(v)-sum(grid[y][x] == "F" for y, x in cells)
            unknown = {p for p in cells if grid[p[0]][p[1]] == "?"}
            if not 0 <= left <= len(unknown):
                raise ValueError("Inconsistent flags or numbers")
            if unknown:
                rules.append((unknown, left))
                frontier.update(unknown)
    # A subset clue can prove cells safe or mined even when neither
    # original clue is decisive and the component is too large to enumerate.
    known = {}
    for u, n in rules:
        key = frozenset(u)
        if key in known and known[key] != n:
            raise ValueError("Contradictory constraints")
        known[key] = n
    originals = list(known.items())
    # Clue neighborhoods have at most eight cells; look up strict subsets
    # instead of comparing every pair of clues on a large board.
    for cells, n in originals:
        ordered = tuple(cells)
        for mask in range(1, (1 << len(ordered)) - 1):
            sub = frozenset(p for i, p in enumerate(ordered) if mask & (1 << i))
            if sub not in known:
                continue
            rest = cells - sub
            remaining = n - known[sub]
            if not 0 <= remaining <= len(rest):
                raise ValueError("Contradictory subset constraints")
            if rest in known and known[rest] != remaining:
                raise ValueError("Contradictory subset constraints")
            # Keep memory bounded; direct deductions are always retained.
            if len(known) < 4096 or remaining in (0, len(rest)):
                known[rest] = remaining
    rules = [(set(u), n) for u, n in known.items()]
    safe = set().union(*(u for u, n in rules if n == 0))
    flags = set().union(*(u for u, n in rules if n == len(u)))
    if safe & flags:
        raise ValueError("Contradictory constraints")
    if safe or flags:
        return ("click", min(safe), 0.) if safe else ("flag", min(flags), 1.)
    if not frontier:
        return None
    risks = {}
    while frontier:
        component = {min(frontier)}
        while True:
            expanded = component.union(*(u for u, _ in rules if u & component))
            if expanded == component:
                break
            component = expanded
        frontier -= component
        if len(component) > limit:
            continue
        cells = sorted(component)
        checks = [([cells.index(p) for p in u], n) for u, n in rules if u & component]
        count, hits = 0, [0]*len(cells)
        for bits in product((0, 1), repeat=len(cells)):
            if all(sum(bits[i] for i in indices) == n for indices, n in checks):
                count += 1
                hits = [a+b for a, b in zip(hits, bits)]
        if not count:
            raise ValueError("Inconsistent board")
        risks.update({p: n/count for p, n in zip(cells, hits)})
    if not risks:
        return None
    p = min(risks, key=risks.get)
    return ("flag" if risks[p] == 1 else "click", p, risks[p])


def verify_mines_transition(before, after, action):
    """A reveal/flag must change the intended square, not just any pixel."""
    if len(before) != len(after) or any(len(a) != len(b) for a, b in zip(before, after)):
        return False
    kind, (r, c) = action
    if before[r][c] != "?":
        return False
    if kind == "flag" and after[r][c] != "F":
        return False
    if kind == "click" and after[r][c] not in "012345678":
        return False
    if kind not in ("click", "flag"):
        return False
    for i, row in enumerate(before):
        for j, old in enumerate(row):
            new = after[i][j]
            if old != "?" and old != new:
                return False
            if (i, j) != (r, c) and old == "?":
                if kind == "flag" and new != "?":
                    return False
                if kind == "click" and new not in "?012345678":
                    return False
    return True


def stockfish(fen, exe=None, stopped=lambda: False):
    if len(fen) > 120 or not re.fullmatch(r"[1-8prnbqkPRNBQK/]+ [wb] (?:-|[KQkq]{1,4}) (?:-|[a-h][36]) [0-9]{1,4} [0-9]{1,4}", fen):
        raise ValueError("Invalid FEN")
    ranks = fen.split()[0].split("/")
    if len(ranks) != 8 or any(sum(int(v) if v.isdigit() else 1 for v in row) != 8 for row in ranks):
        raise ValueError("Invalid rank")
    path = exe or Path(os.environ.get("NYX_STOCKFISH", ""))
    if not path.is_absolute() or not path.is_file():
        raise FileNotFoundError("Configure NYX_STOCKFISH with a trusted Stockfish executable")
    with subprocess.Popen([str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as p:
        try:
            import queue
            import threading
            lines = queue.Queue()

            def pump():
                for line in p.stdout:
                    lines.put(line.strip())
                lines.put("EOF")

            reader = threading.Thread(target=pump, daemon=True)
            reader.start()
            p.stdin.write("uci\n")
            p.stdin.flush()
            end = time.monotonic() + 5
            while not stopped() and time.monotonic() < end:
                try:
                    line = lines.get(timeout=.05)
                except queue.Empty:
                    continue
                if line == "uciok":
                    p.stdin.write(f"position fen {fen}\ngo movetime 250\n")
                    p.stdin.flush()
                if line == "EOF":
                    raise RuntimeError("Stockfish exited unexpectedly")
                if line.startswith("bestmove "):
                    move = line.split()[1]
                    if move in ("0000", "(none)"):
                        return None
                    if not re.fullmatch(r"[a-h][1-8][a-h][1-8][qrbn]?", move):
                        raise ValueError("Bad UCI move")
                    return move
            raise TimeoutError("Stockfish stopped or timed out")
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()
            if "reader" in locals():
                reader.join(timeout=.5)
