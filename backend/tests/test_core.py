from app.services.tiktok_link_service import extract_product_id, extract_tiktok_url
from app.services.coin_service import calculate_coins


def test_extract_tiktok_url():
    text = "ซื้ออันนี้ https://vt.tiktok.com/ZS12345/ ถูกมาก"
    assert extract_tiktok_url(text) == "https://vt.tiktok.com/ZS12345/"


def test_extract_product_id_from_query():
    url = "https://www.tiktok.com/view/product/1234567890?product_id=987654321"
    assert extract_product_id(url) == "987654321"


def test_calculate_coins():
    # 100 commission * 10% * 1.0 = 10 coins
    assert calculate_coins(100) == 10
