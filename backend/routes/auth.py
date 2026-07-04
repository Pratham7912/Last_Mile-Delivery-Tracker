from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from bson import ObjectId

from config import settings
from database import users_collection, agents_collection
from models import UserRegister, UserLogin, UserInDB, UserResponse, AgentStatusUpdate

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

# Password hashing configuration
# We use bcrypt for hashing passwords
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# JWT authentication helper
# We allow OAuth2 authentication with Bearer tokens
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/auth/login-form", auto_error=False)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return encoded_jwt

async def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise credentials_exception
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    try:
        user = await users_collection.find_one({"_id": ObjectId(user_id)})
    except Exception:
        raise credentials_exception

    if user is None:
        raise credentials_exception
    
    # Convert ObjectId to string for Pydantic readability
    user["_id"] = str(user["_id"])
    return user

class RoleChecker:
    def __init__(self, allowed_roles: list):
        self.allowed_roles = allowed_roles

    def __call__(self, current_user: dict = Depends(get_current_user)) -> dict:
        if current_user.get("role") not in self.allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Operation not permitted for this role"
            )
        return current_user

# Endpoints
@router.post("/register", response_model=UserResponse)
async def register(user_in: UserRegister):
    # Check if user already exists
    existing_user = await users_collection.find_one({"email": user_in.email})
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user with this email is already registered."
        )

    # Hash the password
    hashed_password = get_password_hash(user_in.password)
    
    user_doc = {
        "username": user_in.username,
        "email": user_in.email,
        "hashed_password": hashed_password,
        "role": user_in.role
    }
    
    # Insert new user
    result = await users_collection.insert_one(user_doc)
    user_id = str(result.inserted_id)

    # If the user is an agent, auto-initialize their entry in the agents collection
    if user_in.role == "agent":
        agent_doc = {
            "user_id": user_id,
            "name": user_in.username,
            "assigned_zone_id": None,
            "availability_status": "offline",
            "current_location": None
        }
        await agents_collection.insert_one(agent_doc)

    return {
        "id": user_id,
        "username": user_in.username,
        "email": user_in.email,
        "role": user_in.role
    }

@router.post("/login")
async def login(credentials: UserLogin):
    user = await users_collection.find_one({"email": credentials.email})
    if not user or not verify_password(credentials.password, user["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password."
        )
    
    user_id = str(user["_id"])
    access_token = create_access_token(data={"sub": user_id, "role": user["role"]})
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": user_id,
            "username": user["username"],
            "email": user["email"],
            "role": user["role"]
        }
    }

@router.get("/me", response_model=UserResponse)
async def get_me(current_user: dict = Depends(get_current_user)):
    return {
        "id": current_user["_id"],
        "username": current_user["username"],
        "email": current_user["email"],
        "role": current_user["role"]
    }

@router.get("/agent/profile")
async def get_agent_profile(
    current_user: dict = Depends(RoleChecker(["agent"]))
):
    user_id = str(current_user["_id"])
    agent = await agents_collection.find_one({"user_id": user_id})
    if not agent:
        raise HTTPException(status_code=404, detail="Agent profile not found")
    agent["_id"] = str(agent["_id"])
    
    # Resolve zone name
    if agent.get("assigned_zone_id"):
        try:
            from database import zones_collection
            zone = await zones_collection.find_one({"_id": ObjectId(agent["assigned_zone_id"])})
            if zone:
                agent["assigned_zone_name"] = zone["name"]
        except Exception:
            agent["assigned_zone_name"] = "Unknown Zone"
    else:
        agent["assigned_zone_name"] = "Unassigned"
        
    return agent

@router.patch("/agent/status")
async def update_agent_status(
    update: AgentStatusUpdate,
    current_user: dict = Depends(RoleChecker(["agent"]))
):
    user_id = str(current_user["_id"])
    update_fields = {"availability_status": update.availability_status}
    if update.current_location:
        update_fields["current_location"] = update.current_location
        
    await agents_collection.update_one(
        {"user_id": user_id},
        {"$set": update_fields}
    )
    
    agent = await agents_collection.find_one({"user_id": user_id})
    if agent:
        agent["_id"] = str(agent["_id"])
    return agent

