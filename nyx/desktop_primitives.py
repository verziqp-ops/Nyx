"""Universal desktop primitives. No unrestricted command execution or keyboard injection."""
import asyncio
import io
import os
from urllib.parse import urlencode


SEARCH_TOOL = {"name": "web_search", "description": "Open a Google search for a user-requested query. Use the current browser when independent; otherwise open a browser tab. Does not claim results until observed.",
               "parameters": {"type": "OBJECT", "required": ["query"], "properties": {"query": {"type": "STRING"}}}}
GUIDE = """
Choose tools by intent, not magic words. For moving an item into a folder use files(move),
for a second copy use files(copy); read the real list first. For visual repositioning of
an icon without changing its folder, use drag from its center to a free spot in the same
desktop view if supported, then verify its position; don't substitute a filesystem move.
If background icon drag cannot be verified, explain that shared input may be needed.
Use selection/select_all/copy_selection/paste_text for actual editor contents.
For a region screenshot, locate its rectangle on the latest frame and use workspace capture,
not a mouse gesture or Windows screenshot shortcut.
For an internet search use web_search(query) rather than repeatedly clicking the search box.
Read the returned browser status and fresh frame; an opened URL is not proof of results.
Never search for sensitive data without the user's explicit request.
"""


def crop_frame(encoded, rect):
    from PIL import Image
    if (not isinstance(rect, (list, tuple)) or len(rect) != 4
            or any(type(v) is not int for v in rect)):
        raise ValueError("Expected four integer frame coordinates")
    l, t, r, b = rect
    if not (0 <= l < r <= 1000 and 0 <= t < b <= 1000):
        raise ValueError("Frame rectangle outside 0..1000")
    with Image.open(io.BytesIO(encoded)) as im:
        box = (l * im.width // 1000, t * im.height // 1000,
               (r * im.width + 999) // 1000, (b * im.height + 999) // 1000)
        if box[2] <= box[0] or box[3] <= box[1]:
            raise ValueError("Empty screenshot region")
        return im.crop(box).convert("RGB")


def search_url(query):
    if not isinstance(query, str) or not query.strip() or len(query) > 500 or any(ord(c) < 32 for c in query):
        raise ValueError("Invalid search query")
    return "https://www.google.com/search?" + urlencode({"q": query.strip()})


def submit_in_browser(root, url):
    import bg_input
    from input_guard import guard
    guard.check(root, wait=True)
    if not bg_input.is_chromium(root):
        raise PermissionError("Select a Chromium browser window first")
    lib, auto = bg_input._uia()
    top = auto.ElementFromHandle(root)
    edits = top.FindAll(4, auto.CreatePropertyCondition(30003, 50004))
    names = ("address and search bar", "address bar", "адресная строка", "адресний рядок",
             "адресна строка", "рядок адреси", "адреса и поиск", "адреса й пошук",
             "адресна панель", "search or enter web address")
    candidates = []
    for i in range(min(edits.Length, 100)):
        el = edits.GetElement(i)
        if not el.CurrentIsOffscreen and not el.CurrentIsPassword and any(
                n in (el.CurrentName or "").casefold() for n in names):
            candidates.append(el)
    if len(candidates) != 1:
        raise ValueError("Browser address bar not uniquely identified; use a visible browser control")
    el = candidates[0]
    value = el.GetCurrentPattern(10002).QueryInterface(lib.IUIAutomationValuePattern)
    if value.CurrentIsReadOnly:
        raise PermissionError("Browser address bar is read-only")
    guard.check(root)
    el.SetFocus()
    if not el.CurrentHasKeyboardFocus:
        raise PermissionError("Could not focus the browser address bar without global input")
    value.SetValue(url)
    if value.CurrentValue != url or not el.CurrentHasKeyboardFocus:
        raise ValueError("Address bar did not accept the search URL")
    guard.check(root)
    bg_input.press(root, [0x0D])


async def search(agent, args):
    from input_guard import independent, locked, desktop_scope, guard
    try:
        if (not agent.desk.execute or agent.sandbox_root or agent._overridden()
                or guard.stop.is_set() or agent.allowed_apps is not None):
            raise PermissionError("Search unavailable in this task scope")
        url = search_url(args.get("query"))
        if independent() or locked():
            if not agent.root:
                raise PermissionError("Select a browser window first")
            await asyncio.to_thread(submit_in_browser, agent.root, url)
        else:
            if not desktop_scope() or not agent.allow_launch or agent.app_only:
                raise PermissionError("Opening a browser requires desktop scope")
            import webbrowser
            if not await asyncio.to_thread(webbrowser.open, url, 2):
                raise OSError("Windows did not accept browser launch")
        await agent._settle(long=True)
        await agent.send_frame()
        return {"ok": True, "status": "submitted", "verified": False,
                "evidence": "Search URL submitted; results not independently verified",
                "message": "Inspect the actual browser tab and confirm the requested search results before reporting success."}
    except Exception as exc:
        return {"ok": False, "status": "refused", "reason": str(exc)[:200]}
