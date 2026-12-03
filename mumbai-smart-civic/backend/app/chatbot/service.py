from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from fastapi import HTTPException, status

from app.chatbot.data_service import retrieve_role_data
from app.core.config import settings

LOGGER = logging.getLogger(__name__)

MAX_HISTORY_MESSAGES = 10
MAX_NAVIGATION_LINKS = 3

ROUTE_CATALOG: dict[str, dict[str, Any]] = {
    "/": {
        "label": "Open Login",
        "roles": {"guest"},
        "description": "Sign in as a Citizen, Authority/Admin, or NGO user.",
    },
    "/register": {
        "label": "Open Registration",
        "roles": {"guest"},
        "description": "Create a new Citizen or Authority account.",
    },
    "/citizen/dashboard": {
        "label": "Open Citizen Dashboard",
        "roles": {"citizen"},
        "description": "Report an issue via Quick Complaint, view the community feed, upvote issues, search by area/ward, or use the 24x7 Civic Hotline.",
    },
    "/citizen/my-complaints": {
        "label": "Open My Complaints",
        "roles": {"citizen"},
        "description": "Track your submitted complaints, check their status, or submit a new complaint.",
    },
    "/citizen/progress-dashboard": {
        "label": "Open Progress Dashboard",
        "roles": {"citizen"},
        "description": "View resolution progress, area summaries, badges, and recent civic reports.",
    },
    "/citizen/heatmap": {
        "label": "Open Issue Heatmap",
        "roles": {"citizen"},
        "description": "Explore the interactive complaint density map across Mumbai and click an area to find nearby issues.",
    },
    "/citizen/blockchain-ledger": {
        "label": "Open Chain Ledger",
        "roles": {"citizen"},
        "description": "Inspect and verify complaint records on the tamper-evident transparency ledger.",
    },
    "/citizen/notifications": {
        "label": "Open Notifications",
        "roles": {"citizen"},
        "description": "Check portal announcements and notifications.",
    },
    "/citizen/emergency-assistant": {
        "label": "Open Emergency Help",
        "roles": {"citizen"},
        "description": "Get visual emergency guidance steps and a printable safety guide PDF.",
    },
    "/admin/dashboard": {
        "label": "Open Authority Dashboard",
        "roles": {"authority"},
        "description": "Review complaints ranked by impact score, Top Recommended Actions, filter by source, and perform quick status updates.",
    },
    "/admin/all-complaints": {
        "label": "Open All Complaints",
        "roles": {"authority"},
        "description": "Filter all complaints by Open, In Progress, or Resolved, inspect details, and moderate users.",
    },
    "/admin/resolve": {
        "label": "Open Resolve Complaints",
        "roles": {"authority"},
        "description": "Update complaint status to In Progress or Resolved (Resolved requires uploading a fixed-work proof image).",
    },
    "/admin/analytics": {
        "label": "Open Admin Analytics",
        "roles": {"authority"},
        "description": "View the spatial analytics heatmap, average/peak complaint intensity, and recurring hotspot areas.",
    },
    "/admin/ngo-requests": {
        "label": "Open NGO Requests",
        "roles": {"authority"},
        "description": "Approve or reject NGO requests to assist with civic complaints.",
    },
    "/admin/blockchain-ledger": {
        "label": "Open Blockchain Ledger",
        "roles": {"authority"},
        "description": "Anchor complaints and verify the transparency audit chain.",
    },
    "/admin/traffic-prediction": {
        "label": "Open Traffic AI",
        "roles": {"authority"},
        "description": "View 48-hour traffic congestion predictions.",
    },
    "/admin/blocked": {
        "label": "Open Blocked Users",
        "roles": {"authority"},
        "description": "View and unblock restricted user accounts.",
    },
    "/ngo/dashboard": {
        "label": "Open NGO Dashboard",
        "roles": {"ngo"},
        "description": "Overview of your NGO assistance requests, pending approvals, and assigned issues.",
    },
    "/ngo/available-issues": {
        "label": "Open Available Issues",
        "roles": {"ngo"},
        "description": "Browse open civic complaints and submit an assistance request to municipal authorities.",
    },
    "/ngo/my-requests": {
        "label": "Open My Requests",
        "roles": {"ngo"},
        "description": "Track pending, approved, and rejected NGO assistance requests.",
    },
    "/ngo/assigned-issues": {
        "label": "Open Assigned Issues",
        "roles": {"ngo"},
        "description": "Update progress status, post timeline notes, and upload field photos for assigned issues.",
    },
}


