from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import re
from typing import Any

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.core.database import get_database
from app.core.security import _effective_authority_level
from app.models.complaint_model import COMPLAINTS_COLLECTION, serialize_complaint
from app.models.ngo_request_model import NGO_REQUESTS_COLLECTION
from app.services.impact_engine import enrich_complaints_with_impact

OBJECT_ID_RE = re.compile(r"\b([0-9a-fA-F]{24})\b")
ORDINAL_PATTERNS: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"\b(first|1st|#1)\b", re.I), 0),
    (re.compile(r"\b(second|2nd|#2)\b", re.I), 1),
    (re.compile(r"\b(third|3rd|#3)\b", re.I), 2),
    (re.compile(r"\b(fourth|4th|#4)\b", re.I), 3),
    (re.compile(r"\b(fifth|5th|#5)\b", re.I), 4),
    (re.compile(r"\b(last|latest)\s+(one|complaint|issue)\b", re.I), 0),
]
WARD_RE = re.compile(r"\b([A-Z]\s+(?:East|West|North|South|Central)?\s*Ward|[A-Z]\s+Ward)\b", re.I)

CATEGORY_KEYWORDS: list[tuple[tuple[str, ...], str]] = [
    (("garbage", "waste", "trash", "rubbish", "litter", "solid waste"), "garbage"),
    (("pothole", "potholes", "road", "roads", "footpath", "asphalt"), "road"),
    (("water", "leak", "leakage", "pipeline", "pipe"), "water"),
    (("electricity", "electric", "streetlight", "street light", "light", "power", "wire"), "electricity"),
    (("sewage", "drain", "drainage", "sewer", "gutter", "waterlogging"), "sewage"),
    (("general",), "general"),
]

GUIDANCE_PHRASES = (
    "how do i",
    "how can i",
    "how does ",
    "how can ngos",
    "how to ",
    "what does ",
    "what do ",
    "meaning of",
    "mean?",
    "where can i",
    "where is ",
    "what can i do on",
    "what information is required",
    "what should i do if",
    "which civic issues can i report",
    "how can i identify",
)

DATA_TRIGGER_WORDS = (
    "my complaint",
    "my complaints",
    "my report",
    "my reports",
    "my issue",
    "my issues",
    "my request",
    "my requests",
    "my history",
    "my assigned",
    "assigned issue",
    "assigned issues",
    "available issue",
    "available issues",
    "show ",
    "list ",
    "view ",
    "fetch ",
    "get ",
    "check ",
    "find ",
    "details of",
    "detail of",
    "tell me about",
    "more about",
    "status of",
    "statistics",
    "stats",
    "summary",
    "summarize",
    "overview",
    "how many",
    "count",
    "total",
    "recent",
    "latest",
    "recurring",
    "trend",
    "trends",
    "hotspot",
    "hotspots",
    "most common",
    "frequent",
    "which ward",
    "which area",
    "any update",
    "any updates",
)


def _format_dt(value: Any) -> str | None:
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.strftime("%d %b %Y, %I:%M %p UTC")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _extract_status_filter(text: str) -> str | None:
    low = text.lower()
    if any(tok in low for tok in ("in progress", "in-progress", "ongoing", "being worked")):
        return "In Progress"
    if any(tok in low for tok in ("resolved", "closed", "completed", "fixed")):
        return "Resolved"
    if any(tok in low for tok in ("pending", "open", "unresolved", "unassigned")):
        # Note: "unresolved" is handled separately when combined with non-open if needed;
        # for standard pending/open filter, complaints use status="Open".
        if "unresolved" in low and "open" not in low and "pending" not in low:
            return "__unresolved__"
        return "Open"
    return None


def _extract_category_filter(text: str) -> str | None:
    low = text.lower()
    for keywords, category in CATEGORY_KEYWORDS:
        if any(re.search(rf"\b{re.escape(kw)}\b", low) for kw in keywords):
            return category
    return None


def _extract_ward_filter(text: str) -> str | None:
    match = WARD_RE.search(text)
    if match:
        return " ".join(match.group(1).split())
    return None


def _extract_complaint_id(text: str, context_complaint_ids: list[str] | None) -> str | None:
    match = OBJECT_ID_RE.search(text)
    if match:
        return match.group(1)

    if context_complaint_ids:
        for pattern, idx in ORDINAL_PATTERNS:
            if pattern.search(text) and 0 <= idx < len(context_complaint_ids):
                return context_complaint_ids[idx]
        if len(context_complaint_ids) == 1 and any(
            phrase in text.lower()
            for phrase in ("that complaint", "this complaint", "this issue", "that issue", "more details", "full details")
        ):
            return context_complaint_ids[0]
    return None


