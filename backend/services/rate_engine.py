from typing import Optional
from database import zones_collection, rate_cards_collection, cod_surcharge_config_collection

async def detect_zone(pincode: str) -> Optional[dict]:
    """
    Finds a zone that covers the specified pincode.
    """
    zone = await zones_collection.find_one({"pincodes": pincode})
    if zone:
        zone["_id"] = str(zone["_id"])
    return zone

async def calculate_rate(
    pickup_pincode: str,
    drop_pincode: str,
    length: float,
    width: float,
    height: float,
    actual_weight: float,
    order_type: str,  # "B2B", "B2C"
    payment_type: str  # "Prepaid", "COD"
) -> dict:
    """
    Core Rate Calculation Engine:
    1. Resolve pickup zone and drop zone from the addresses/pincodes
    2. Volumetric weight = (L * B * H) / 5000
    3. Billable weight = MAX(actual_weight, volumetric_weight)
    4. Rate lookup: intra-zone or inter-zone based on zone matching
    5. COD surcharge: add if COD
    6. Total charge breakdown
    """
    # 1. Zone detection
    pickup_zone = await detect_zone(pickup_pincode)
    if not pickup_zone:
        raise ValueError(f"Pickup pincode '{pickup_pincode}' is not covered by any delivery zone.")

    drop_zone = await detect_zone(drop_pincode)
    if not drop_zone:
        raise ValueError(f"Drop pincode '{drop_pincode}' is not covered by any delivery zone.")

    # 2. Volumetric weight
    volumetric_weight = (length * width * height) / 5000.0

    # 3. Billable weight
    billable_weight = max(actual_weight, volumetric_weight)

    # 4. Rate lookup
    relation = "intra" if pickup_zone["_id"] == drop_zone["_id"] else "inter"
    
    rate_card = await rate_cards_collection.find_one({
        "order_type": order_type,
        "zone_relation": relation
    })
    
    if not rate_card:
        raise ValueError(
            f"Rate card not found for order type: {order_type} and relation: {relation}."
        )

    base_rate = rate_card["rate"]
    rate_applied = base_rate * billable_weight

    # 5. COD surcharge
    cod_surcharge = 0.0
    if payment_type == "COD":
        surcharge_config = await cod_surcharge_config_collection.find_one({
            "order_type": order_type
        })
        if not surcharge_config:
            raise ValueError(f"COD surcharge not configured for order type: {order_type}.")
        cod_surcharge = surcharge_config["surcharge_amount"]

    # 6. Total charge
    total = rate_applied + cod_surcharge

    return {
        "pickup_zone": pickup_zone["name"],
        "pickup_zone_id": pickup_zone["_id"],
        "drop_zone": drop_zone["name"],
        "drop_zone_id": drop_zone["_id"],
        "relation": relation,
        "volumetric_weight": round(volumetric_weight, 3),
        "actual_weight": round(actual_weight, 3),
        "billable_weight": round(billable_weight, 3),
        "base_rate": round(base_rate, 2),
        "rate_applied": round(rate_applied, 2),
        "cod_surcharge": round(cod_surcharge, 2),
        "total": round(total, 2)
    }
