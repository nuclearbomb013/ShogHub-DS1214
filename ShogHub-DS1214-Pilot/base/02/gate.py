"""Decide whether required checks are satisfied."""
def allow(required, events, code):
    return code == 0 and all(s != "FAIL" for k, s in events if k in required)
