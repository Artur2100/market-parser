from app.intelligence.economics import UnitCost, calculate_unit_economics, missing_cost_fields
from app.intelligence.market import discover_product_opportunities, summarize_competitors


def test_unit_economics_calculates_only_explicit_costs():
    result = calculate_unit_economics(1000, UnitCost(
        unit_cost_rub=200, commission_percent=30, tax_percent=6,
        logistics_rub=70, packaging_rub=20, other_costs_rub=10,
        advertising_rub=50,
    ))
    assert result["commission_rub"] == 300
    assert result["tax_rub"] == 60
    assert result["known_costs_rub"] == 350
    assert result["contribution_rub"] == 290
    assert result["contribution_margin_percent"] == 29


def test_unit_economics_rejects_invalid_values():
    import pytest
    with pytest.raises(ValueError):
        calculate_unit_economics(0, UnitCost(1, 10, 6))
    with pytest.raises(ValueError):
        calculate_unit_economics(100, UnitCost(-1, 10, 6))


def test_missing_cost_fields_are_explicit():
    assert missing_cost_fields({"unit_cost_rub": 100}) == ["commission_percent", "tax_percent"]


def test_competitor_summary_excludes_own_seller_from_competitor_list():
    result = summarize_competitors([
        {"id": 1, "seller": {"name": "Алтайский уезд"}, "sales": 10, "revenue": 5000, "final_price": 500},
        {"id": 2, "seller": {"name": "Конкурент А"}, "sales": 20, "revenue": 12000, "final_price": 600},
        {"id": 3, "seller": {"name": "Конкурент А"}, "sales": 5, "revenue": 3000, "final_price": 600},
        {"id": 4, "seller": {"name": "Конкурент Б"}, "sales": 5, "revenue": 2000, "final_price": 400},
    ], own_seller_names={"Алтайский уезд"})
    assert result["products_analyzed"] == 4
    assert result["own_sales"] == 10
    assert result["competitor_count"] == 2
    assert result["competitors"][0]["seller"] == "Конкурент А"
    assert result["competitors"][0]["items"] == 2


def test_product_hunter_excludes_tracked_and_own_products_and_marks_margin_unknown():
    rows = [
        {"id": 10, "name": "Tracked", "seller": "Other", "sales": 100, "revenue": 50000, "final_price": 500},
        {"id": 11, "name": "New product", "seller": "Other", "sales": 50, "revenue": 40000, "sales_prev": 25, "final_price": 800},
        {"id": 12, "name": "Own new", "seller": "Алтайский уезд", "sales": 80, "revenue": 60000, "final_price": 750},
    ]
    result = discover_product_opportunities(
        rows, tracked_skus={"10"}, own_seller_names={"Алтайский уезд"}
    )
    assert [item["sku"] for item in result] == ["11"]
    assert result[0]["growth_percent"] == 100
    assert result[0]["margin_status"] == "not_calculated"
    assert result[0]["opportunity_score"] > 0


def test_product_hunter_calculates_margin_only_when_costs_complete():
    result = discover_product_opportunities(
        [{"id": 21, "name": "Opportunity", "url": "https://example.test/21", "sales": 10, "revenue": 5000, "final_price": 500}],
        tracked_skus=set(),
        cost_by_sku={"21": {
            "unit_cost_rub": 100, "commission_percent": 20, "tax_percent": 6,
            "logistics_rub": 50,
        }},
    )
    assert result[0]["url"] == "https://example.test/21"
    assert result[0]["margin_status"] == "calculated_from_supplied_costs"
    assert result[0]["unit_economics"]["contribution_rub"] == 220



def test_seller_identity_normalization_matches_brand_variants():
    result = summarize_competitors([
        {"seller": "ИП Юдина Н.А.", "sales": 10, "revenue": 5000},
        {"seller": "Конкурент", "sales": 20, "revenue": 10000},
    ], own_seller_names={"ИП Юдина Н А"})
    assert result["own_products_in_sample"] == 1
    assert result["own_sales"] == 10
    assert result["competitor_count"] == 1


def test_product_hunter_excludes_chamomile_and_milk_thistle():
    rows = [
        {"id": 31, "name": "Ромашка цветки сушеные", "sales": 100, "revenue": 10000},
        {"id": 32, "name": "Расторопша семена", "sales": 90, "revenue": 9000},
        {"id": 33, "name": "Кора осины молотая", "sales": 80, "revenue": 8000},
    ]
    result = discover_product_opportunities(
        rows, tracked_skus=set(),
        excluded_keywords={"ромашка", "расторопка", "расторопша"},
        relevant_keywords={"трав", "корень", "кора", "чага"},
    )
    assert [item["sku"] for item in result] == ["33"]



def test_product_hunter_ignores_irrelevant_category_items():
    rows = [
        {"id": 41, "name": "Чайный напиток в стиках", "sales": 500, "revenue": 50000},
        {"id": 42, "name": "Чага березовая дробленая", "sales": 50, "revenue": 10000},
    ]
    result = discover_product_opportunities(
        rows, tracked_skus=set(), relevant_keywords={"чага", "кора", "трав"},
    )
    assert [item["sku"] for item in result] == ["42"]


def test_product_hunter_calculates_growth_from_real_sales_graph():
    result = discover_product_opportunities(
        [{
            "id": 51, "name": "Чага березовая", "sales": 210, "revenue": 10000,
            "sales_graph": [10] * 7 + [20] * 7 + [30] * 7 + [40] * 7,
        }],
        tracked_skus=set(), relevant_keywords={"чага"},
    )
    assert result[0]["growth_percent"] == 33.33
    assert result[0]["growth_basis"] == "last_7_days_vs_previous_7_days"
