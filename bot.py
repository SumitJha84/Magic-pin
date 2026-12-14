"""Deterministic, context-grounded message composition for Vera."""
from __future__ import annotations

from datetime import datetime
import re
from typing import Any


def _get(obj: dict, *path: str, default=None):
    for key in path:
        if not isinstance(obj, dict) or key not in obj:
            return default
        obj = obj[key]
    return obj


def _pct(value: Any) -> str:
    try:
        return f"{abs(float(value)):.0%}"
    except (TypeError, ValueError):
        return str(value)


def _first_name(merchant: dict) -> str:
    return (_get(merchant, "identity", "owner_first_name") or
            str(_get(merchant, "identity", "name", default="there")).split()[0])


def _digest(category: dict, trigger: dict) -> dict:
    items = category.get("digest") or []
    wanted = _get(trigger, "payload", "top_item_id")
    return next((x for x in items if x.get("id") == wanted), items[0] if items else {})


def _customer_allowed(customer: dict, kind: str) -> bool:
    consent = customer.get("consent") or {}
    if not consent.get("opted_in_at"):
        return False
    scopes = consent.get("scope") or []
    scope_by_kind = {
        "recall_due": {"recall_reminders", "appointment_reminders"},
        "customer_lapsed_soft": {"recall_reminders"},
        "appointment_tomorrow": {"appointment_reminders"},
        "appointment_reminder": {"appointment_reminders"},
        "chronic_refill_due": {"refill_reminders"},
        "customer_lapsed_hard": {"winback_offers"},
        "trial_followup": {"trial_followup", "appointment_reminders"},
        "bridal_followup": {"bridal_package_followup"},
        "wedding_package_followup": {"bridal_package_followup"},
    }
    required = scope_by_kind.get(kind, set())
    return bool(required.intersection(scopes))