def _is_short_data_followup(text: str, history: list[dict[str, str]]) -> bool:
    if not history:
        return False
    low = text.strip().lower()
    if len(low.split()) > 9:
        return False
    has_filter = bool(
        _extract_status_filter(low)
        or _extract_category_filter(low)
        or _extract_ward_filter(low)
    )
    if not has_filter:
        return False
    last_assistant = next(
        (m.get("content", "") for m in reversed(history) if m.get("role") == "assistant"),
        "",
    ).lower()
    return any(
        tok in last_assistant
        for tok in ("complaint", "complaints", "issue", "issues", "total", "resolved", "open", "pending")
    )


def detect_data_intent(
    *,
    message: str,
    history: list[dict[str, str]],
    context_complaint_ids: list[str] | None,
) -> dict[str, Any] | None:
    text = message.strip()
    low = text.lower()

    complaint_id = _extract_complaint_id(text, context_complaint_ids)
    if complaint_id:
        return {
            "kind": "detail",
            "complaint_id": complaint_id,
            "status": None,
            "category": None,
            "ward": None,
        }

    is_guidance_question = any(phrase in low for phrase in GUIDANCE_PHRASES)
    has_explicit_personal_or_stats = any(
        tok in low
        for tok in (
            "my complaint",
            "my complaints",
            "my report",
            "my reports",
            "my issue",
            "my issues",
            "my history",
            "my assigned",
            "my request",
            "my requests",
            "how many",
            "statistics",
            "stats",
            "summary",
            "summarize",
            "available issue",
            "available issues",
            "recurring",
            "trends",
            "recent complaints",
            "latest complaints",
        )
    )
    if is_guidance_question and not has_explicit_personal_or_stats:
        return None

    has_data_trigger = any(tok in low for tok in DATA_TRIGGER_WORDS) or _is_short_data_followup(text, history)
    if not has_data_trigger:
        return None

    status_filter = _extract_status_filter(low)
    category_filter = _extract_category_filter(low)
    ward_filter = _extract_ward_filter(low)

    if any(tok in low for tok in ("recurring", "trend", "trends", "hotspot", "hotspots", "most common", "frequent", "which ward", "which area")):
        kind = "trends"
    elif any(tok in low for tok in ("stat", "statistics", "summary", "summarize", "overview", "how many", "count", "total", "history", "breakdown")):
        kind = "stats"
    else:
        kind = "list"

    return {
        "kind": kind,
        "complaint_id": None,
        "status": status_filter,
        "category": category_filter,
        "ward": ward_filter,
        "scope_hint": (
            "assigned"
            if any(tok in low for tok in ("assigned", "my work", "working on"))
            else ("requests" if "request" in low else None)
        ),
    }


def _to_card(
    doc: dict[str, Any],
    *,
    role_context: str,
    detail_view: bool = False,
) -> dict[str, Any]:
    s = serialize_complaint(doc)
    card: dict[str, Any] = {
        "id": s["id"],
        "description": str(s.get("description") or "").strip(),
        "category": str(s.get("category") or "general"),
        "status": str(s.get("status") or "Open"),
        "progress_status": s.get("progress_status"),
        "ward": s.get("ward"),
        "landmark": s.get("landmark"),
        "department": s.get("department"),
        "upvotes_count": int(s.get("upvotes_count") or 0),
        "created_at": _format_dt(s.get("created_at")),
        "detail_view": detail_view,
    }

    if role_context in {"citizen", "authority"}:
        card["assigned_ngo_name"] = s.get("assigned_ngo_name")
        card["resolution_note"] = s.get("resolution_note") if detail_view or s.get("status") == "Resolved" else None
        card["resolved_at"] = _format_dt(s.get("resolved_at")) if s.get("resolved_at") else None

    if role_context == "authority":
        card["impact_priority"] = s.get("impact_priority")
        card["impact_score"] = (
            round(float(s["impact_score"]), 1) if s.get("impact_score") is not None else None
        )

    if role_context == "ngo":
        # Never expose reporter PII or personal resolution notes unless assigned to this NGO
        card["assigned_ngo_name"] = s.get("assigned_ngo_name")

    return card


