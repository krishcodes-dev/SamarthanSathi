"""
Seed the 33 demo Mumbai resources and the two demo accounts. Idempotent: safe to run any number of
times.

Each resource gets a deterministic id, uuid5(SEED_NAMESPACE, provider_name), and is upserted on
that id; its provider likewise, uuid5(SEED_NAMESPACE, "provider:" + lower(name)), the ids migration
0005 gives existing providers. Re-running resets the demo resources to the values below (including
stock, and restores any that were archived) and leaves any other rows alone. Each demo account is
uuid5(SEED_NAMESPACE, "user:" + lower(email)); a re-run sets its password, role and enabled state
back to the values below. Requires the schema to exist: run `make db-migrate` first.
"""

import asyncio
import os
import sys
import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.sql.dml import Insert

# Add backend directory to python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app.core.database import get_engine, get_sessionmaker
from app.models.crisis import Provider, Resource, ResourceType
from app.models.user import Role, User
from app.services.auth import hash_password

# Fixed namespace for demo-resource ids. Never change it: existing ids would stop matching.
SEED_NAMESPACE = uuid.UUID("5f0c3f4e-9a57-4d0e-8a43-3b0d6a9c2e11")

# Demo Data - Mumbai Resources (Merged)
RESOURCES = [
    # =====================
    # 🏥 MEDICAL
    # =====================
    {
        "provider_name": "Lilavati Hospital Ambulance Service",
        "resource_type": ResourceType.MEDICAL,
        "quantity_available": 5,
        "latitude": 19.0504,
        "longitude": 72.8291,
        "location_name": "Bandra West, Mumbai",
    },
    {
        "provider_name": "Cooper Hospital Trauma Center",
        "resource_type": ResourceType.MEDICAL,
        "quantity_available": 8,
        "latitude": 19.1075,
        "longitude": 72.8362,
        "location_name": "Juhu, Mumbai",
    },
    {
        "provider_name": "Sion Hospital ER Unit",
        "resource_type": ResourceType.MEDICAL,
        "quantity_available": 12,
        "latitude": 19.0357,
        "longitude": 72.8611,
        "location_name": "Sion Hospital, Mumbai",
    },
    {
        "provider_name": "Bombay Hospital Rapid Response",
        "resource_type": ResourceType.MEDICAL,
        "quantity_available": 4,
        "latitude": 18.9405,
        "longitude": 72.8282,
        "location_name": "Marine Lines, Mumbai",
    },
    {
        "provider_name": "Kokilaben Hospital Ambulance",
        "resource_type": ResourceType.MEDICAL,
        "quantity_available": 6,
        "latitude": 19.1316,
        "longitude": 72.8252,
        "location_name": "Andheri West, Mumbai",
    },
    {
        "provider_name": "Fortis Hospital Mulund Unit",
        "resource_type": ResourceType.MEDICAL,
        "quantity_available": 7,
        "latitude": 19.1623,
        "longitude": 72.9417,
        "location_name": "Mulund Goregaon Link Rd, Mumbai",
    },
    {
        "resource_type": ResourceType.MEDICAL,
        "provider_name": "K. B. Bhabha Municipal General Hospital",
        "quantity_available": 100,
        "latitude": 19.0630,
        "longitude": 72.8290,
        "location_name": "Bandra West",
    },
    {
        "resource_type": ResourceType.MEDICAL,
        "provider_name": "Hiranandani Hospital",
        "quantity_available": 50,
        "latitude": 19.1150,
        "longitude": 72.9050,
        "location_name": "Powai",
    },
    {
        "resource_type": ResourceType.MEDICAL,
        "provider_name": "Municipal Ambulance Service (Mumbai)",
        "quantity_available": 10,
        "latitude": 18.9400,
        "longitude": 72.8350,
        "location_name": "CST",
    },
    # =====================
    # 🚒 RESCUE
    # =====================
    {
        "provider_name": "Mumbai Fire Brigade - Andheri Station",
        "resource_type": ResourceType.RESCUE,
        "quantity_available": 3,
        "latitude": 19.1155,
        "longitude": 72.8447,
        "location_name": "Andheri East Fire Station",
    },
    {
        "provider_name": "Mumbai Fire Brigade - Byculla HQ",
        "resource_type": ResourceType.RESCUE,
        "quantity_available": 10,
        "latitude": 18.9723,
        "longitude": 72.8335,
        "location_name": "Byculla, Mumbai",
    },
    {
        "provider_name": "NDRF Unit 5 - Ghatkopar Base",
        "resource_type": ResourceType.RESCUE,
        "quantity_available": 40,
        "latitude": 19.0860,
        "longitude": 72.9090,
        "location_name": "Ghatkopar, Mumbai",
    },
    {
        "provider_name": "Juhu Beach Lifeguard Station",
        "resource_type": ResourceType.RESCUE,
        "quantity_available": 6,
        "latitude": 19.0984,
        "longitude": 72.8265,
        "location_name": "Juhu Beach, Mumbai",
    },
    {
        "provider_name": "Civil Defence Corps - Dadar",
        "resource_type": ResourceType.RESCUE,
        "quantity_available": 25,
        "latitude": 19.0178,
        "longitude": 72.8478,
        "location_name": "Dadar West, Mumbai",
    },
    {
        "provider_name": "Thane Disaster Response Force",
        "resource_type": ResourceType.RESCUE,
        "quantity_available": 15,
        "latitude": 19.2183,
        "longitude": 72.9781,
        "location_name": "Teen Hath Naka, Thane",
    },
    {
        "resource_type": ResourceType.RESCUE,
        "provider_name": "Fire Station Malad",
        "quantity_available": 4,
        "latitude": 19.1750,
        "longitude": 72.8500,
        "location_name": "Malad",
    },
    {
        "resource_type": ResourceType.RESCUE,
        "provider_name": "Municipal Rescue Cell Kurla",
        "quantity_available": 2,
        "latitude": 19.0700,
        "longitude": 72.8900,
        "location_name": "Kurla",
    },
    {
        "resource_type": ResourceType.RESCUE,
        "provider_name": "Police Disaster Response Unit – Andheri",
        "quantity_available": 3,
        "latitude": 19.1150,
        "longitude": 72.8400,
        "location_name": "Andheri",
    },
    # =====================
    # 🏕️ SHELTER
    # =====================
    {
        "provider_name": "St. Xavier's College Hall",
        "resource_type": ResourceType.SHELTER,
        "quantity_available": 200,
        "latitude": 18.9427,
        "longitude": 72.8315,
        "location_name": "Dhobi Talao, Mumbai",
    },
    {
        "provider_name": "Andheri Sports Complex",
        "resource_type": ResourceType.SHELTER,
        "quantity_available": 500,
        "latitude": 19.1245,
        "longitude": 72.8360,
        "location_name": "Andheri West, Mumbai",
    },
    {
        "provider_name": "Don Bosco School Matunga",
        "resource_type": ResourceType.SHELTER,
        "quantity_available": 150,
        "latitude": 19.0253,
        "longitude": 72.8580,
        "location_name": "Matunga, Mumbai",
    },
    {
        "provider_name": "NESCO Center Goregaon",
        "resource_type": ResourceType.SHELTER,
        "quantity_available": 1000,
        "latitude": 19.1550,
        "longitude": 72.8533,
        "location_name": "Goregaon East, Mumbai",
    },
    {
        "resource_type": ResourceType.SHELTER,
        "provider_name": "School Relief Camp – Parel",
        "quantity_available": 250,
        "latitude": 19.0150,
        "longitude": 72.8400,
        "location_name": "Parel",
    },
    {
        "resource_type": ResourceType.SHELTER,
        "provider_name": "IIT Powai Hostel (Temporary)",
        "quantity_available": 200,
        "latitude": 19.1300,
        "longitude": 72.9100,
        "location_name": "Powai",
    },
    # =====================
    # 🚰 FOOD/WATER
    # =====================
    {
        "provider_name": "Akshaya Patra Mumbai",
        "resource_type": ResourceType.FOOD,
        "quantity_available": 5000,
        "latitude": 19.0435,
        "longitude": 72.8227,
        "location_name": "Worli, Mumbai",
    },
    {
        "provider_name": "Roti Bank Foundation",
        "resource_type": ResourceType.FOOD,
        "quantity_available": 200,
        "latitude": 19.0166,
        "longitude": 72.8304,
        "location_name": "Lower Parel, Mumbai",
    },
    {
        "provider_name": "Mumbai Dabbawala Association",
        "resource_type": ResourceType.FOOD,
        "quantity_available": 1000,
        "latitude": 19.0600,
        "longitude": 72.8500,
        "location_name": "Bandra East, Mumbai",
    },
    {
        "provider_name": "Khalsa Aid Mumbai Team",
        "resource_type": ResourceType.WATER,
        "quantity_available": 1000,
        "latitude": 19.0805,
        "longitude": 72.8950,
        "location_name": "Vidyavihar, Mumbai",
    },
    {
        "provider_name": "Reliance Foundation Relief",
        "resource_type": ResourceType.FOOD,
        "quantity_available": 2000,
        "latitude": 19.0760,
        "longitude": 72.8777,
        "location_name": "BKC, Mumbai",
    },
    {
        "provider_name": "Zomato Feeding India",
        "resource_type": ResourceType.FOOD,
        "quantity_available": 500,
        "latitude": 19.1136,
        "longitude": 72.8697,
        "location_name": "Marol, Andheri East",
    },
    {
        "resource_type": ResourceType.WATER,
        "provider_name": "Municipal Water Tanker – Powai",
        "quantity_available": 8000,
        "latitude": 19.1150,
        "longitude": 72.9050,
        "location_name": "Powai",
    },
    {
        "resource_type": ResourceType.FOOD,
        "provider_name": "Food Distribution Center Dharavi",
        "quantity_available": 1500,
        "latitude": 19.0300,
        "longitude": 72.8500,
        "location_name": "Dharavi",
    },
    {
        "resource_type": ResourceType.WATER,
        "provider_name": "Municipal Tanker Goregaon",
        "quantity_available": 6000,
        "latitude": 19.1600,
        "longitude": 72.8600,
        "location_name": "Goregaon",
    },
]


