from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, EmailStr, BeforeValidator
from typing_extensions import Annotated
from bson import ObjectId

# Helper to handle MongoDB ObjectId as string in Pydantic
PyObjectId = Annotated[str, BeforeValidator(str)]

# --- USER MODELS ---
class UserRegister(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=6)
    role: str = Field(..., pattern="^(customer|agent)$")

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserInDB(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    username: str
    email: EmailStr
    hashed_password: str
    role: str # customer, agent, admin

    class Config:
        populate_by_name = True

class UserResponse(BaseModel):
    id: PyObjectId
    username: str
    email: EmailStr
    role: str

    class Config:
        populate_by_name = True

# --- ZONE MODELS ---
class ZoneCreate(BaseModel):
    name: str
    pincodes: List[str]

class ZoneInDB(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    name: str
    pincodes: List[str]

    class Config:
        populate_by_name = True

# --- RATE CARD MODELS ---
class RateCardCreate(BaseModel):
    order_type: str = Field(..., pattern="^(B2B|B2C)$")
    zone_relation: str = Field(..., pattern="^(intra|inter)$")
    rate: float = Field(..., gt=0)

class RateCardInDB(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    order_type: str # B2B, B2C
    zone_relation: str # intra, inter
    rate: float

    class Config:
        populate_by_name = True

# --- COD SURCHARGE MODELS ---
class CODSurchargeCreate(BaseModel):
    order_type: str = Field(..., pattern="^(B2B|B2C)$")
    surcharge_amount: float = Field(..., ge=0)

class CODSurchargeInDB(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    order_type: str
    surcharge_amount: float

    class Config:
        populate_by_name = True

# --- AGENT MODELS ---
class AgentInDB(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    user_id: str
    name: str
    assigned_zone_id: Optional[str] = None
    availability_status: str = "offline" # available, busy, offline
    current_location: Optional[Dict[str, float]] = None # {"lat": float, "lng": float}

    class Config:
        populate_by_name = True

class AgentStatusUpdate(BaseModel):
    availability_status: str = Field(..., pattern="^(available|busy|offline)$")
    current_location: Optional[Dict[str, float]] = None

# --- ORDER MODELS ---
class ChargeBreakdown(BaseModel):
    pickup_zone: Optional[str] = None
    drop_zone: Optional[str] = None
    relation: str # intra, inter
    volumetric_weight: float
    actual_weight: float
    billable_weight: float
    base_rate: float
    rate_applied: float
    cod_surcharge: float
    total: float

class StatusHistoryItem(BaseModel):
    status: str
    timestamp: str # ISO format
    actor_id: str
    actor_name: str
    actor_role: str
    notes: Optional[str] = None

class RescheduleHistoryItem(BaseModel):
    new_date: str # YYYY-MM-DD
    created_at: str # ISO format

class OrderCreate(BaseModel):
    pickup_address: str
    pickup_pincode: str
    drop_address: str
    drop_pincode: str
    length: float = Field(..., gt=0, description="Length in cm")
    width: float = Field(..., gt=0, description="Width in cm")
    height: float = Field(..., gt=0, description="Height in cm")
    actual_weight: float = Field(..., gt=0, description="Actual weight in kg")
    order_type: str = Field(..., pattern="^(B2B|B2C)$")
    payment_type: str = Field(..., pattern="^(Prepaid|COD)$")

class OrderInDB(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    customer_id: str
    pickup_address: str
    pickup_pincode: str
    pickup_zone_id: Optional[str] = None
    drop_address: str
    drop_pincode: str
    drop_zone_id: Optional[str] = None
    length: float
    width: float
    height: float
    actual_weight: float
    volumetric_weight: float
    billable_weight: float
    order_type: str # B2B, B2C
    payment_type: str # Prepaid, COD
    charge_breakdown: ChargeBreakdown
    current_status: str # Draft, Placed, Picked Up, In Transit, Out for Delivery, Delivered, Failed
    agent_id: Optional[str] = None
    status_history: List[StatusHistoryItem] = Field(default_factory=list)
    reschedule_history: List[RescheduleHistoryItem] = Field(default_factory=list)

    class Config:
        populate_by_name = True

class StatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(Picked Up|In Transit|Out for Delivery|Delivered|Failed)$")
    notes: Optional[str] = None

class OrderAssign(BaseModel):
    agent_id: Optional[str] = None

class OrderReschedule(BaseModel):
    new_date: str = Field(..., pattern="^\\d{4}-\\d{2}-\\d{2}$") # YYYY-MM-DD

# --- RESCHEDULE REQUEST MODELS ---
class RescheduleRequestInDB(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    order_id: str
    original_attempt_ref: int # index of the Failed status in history
    new_date: str
    created_at: str

    class Config:
        populate_by_name = True
