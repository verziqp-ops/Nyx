"""Pure per-task recovery bookkeeping; never executes desktop input."""
class TaskAttempts:
    LIMIT = 6
    MUTATIONS = frozenset({"act", "open_app", "target_window", "files", "paste_diagram", "web_search"})
    def __init__(self):
        self.failures = 0

    @property
    def exhausted(self):
        return self.failures >= self.LIMIT

    def record(self, tool, result, *, changed=False):
        if tool not in self.MUTATIONS:
            return
        if result.get("ok") is False or result.get("status") in {
            "no_evidence", "repeat_refused", "loop_refused", "not_found_again",
            "refused_before_input", "empty", "no_action"
        }:
            self.failures += 1
        elif result.get("ok") is True:
            if tool == "act" and not changed:
                if result.get("status") != "already_done":
                    self.failures += 1
            else:
                self.failures = 0


def completion_caption(status, answer=None):
    if status == "done":
        return answer or "Done"
    if status == "unverified":
        return "Completion not verified"
    if status == "stalled":
        return "Stopped: repeated failures without progress"
    if status == "max_calls":
        return "Stopped: task limit reached"
    return "Stopped: " + str(status or "unknown")
