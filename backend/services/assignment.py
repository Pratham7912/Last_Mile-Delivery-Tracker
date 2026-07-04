import math
import logging
from datetime import datetime
from typing import Optional
from bson import ObjectId

from database import agents_collection, orders_collection, zones_collection

logger = logging.getLogger(__name__)

def calculate_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Haversine formula to compute great-circle distance between two points in km.
    """
    R = 6371.0  # Earth's radius in km
    lat1_rad = math.radians(lat1)
    lon1_rad = math.radians(lon1)
    lat2_rad = math.radians(lat2)
    lon2_rad = math.radians(lon2)

    dlat = lat2_rad - lat1_rad
    dlon = lon2_rad - lon1_rad

    a = math.sin(dlat / 2)**2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2)**2
    c = 2 * math.asin(math.sqrt(a))
    return R * c

async def assign_agent(
    order_id: str,
    agent_user_id: Optional[str] = None,
    auto: bool = False,
    actor_user: Optional[dict] = None
) -> dict:
    """
    Assigns an agent to an order (manual or auto-assignment).
    Updates agent status to 'busy'.
    """
    order = await orders_collection.find_one({"_id": ObjectId(order_id)})
    if not order:
        raise ValueError("Order not found.")

    assigned_agent = None

    if auto:
        # Auto-assignment logic
        pickup_zone_id = order.get("pickup_zone_id")
        
        # Get all available agents
        available_agents = await agents_collection.find({
            "availability_status": "available"
        }).to_list(1000)

        if not available_agents:
            raise ValueError("No available agents in the system at this time.")

        # Default coordinates for zones if exact agent coordinates aren't tracked
        zone_coords = {
            "North Zone": {"lat": 28.6139, "lng": 77.2090},  # Delhi
            "South Zone": {"lat": 19.0760, "lng": 72.8777},  # Mumbai
            "East Zone": {"lat": 22.5726, "lng": 88.3639},   # Kolkata
            "West Zone": {"lat": 17.3850, "lng": 78.4867}    # Hyderabad
        }

        # Resolve order pickup location coordinates
        order_lat = 0.0
        order_lng = 0.0
        if pickup_zone_id:
            pickup_zone = await zones_collection.find_one({"_id": ObjectId(pickup_zone_id)})
            if pickup_zone:
                coords = zone_coords.get(pickup_zone["name"], {"lat": 0.0, "lng": 0.0})
                order_lat = coords["lat"]
                order_lng = coords["lng"]

        best_agent = None
        best_score = -999999.0

        for agent in available_agents:
            score = 0.0
            
            # Priority 1: Zone match (+1000 points)
            if agent.get("assigned_zone_id") == pickup_zone_id:
                score += 1000.0
            
            # Priority 2: Physical proximity based on last known GPS coordinates
            agent_loc = agent.get("current_location")
            if agent_loc and "lat" in agent_loc and "lng" in agent_loc:
                dist = calculate_distance(order_lat, order_lng, agent_loc["lat"], agent_loc["lng"])
                score -= dist  # Closer agents have higher scores
            
            if score > best_score:
                best_score = score
                best_agent = agent

        if not best_agent:
            raise ValueError("No matching agent found.")
        
        assigned_agent = best_agent
    else:
        # Manual assignment
        if not agent_user_id:
            raise ValueError("Agent user ID must be provided for manual assignment.")
            
        agent = await agents_collection.find_one({"user_id": agent_user_id})
        if not agent:
            raise ValueError("Agent profile not found.")
            
        if agent.get("availability_status") == "offline":
            raise ValueError("Selected agent is offline and cannot be assigned.")
            
        assigned_agent = agent

    # Update previous agent's status to 'available' if they were already assigned
    previous_agent_id = order.get("agent_id")
    if previous_agent_id:
        await agents_collection.update_one(
            {"user_id": previous_agent_id},
            {"$set": {"availability_status": "available"}}
        )

    # Set new agent's status to 'busy'
    await agents_collection.update_one(
        {"_id": ObjectId(assigned_agent["_id"])},
        {"$set": {"availability_status": "busy"}}
    )

    # Create immutable status history entry
    actor_id = actor_user["_id"] if actor_user else "system"
    actor_name = actor_user["username"] if actor_user else "Auto-Assignment Engine"
    actor_role = actor_user["role"] if actor_user else "system"

    status_entry = {
        "status": order["current_status"],
        "timestamp": datetime.utcnow().isoformat(),
        "actor_id": actor_id,
        "actor_name": actor_name,
        "actor_role": actor_role,
        "notes": f"Assigned to agent: {assigned_agent['name']}."
    }

    # Update order
    await orders_collection.update_one(
        {"_id": ObjectId(order_id)},
        {
            "$set": {"agent_id": assigned_agent["user_id"]},
            "$push": {"status_history": status_entry}
        }
    )

    return assigned_agent
