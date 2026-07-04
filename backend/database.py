import logging
import motor.motor_asyncio
from config import settings

logger = logging.getLogger(__name__)

client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGO_URI)
db = client[settings.DATABASE_NAME]

# Collections
users_collection = db["users"]
zones_collection = db["zones"]
rate_cards_collection = db["rate_cards"]
cod_surcharge_config_collection = db["cod_surcharge_config"]
agents_collection = db["agents"]
orders_collection = db["orders"]
reschedule_requests_collection = db["reschedule_requests"]

async def init_db():
    try:
        # Create indexes
        await users_collection.create_index("email", unique=True)
        await zones_collection.create_index("name", unique=True)
        # Note: agents reference user_id
        await agents_collection.create_index("user_id", unique=True)
        await orders_collection.create_index("current_status")
        await orders_collection.create_index("customer_id")
        await orders_collection.create_index("agent_id")
        await orders_collection.create_index("pickup_zone_id")
        await orders_collection.create_index("drop_zone_id")
        logger.info("MongoDB indexes initialized successfully.")
    except Exception as e:
        logger.error(f"Error initializing MongoDB indexes: {e}")
