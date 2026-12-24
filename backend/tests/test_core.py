from fastapi.testclient import TestClient

from app.main import app
from app.services.coin_service import calculate_coins
from app.services.tiktok_link_service import extract_product_id, extract_tiktok_url


def test_extract_tiktok_url():
    text = "ซื้ออันนี้ https://vt.tiktok.com/ZS12345/ ถูกมาก"
    assert extract_tiktok_url(text) == "https://vt.tiktok.com/ZS12345/"


def test_extract_product_id_from_query():
    url = "https://www.tiktok.com/view/product/1234567890?product_id=987654321"
    assert extract_product_id(url) == "987654321"


def test_calculate_coins():
    # 100 commission * 10% * 1.0 = 10 coins
    assert calculate_coins(100) == 10


def test_liff_page_and_config():
    with TestClient(app) as client:
        r_cfg = client.get("/api/liff/config")
        assert r_cfg.status_code == 200
        assert "liff_url" in r_cfg.json()

        r_html = client.get("/liff")
        assert r_html.status_code == 200
        assert "TikTok Coin Loyalty" in r_html.text

        r_me = client.get("/api/liff/me", headers={"X-Line-User-Id": "test-liff-user"})
        assert r_me.status_code == 200
        data = r_me.json()
        assert data["balance"]["available_coins"] == 0
        assert data["balance"]["pending_coins"] == 0


def test_strict_product_id():
    from app.services.tiktok_link_service import extract_strict_product_id as f
    assert f('https://www.tiktok.com/view/product/1729957803977837407?x=1') == '1729957803977837407'
    assert f('https://www.tiktok.com/@user/video/7300000000000000000') is None
    assert f('https://www.tiktok.com/@wachy_ai') is None
    assert f('https://shop.tiktok.com/view/product/123?product_id=999') == '999'

