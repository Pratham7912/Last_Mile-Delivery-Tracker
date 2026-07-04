from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from bson import ObjectId

from routes.auth import get_current_user, RoleChecker
from database import (
    orders_collection,
    users_collection,
    reschedule_requests_collection,
    agents_collection
)
from models import (
    OrderCreate,
    OrderInDB,
    StatusUpdate,
    OrderAssign,
    OrderReschedule,
    StatusHistoryItem,
    RescheduleHistoryItem
)
from services.rate_engine import calculate_rate
from services.assignment import assign_agent
from services.notifications import send_status_email

router = APIRouter(prefix="/api/orders", tags=["Order Management"])

async def get_user_email(user_id: str) -> str:
    user = await users_collection.find_one({"_id": ObjectId(user_id)})
    if user:
        return user["email"]
    return "customer@tracker.com"

@router.post("/calculate")
async def estimate_charge(
    order_in: OrderCreate,
    current_user: dict = Depends(get_current_user)
):
    """
    Calculate delivery charges without creating an order (dry-run).
    """
    try:
        breakdown = await calculate_rate(
            pickup_pincode=order_in.pickup_pincode,
            drop_pincode=order_in.drop_pincode,
            length=order_in.length,
            width=order_in.width,
            height=order_in.height,
            actual_weight=order_in.actual_weight,
            order_type=order_in.order_type,
            payment_type=order_in.payment_type
        )
        return breakdown
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