# The demo accounts. These passwords are public on purpose: the landing page shows them so anyone
# can try the dashboard, and the nightly reset restores them. They protect nothing but a demo
# database that is wiped every night (docs/architecture.md, "Known gaps").
DEMO_ACCOUNTS = [
    {
        "email": "admin@samarthansathi.demo",
        "password": "demo-admin-2026",  # pragma: allowlist secret (published demo password)
        "role": Role.ADMIN,
    },
    {
        "email": "dispatcher@samarthansathi.demo",
        "password": "demo-dispatcher-2026",  # pragma: allowlist secret (published demo password)
        "role": Role.DISPATCHER,
    },
]


def user_seed_id(email: str) -> uuid.UUID:
    """Stable id for a demo account, so audit events keep naming the same user after a reset."""
    return uuid.uuid5(SEED_NAMESPACE, "user:" + email.lower())


def seed_id(provider_name: str) -> uuid.UUID:
    """Stable id for a demo resource: the same provider name always maps to the same UUID."""
    return uuid.uuid5(SEED_NAMESPACE, provider_name)


def provider_seed_id(name: str) -> uuid.UUID:
    """Stable id for a provider; migration 0005 computes the same one for existing names."""
    return uuid.uuid5(SEED_NAMESPACE, "provider:" + name.lower())


