"""Use one labelled observation for visual calibration, then process moves locally."""
import asyncio
import threading
import time
import numpy as np

import game_logic as logic
from game_knowledge import agent_guide
from input_guard import guard, independent
from workspace_tools import capture

TOOL = {"name": "board", "description": "Local single-player board solver. Only for permitted solo games.",
        "parameters": {"type": "OBJECT", "required": ["op"], "properties": {
            "op": {"type": "STRING", "enum": ["start", "status", "pause", "resume", "stop"]},
            "game": {"type": "STRING", "enum": ["xo", "2048", "snake", "mines", "chess"]},
            "grid": {"type": "ARRAY", "items": {"type": "STRING"}},
            "box": {"type": "ARRAY", "items": {"type": "INTEGER"}},
            "fen": {"type": "STRING"}, "solo": {"type": "BOOLEAN"}}}}
GUIDE = """
Only for confirmed solo play with automation allowed, identify the game and board visually.
Use board(start,solo=true,game,box,grid) for a local worker; do not issue simultaneous act steps.
box=[left,top,right,bottom] in 0..1000 relative to target window including frame, exact grid only.
grid is rows as strings: xo X O . ; snake H head B body F food . empty; mines ? hidden F flag 0..8 open;
2048 rows of space-separated integers, 0 empty; chess white below, ranks as piece letters or . and exact fen.
If uncertain ask. Use status after recalibration requests. Never treat a probabilistic move as guaranteed.
Use these local rules to understand the task before taking action. For the five supported
games use board(start) after observing the actual board and confirming permitted solo play.
For other games use the normal agent and legal moves; the local board tool does not support them.
If a worker stops for an unknown tile, changed grid, new window or uncertain calibration,
observe the current target again and label a fresh grid before restarting the worker.
Do not repeat a stale start or send clicks while a worker is active. A fully hidden Minesweeper
board contains no constraints: first verify the variant's first-click safety, otherwise ask
before guessing. When a later guess is unavoidable, report uncertainty and ask before acting;
do not call a risk estimate a guarantee. If there is no known legal move, inspect the game
state rather than assuming the game is finished. For unknown games consult in-game rules
or trustworthy documentation, distinguish variants, and verify each action.
Stop on user cancellation.
""" + "\nBuilt-in game knowledge:\n" + agent_guide()


def parse(game, rows):
    if not rows or len(rows) > 40:
        raise ValueError("Missing or oversized grid")
    grid = [row.split() if game == "2048" else list(row) for row in rows]
    if not 2 <= len(grid[0]) <= 48 or any(len(row) != len(grid[0]) for row in grid):
        raise ValueError("Ragged board")
    symbols = {"xo": "XO.", "snake": "HBF.", "mines": "?F012345678", "chess": "prnbqkPRNBQK."}
    if game == "2048":
        logic.expectimax([[int(v) for v in row] for row in grid], 1)
    elif any(v not in symbols[game] for row in grid for v in row):
        raise ValueError("Unknown cell")
    n = {"xo": 3, "chess": 8}.get(game)
    if n and (len(grid) != n or len(grid[0]) != n):
        raise ValueError("Wrong grid size")
    return grid


class Grid:
    def __init__(self, im, box, grid):
        l, t, r, b = box
        if not (0 <= l < r <= 1000 and 0 <= t < b <= 1000):
            raise ValueError("Invalid board box")
        self.size = im.size
        self.rows, self.cols = len(grid), len(grid[0])
        self.left, self.top = l*im.width/1000, t*im.height/1000
        self.dx = (r-l)*im.width/1000/self.cols
        self.dy = (b-t)*im.height/1000/self.rows
        if min(self.dx, self.dy) < 8:
            raise ValueError("Cells too small")
        self.samples = {}
        for i, row in enumerate(grid):
            for j, v in enumerate(row):
                group = self.samples.setdefault(v, [])
                if len(group) < 5:
                    group.append(self.tile(im, i, j))
        if self.read(im) != grid:
            raise ValueError("Calibration uncertain")

    def center(self, i, j):
        return round(self.left+(j+.5)*self.dx), round(self.top+(i+.5)*self.dy)

    def tile(self, im, i, j):
        x, y = self.center(i, j)
        a, b = self.dx*.43, self.dy*.43
        return np.asarray(im.crop((x-a, y-b, x+a, y+b)).resize((14, 14)), dtype=np.float32)

    def read(self, im):
        if self.size != im.size:
            raise ValueError("Resize; recalibrate")
        def cell(i, j):
            tile = self.tile(im, i, j)
            matches = sorted((min(float(np.mean((s-tile)**2)) for s in samples), v)
                             for v, samples in self.samples.items())
            score, v = matches[0]
            if score > 100 or len(matches) > 1 and matches[1][0] <= score*1.5+1:
                raise ValueError("New or ambiguous tile; recalibrate")
            return v
        return [[cell(i, j) for j in range(self.cols)] for i in range(self.rows)]