def resolve_role_context(current_user: dict[str, Any] | None) -> str:
    if not current_user:
        return "guest"
    role = str(current_user.get("role") or "").strip().lower()
    if role in {"authority", "admin"}:
        return "authority"
    if role == "ngo":
        return "ngo"
    if role == "citizen":
        return "citizen"
    return "guest"


def get_allowed_routes_for_role(role_context: str) -> dict[str, dict[str, Any]]:
    return {
        path: meta
        for path, meta in ROUTE_CATALOG.items()
        if role_context in meta["roles"]
    }


def _build_system_prompt(role_context: str, current_path: str | None) -> str:
    allowed_routes = get_allowed_routes_for_role(role_context)
    routes_block = "\n".join(
        f"- {path} ({meta['label']}): {meta['description']}"
        for path, meta in allowed_routes.items()
    )

    role_focus = {
        "citizen": (
            "The user is logged in as a CITIZEN. Prioritize citizen complaint reporting, tracking, "
            "heatmaps, upvotes, notifications, chain ledger, and emergency help."
        ),
        "authority": (
            "The user is logged in as an AUTHORITY/ADMIN. Prioritize complaint management, "
            "impact-based prioritization, status updates with proof images, spatial analytics, NGO request approvals, and user moderation."
        ),
        "ngo": (
            "The user is logged in as an NGO partner. Prioritize finding available open issues, "
            "requesting to assist, tracking request approvals, and updating assigned issue progress."
        ),
        "guest": (
            "The user is currently NOT logged in (GUEST). Provide helpful general portal guidance, "
            "ask which role they need help with (Citizen, Authority/Admin, or NGO) if unclear, "
            "and direct them to Login (/) or Registration (/register) when they ask to access portal tools."
        ),
    }[role_context]

    return f"""You are "Mumbai Civic Assistant" ("Your Civic Assistance Guide") for Mumbai Smart Civic Portal.

USER CONTEXT:
- Role: {role_context}
- Page: {current_path or "unknown"}
- Focus: {role_focus}

PORTAL FACTS (only describe real features):
- Citizen: Submit complaints on Citizen Dashboard ("Quick Complaint" -> "Report Issue") or My Complaints ("New Complaint"). Required fields: Title, Category (Garbage, Road/Pothole, Water Supply, Electricity, Sewage), Description, Ward, Nearest Landmark, and mandatory Image Evidence (file upload or camera; AI verifies garbage/pothole images). Coordinates (Lat/Lng) are optional. 24x7 Civic Hotline: +16018043496. Statuses: Open/Pending (logged, awaiting action), In Progress (actively being addressed), Resolved (completed with proof image). Other pages: Community Feed (upvotes), Progress Dashboard, Heatmap (click map to view nearby issues), Chain Ledger, Notifications, Emergency Help (visual safety steps & PDF).
- Authority/Admin: Authority Dashboard ranks complaints by Impact Score & Priority Score with Top Recommended Actions, source filters (All/Web/Call/WhatsApp), and quick status updates. All Complaints filters by All/Open/In Progress/Resolved and allows blocking abusive users. Resolve Complaints updates status to In Progress or Resolved (Resolved requires a fixed-work proof image). Spatial Analytics shows the ward complaint heatmap & intensity. Also: NGO Requests (approve/reject), Blockchain Ledger, Traffic AI (48h congestion forecast), Blocked Users.
- NGO: NGO Dashboard tracks requests & assigned work. Available Issues lets NGOs browse open issues and request to assist. My Requests tracks pending/approved/rejected requests. Assigned Issues lets NGOs update progress (Pending/In Progress/Resolved) with notes & photos synced globally.

ALLOWED ROUTES FOR THIS USER ({role_context}):
{routes_block}

RULES:
1. Guide only: NEVER claim you submitted, filled, updated, or resolved a complaint, or detected GPS location.
2. NEVER invent routes, features, live stats, or complaint records.
3. ONLY suggest paths from ALLOWED ROUTES above. Never expose Admin or NGO routes to Citizens or Guests.
4. Stay on Mumbai Smart Civic Portal and general civic topics (sanitation, waste, roads, water, sewage, streetlights). Politely decline unrelated topics.
5. Be friendly, concise, jargon-free, and use numbered steps for instructions. Never reveal API keys or internal details.

Respond ONLY with JSON:
{{"reply": "<response text>", "suggested_routes": ["<0 to 3 exact paths from ALLOWED ROUTES>"]}}"""


