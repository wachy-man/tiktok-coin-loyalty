import base64
import hashlib
import hmac
import logging
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

LINE_REPLY_URL = "https://api.line.me/v2/bot/message/reply"
LINE_PUSH_URL = "https://api.line.me/v2/bot/message/push"


def verify_line_signature(body: bytes, signature: str | None) -> bool:
    if not settings.line_channel_secret or not signature:
        return False
    digest = hmac.new(settings.line_channel_secret.encode("utf-8"), body, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode("utf-8")
    return hmac.compare_digest(expected, signature)


def _auth_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.line_channel_access_token}",
        "Content-Type": "application/json",
    }


async def reply_text(reply_token: str, text: str) -> None:
    if not settings.line_channel_access_token:
        logger.warning("LINE_CHANNEL_ACCESS_TOKEN not set; skip reply")
        return
    payload = {"replyToken": reply_token, "messages": [{"type": "text", "text": text[:5000]}]}
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(LINE_REPLY_URL, headers=_auth_headers(), json=payload)
        if resp.is_error:
            logger.error("LINE reply failed: %s %s", resp.status_code, resp.text)


async def reply_messages(reply_token: str, messages: list[dict[str, Any]]) -> None:
    if not settings.line_channel_access_token:
        logger.warning("LINE_CHANNEL_ACCESS_TOKEN not set; skip reply")
        return
    payload = {"replyToken": reply_token, "messages": messages[:5]}
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(LINE_REPLY_URL, headers=_auth_headers(), json=payload)
        if resp.is_error:
            logger.error("LINE reply failed: %s %s", resp.status_code, resp.text)


async def push_text(to_line_user_id: str, text: str) -> None:
    """Use sparingly (important notifications only) to control quota."""
    if not settings.line_channel_access_token:
        logger.warning("LINE_CHANNEL_ACCESS_TOKEN not set; skip push")
        return
    payload = {"to": to_line_user_id, "messages": [{"type": "text", "text": text[:5000]}]}
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(LINE_PUSH_URL, headers=_auth_headers(), json=payload)
        if resp.is_error:
            logger.error("LINE push failed: %s %s", resp.status_code, resp.text)


async def push_messages(to_line_user_id: str, messages: list[dict[str, Any]]) -> None:
    """Push Flex/rich messages for important events (e.g. completed affiliate link)."""
    if not settings.line_channel_access_token:
        logger.warning("LINE_CHANNEL_ACCESS_TOKEN not set; skip push")
        return
    payload = {"to": to_line_user_id, "messages": messages[:5]}
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(LINE_PUSH_URL, headers=_auth_headers(), json=payload)
        if resp.is_error:
            logger.error("LINE push failed: %s %s", resp.status_code, resp.text)
