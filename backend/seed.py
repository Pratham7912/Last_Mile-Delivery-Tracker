import asyncio
import logging
from motor.motor_asyncio import AsyncIOMotorClient
from config import settings
from passlib.context import CryptContext

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("seed")

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

async def run_seed():
    logger.info("Connecting to MongoDB for seeding...")
    client = AsyncIOMotorClient(settings.MONGO_URI)
    db = client[settings.DATABASE_NAME]

    # Collections
    users_col = db["users"]
    zones_col = db["zones"]
    rates_col = db["rate_cards"]
    surcharges_col = db["cod_surcharge_config"]
    agents_col = db["agents"]
    orders_col = db["orders"]
    reschedules_col = db["reschedule_requests"]

    # Clear existing collections
    logger.info("Clearing existing collections...")
    await users_col.delete_many({})
    await zones_col.delete_many({})
    await rates_col.delete_many({})
    await surcharges_col.delete_many({})
    await agents_col.delete_many({})
    await orders_col.delete_many({})
    await reschedules_col.delete_many({})

    # 1. Seed Zones
    logger.info("Seeding zones...")
    zones_data = [
        {"name": "North Zone", "pincodes": ["110001", "110002", "110003", "110011", "110020"]},
        {"name": "South Zone", "pincodes": ["400001", "400002", "400003", "400011", "400020"]},
        {"name": "East Zone", "pincodes": ["700001", "700002", "700003", "700011", "700020"]},
        {"name": "West Zone", "pincodes": ["500001", "500002", "500003", "500011", "500020"]}
    ]
    zones_inserted = {}
    for z in zones_data:
        res = await zones_col.insert_one(z)
        zones_inserted[z["name"]] = str(res.inserted_id)

    # 2. Seed Rate Cards
    logger.info("Seeding rate cards...")
    rates_data = [
        {"order_type": "B2B", "zone_relation": "intra", "rate": 20.0},
        {"order_type": "B2B", "zone_relation": "inter", "rate": 50.0},
        {"order_type": "B2C", "zone_relation": "intra", "rate": 35.0},
        {"order_type": "B2C", "zone_relation": "inter", "rate": 80.0}
    ]
    await rates_col.insert_many(rates_data)

    # 3. Seed COD Surcharges
    logger.info("Seeding COD surcharges...")
    surcharges_data = [
        {"order_type": "B2B", "surcharge_amount": 10.0},
        {"order_type": "B2C", "surcharge_amount": 20.0}
    ]
    await surcharges_col.insert_many(surcharges_data)

    # 4. Seed Users
    logger.info("Seeding users...")
    
    # Admin
    admin_id = await users_col.insert_one({
        "username": "System Admin",
        "email": "admin@tracker.com",
        "hashed_password": get_password_hash("Admin@123"),
        "role": "admin"
    })

    # Customer
    customer_id = await users_col.insert_one({
        "username": "Standard Customer",
        "email": "customer@tracker.com",
        "hashed_password": get_password_hash("Customer@123"),
        "role": "customer"
    })

    # Delivery Agents
    agent1_uid = await users_col.insert_one({
        "username": "Agent North",
        "email": "agent1@tracker.com",
        "hashed_password": get_password_hash("Agent@123"),
        "role": "agent"
    })
    agent2_uid = await users_col.insert_one({
        "username": "Agent South",
        "email": "agent2@tracker.com",
        "hashed_password": get_password_hash("Agent@123"),
        "role": "agent"
    })

    # 5. Seed Agent Collections
    logger.info("Seeding agent availability and configurations...")
    await agents_col.insert_many([
        {
            "user_id": str(agent1_uid.inserted_id),
            "name": "Agent North",
            "assigned_zone_id": zones_inserted["North Zone"],
            "availability_status": "available",
            "current_location": {"lat": 28.6139, "lng": 77.2090} # New Delhi
        },
        {
            "user_id": str(agent2_uid.inserted_id),
            "name": "Agent South",
            "assigned_zone_id": zones_inserted["South Zone"],
            "availability_status": "available",
            "current_location": {"lat": 19.0760, "lng": 72.8777} # Mumbai
        }
    ])

    logger.info("Seeding complete. Default credentials:")
    logger.info("Admin: admin@tracker.com / Admin@123")
    logger.info("Customer: customer@tracker.com / Customer@123")
    logger.info("Agents: agent1@tracker.com or agent2@tracker.com / Agent@123")

if __name__ == "__main__":
    asyncio.run(run_seed())