@router.post("")
async def create_order(
    order_in: OrderCreate,
    current_user: dict = Depends(get_current_user)
):
    """
    Create a new delivery order. Initially stored in 'Draft' status for review/confirmation.
    """
    # Admins can create orders on behalf of any customer. By default, orders belong to current user.
    customer_id = str(current_user["_id"])
    
    try:
        breakdown = await calculate_rate(
            pickup_pincode=order_in.pickup_pincode,
            drop_pincode=order_in.drop_pincode,
            length=order_in.length,
            width=order_in.width,
            height=order_in.height,
            actual_weight=order_in.actual_weight,
            order_type=order_in.order_type,
            payment_type=order_in.payment_type
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

    status_history_item = StatusHistoryItem(
        status="Draft",
        timestamp=datetime.utcnow().isoformat(),
        actor_id=customer_id,
        actor_name=current_user["username"],
        actor_role=current_user["role"],
        notes="Order initialized as draft."
    )

    order_doc = {
        "customer_id": customer_id,
        "pickup_address": order_in.pickup_address,
        "pickup_pincode": order_in.pickup_pincode,
        "pickup_zone_id": breakdown["pickup_zone_id"],
        "drop_address": order_in.drop_address,
        "drop_pincode": order_in.drop_pincode,
        "drop_zone_id": breakdown["drop_zone_id"],
        "length": order_in.length,
        "width": order_in.width,
        "height": order_in.height,
        "actual_weight": order_in.actual_weight,
        "volumetric_weight": breakdown["volumetric_weight"],
        "billable_weight": breakdown["billable_weight"],
        "order_type": order_in.order_type,
        "payment_type": order_in.payment_type,
        "charge_breakdown": breakdown,
        "current_status": "Draft",
        "agent_id": None,
        "status_history": [status_history_item.dict()],
        "reschedule_history": []
    }

    result = await orders_collection.insert_one(order_doc)
    order_doc["_id"] = str(result.inserted_id)
    return order_doc

@router.post("/{id}/confirm")
async def confirm_order(
    id: str,
    current_user: dict = Depends(get_current_user)
):
    """
    Confirm a Draft order. Switches status to Placed and triggers auto-assignment of delivery agent.
    """
    order = await orders_collection.find_one({"_id": ObjectId(id)})
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    if order["current_status"] != "Draft":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order cannot be confirmed from status: {order['current_status']}"
        )

    # Validate ownership (only owner or admin can confirm)
    if current_user["role"] != "admin" and order["customer_id"] != str(current_user["_id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to confirm this order."
        )

    confirm_status = "Placed"
    status_entry = StatusHistoryItem(
        status=confirm_status,
        timestamp=datetime.utcnow().isoformat(),
        actor_id=str(current_user["_id"]),
        actor_name=current_user["username"],
        actor_role=current_user["role"],
        notes="Order confirmed by customer."
    )

    await orders_collection.update_one(
        {"_id": ObjectId(id)},
        {
            "$set": {"current_status": confirm_status},
            "$push": {"status_history": status_entry.dict()}
        }
    )

    # Trigger agent auto-assignment
    try:
        await assign_agent(order_id=id, auto=True)
    except Exception as e:
        logger = router.tags[0] # or use logger imported
        # We don't crash if assignment fails (e.g. no agents available); order stays in Placed status for manual assignment
        pass

    # Fetch updated order to return
    updated_order = await orders_collection.find_one({"_id": ObjectId(id)})
    updated_order["_id"] = str(updated_order["_id"])
    
    # Notify Customer
    customer_email = await get_user_email(updated_order["customer_id"])
    await send_status_email(customer_email, id, confirm_status, "Order has been confirmed and agent assignment is triggered.")

    return updated_order

@router.get("/{id}/tracking")
async def get_order_tracking(
    id: str,
    current_user: dict = Depends(get_current_user)
):
    """
    Get live tracking details and status history timeline for an order.
    """
    order = await orders_collection.find_one({"_id": ObjectId(id)})
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    # Access Control: Admin can see anything. Customers see their own. Agents see their assigned.
    if current_user["role"] == "customer" and order["customer_id"] != str(current_user["_id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied."
        )
    elif current_user["role"] == "agent" and order.get("agent_id") != str(current_user["_id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. This order is not assigned to you."
        )

    order["_id"] = str(order["_id"])
    return order

@router.get("")
async def list_user_orders(
    current_user: dict = Depends(get_current_user)
):
    """
    List orders belonging to the authenticated user based on role.
    """
    user_id = str(current_user["_id"])
    if current_user["role"] == "customer":
        orders = await orders_collection.find({"customer_id": user_id}).to_list(1000)
    elif current_user["role"] == "agent":
        orders = await orders_collection.find({"agent_id": user_id}).to_list(1000)
    else: # admin
        orders = await orders_collection.find({}).to_list(1000)

    for o in orders:
        o["_id"] = str(o["_id"])
    return orders

@router.patch("/{id}/status")
async def update_order_status(
    id: str,
    update: StatusUpdate,
    current_user: dict = Depends(get_current_user)
):
    """
    Updates the delivery order status. Available to assigned agents and admins.
    """
    order = await orders_collection.find_one({"_id": ObjectId(id)})
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    # Role validation
    is_admin = current_user["role"] == "admin"
    is_assigned_agent = current_user["role"] == "agent" and order.get("agent_id") == str(current_user["_id"])

    if not is_admin and not is_assigned_agent:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to update this order's status."
        )

    new_status = update.status
    notes = update.notes or f"Status updated by {current_user['username']}."

    # For Agents, enforce standard transition lifecycle
    if not is_admin:
        allowed_transitions = {
            "Placed": ["Picked Up"],
            "Picked Up": ["In Transit"],
            "In Transit": ["Out for Delivery"],
            "Out for Delivery": ["Delivered", "Failed"]
        }
        current = order["current_status"]
        allowed = allowed_transitions.get(current, [])
        if new_status not in allowed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot transition order status from '{current}' to '{new_status}'."
            )

    # Append to status history
    status_entry = StatusHistoryItem(
        status=new_status,
        timestamp=datetime.utcnow().isoformat(),
        actor_id=str(current_user["_id"]),
        actor_name=current_user["username"],
        actor_role=current_user["role"],
        notes=notes
    )

    update_doc = {
        "$set": {"current_status": new_status},
        "$push": {"status_history": status_entry.dict()}
    }

    # Execute update
    await orders_collection.update_one({"_id": ObjectId(id)}, update_doc)

    # Post-status updates logic:
    # If the order is Delivered or Failed, release the agent to "available"
    if new_status in ["Delivered", "Failed"] and order.get("agent_id"):
        await agents_collection.update_one(
            {"user_id": order["agent_id"]},
            {"$set": {"availability_status": "available"}}
        )

    # Send Notification Email to Customer
    customer_email = await get_user_email(order["customer_id"])
    await send_status_email(customer_email, id, new_status, notes)

    updated_order = await orders_collection.find_one({"_id": ObjectId(id)})
    updated_order["_id"] = str(updated_order["_id"])
    return updated_order

@router.post("/{id}/assign")
async def assign_agent_to_order(
    id: str,
    payload: Optional[OrderAssign] = None,
    auto: bool = Query(False),
    current_user: dict = Depends(RoleChecker(["admin"]))
):
    """
    Logistics Admin endpoint to assign an agent manually or trigger auto-assignment.
    """
    try:
        agent_id = payload.agent_id if payload else None
        agent_profile = await assign_agent(
            order_id=id,
            agent_user_id=agent_id,
            auto=auto,
            actor_user=current_user
        )
        return {"status": "success", "assigned_agent": agent_profile["name"]}
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

@router.post("/{id}/reschedule")
async def reschedule_order(
    id: str,
    reschedule: OrderReschedule,
    current_user: dict = Depends(RoleChecker(["customer"]))
):
    """
    Customer reschedules a 'Failed' delivery. Triggers new date logging, appends status timeline,
    and runs auto-assignment for the new attempt.
    """
    order = await orders_collection.find_one({"_id": ObjectId(id)})
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    if order["customer_id"] != str(current_user["_id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only reschedule your own orders."
        )

    if order["current_status"] != "Failed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only orders with status 'Failed' can be rescheduled."
        )

    # Find the index of the last Failed status in status history to reference
    failed_index = -1
    for idx, hist in enumerate(order.get("status_history", [])):
        if hist["status"] == "Failed":
            failed_index = idx

    created_at_time = datetime.utcnow().isoformat()
    
    # 1. Create reschedule request document
    reschedule_request = {
        "order_id": id,
        "original_attempt_ref": failed_index,
        "new_date": reschedule.new_date,
        "created_at": created_at_time
    }
    await reschedule_requests_collection.insert_one(reschedule_request)

    # 2. Append to reschedule history list on the order
    res_history_item = RescheduleHistoryItem(
        new_date=reschedule.new_date,
        created_at=created_at_time
    )

    # 3. Re-set status to 'Placed' for new attempt
    status_entry = StatusHistoryItem(
        status="Placed",
        timestamp=created_at_time,
        actor_id=str(current_user["_id"]),
        actor_name=current_user["username"],
        actor_role=current_user["role"],
        notes=f"Order rescheduled for: {reschedule.new_date}."
    )

    await orders_collection.update_one(
        {"_id": ObjectId(id)},
        {
            "$set": {
                "current_status": "Placed",
                "agent_id": None # clear agent for new assignment
            },
            "$push": {
                "reschedule_history": res_history_item.dict(),
                "status_history": status_entry.dict()
            }
        }
    )

    # 4. Trigger auto-assignment for the new attempt
    try:
        await assign_agent(order_id=id, auto=True)
    except Exception:
        # Ignore if no agent is available immediately; admin can assign manually
        pass

    updated_order = await orders_collection.find_one({"_id": ObjectId(id)})
    updated_order["_id"] = str(updated_order["_id"])

    # Notify customer
    customer_email = await get_user_email(updated_order["customer_id"])
    await send_status_email(
        customer_email, 
        id, 
        "Placed", 
        f"Delivery rescheduled successfully for {reschedule.new_date}."
    )

    return updated_order
