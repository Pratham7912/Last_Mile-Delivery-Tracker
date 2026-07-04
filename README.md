# Last-Mile Delivery Tracker

A complete, production-ready logistics operations system featuring dynamic delivery zone detection, a volumetric rate calculation engine, intelligent proximity-based agent auto-assignment, email notifications, and an immutable status history audit log.

The platform consists of a **FastAPI** backend (Python) communicating asynchronously with a **MongoDB** database via **Motor**, and a premium **Vanilla HTML/CSS/JavaScript** frontend dashboard utilizing a glassmorphic dark-mode design system.

---

## Quick Start & Setup Guide

### 1. Prerequisites
- **Python 3.10+** (verified on Python 3.14)
- **MongoDB** running locally on port `27017` (or a remote MongoDB Atlas connection URI)

### 2. Environment Configuration
Create a `.env` file inside the `/backend` directory matching the variables in `backend/.env.example`:

```ini
MONGO_URI=mongodb+srv://<username>:<password>@cluster.mongodb.net/last_mile_tracker?retryWrites=true&w=majority
DATABASE_NAME=last_mile_tracker
JWT_SECRET=your-super-secret-jwt-signing-key-change-in-production
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=1440
RESEND_API_KEY=re_your_api_key_here
SENDER_EMAIL=onboarding@resend.dev
```

*Note: If no `RESEND_API_KEY` is specified, the application automatically runs in a notification sandbox and logs formatting outputs to the server console.*

### 3. Server Installation & Execution
Navigate to the `/backend` folder, install requirements, and boot the server:

```bash
cd backend
py -m pip install -r requirements.txt
py -m uvicorn main:app --reload --port 8000
```

### 4. Automatic Database Seeding
On startup, the backend automatically seeds itself if it detects an empty database. This includes:
- **Admin**: `admin@tracker.com` / `Admin@123`
- **Customer**: `customer@tracker.com` / `Customer@123`
- **Agents**: `agent1@tracker.com` & `agent2@tracker.com` / `Agent@123`
- Configured Zones (North & South), inter/intra rates, and COD surcharges.

To manually re-run seed scripts at any time:
```bash
py seed.py
```

### 5. Accessing the Dashboards
Open `http://localhost:8000` in your web browser. The frontend files are served directly from the root path:
- **Login screen**: `http://localhost:8000/login.html`
- **Customer Dashboard**: `http://localhost:8000/customer.html`
- **Agent Dashboard**: `http://localhost:8000/agent.html`
- **Admin Panel**: `http://localhost:8000/admin.html`

### 6. Executing Unit Tests
To run unit tests for the core rate calculation engine:
```bash
cd backend
py -m pytest tests/
```

---

## MongoDB Schema Designs

All schemas are enforced programmatically using Pydantic models on entry:

### 1. `users`
Represents customer, agent, and administrative portal accounts.
- `_id`: ObjectId
- `username`: String
- `email`: String (Unique index)
- `hashed_password`: String (Bcrypt)
- `role`: String (`customer` | `agent` | `admin`)

### 2. `zones`
Configures geographical delivery limits mapped by pin codes.
- `_id`: ObjectId
- `name`: String (Unique index, e.g. "North Zone")
- `pincodes`: Array of Strings (e.g. `["110001", "110002"]`)

### 3. `rate_cards`
Data-driven tariff cards.
- `_id`: ObjectId
- `order_type`: String (`B2B` | `B2C`)
- `zone_relation`: String (`intra` | `inter`)
- `rate`: Double (Base price tariff per billable kilogram)

### 4. `cod_surcharge_config`
Configures cash handling surcharges.
- `_id`: ObjectId
- `order_type`: String (`B2B` | `B2C`)
- `surcharge_amount`: Double (Flat fee applied only to COD payments)

### 5. `agents`
Maintains duty records for delivery couriers.
- `_id`: ObjectId
- `user_id`: String (References `users._id`)
- `name`: String
- `assigned_zone_id`: String (References `zones._id` | Null)
- `availability_status`: String (`available` | `busy` | `offline`)
- `current_location`: Object (`{"lat": Double, "lng": Double}` | Null)

### 6. `orders`
The primary ledger document tracking shipment details, billing calculations, and immutable history.
- `_id`: ObjectId
- `customer_id`: String (References `users._id`)
- `pickup_address`: String
- `pickup_pincode`: String
- `pickup_zone_id`: String (Resolved `zones._id`)
- `drop_address`: String
- `drop_pincode`: String
- `drop_zone_id`: String (Resolved `zones._id`)
- `length`: Double (cm)
- `width`: Double (cm)
- `height`: Double (cm)
- `actual_weight`: Double (kg)
- `volumetric_weight`: Double (kg)
- `billable_weight`: Double (kg)
- `order_type`: String (`B2B` | `B2C`)
- `payment_type`: String (`Prepaid` | `COD`)
- `charge_breakdown`: Object (`ChargeBreakdown` schema)
- `current_status`: String (`Draft` | `Placed` | `Picked Up` | `In Transit` | `Out for Delivery` | `Delivered` | `Failed`)
- `agent_id`: String (References `users._id` | Null)
- `status_history`: Array of Objects (`StatusHistoryItem`: status, timestamp, actor_id, actor_name, actor_role, notes)
- `reschedule_history`: Array of Objects (`RescheduleHistoryItem`: new_date, created_at)

