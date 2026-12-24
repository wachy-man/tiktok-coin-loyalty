import re
from urllib.parse import parse_qs, urlparse

import httpx

TIKTOK_HOST_MARKERS = ("tiktok.com", "vt.tiktok.com")


def extract_tiktok_url(text: str) -> str | None:
    """Return the first TikTok-like URL found in text."""
    if not text:
        return None
    match = re.search(r"(https?://[^\s]+)", text)
    if not match:
        return None
    url = match.group(1).rstrip(").,>\"'")
    if any(marker in url.lower() for marker in TIKTOK_HOST_MARKERS):
        return url
    return None


def is_tiktok_url(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return False
    return host == "vt.tiktok.com" or host.endswith("tiktok.com")


async def unshorten_url(url: str, timeout: float = 10.0) -> str:
    """Follow redirects to get the final URL. Returns original on failure."""
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
            resp = await client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            return str(resp.url)
    except Exception:
        return url


def extract_product_id(url: str) -> str | None:
    """Best-effort extraction of product/item id from a TikTok URL."""
    if not url:
        return None
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)

    # Common patterns: ?product_id=... or ?item_id=...
    for key in ("product_id", "item_id"):
        if key in qs and qs[key]:
            return qs[key][0]

    # Path patterns like /product/1234567890 or /view/product/1234567890
    m = re.search(r"/product/(\d+)", parsed.path)
    if m:
        return m.group(1)

    # video/item pattern /video/1234567890 (fallback identifier)
    m = re.search(r"/video/(\d+)", parsed.path)
    if m:
        return m.group(1)

    return None


def extract_strict_product_id(url: str) -> str | None:
    """Product id only from real product patterns (not video ids)."""
    if not url:
        return None
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if qs.get("product_id"):
        return qs["product_id"][0]
    m = re.search(r"/(?:view/)?product/(\d+)", parsed.path) or re.search(r"/pdp/(?:[^/]+/)?(\d{8,})", parsed.path)
    return m.group(1) if m else None


def extract_any_url(text: str) -> str | None:
    m = re.search(r"(https?://[^\s]+)", text or "")
    return m.group(1).rstrip(").,>\"'") if m else None


async def normalize_tiktok_link(url: str) -> dict:
    final_url = await unshorten_url(url)
    product_id = extract_product_id(final_url) or extract_product_id(url)
    strict_id = extract_strict_product_id(final_url) or extract_strict_product_id(url)
    return {
        "is_product": bool(strict_id),
        "original_url": url,
        "normalized_url": final_url,
        "product_id": product_id,
    }


def build_affiliate_link(*, normalized_url: str, original_url: str, product_id: str | None, template: str = "") -> str:
    """Build the link to send back to the user.

    If an affiliate_link_template is configured, use it (supports {product_id}, {normalized_url}, {original_url}).
    Otherwise fall back to a clean product URL when we have a product_id, or the normalized URL.
    """
    if template:
        try:
            return template.format(
                product_id=product_id or "",
                normalized_url=normalized_url,
                original_url=original_url,
            )
        except Exception:
            pass

    if product_id:
        # Default: direct TikTok product view link (works as a share/buy link)
        return f"https://www.tiktok.com/view/product/{product_id}"

    # Fallback: return the normalized/original link
    return normalized_url or original_url
