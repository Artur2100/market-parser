from app.intelligence.scan import run_category_scan


def test_category_scan_defaults_to_one_request_dry_run():
    result = run_category_scan(marketplace="wildberries", execute=False, limit=50)
    assert result["status"] == "dry_run"
    assert result["requests_planned"] == 1
    assert result["category_ref"] == "1508"
    assert result["live_request"] is False


def test_category_scan_rejects_bad_marketplace_and_limit():
    import pytest
    with pytest.raises(ValueError):
        run_category_scan(marketplace="unknown", execute=False)
    with pytest.raises(ValueError):
        run_category_scan(marketplace="ozon", execute=False, limit=0)
