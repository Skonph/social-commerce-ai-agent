"""TikTok/IG Comment-to-DM Adapter & 1-Tap LINE OA Handoff."""

from __future__ import annotations

from typing import Dict

TRIGGER_KEYWORDS = ("price", "link", "สนใจ", "ราคา", "พิกัด", "cf", "สั่ง", "คุ้ม")


def is_comment_to_dm_trigger(comment_text: str) -> bool:
    lower = comment_text.lower()
    return any(kw in lower for kw in TRIGGER_KEYWORDS)


def build_comment_auto_dm_reply(handle: str, sku_name: str, thb_per_use: str, price_thb: str, handoff_token: str) -> Dict[str, str]:
    dm_text = (
        f"สวัสดีค่า {handle} ขอบคุณที่สนใจ {sku_name} นะคะ\n"
        f"• ราคา {price_thb} บาท (เฉลี่ยเพียง {thb_per_use} บาท/ครั้ง ส่งฟรี EMS/Flash)\n"
        f"• สั่งซื้อ / ส่งสลิป / ถามข้อมูลผิวแพ้ง่าย กดลิงก์ต่อที่ LINE OA ได้เลย (ประวัติคุยตามไปอัตโนมัติ): "
        f"https://line.me/R/oaMessage/@siamglow/?handoff={handoff_token}"
    )
    return {
        "public_comment_reply": f"ทักแชทส่งรายละเอียดโปร {price_thb} บาท ({thb_per_use} บ./ครั้ง) ให้แล้วนะคะ เช็ค DM ได้เลยค่า",
        "dm_text": dm_text,
        "handoff_token": handoff_token,
    }