def seed_statements() -> list[Insert]:
    """The upserts of every demo provider, then every demo resource, on their deterministic ids."""
    rows = []
    for r in RESOURCES:
        row = {k: v for k, v in r.items() if k != "provider_name"}
        row["id"] = seed_id(r["provider_name"])
        row["provider_id"] = provider_seed_id(r["provider_name"])
        rows.append(row)
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("Duplicate provider_name in RESOURCES: seed ids must be unique")

    providers = insert(Provider).values(
        [
            {"id": provider_seed_id(r["provider_name"]), "name": r["provider_name"]}
            for r in RESOURCES
        ]
    )
    providers = providers.on_conflict_do_update(
        index_elements=[Provider.id], set_={"name": providers.excluded.name}
    )
    resources = insert(Resource).values(rows)
    resources = resources.on_conflict_do_update(
        index_elements=[Resource.id],
        set_={
            "resource_type": resources.excluded.resource_type,
            "provider_id": resources.excluded.provider_id,
            "quantity_available": resources.excluded.quantity_available,
            "latitude": resources.excluded.latitude,
            "longitude": resources.excluded.longitude,
            "location_name": resources.excluded.location_name,
            "archived_at": None,
            "last_updated": func.now(),
        },
    )
    users = insert(User).values(
        [
            {
                "id": user_seed_id(a["email"]),
                "email": a["email"],
                "password_hash": hash_password(a["password"]),
                "role": a["role"],
            }
            for a in DEMO_ACCOUNTS
        ]
    )
    users = users.on_conflict_do_update(
        index_elements=[User.id],
        set_={
            "email": users.excluded.email,
            "password_hash": users.excluded.password_hash,
            "role": users.excluded.role,
            "disabled_at": None,
        },
    )
    return [providers, resources, users]


async def seed_resources() -> None:
    print("🌱 Seeding demo resources...")
    async with get_sessionmaker()() as session:
        for statement in seed_statements():
            await session.execute(statement)
        await session.commit()
        total = await session.scalar(select(func.count()).select_from(Resource))

    await get_engine().dispose()
    print(
        f"✅ Upserted {len(RESOURCES)} demo resources (total {total}) "
        f"and {len(DEMO_ACCOUNTS)} demo accounts"
    )


if __name__ == "__main__":
    try:
        asyncio.run(seed_resources())
    except Exception as e:
        print(f"❌ Error seeding resources: {e}")
        sys.exit(1)