def _sanitize_navigation_links(
    raw_routes: Any,
    role_context: str,
) -> list[dict[str, str]]:
    if not isinstance(raw_routes, list):
        return []
    allowed_routes = get_allowed_routes_for_role(role_context)
    links: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw_routes:
        if not isinstance(item, str):
            continue
        path = item.strip()
        if path in seen or path not in allowed_routes:
            continue
        seen.add(path)
        links.append({"path": path, "label": allowed_routes[path]["label"]})
        if len(links) >= MAX_NAVIGATION_LINKS:
            break
    return links


def _parse_assistant_payload(raw_content: str, role_context: str) -> tuple[str, list[dict[str, str]]]:
    text = (raw_content or "").strip()
    if not text:
        raise ValueError("Empty response from assistant")

    # Strip optional markdown code fences if present
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1]).strip()

    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict) and isinstance(parsed.get("reply"), str) and parsed["reply"].strip():
            links = _sanitize_navigation_links(parsed.get("suggested_routes"), role_context)
            return parsed["reply"].strip(), links
    except json.JSONDecodeError:
        pass

    # Fallback if the model returned plain text instead of JSON
    return text, []


async def generate_chatbot_reply(
    *,
    message: str,
    history: list[dict[str, str]],
    current_user: dict[str, Any] | None,
    current_path: str | None,
    context_complaint_ids: list[str] | None = None,
) -> dict[str, Any]:
    if not settings.groq_api_key or not settings.groq_api_key.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Mumbai Civic Assistant is currently unavailable. Please try again later.",
        )

    role_context = resolve_role_context(current_user)
    retrieved_data = await retrieve_role_data(
        role_context=role_context,
        current_user=current_user,
        message=message,
        history=history,
        context_complaint_ids=context_complaint_ids,
    )

    system_prompt = _build_system_prompt(role_context, current_path)
    if retrieved_data is not None:
        compact_data = json.dumps(retrieved_data, ensure_ascii=False)
        system_prompt += (
            "\n\nVERIFIED PORTAL DATA (retrieved securely by backend for this user's role — "
            "base any numbers, statuses, or complaint facts ONLY on this JSON; do NOT invent records; "
            "keep your text concise since structured cards are shown below your reply):\n"
            f"{compact_data}"
        )

    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for item in history[-MAX_HISTORY_MESSAGES:]:
        role = item.get("role")
        content = (item.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            messages.append({"role": role, "content": content[:1500]})
    messages.append({"role": "user", "content": message})

    endpoint = f"{settings.groq_api_base.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.groq_api_key.strip()}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": settings.groq_model,
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": 550,
        "response_format": {"type": "json_object"},
    }

    try:
        async with httpx.AsyncClient(timeout=settings.groq_timeout_seconds) as client:
            response = await client.post(endpoint, headers=headers, json=payload)
            if response.status_code == 400 and (
                "response_format" in response.text or "json_validate_failed" in response.text
            ):
                payload.pop("response_format", None)
                response = await client.post(endpoint, headers=headers, json=payload)

            if response.status_code == 429:
                retry_after_raw = response.headers.get("retry-after")
                try:
                    retry_after = float(retry_after_raw) if retry_after_raw else 0.0
                except ValueError:
                    retry_after = 0.0
                if 0 < retry_after <= 4.0:
                    import asyncio
                    await asyncio.sleep(retry_after)
                    response = await client.post(endpoint, headers=headers, json=payload)

            if response.status_code == 429:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="The assistant is receiving too many requests right now. Please wait a moment and try again.",
                )

            response.raise_for_status()
            data = response.json()
    except HTTPException:
        raise
    except httpx.TimeoutException as exc:
        LOGGER.warning("Groq API request timed out: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="The assistant took too long to respond. Please try again.",
        ) from exc
    except httpx.HTTPStatusError as exc:
        LOGGER.warning("Groq API returned HTTP %s", exc.response.status_code if exc.response else "unknown")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to get a response from the assistant right now. Please try again shortly.",
        ) from exc
    except httpx.HTTPError as exc:
        LOGGER.warning("Groq API connection error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach the assistant service right now. Please try again shortly.",
        ) from exc

    choices = data.get("choices") if isinstance(data, dict) else None
    if not isinstance(choices, list) or not choices:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Received an invalid response from the assistant. Please try again.",
        )

    raw_content = choices[0].get("message", {}).get("content", "")
    try:
        reply, navigation_links = _parse_assistant_payload(raw_content, role_context)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Received an empty response from the assistant. Please try again.",
        ) from exc

    return {
        "reply": reply,
        "role_context": role_context,
        "navigation_links": navigation_links,
        "data": retrieved_data,
    }
