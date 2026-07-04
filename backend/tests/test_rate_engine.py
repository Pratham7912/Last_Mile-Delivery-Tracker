import pytest
from unittest.mock import AsyncMock, patch
from services.rate_engine import calculate_rate

@pytest.mark.asyncio
async def test_calculate_rate_intra_zone_prepaid():
    """
    Tests intra-zone prepaid order where actual weight is higher than volumetric weight.
    """
    mock_zone = {
        "_id": "64bfbf3dcf9e1d88a10bc111",
        "name": "North Zone",
        "pincodes": ["110001", "110002"]
    }
    mock_rate_card = {
        "_id": "64bfbf3dcf9e1d88a10bc222",
        "order_type": "B2B",
        "zone_relation": "intra",
        "rate": 20.0
    }
    
    with patch("services.rate_engine.zones_collection") as mock_zones_col, \
         patch("services.rate_engine.rate_cards_collection") as mock_rates_col:
         
        mock_zones_col.find_one = AsyncMock(return_value=mock_zone)
        mock_rates_col.find_one = AsyncMock(return_value=mock_rate_card)
        
        # Dimensions: 10 x 10 x 10 cm = 1000 / 5000 = 0.2 kg volumetric weight.
        # Actual weight: 1.5 kg.
        # Billable weight = max(1.5, 0.2) = 1.5 kg.
        # Rate applied = 20.0 * 1.5 = 30.0
        # COD surcharge = 0.0 (Prepaid)
        # Total = 30.0
        result = await calculate_rate(
            pickup_pincode="110001",
            drop_pincode="110002",
            length=10.0,
            width=10.0,
            height=10.0,
            actual_weight=1.5,
            order_type="B2B",
            payment_type="Prepaid"
        )
        
        assert result["pickup_zone"] == "North Zone"
        assert result["drop_zone"] == "North Zone"
        assert result["relation"] == "intra"
        assert result["volumetric_weight"] == 0.2
        assert result["actual_weight"] == 1.5
        assert result["billable_weight"] == 1.5
        assert result["rate_applied"] == 30.0
        assert result["cod_surcharge"] == 0.0
        assert result["total"] == 30.0

@pytest.mark.asyncio
async def test_calculate_rate_inter_zone_cod():
    """
    Tests inter-zone COD order where volumetric weight is higher than actual weight.
    """
    mock_pickup_zone = {
        "_id": "64bfbf3dcf9e1d88a10bc111",
        "name": "North Zone",
        "pincodes": ["110001"]
    }
    mock_drop_zone = {
        "_id": "64bfbf3dcf9e1d88a10bc333",
        "name": "South Zone",
        "pincodes": ["400001"]
    }
    mock_rate_card = {
        "_id": "64bfbf3dcf9e1d88a10bc222",
        "order_type": "B2C",
        "zone_relation": "inter",
        "rate": 80.0
    }
    mock_surcharge = {
        "_id": "64bfbf3dcf9e1d88a10bc444",
        "order_type": "B2C",
        "surcharge_amount": 20.0
    }
    
    with patch("services.rate_engine.zones_collection") as mock_zones_col, \
         patch("services.rate_engine.rate_cards_collection") as mock_rates_col, \
         patch("services.rate_engine.cod_surcharge_config_collection") as mock_surcharges_col:
         
        # Make detect_zone return pickup_zone for 110001 and drop_zone for 400001
        async def side_effect_find_one(query):
            if query.get("pincodes") == "110001":
                return mock_pickup_zone
            elif query.get("pincodes") == "400001":
                return mock_drop_zone
            return None

        mock_zones_col.find_one = AsyncMock(side_effect=side_effect_find_one)
        mock_rates_col.find_one = AsyncMock(return_value=mock_rate_card)
        mock_surcharges_col.find_one = AsyncMock(return_value=mock_surcharge)
        
        # Dimensions: 50 x 40 x 30 cm = 60000 / 5000 = 12.0 kg volumetric weight.
        # Actual weight: 5.0 kg.
        # Billable weight = max(5.0, 12.0) = 12.0 kg.
        # Rate applied = 80.0 * 12.0 = 960.0
        # COD surcharge = 20.0 (COD)
        # Total = 960.0 + 20.0 = 980.0
        result = await calculate_rate(
            pickup_pincode="110001",
            drop_pincode="400001",
            length=50.0,
            width=40.0,
            height=30.0,
            actual_weight=5.0,
            order_type="B2C",
            payment_type="COD"
        )
        
        assert result["pickup_zone"] == "North Zone"
        assert result["drop_zone"] == "South Zone"
        assert result["relation"] == "inter"
        assert result["volumetric_weight"] == 12.0
        assert result["actual_weight"] == 5.0
        assert result["billable_weight"] == 12.0
        assert result["rate_applied"] == 960.0
        assert result["cod_surcharge"] == 20.0
        assert result["total"] == 980.0

@pytest.mark.asyncio
async def test_calculate_rate_invalid_pincode():
    """
    Tests that a ValueError is raised when pincode is not covered by any zone.
    """
    with patch("services.rate_engine.zones_collection") as mock_zones_col:
        mock_zones_col.find_one = AsyncMock(return_value=None)
        
        with pytest.raises(ValueError, match="is not covered by any delivery zone"):
            await calculate_rate(
                pickup_pincode="999999",
                drop_pincode="110001",
                length=10.0,
                width=10.0,
                height=10.0,
                actual_weight=1.5,
                order_type="B2B",
                payment_type="Prepaid"
            )

@pytest.mark.asyncio
async def test_calculate_rate_missing_rate_card():
    """
    Tests that a ValueError is raised if rate card is not found.
    """
    mock_zone = {
        "_id": "64bfbf3dcf9e1d88a10bc111",
        "name": "North Zone",
        "pincodes": ["110001"]
    }
    
    with patch("services.rate_engine.zones_collection") as mock_zones_col, \
         patch("services.rate_engine.rate_cards_collection") as mock_rates_col:
         
        mock_zones_col.find_one = AsyncMock(return_value=mock_zone)
        mock_rates_col.find_one = AsyncMock(return_value=None)  # rate card missing
        
        with pytest.raises(ValueError, match="Rate card not found"):
            await calculate_rate(
                pickup_pincode="110001",
                drop_pincode="110001",
                length=10.0,
                width=10.0,
                height=10.0,
                actual_weight=1.5,
                order_type="B2B",
                payment_type="Prepaid"
            )
