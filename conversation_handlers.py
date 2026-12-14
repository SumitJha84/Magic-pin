"""Rule-based multi-turn handling for merchant conversations."""
from __future__ import annotations
import re

AUTO_PATTERNS = (
    r"thank you for contacting", r"thanks for contacting", r"team will (?:respond|get back)",
    r"we will get back", r"automated assistant", r"your message is important",
    r"hamari team tak", r"office hours", r"currently unavailable",
)
NO_PATTERNS = (r"\bstop\b", r"not interested", r"don't message", r"do not message", r"unsubscribe", r"useless", r"bothering me")
YES_PATTERNS = (r"\byes\b", r"let'?s do it", r"go ahead", r"please do", r"sounds good", r"ok(?:ay)?(?:\s|$)", r"send (?:it|me)", r"share (?:it|the)")

def _matches(patterns, text):
    return any(re.search(p, text, re.I) for p in patterns)

def respond(state: dict | None, merchant_message: str) -> dict:
    state = state or {}
    msg = (merchant_message or "").strip()
    hist = state.setdefault("turns", [])
    auto_count = int(state.get("auto_reply_count", 0))
    if _matches(NO_PATTERNS, msg):
        state["ended"] = True
        return {"action": "end", "rationale": "The merchant asked to stop or expressed clear disinterest; closing and suppressing this conversation."}
    if _matches(AUTO_PATTERNS, msg):
        auto_count += 1; state["auto_reply_count"] = auto_count
        if auto_count >= 3:
            state["ended"] = True
            return {"action": "end", "rationale": "Three canned replies indicate the owner is not engaging; closing to avoid repeated messages."}
        if auto_count == 1:
            hist.append({"role": "merchant", "message": msg})
            return {"action": "send", "body": "This looks like your WhatsApp auto-reply 😊 When the owner sees this, they can reply YES and I’ll pick it up from there.", "cta": "binary_yes_no", "rationale": "Detected a likely canned reply and made one brief handoff prompt."}
        return {"action": "wait", "wait_seconds": 86400, "rationale": "The same conversation received another automated reply; waiting a day for the owner."}
    state["auto_reply_count"] = 0
    hist.append({"role": "merchant", "message": msg})
    if not msg:
        return {"action": "wait", "wait_seconds": 1800, "rationale": "No readable reply content; waiting for a substantive response."}
    if _matches(YES_PATTERNS, msg):
        state["intent_committed"] = True
        topic = state.get("topic", "the update")
        return {"action": "send", "body": f"Great — I’ll prepare {topic} now and show you a draft to approve before anything is sent or published. Reply CONFIRM when you’re happy with it.", "cta": "binary_confirm_cancel", "rationale": "The merchant has clearly opted in; moving to a concrete draft and approval step instead of asking another qualification question."}
    if re.search(r"\b(?:when|later|busy|tomorrow|call me)\b", msg, re.I):
        return {"action": "wait", "wait_seconds": 14400, "rationale": "The merchant indicated they are busy; backing off for four hours."}
    if re.search(r"\b(?:gst|tax|legal|lawsuit|medical diagnosis)\b", msg, re.I):
        return {"action": "send", "body": "That’s outside what I can help with directly, so please check with the relevant professional. I can still help with your business profile or the update we were discussing. Which would be useful?", "cta": "open_ended", "rationale": "Politely scopes the request and offers to return to Vera’s merchant-support tasks."}
    return {"action": "send", "body": "I can help with that. Tell me the one detail you’d like me to use, and I’ll prepare a draft for your review.", "cta": "open_ended", "rationale": "Acknowledges the reply and asks only for the minimum detail needed to proceed."}
