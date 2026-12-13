"""Channel normalization and Flex Message schemas."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


ChannelType = Literal["tiktok_comment", "tiktok_dm", "line_oa"]


class TikTokCommentIn(BaseModel):
    session_id: Optional[str] = None
    video_id: str = "VID-SG-SERUM-01"
    handle: str = "@nook_bkk"
    comment_text: str


class TikTokDmIn(BaseModel):
    session_id: Optional[str] = None
    handle: str = "@nook_bkk"
    message_text: str


class LineMessageIn(BaseModel):
    session_id: Optional[str] = None
    line_user_id: str = "U_line_nook_001"
    message_text: str
    order_id: Optional[str] = None
    attachment_type: Optional[Literal["slip", "damage_photo"]] = None
    attachment_ref: Optional[str] = None


class HandoffExecuteIn(BaseModel):
    handoff_token: str
    line_user_id: str = "U_line_nook_001"


class FlexMessagePayload(BaseModel):
    card_type: Literal[
        "product_value",
        "bundle_quote",
        "promptpay_qr",
        "payment_receipt",
        "tracking_status",
        "delay_apology",
        "return_resolution",
    ]
    alt_text: str
    title: str
    subtitle: Optional[str] = None
    badges: List[str] = Field(default_factory=list)
    rows: List[Dict[str, str]] = Field(default_factory=list)
    highlight_text: Optional[str] = None
    cta_label: Optional[str] = None
    cta_action: Optional[str] = None
    raw_flex_json: Dict[str, Any] = Field(default_factory=dict)


class NormalizedEvent(BaseModel):
    event_id: str
    session_id: str
    customer_id: str
    channel: ChannelType
    sender_handle: str
    raw_text: str
    order_id: Optional[str] = None
    handoff_token: Optional[str] = None