### 7. `reschedule_requests`
Audit records tracking failed shipment reschedule inputs.
- `_id`: ObjectId
- `order_id`: String (References `orders._id`)
- `original_attempt_ref`: Integer (Index of the Failed entry inside order's `status_history` list)
- `new_date`: String (YYYY-MM-DD)
- `created_at`: String (ISO Timestamp)

---

## API Documentation

FastAPI provides interactive documentation at `http://localhost:8000/docs`.

### Authentication
- `POST /api/auth/register`: Create customer or agent login.
- `POST /api/auth/login`: Authenticate and obtain JWT token.
- `GET /api/auth/agent/profile`: Retrieve agent's home zone and status.
- `PATCH /api/auth/agent/status`: Change agent availability status.

### Client Shipments
- `POST /api/orders`: Create a shipment (saved as `Draft` status).
- `POST /api/orders/{id}/confirm`: Confirm order (transitions status to `Placed` and triggers auto-assignment).
- `GET /api/orders/{id}/tracking`: Access tracking logs.
- `POST /api/orders/{id}/reschedule`: Reschedule a `Failed` order.

### Administration & Dispatch
- `GET /api/admin/orders?status=&zone=&agent=`: Filter and track all shipments.
- `POST /api/admin/zones`: Upsert delivery zones.
- `POST /api/admin/rate-cards`: Upsert tariff cards.
- `POST /api/admin/cod-surcharge`: Upsert COD surcharge thresholds.
- `GET /api/admin/agents`: Monitor courier status.
- `POST /api/orders/{id}/assign?auto=true`: Allocate agent (manual or automatic).

---

## System Design Write-Up

### 1. Rate Calculation Engine
Billing calculations must strictly prioritize data-driven config files to prevent hardcoding. On order creation, the billing engine performs calculations in a deterministic sequence:
1. **Volumetric Weight Estimation**: Evaluates package volumes using standard freight factors:
   $$\text{Volumetric Weight (kg)} = \frac{L \times B \times H \text{ (cm)}}{5000}$$
2. **Billable Weight Selection**: Implements cargo weight optimization matching bulk density criteria:
   $$\text{Billable Weight} = \max(\text{Actual Weight}, \text{Volumetric Weight})$$
3. **Zone Mapping & Pricing Relation**: Traces pickup and drop-off postal pin codes. If the pickup and drop zone database IDs match, the relation is classified as `intra` (local tariff); otherwise, it is classified as `inter` (cross-boundary tariff).
4. **Tariff Resolution & COD Surcharges**: Fetches base rates per kilogram from the active `rate_cards` collection matching the specific order type (`B2B`/`B2C`) and relation (`intra`/`inter`). Surcharges for Cash-On-Delivery are retrieved from the `cod_surcharge_config` collection and added to the total invoice if `payment_type == "COD"`.
5. **Invoice Generation**:
   $$\text{Total Invoice} = (\text{Billable Weight} \times \text{Base Rate}) + \text{COD Surcharge}$$

### 2. Zone Detection Approach
Geographical grouping maps incoming postal codes to logistics zones dynamically. Each zone document contains an array of covered pin codes. When lookup triggers, the application queries the `zones` collection:
```python
zone = await zones_collection.find_one({"pincodes": pincode})
```
This maps raw user addresses to exact terminal zones, matching pickup and drop postal codes to active zones on order initialization. If a pin code is not configured, the application flags a warning constraint, informing the user that the service is unavailable at that destination.

### 3. Agent Auto-Assignment Heuristics
The dispatch routing system utilizes structured priority queues and proximity filters to assign orders to the best agent:
1. **Status Filter**: Identifies agents whose `availability_status` is `available`.
2. **Primary Priority (Zone Alignment)**: Searches for available agents whose home `assigned_zone_id` matches the shipment's origin `pickup_zone_id`.
3. **Secondary Priority (GPS Proximity)**: Within matching candidate pools, the engine calculates distances between the active agent's last logged GPS coordinate and the center coordinate of the shipment's origin zone using the Haversine formula:
   $$d = 2R \arcsin\left(\sqrt{\sin^2\left(\frac{\Delta\phi}{2}\right) + \cos(\phi_1)\cos(\phi_2)\sin^2\left(\frac{\Delta\lambda}{2}\right)}\right)$$
4. **Fallback State**: If no agent is found in the home zone, it selects the closest available agent across other zones.
5. **State Locking**: The assigned agent is marked `busy` to prevent double-booking.

### 4. Failed Delivery & Reschedule Flow
Failed deliveries trigger rescheduling states that preserve historical data:
1. **Status Update**: The agent sets status to `Failed` and inputs notes (e.g. "Customer not home").
2. **Agent Release**: The agent's state transitions back to `available`.
3. **Audit Trail**: The `Failed` state is appended to the order's immutable `status_history` list.
4. **Reschedule Trigger**: The customer inputs a new date via the portal. This registers a `reschedule_requests` document referencing the original failed attempt index.
5. **Reset & Re-allocation**: The order status resets to `Placed`, clears the previous agent, and re-triggers the proximity auto-assignment engine for a new delivery attempt.
