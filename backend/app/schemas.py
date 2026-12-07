from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from typing import Annotated


Priority = Literal["Critical", "High", "Medium", "Low"]
TicketStatus = Literal[
    "New",
    "AI Triaged",
    "Human Review",
    "Assigned",
    "In Progress",
    "Pending Customer",
    "Resolved",
    "Closed",
    "Reopened",
    "Escalated",
]
Channel = Literal["Email", "Web", "Chat", "API"]
ReviewAction = Literal["approve", "override"]


class DepartmentCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]


class SLATargetUpdate(BaseModel):
    response_target_hours: int = Field(ge=1, le=720)


class TicketResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    subject: str
    description: str
    customer_name: str
    customer_email: str
    channel: Channel
    category: str
    priority: Priority
    sentiment: Literal["Positive", "Neutral", "Negative"]
    department: str
    status: TicketStatus
    confidence: float = Field(ge=0, le=1)
    review_required: bool
    ai_source: str
    assigned_agent: str | None = None
    assigned_agent_id: int | None = None
    recommended_department: str | None = None
    recommended_priority: Priority | None = None
    priority_confirmation_required: bool = False
    priority_review_due_at: datetime | None = None
    allowed_statuses: list[TicketStatus] = Field(default_factory=list)
    created_at: datetime
    first_response_at: datetime | None = None
    resolved_at: datetime | None = None
    sla_due_at: datetime
    sla_target_hours: int
    sla_breached: bool
    last_activity: str


class TicketCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(min_length=5, max_length=160)
    description: str = Field(min_length=10, max_length=5000)
    customer_name: str = Field(min_length=2, max_length=120)
    customer_email: EmailStr
    channel: Channel = "Web"


class TicketReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: ReviewAction
    priority: Priority | None = None
    department: str | None = Field(default=None, min_length=2, max_length=80)
    note: str | None = Field(default=None, max_length=500)


class TicketStatusUpdate(BaseModel):
    status: TicketStatus
    reason: str | None = Field(default=None, max_length=500)


class TicketAssignmentRequest(BaseModel):
    agent_id: int


class AuditLogResponse(BaseModel):
    id: str
    ticket_id: str | None
    action: str
    actor: str
    details: str
    created_at: datetime


CleanComment = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class TicketCommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: CleanComment
    visibility: Literal["public", "internal"] = "public"


class TicketCommentResponse(BaseModel):
    body: str
    visibility: Literal["public", "internal"]
    id: int
    author: str
    created_at: datetime


class FeedbackCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: int = Field(ge=1, le=5)
    comment: CleanComment | None = None


class FeedbackResponse(FeedbackCreate):
    created_at: datetime


class Dashboard(BaseModel):
    total_tickets: int
    open_tickets: int
    resolved_tickets: int
    critical_tickets: int
    average_first_response_minutes: int | None
    average_resolution_hours: float | None
    sla_compliance_rate: float | None
    sla_breach_rate: float | None
    ai_automation_coverage: float
    human_override_rate: float
    verified_label_count: int
    classification_accuracy: float | None
    classification_accuracy_note: str
    volume_by_day: list[dict[str, int | str]]
    department_load: list[dict[str, int | str]]
    sentiment_trend: list[dict[str, int | str]]


class KnowledgeBaseDocumentResponse(BaseModel):
    id: str
    title: str
    category: str
    summary: str
    source: str
    updated_at: datetime


class KnowledgeBaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=2, max_length=200)
    category: str = Field(min_length=2, max_length=80)
    content: str = Field(min_length=20, max_length=15000)


class ResponseDraftResponse(BaseModel):
    id: int
    ticket_id: str
    provider: str
    model_version: str
    body: str
    source_document_ids: list[str]
    approval_status: str
    created_at: datetime
    approved_at: datetime | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    roles: list[str]
    organization_id: int | None = None
    organization_name: str | None = None
    portfolio_workspace: bool = False
    customer_email: EmailStr | None = None


class TokenResponse(BaseModel):
    access_token: str | None
    token_type: Literal["bearer"] = "bearer"
    expires_in_minutes: int
    user: UserResponse