def _compute_stats(docs: list[dict[str, Any]], *, scope_label: str) -> dict[str, Any]:
    total = len(docs)
    open_count = 0
    in_progress_count = 0
    resolved_count = 0
    cat_counter: Counter[str] = Counter()
    ward_counter: Counter[str] = Counter()
    recurring_count = 0

    for doc in docs:
        st = str(doc.get("status") or "Open").strip()
        if st == "Resolved":
            resolved_count += 1
        elif st == "In Progress":
            in_progress_count += 1
        else:
            open_count += 1

        cat = str(doc.get("category") or "general").strip().lower()
        cat_counter[cat] += 1

        ward = str(doc.get("ward") or "").strip()
        if ward:
            ward_counter[ward] += 1

        if doc.get("is_duplicate") or doc.get("cluster_id") or int(doc.get("duplicate_count") or 1) > 1:
            recurring_count += 1

    return {
        "scope_label": scope_label,
        "total": total,
        "open_count": open_count,
        "in_progress_count": in_progress_count,
        "resolved_count": resolved_count,
        "by_category": [{"name": name, "count": count} for name, count in cat_counter.most_common(6)],
        "top_wards": [{"name": name, "count": count} for name, count in ward_counter.most_common(5)],
        "recurring_count": recurring_count,
    }


def _apply_filters(
    docs: list[dict[str, Any]],
    *,
    status_filter: str | None,
    category_filter: str | None,
    ward_filter: str | None,
) -> list[dict[str, Any]]:
    filtered = docs
    if status_filter == "__unresolved__":
        filtered = [d for d in filtered if str(d.get("status") or "") != "Resolved"]
    elif status_filter:
        filtered = [d for d in filtered if str(d.get("status") or "") == status_filter]

    if category_filter:
        filtered = [
            d for d in filtered
            if str(d.get("category") or "").strip().lower() == category_filter
        ]

    if ward_filter:
        w_low = ward_filter.lower()
        filtered = [
            d for d in filtered
            if w_low in str(d.get("ward") or "").lower()
            or w_low in str(d.get("landmark") or "").lower()
        ]
    return filtered


async def _retrieve_citizen_data(
    db: AsyncIOMotorDatabase,
    current_user: dict[str, Any],
    intent: dict[str, Any],
) -> dict[str, Any]:
    try:
        user_oid = ObjectId(current_user["id"])
    except Exception:
        return {
            "kind": "denied",
            "title": "Unable to verify account",
            "empty_message": "Your session could not be verified. Please sign in again.",
            "stats": None,
            "complaints": [],
            "total_matching": 0,
        }

    if intent["kind"] == "detail":
        cid = intent["complaint_id"]
        try:
            c_oid = ObjectId(cid)
        except Exception:
            return {
                "kind": "empty",
                "title": "Complaint Not Found",
                "empty_message": "Invalid complaint ID format.",
                "stats": None,
                "complaints": [],
                "total_matching": 0,
            }

        doc = await db[COMPLAINTS_COLLECTION].find_one({"_id": c_oid})
        if not doc:
            return {
                "kind": "empty",
                "title": "Complaint Not Found",
                "empty_message": f"No complaint found with ID {cid}.",
                "stats": None,
                "complaints": [],
                "total_matching": 0,
            }
        if str(doc.get("user_id") or "") != str(user_oid):
            return {
                "kind": "denied",
                "title": "Access Restricted",
                "empty_message": "You can only view details for complaints that you submitted.",
                "stats": None,
                "complaints": [],
                "total_matching": 0,
            }
        card = _to_card(doc, role_context="citizen", detail_view=True)
        return {
            "kind": "complaint_detail",
            "title": "Complaint Details",
            "empty_message": None,
            "stats": None,
            "complaints": [card],
            "total_matching": 1,
        }

    all_mine = await (
        db[COMPLAINTS_COLLECTION]
        .find({"user_id": user_oid})
        .sort("created_at", -1)
        .to_list(length=200)
    )
    filtered = _apply_filters(
        all_mine,
        status_filter=intent["status"],
        category_filter=intent["category"],
        ward_filter=intent["ward"],
    )

    stats = _compute_stats(all_mine, scope_label="Your Complaint History")
    if not filtered:
        return {
            "kind": "empty",
            "title": "Your Complaints",
            "empty_message": "No matching complaints were found in your account.",
            "stats": stats if all_mine and intent["kind"] in {"stats", "trends"} else None,
            "complaints": [],
            "total_matching": 0,
        }

    cards = [_to_card(doc, role_context="citizen") for doc in filtered[:5]]
    return {
        "kind": "stats" if intent["kind"] in {"stats", "trends"} else "complaints",
        "title": "Your Complaint Summary" if intent["kind"] in {"stats", "trends"} else "Your Complaints",
        "empty_message": None,
        "stats": stats,
        "complaints": cards,
        "total_matching": len(filtered),
    }


