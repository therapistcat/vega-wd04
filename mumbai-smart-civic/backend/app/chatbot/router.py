from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator

from app.chatbot.service import generate_chatbot_reply
from app.core.security import get_optional_current_user

router = APIRouter(prefix="/chatbot", tags=["chatbot"])


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1500)


class ChatbotMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[ChatHistoryItem] = Field(default_factory=list, max_length=20)
    current_path: str | None = Field(default=None, max_length=200)
    context_complaint_ids: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("message")
    @classmethod
    def validate_non_empty_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty")
        return cleaned


class NavigationLink(BaseModel):
    path: str
    label: str


class ComplaintCard(BaseModel):
    id: str
    description: str
    category: str
    status: str
    progress_status: str | None = None
    ward: str | None = None
    landmark: str | None = None
    department: str | None = None
    upvotes_count: int = 0
    impact_priority: str | None = None
    impact_score: float | None = None
    assigned_ngo_name: str | None = None
    resolution_note: str | None = None
    created_at: str | None = None
    resolved_at: str | None = None
    detail_view: bool = False


class BreakdownItem(BaseModel):
    name: str
    count: int


class StatsSummary(BaseModel):
    scope_label: str
    total: int = 0
    open_count: int = 0
    in_progress_count: int = 0
    resolved_count: int = 0
    by_category: list[BreakdownItem] = Field(default_factory=list)
    top_wards: list[BreakdownItem] = Field(default_factory=list)
    recurring_count: int | None = None


class ChatbotDataPayload(BaseModel):
    kind: Literal["complaints", "complaint_detail", "stats", "empty", "denied"]
    title: str
    empty_message: str | None = None
    stats: StatsSummary | None = None
    complaints: list[ComplaintCard] = Field(default_factory=list)
    total_matching: int = 0


class ChatbotMessageResponse(BaseModel):
    reply: str
    role_context: Literal["citizen", "authority", "ngo", "guest"]
    navigation_links: list[NavigationLink] = Field(default_factory=list)
    data: ChatbotDataPayload | None = None


@router.post("/message", response_model=ChatbotMessageResponse)
async def post_chatbot_message(
    payload: ChatbotMessageRequest,
    current_user: dict[str, Any] | None = Depends(get_optional_current_user),
) -> ChatbotMessageResponse:
    if not payload.message:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a message before sending.",
        )

    result = await generate_chatbot_reply(
        message=payload.message,
        history=[item.model_dump() for item in payload.history],
        current_user=current_user,
        current_path=payload.current_path,
        context_complaint_ids=payload.context_complaint_ids,
    )
    return ChatbotMessageResponse.model_validate(result)
