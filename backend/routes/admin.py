from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, status
from bson import ObjectId

from routes.auth import RoleChecker, get_current_user
from database import (
    zones_collection,
    rate_cards_collection,
    cod_surcharge_config_collection,
    orders_collection,
    agents_collection
)
from models import (
    ZoneCreate,
    RateCardCreate,
    CODSurchargeCreate
)

router = APIRouter(prefix="/api/admin", tags=["Admin Command Center"])

@router.get("/orders")
async def list_orders(
    status: Optional[str] = None,
    zone: Optional[str] = None,
    agent: Optional[str] = None,
    current_user: dict = Depends(RoleChecker(["admin"]))
):
    """
    Get all system orders with optional filters for logistics monitoring.
    """
    query = {}
    if status:
        query["current_status"] = status
    
    if zone:
        # Check if the zone is either the pickup or drop zone of the order
        query["$or"] = [
            {"pickup_zone_id": zone},
            {"drop_zone_id": zone}
        ]
    
    if agent:
        if agent == "unassigned":
            query["agent_id"] = None
        else:
            query["agent_id"] = agent

    orders = await orders_collection.find(query).to_list(1000)
    for o in orders:
        o["_id"] = str(o["_id"])
    return orders

@router.post("/zones")
async def create_zone(
    zone: ZoneCreate,
    current_user: dict = Depends(RoleChecker(["admin"]))
):
    """
    Create a new delivery zone or update its coverage pin codes.
    """
    await zones_collection.update_one(
        {"name": zone.name},
        {"$set": {"pincodes": zone.pincodes}},
        upsert=True
    )
    result = await zones_collection.find_one({"name": zone.name})
    result["_id"] = str(result["_id"])
    return result

@router.get("/zones")
async def list_zones(
    current_user: dict = Depends(get_current_user)
):
    """
    Get all delivery zones (shared endpoint for config checks).
    """
    zones = await zones_collection.find({}).to_list(1000)
    for z in zones:
        z["_id"] = str(z["_id"])
    return zones

@router.post("/rate-cards")
async def create_rate_card(
    rate_card: RateCardCreate,
    current_user: dict = Depends(RoleChecker(["admin"]))
):
    """
    Create or update base tariff rate cards.
    """
    await rate_cards_collection.update_one(
        {
            "order_type": rate_card.order_type,
            "zone_relation": rate_card.zone_relation
        },
        {"$set": {"rate": rate_card.rate}},
        upsert=True
    )
    result = await rate_cards_collection.find_one({
        "order_type": rate_card.order_type,
        "zone_relation": rate_card.zone_relation
    })
    result["_id"] = str(result["_id"])
    return result

@router.get("/rate-cards")
async def list_rate_cards(
    current_user: dict = Depends(RoleChecker(["admin"]))
):
    """
    List all registered rates.
    """
    cards = await rate_cards_collection.find({}).to_list(1000)
    for c in cards:
        c["_id"] = str(c["_id"])
    return cards

@router.post("/cod-surcharge")
async def create_cod_surcharge(
    surcharge: CODSurchargeCreate,
    current_user: dict = Depends(RoleChecker(["admin"]))
):
    """
    Create or update COD cash surcharge limits.
    """
    await cod_surcharge_config_collection.update_one(
        {"order_type": surcharge.order_type},
        {"$set": {"surcharge_amount": surcharge.surcharge_amount}},
        upsert=True
    )
    result = await cod_surcharge_config_collection.find_one({
        "order_type": surcharge.order_type
    })
    result["_id"] = str(result["_id"])
    return result

@router.get("/cod-surcharges")
async def list_cod_surcharges(
    current_user: dict = Depends(RoleChecker(["admin"]))
):
    """
    Get COD config list.
    """
    surcharges = await cod_surcharge_config_collection.find({}).to_list(1000)
    for s in surcharges:
        s["_id"] = str(s["_id"])
    return surcharges

@router.get("/agents")
async def list_agents(
    current_user: dict = Depends(RoleChecker(["admin"]))
):
    """
    Retrieve listing of logistics personnel status.
    """
    agents = await agents_collection.find({}).to_list(1000)
    for a in agents:
        a["_id"] = str(a["_id"])
        if a.get("assigned_zone_id"):
            try:
                zone = await zones_collection.find_one({"_id": ObjectId(a["assigned_zone_id"])})
                if zone:
                    a["assigned_zone_name"] = zone["name"]
            except Exception:
                a["assigned_zone_name"] = "Unknown Zone"
        else:
            a["assigned_zone_name"] = "Unassigned"
    return agents