async def _retrieve_authority_data(
    db: AsyncIOMotorDatabase,
    current_user: dict[str, Any],
    intent: dict[str, Any],
) -> dict[str, Any]:
    if _effective_authority_level(current_user) < settings.authority_min_level_list:
        return {
            "kind": "denied",
            "title": "Insufficient Authority Level",
            "empty_message": "Your authority rank does not permit listing complaints.",
            "stats": None,
            "complaints": [],
            "total_matching": 0,
        }

    if intent["kind"] == "detail":
        cid = intent["complaint_id"]
        try:
            c_oid = ObjectId(cid)
        except Exception:
            return {
                "kind": "empty",
                "title": "Complaint Not Found",
                "empty_message": "Invalid complaint ID format.",
                "stats": None,
                "complaints": [],
                "total_matching": 0,
            }
        doc = await db[COMPLAINTS_COLLECTION].find_one({"_id": c_oid})
        if not doc:
            return {
                "kind": "empty",
                "title": "Complaint Not Found",
                "empty_message": f"No complaint found with ID {cid}.",
                "stats": None,
                "complaints": [],
                "total_matching": 0,
            }
        enriched = await enrich_complaints_with_impact(db, [doc])
        card = _to_card(enriched[0], role_context="authority", detail_view=True)
        return {
            "kind": "complaint_detail",
            "title": "Complaint Details",
            "empty_message": None,
            "stats": None,
            "complaints": [card],
            "total_matching": 1,
        }

    all_docs = await (
        db[COMPLAINTS_COLLECTION]
        .find({})
        .sort("created_at", -1)
        .to_list(length=500)
    )
    filtered = _apply_filters(
        all_docs,
        status_filter=intent["status"],
        category_filter=intent["category"],
        ward_filter=intent["ward"],
    )

    stats = _compute_stats(all_docs, scope_label="Portal-Wide Complaint Statistics")
    if not filtered:
        return {
            "kind": "empty",
            "title": "Authority Complaint Query",
            "empty_message": "No complaints matched the requested filters.",
            "stats": stats if intent["kind"] in {"stats", "trends"} else None,
            "complaints": [],
            "total_matching": 0,
        }

    sample_docs = filtered[:20]
    try:
        sample_docs = await enrich_complaints_with_impact(db, sample_docs)
    except Exception:
        pass

    if intent["kind"] == "trends":
        sample_docs.sort(
            key=lambda row: (
                int(row.get("duplicate_count") or 1),
                float(row.get("impact_score") or 0.0),
            ),
            reverse=True,
        )

    cards = [_to_card(doc, role_context="authority") for doc in sample_docs[:5]]
    return {
        "kind": "stats" if intent["kind"] in {"stats", "trends"} else "complaints",
        "title": (
            "Recurring Issues & Trends"
            if intent["kind"] == "trends"
            else ("Overall Complaint Statistics" if intent["kind"] == "stats" else "Matching Complaints")
        ),
        "empty_message": None,
        "stats": stats,
        "complaints": cards,
        "total_matching": len(filtered),
    }