def compose(category: dict, merchant: dict, trigger: dict, customer: dict | None = None) -> dict:
    """Compose a concise message using only facts present in supplied contexts."""
    category = category or {}; merchant = merchant or {}; trigger = trigger or {}
    payload = trigger.get("payload") or {}
    kind = trigger.get("kind", "update")
    suppression_key = trigger.get("suppression_key") or f"{kind}:{merchant.get('merchant_id', 'merchant')}:{trigger.get('id', 'event')}"
    if payload.get("placeholder"):
        return {"body": "", "cta": "none",
                "send_as": "merchant_on_behalf" if trigger.get("scope") == "customer" else "vera",
                "suppression_key": suppression_key,
                "rationale": "No message is sent because this trigger is marked as placeholder data and lacks verified composition facts."}
    name = _first_name(merchant)
    biz = _get(merchant, "identity", "name", default="your business")
    city = _get(merchant, "identity", "city", default="")
    perf = merchant.get("performance") or {}
    is_customer_trigger = trigger.get("scope") == "customer"
    if is_customer_trigger and customer is None:
        return {"body": "", "cta": "none", "send_as": "merchant_on_behalf",
                "suppression_key": trigger.get("suppression_key", f"{kind}:{trigger.get('id', 'event')}"),
                "rationale": "No customer message is sent because the matching customer context is unavailable."}
    customer_scope = is_customer_trigger and customer is not None
    if customer_scope and (customer.get("merchant_id") not in (None, merchant.get("merchant_id")) or not _customer_allowed(customer, kind)):
        return {"body": "", "cta": "none", "send_as": "merchant_on_behalf",
                "suppression_key": trigger.get("suppression_key", f"{kind}:{trigger.get('id', 'event')}"),
                "rationale": "No customer message is sent because the context does not establish matching merchant identity and applicable outreach consent."}

    if customer_scope:
        cust_name = _get(customer, "identity", "name", default="there")
        rel = customer.get("relationship") or {}
        prefs = customer.get("preferences") or {}
        consent_label = "merchant_on_behalf"
        slots = payload.get("available_slots") or []
        slot_text = ", ".join(x.get("label", "") for x in slots[:2] if x.get("label"))
        offers = [o.get("title") for o in merchant.get("offers", []) if o.get("status") == "active" and o.get("title")]
        if kind in {"recall_due", "customer_lapsed_soft"}:
            due = payload.get("service_due", "your follow-up")
            months = re.search(r"(\d+)[_-]month", str(due))
            elapsed = f"it's been about {months.group(1)} months since your visit" if months else "your follow-up is due"
            parts = [f"Hi {cust_name}, {biz} here — {elapsed}. We can help with {str(due).replace('_', ' ').replace('-', ' ')}."]
            if slot_text: parts.append(f"Available: {slot_text}.")
            if offers: parts.append(f"Current offer: {offers[0]}.")
            body = " ".join(parts) + " Reply with a slot that works, or suggest another time."
            cta = "open_ended"
        elif kind in {"appointment_tomorrow", "appointment_reminder"}:
            when = payload.get("appointment_time") or payload.get("appointment_at") or payload.get("date")
            body = f"Hi {cust_name}, a reminder from {biz}: your appointment is {('scheduled for ' + str(when)) if when else 'coming up'}. Please reply YES to confirm or let us know if you need to reschedule."
            cta = "binary_yes_no"
        elif kind in {"bridal_followup", "wedding_package_followup", "trial_followup"}:
            wedding = payload.get("wedding_date")
            options = payload.get("next_session_options") or []
            timing = options[0].get("label") if options and isinstance(options[0], dict) else None
            body = f"Hi {cust_name}, {biz} here. Following up on your recent visit" + (f" for your {wedding} wedding" if wedding else "") + (f". One available time is {timing}" if timing else "") + ". Would you like us to share the next step?"
            cta = "binary_yes_no"
        elif kind == "customer_lapsed_hard":
            days = payload.get("days_since_last_visit")
            body = f"Hi {cust_name}, {biz} here. It’s been {days} days since your last visit" if days is not None else f"Hi {cust_name}, {biz} here. We’d be glad to welcome you back"
            body += ". Would you like us to share current membership options?"
            cta = "binary_yes_no"
        elif kind == "chronic_refill_due":
            due = payload.get("stock_runs_out_iso")
            if not due or payload.get("placeholder"):
                return {"body": "", "cta": "none", "send_as": "merchant_on_behalf", "suppression_key": trigger.get("suppression_key", f"{kind}:{trigger.get('id', 'event')}"), "rationale": "No refill message is sent because this trigger lacks a verified refill date or is marked as placeholder data."}
            body = f"Hi {cust_name}, a refill reminder from {biz}: your regular refill may be due before {due[:10]}. Reply if you’d like us to check availability or delivery."
            cta = "open_ended"
        else:
            body = f"Hi {cust_name}, a note from {biz} about your recent visit. Reply if you'd like us to help with the next step."
            cta = "open_ended"
        # Match documented language preference without inventing translations.
        if "hi-en" in str(_get(customer, "identity", "language_pref", default="")).lower() and kind in {"recall_due", "customer_lapsed_soft"}:
            body = body.replace("Available:", "Apke liye available:").replace("Reply with a slot that works", "Jo slot suit kare reply karein")
        send_as = consent_label
        rationale = "Customer follow-up is grounded in the trigger and sent only when recorded consent covers the outreach."
    else:
        send_as = "vera"
        cta = "open_ended"
        if kind in {"research_digest", "category_research_digest_release"}:
            item = _digest(category, trigger)
            if item:
                detail = item.get("summary") or item.get("actionable") or item.get("title", "")
                source = item.get("source")
                body = f"Hi {name}, {item.get('title', 'a new category update')}" + (f" — {detail}" if detail and detail != item.get("title") else "") + (f" ({source})" if source else "") + ". Want me to turn this into a short customer-ready post?"
            else:
                body = f"Hi {name}, there's a new update for {category.get('display_name', category.get('slug', 'your category'))}. I don't have the source details in this context yet; should I share them when available?"
        elif kind in {"regulation_change", "compliance_update"}:
            item = _digest(category, trigger); deadline = payload.get("deadline_iso")
            summary = str(item.get("summary", "")).strip().rstrip(".")
            body = f"Hi {name}, a {item.get('source', 'category')} compliance update is relevant to {biz}: {item.get('title', 'requirements have changed')}" + (f". Effective date: {deadline}" if deadline else "") + (f" — {summary}" if summary else "") + ". Want a concise checklist?"
        elif kind in {"perf_dip", "seasonal_perf_dip"}:
            metric = payload.get("metric", "performance")
            delta = payload.get("delta_pct", _get(perf, "delta_7d", f"{metric}_pct"))
            value = _pct(delta) if delta is not None else None
            base = payload.get("vs_baseline")
            verb = "are" if str(metric).lower() in {"calls", "views", "leads", "directions"} else "is"
            body = f"Hi {name}, {metric} for {biz}" + (f" {verb} down {value}" if value else " has dipped") + (f" over {payload.get('window', 'the recent period')}" if payload.get("window") else "") + (f" (baseline: {base})" if base is not None else "") + ("; this is marked as seasonal, so let's compare again after the window." if payload.get("is_expected_seasonal") else ". Want me to check the listing for one fix to test?")
            if payload.get("is_expected_seasonal"): cta = "none"
        elif kind in {"perf_spike", "milestone_reached"}:
            metric = payload.get("metric", "views")
            value = payload.get("value_now", perf.get(metric))
            delta = payload.get("delta_pct")
            body = f"Hi {name}, {biz} has a useful signal: {metric} reached {value}" if value is not None else f"Hi {name}, {biz} has a positive {metric} signal"
            if delta is not None: body += f" ({_pct(delta)} change)"
            body += ". Want me to turn this into a short update you can share?"
        elif kind in {"renewal_due", "subscription_expiry"}:
            days = payload.get("days_remaining", _get(merchant, "subscription", "days_remaining"))
            plan = payload.get("plan", _get(merchant, "subscription", "plan", default="current plan"))
            body = f"Hi {name}, your {plan} plan" + (f" has {days} days remaining" if days is not None else " is due for renewal") + ". Would you like the renewal details?"
        elif kind in {"review_theme_emerged"}:
            body = f"Hi {name}, {payload.get('occurrences_30d', 'Several')} recent reviews mention {payload.get('theme', 'the same theme')}" + (f" — for example, ‘{payload.get('common_quote')}’" if payload.get("common_quote") else "") + ". Want me to draft a calm response and one operational fix to consider?"
        elif kind == "competitor_opened":
            comp = payload.get("competitor_name", "a nearby competitor")
            distance = payload.get("distance_km")
            offer = payload.get("their_offer")
            body = f"Hi {name}, {comp} opened" + (f" {distance} km from {biz}" if distance is not None else f" near {biz}") + (f" with {offer}" if offer else "") + ". Rather than matching their price, want me to draft a message around one of your strengths?"
        elif kind == "cde_opportunity":
            item_id = payload.get("digest_item_id") or payload.get("top_item_id")
            item = next((d for d in category.get("digest", []) if d.get("id") == item_id), {})
            when = item.get("date")
            fee = str(payload.get("fee", "")).replace("_", " ")
            body = f"Hi {name}, a relevant learning opportunity: {item.get('title', 'a category training event')}" + (f" on {when}" if when else "") + (f"; {payload.get('credits')} credits" if payload.get("credits") is not None else "") + (f"; fee: {fee}" if fee else "") + ". Want the details?"
        elif kind == "gbp_unverified":
            path = payload.get("verification_path", "the verification steps")
            uplift = payload.get("estimated_uplift_pct")
            body = f"Hi {name}, {biz}’s Google profile is still unverified. The available path is {path.replace('_', ' ')}" + (f"; comparable listings estimate up to {_pct(uplift)} more visibility" if uplift is not None else "") + ". Want me to walk you through verification?"
        elif kind == "dormant_with_vera":
            days = payload.get("days_since_last_merchant_message")
            topic = str(payload.get("last_topic", "your business profile")).replace("_", " ")
            body = f"Hi {name}, it’s been {days} days since we last picked up {topic}. I can prepare one useful next step for {biz}; want to see it?"
        elif kind == "category_seasonal":
            trends = payload.get("trends") or []
            body = f"Hi {name}, a seasonal demand shift is flagged for {payload.get('season', 'this season').replace('_', ' ')}" + (f": {', '.join(str(x).replace('_', ' ') for x in trends[:3])}" if trends else "") + f". Want a quick stock or profile checklist for {biz}?"
        elif kind == "supply_alert":
            batches = payload.get("affected_batches") or []
            body = f"Hi {name}, a supply notice flags {payload.get('molecule', 'a product')}" + (f" in batches {', '.join(batches)}" if batches else "") + ". Please verify affected stock against the official notice and follow your standard recall process. Want me to format a staff checklist?"
        elif kind in {"festival_upcoming", "local_event", "ipl_match_today", "weather_heatwave", "weather_alert", "local_news_event"}:
            event = payload.get("festival") or payload.get("match") or payload.get("event") or payload.get("headline") or kind.replace("_", " ")
            timing = payload.get("days_until")
            body = f"Hi {name}, {event}" + (f" is in {timing} days" if timing is not None else " is relevant today") + f" in {city or 'your area'}. Want a category-fit message for {biz}?"
        elif kind in {"curious_ask_due", "scheduled_recurring"}:
            body = f"Hi {name}, quick check for {biz}: what service or product has customers asking about most this week? I'll turn your answer into a short Google post draft."
        elif kind in {"active_planning_intent", "intent_handoff"}:
            topic = payload.get("intent_topic", "the plan we discussed")
            body = f"Hi {name}, picking up your interest in {str(topic).replace('_', ' ')}. I can prepare the first draft now; reply YES and I'll show it for your approval."
            cta = "binary_yes_no"
        elif kind in {"renewal_due", "winback_eligible"}:
            body = f"Hi {name}, your {biz} account may be eligible for a return plan. Want me to check the available details?"
        else:
            facts = [f"{k.replace('_', ' ')}: {v}" for k, v in payload.items() if isinstance(v, (str, int, float)) and k not in {"placeholder"}]
            body = f"Hi {name}, a {kind.replace('_', ' ')} update came in for {biz}" + (" — " + "; ".join(facts[:2]) if facts else "") + ". Want me to look at the next step?"
        rationale = f"References the {kind.replace('_', ' ')} trigger and uses only supplied merchant, category, or trigger facts."

    suppression = trigger.get("suppression_key") or f"{kind}:{merchant.get('merchant_id', 'merchant')}:{trigger.get('id', 'event')}"
    result = {"body": body, "cta": cta, "send_as": send_as, "suppression_key": suppression, "rationale": rationale}
    return result
