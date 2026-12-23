import hashlib
import hmac
import json
import logging
import time
import uuid
from datetime import datetime, timezone

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


async def trigger_showcase_worker(
    *,
    job_id: int,
    product_id: str | None,
    original_url: str,
    normalized_url: str | None,
) -> bool:
    """Send a signed OpenBot webhook request to wake the Showcase-Linker worker immediately.

    OpenBot webhook request format (native):
      POST application/json: {"type": ..., "occurredAt": ..., "data": ...}
      x-openbot-timestamp: Unix seconds (within 300s of host clock)
      x-openbot-delivery-id: unique id per event
      x-openbot-signature: sha256=<hex HMAC-SHA256 of '<timestamp>.<delivery_id>.<exact body bytes>'>
    Best-effort: failures are logged and never block the LINE reply.
    """
    url = settings.openbot_trigger_url
    secret = settings.openbot_trigger_secret
    if not url or not secret:
        logger.warning("OpenBot webhook trigger is not configured; worker will wait for manual/polled pickup")
        return False

    body = json.dumps(
        {
            "type": settings.openbot_trigger_event_type,
            "occurredAt": datetime.now(timezone.utc).isoformat(),
            "data": {
                "job_id": job_id,
                "product_id": product_id,
                "original_url": original_url,
                "normalized_url": normalized_url,
            },
        },
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    timestamp = str(int(time.time()))
    delivery_id = uuid.uuid4().hex
    digest = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.{delivery_id}.".encode("utf-8") + body,
        hashlib.sha256,
    ).hexdigest()

    headers = {
        "Content-Type": "application/json",
        "x-openbot-timestamp": timestamp,
        "x-openbot-delivery-id": delivery_id,
        "x-openbot-signature": f"sha256={digest}",
    }

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.post(url, content=body, headers=headers)
        if resp.is_error:
            logger.error("OpenBot webhook trigger failed: HTTP %s", resp.status_code)
            return False
        logger.info("OpenBot webhook trigger accepted: HTTP %s", resp.status_code)
        return True
    except Exception:
        logger.exception("OpenBot webhook trigger error")
        return False
