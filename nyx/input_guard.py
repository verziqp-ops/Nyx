"""One pinned destination per v2_stream process. No global input injection."""
import os
import threading
import time


def independent():
    return os.getenv('NYX_INPUT_MODE') == 'independent'


def desktop_scope():
    return os.environ.get("NYX_SCOPE") == "desktop" and not os.getenv("NYX_TARGET_PID")


def locked():
    return os.getenv("NYX_SCOPE") == "locked" or (independent() and not desktop_scope())


class Guard:
    def __init__(self):
        self.stop = threading.Event()
        self.target = None
        self.busy_until = 0
        self.held = set()

    def pin(self, hwnd):
        import win32process
        identity = win32process.GetWindowThreadProcessId(hwnd)
        if self.target != (hwnd, identity):
            self.busy_until = 0
            self.held.clear()
        self.target = (hwnd, identity)

    def physical(self, hwnd, vk, down):
        if not self.target:
            return
        if not down:
            self.held.discard(vk)
        if hwnd == self.target[0]:
            if down and vk:
                self.held.add(vk)
            self.busy_until = time.monotonic() + .35

    def validate(self, hwnd, identity, root, release=False):
        if self.target != (root, identity) or not hwnd:
            raise PermissionError("Window lock changed; select the target again")
        if release:
            return
        if self.stop.is_set():
            raise PermissionError("Stopped")
        if self.held or time.monotonic() < self.busy_until:
            raise BlockingIOError("Target busy; observe again before retrying")

    def check(self, hwnd, release=False, wait=False, observation=False):
        if not independent():
            return
        import win32gui as gui
        import win32process
        end = time.monotonic() + (1.2 if wait else 0)
        while True:
            root = gui.GetAncestor(hwnd, 2)
            if not release and (gui.IsIconic(root) or not gui.IsWindowVisible(root)):
                raise PermissionError("Target unavailable; refusing to activate it")
            try:
                self.validate(hwnd, win32process.GetWindowThreadProcessId(root), root, release or observation)
                if observation and self.stop.is_set():
                    raise PermissionError("Stopped")
                return
            except BlockingIOError:
                if time.monotonic() >= end:
                    raise
                self.stop.wait(.03)


guard = Guard()