def decide(game, grid, fen="", stopped=lambda: False):
    if game == "2048":
        key = logic.expectimax([[int(v) for v in row] for row in grid])
        return [("key", key)] if key else []
    if game == "snake":
        key = logic.snake(grid)
        return [("key", key)] if key else []
    if game == "xo":
        _, i = logic.minimax("".join(sum(grid, [])))
        return [("click", divmod(i, 3))] if i is not None else []
    if game == "mines":
        move = logic.mines(grid)
        if move and 0 < move[2] < 1:
            raise ValueError(f"No certain move. Estimated risk {move[2]:.2%} at {move[1]}")
        return [move[:2]] if move else []
    if game != "chess":
        raise ValueError("Unknown game")
    ranks = ["".join("."*int(c) if c.isdigit() else c for c in row) for row in fen.split()[0].split("/")]
    if ranks != ["".join(row) for row in grid]:
        raise ValueError("FEN disagrees with grid")
    move = logic.stockfish(fen, stopped=stopped)
    if not move:
        return []
    if len(move) > 4:
        raise ValueError("Promotion requires confirmation")
    return [("click", (8-int(move[i+1]), ord(move[i])-97)) for i in (0, 2)]


class Worker:
    def __init__(self, root, args):
        self.root, self.args = root, args
        self.cancel, self.paused = threading.Event(), threading.Event()
        self.status, self.moves = "starting", 0
        self.thread = threading.Thread(target=self.run, daemon=True)

    def stopped(self):
        return self.cancel.is_set() or guard.stop.is_set()

    def run(self):
        import win32gui as gui
        import bg_input
        try:
            game = self.args["game"]
            grid = parse(game, self.args["grid"])
            frame = lambda: capture(self.root, "window")
            image = frame()
            import grid as lattice
            found = lattice.find(np.asarray(image)[:, :, ::-1])
            box = self.args.get("box")
            if found and (found.rows, found.cols) == (len(grid), len(grid[0])):
                normalized = [round(1000*v/(image.height if i%2 else image.width))
                              for i, v in enumerate(found.rect)]
                if not box or max(abs(a-b) for a,b in zip(normalized, box)) <= 35:
                    box = normalized
            if not box:
                raise ValueError("Grid not located; provide board box")
            reader = Grid(image, box, grid)
            self.status = "running"
            while not self.stopped():
                if self.paused.is_set():
                    self.cancel.wait(.05)
                    continue
                guard.check(self.root, wait=True)
                actions = decide(game, grid, self.args.get("fen", ""), self.stopped)
                if not actions:
                    self.status = "no legal or certain move"
                    return
                if reader.read(frame()) != grid:
                    raise ValueError("Board changed before move")
                pos = gui.GetWindowRect(self.root)
                for kind, arg in actions:
                    guard.check(self.root)
                    if self.stopped() or self.paused.is_set() or pos != gui.GetWindowRect(self.root):
                        raise ValueError("Interrupted; recheck board")
                    if kind == "key":
                        bg_input.press(self.root, [{"left":37, "up":38, "right":39, "down":40}[arg]])
                    else:
                        dx, dy = reader.center(*arg)
                        bg_input.click(self.root, (pos[0]+dx, pos[1]+dy), button="right" if kind == "flag" else "left")
                end, previous = time.monotonic()+2, None
                while not self.stopped() and time.monotonic() < end:
                    self.cancel.wait(.04)
                    try:
                        nxt = reader.read(frame())
                    except ValueError:
                        previous = None
                        continue
                    if nxt != grid and (game == "snake" or nxt == previous):
                        break
                    previous = nxt
                else:
                    raise ValueError("Change not verified; recalibrate instead of replaying")
                if game == "mines" and not logic.verify_mines_transition(grid, nxt, actions[0]):
                    raise ValueError("Unexpected Minesweeper transition; observe and recalibrate")
                self.moves += 1
                if game == "chess":
                    self.status = "Observe opponent and supply fresh FEN"
                    return
                if game == "xo":
                    while sum(r.count(".") for r in nxt) == sum(r.count(".") for r in grid)-1:
                        if logic.minimax("".join(sum(nxt, [])))[1] is None or self.stopped():
                            self.status = "finished"
                            return
                        self.cancel.wait(.2)
                        nxt = reader.read(frame())
                grid = nxt
        except Exception as exc:
            self.status = str(exc)[:180]
        finally:
            if self.stopped():
                self.status = "stopped"


async def dispatch(agent, args):
    worker = getattr(agent, "_board", None)
    op = args.get("op")
    try:
        if op == "start":
            if (not independent() or not agent.desk.execute or agent.sandbox_root or args.get("solo") is not True
                    or worker and worker.thread.is_alive()):
                raise PermissionError("Requires independent mode, idle target and permitted solo play")
            if not await agent._confirm("Solo game automation · " + str(args.get("game"))) or agent._overridden():
                raise PermissionError("Not approved")
            agent._board = worker = Worker(agent.root, args)
            worker.thread.start()
        elif not worker:
            raise ValueError("No game session")
        elif op == "pause":
            worker.paused.set()
        elif op == "resume":
            worker.paused.clear()
        elif op == "stop":
            worker.cancel.set()
        return {"ok": True, "state": worker.status, "paused": worker.paused.is_set(), "verified_moves": worker.moves}
    except Exception as exc:
        return {"ok": False, "reason": str(exc)[:200]}
