from app.analytics.normalize import normalize_report


def test_normalizes_real_mpstats_wb_full_shape():
    payload = {
        "id": 1899518734,
        "rating": 5,
        "comments": 34,
        "balance": 89,
        "price": {"price": 1000, "final_price": 515},
        "discount": 49,
        "subject": {
            "commission": {"fbo": 30.5, "fbs": 35},
            "purchase": {"purchase": 91.09},
        },
        "period_stats": {
            "sales": 186,
            "revenue": 100992,
            "sales_avg": 6,
            "revenue_avg": 3257.81,
        },
    }

    result = normalize_report(payload)

    assert result["record_count"] == 1
    assert result["metrics"] == {
        "sales": 186,
        "revenue": 100992,
        "price": 515,
        "stock": 89,
        "rating": 5,
        "reviews": 34,
        "discount_percent": 49,
        "commission_fbo_percent": 30.5,
        "commission_fbs_percent": 35,
        "purchase_cost": 91.09,
        "sales_avg_per_day": 6,
        "revenue_avg_per_day": 3257.81,
    }
    assert result["raw_payload"] == payload


def test_normalizes_real_mpstats_ozon_full_shape():
    payload = {
        "id": 4648986046,
        "rating": 4.9,
        "comments": 1809,
        "balance": 0,
        "price": {"price": 658, "final_price": 581},
        "period_stats": {"revenue": 135286, "sales": 205, "sales_avg": 7},
    }
    metrics = normalize_report(payload)["metrics"]
    assert metrics["sales"] == 205
    assert metrics["revenue"] == 135286
    assert metrics["price"] == 581
    assert metrics["stock"] == 0
    assert metrics["rating"] == 4.9
    assert metrics["reviews"] == 1809


def test_normalizer_does_not_invent_missing_costs():
    result = normalize_report({"id": 1, "period_stats": {"sales": 10}})
    assert "purchase_cost" not in result["metrics"]


def test_verified_troychatka_wb_full_response_extracts_period_comparisons_and_fees():
    payload = {
        "id": 1899518734,
        "brand": "АЛТАЙСКИЙ УЕЗДЪ",
        "seller": {"id": 250185010, "name": "ИП Юдина Н А"},
        "rating": 5,
        "comments": 34,
        "balance": 89,
        "stock": {"fbo": 42, "fbs": 47},
        "price": {"price": 1000, "final_price": 515, "wallet_price": 504},
        "discount": 49,
        "subject": {
            "commission": {"fbo": 30.5, "fbs": 35},
            "purchase": {"purchase": 91.09, "purchase_after_return": 91.05},
        },
        "period_stats": {
            "sales": 186, "revenue": 100992, "sales_avg": 6,
            "revenue_avg": 3257.81, "sales_prev": 23, "revenue_prev": 14267,
            "sales_avg_with_stock": 7, "revenue_avg_with_stock": 3938,
            "days_in_stock": 18, "lost_profit": 67328, "lost_profit_percent": 40,
        },
        "adv_stats": {"post_count": 0, "has_direct": False, "has_external_seo": False},
    }
    result = normalize_report(payload)
    metrics = result["metrics"]
    assert metrics["sales"] == 186
    assert metrics["sales_prev"] == 23
    assert metrics["revenue_prev"] == 14267
    assert metrics["commission_fbo_percent"] == 30.5
    assert metrics["commission_fbs_percent"] == 35
    assert metrics["purchase_cost"] == 91.09
    assert metrics["stock_fbo"] == 42
    assert metrics["stock_fbs"] == 47
    assert metrics["lost_profit_percent"] == 40
    assert result["records"][0]["seller"]["name"] == "ИП Юдина Н А"


def test_verified_troychatka_ozon_full_response_extracts_period_comparisons():
    payload = {
        "id": 4648986046,
        "seller": {"id": 4947495, "name": "АЛТАЙСКИЙ УЕЗДЪ"},
        "rating": 4.9, "comments": 1809, "balance": 0,
        "price": {"price": 658, "final_price": 581, "ozon_card_price": 523},
        "period_stats": {
            "revenue": 135286, "revenue_avg": 4364.06,
            "sales": 205, "sales_avg": 7, "sales_prev": 997,
            "revenue_prev": 647549, "sales_estimated": 268,
        },
        "adv_stats": {"has_direct": 0, "has_external_seo": 1},
    }
    metrics = normalize_report(payload)["metrics"]
    assert metrics["sales"] == 205
    assert metrics["sales_prev"] == 997
    assert metrics["revenue_prev"] == 647549
    assert metrics["price"] == 581
    assert metrics["stock"] == 0
    assert metrics["ad_external_seo"] == 1