async def _retrieve_ngo_data(
    db: AsyncIOMotorDatabase,
    current_user: dict[str, Any],
    intent: dict[str, Any],
) -> dict[str, Any]:
    try:
        ngo_id = str(current_user["id"])
        ngo_oid = ObjectId(ngo_id)
    except Exception:
        return {
            "kind": "denied",
            "title": "Unable to verify NGO account",
            "empty_message": "Your NGO session could not be verified. Please sign in again.",
            "stats": None,
            "complaints": [],
            "total_matching": 0,
        }

    # Explicit individual complaint check: NGO may view ONLY unassigned Open issues
    # or issues explicitly assigned to this NGO.
    if intent["kind"] == "detail":
        cid = intent["complaint_id"]
        try:
            c_oid = ObjectId(cid)
        except Exception:
            return {
                "kind": "empty",
                "title": "Issue Not Found",
                "empty_message": "Invalid issue ID format.",
                "stats": None,
                "complaints": [],
                "total_matching": 0,
            }

        doc = await db[COMPLAINTS_COLLECTION].find_one({"_id": c_oid})
        if not doc:
            return {
                "kind": "empty",
                "title": "Issue Not Found",
                "empty_message": f"No civic issue found with ID {cid}.",
                "stats": None,
                "complaints": [],
                "total_matching": 0,
            }

        is_open_available = doc.get("status") == "Open" and doc.get("assigned_ngo_id") is None
        is_assigned_to_me = str(doc.get("assigned_ngo_id") or "") == ngo_id
        if not (is_open_available or is_assigned_to_me):
            return {
                "kind": "denied",
                "title": "Access Restricted",
                "empty_message": (
                    "NGOs can only view individual details for open unassigned issues "
                    "or issues assigned to your NGO."
                ),
                "stats": None,
                "complaints": [],
                "total_matching": 0,
            }

        card = _to_card(doc, role_context="ngo", detail_view=True)
        return {
            "kind": "complaint_detail",
            "title": "Issue Details",
            "empty_message": None,
            "stats": None,
            "complaints": [card],
            "total_matching": 1,
        }

    # Permitted NGO complaint scope: unassigned Open issues + issues assigned to this NGO
    permitted_query = {
        "$or": [
            {"status": "Open", "assigned_ngo_id": None},
            {"assigned_ngo_id": {"$in": [ngo_oid, ngo_id]}},
        ]
    }
    permitted_docs = await (
        db[COMPLAINTS_COLLECTION]
        .find(permitted_query)
        .sort("updated_at", -1)
        .to_list(length=500)
    )

    if intent.get("scope_hint") == "assigned":
        scoped_docs = [d for d in permitted_docs if str(d.get("assigned_ngo_id") or "") == ngo_id]
        scope_label = "Issues Assigned to Your NGO"
    elif intent.get("scope_hint") == "requests":
        requests = await (
            db[NGO_REQUESTS_COLLECTION]
            .find({"ngo_id": {"$in": [ngo_oid, ngo_id]}})
            .sort("created_at", -1)
            .to_list(length=100)
        )
        issue_ids = [r.get("issue_id") for r in requests if isinstance(r.get("issue_id"), ObjectId)]
        scoped_docs = [d for d in permitted_docs if d.get("_id") in set(issue_ids)]
        scope_label = "Your NGO Assistance Requests"
    else:
        scoped_docs = permitted_docs
        scope_label = "NGO-Accessible Civic Issues"

    filtered = _apply_filters(
        scoped_docs,
        status_filter=intent["status"],
        category_filter=intent["category"],
        ward_filter=intent["ward"],
    )

    stats = _compute_stats(permitted_docs, scope_label=scope_label)
    if not filtered:
        return {
            "kind": "empty",
            "title": scope_label,
            "empty_message": "No accessible civic issues matched your request.",
            "stats": stats if intent["kind"] in {"stats", "trends"} else None,
            "complaints": [],
            "total_matching": 0,
        }

    cards = [_to_card(doc, role_context="ngo") for doc in filtered[:5]]
    return {
        "kind": "stats" if intent["kind"] in {"stats", "trends"} else "complaints",
        "title": (
            "Recurring Community Issues"
            if intent["kind"] == "trends"
            else ("NGO Community Issue Summary" if intent["kind"] == "stats" else scope_label)
        ),
        "empty_message": None,
        "stats": stats,
        "complaints": cards,
        "total_matching": len(filtered),
    }


async def retrieve_role_data(
    *,
    role_context: str,
    current_user: dict[str, Any] | None,
    message: str,
    history: list[dict[str, str]],
    context_complaint_ids: list[str] | None = None,
) -> dict[str, Any] | None:
    intent = detect_data_intent(
        message=message,
        history=history,
        context_complaint_ids=context_complaint_ids,
    )
    if intent is None:
        return None

    if role_context == "guest" or not current_user:
        return {
            "kind": "denied",
            "title": "Sign In Required",
            "empty_message": "Please log in to view complaint records, statuses, or portal statistics.",
            "stats": None,
            "complaints": [],
            "total_matching": 0,
        }

    try:
        db = get_database()
    except Exception:
        return {
            "kind": "empty",
            "title": "Data Temporarily Unavailable",
            "empty_message": "Live portal records are temporarily unavailable. Please try again shortly.",
            "stats": None,
            "complaints": [],
            "total_matching": 0,
        }

    if role_context == "citizen":
        return await _retrieve_citizen_data(db, current_user, intent)
    if role_context == "authority":
        return await _retrieve_authority_data(db, current_user, intent)
    if role_context == "ngo":
        return await _retrieve_ngo_data(db, current_user, intent)

    return None
