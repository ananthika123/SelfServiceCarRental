"""GraphQL & REST coexistence tests."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.graphql import schema as gql_schema
from app.main import app
from app.services import vehicle_service
from app.services.cache_service import cache_service

client = TestClient(app)


def test_graphql_health_and_integrations():
    res = client.post(
        "/graphql",
        json={
            "query": """
                query {
                  health { status service environment }
                  integrationsStatus { supabaseConfigured storageBucket redisMode mongodbMode messagingMode }
                }
            """
        },
    )
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["health"]["status"] == "healthy"
    assert data["integrationsStatus"]["storageBucket"] == "inspection-photos"


def test_graphql_vehicles_query_coexists_with_rest(monkeypatch):
    cache_service.delete_prefix("vehicles:")
    fake_rows = [
        {
            "id": "veh-gql-1",
            "brand": "Porsche",
            "model": "Macan S",
            "category": "Luxury SUV",
            "transmission": "Automatic",
            "fuel_type": "Petrol",
            "seats": 5,
            "price_per_day": 149.0,
            "registration_number": "PRC-8810",
            "is_available": True,
        }
    ]
    fake_sb = SimpleNamespace(
        table=lambda _name: SimpleNamespace(
            select=lambda *_a: SimpleNamespace(
                order=lambda *_a, **_k: SimpleNamespace(
                    execute=lambda: SimpleNamespace(data=fake_rows)
                )
            )
        )
    )
    monkeypatch.setattr(vehicle_service, "get_supabase_client", lambda: fake_sb)
    monkeypatch.setattr(gql_schema, "list_vehicles", vehicle_service.list_vehicles)

    rest_res = client.get("/api/v1/vehicles")
    assert rest_res.status_code == 200
    assert rest_res.json()["total"] == 1

    gql_res = client.post(
        "/graphql",
        json={
            "query": """
                query {
                  vehicles(availableOnly: true) {
                    id
                    name
                    dailyRate
                    plate
                    status
                  }
                }
            """
        },
    )
    assert gql_res.status_code == 200
    vehicles = gql_res.json()["data"]["vehicles"]
    assert len(vehicles) == 1
    assert vehicles[0]["name"] == "Porsche Macan S"
    assert vehicles[0]["dailyRate"] == 149.0
    assert vehicles[0]["plate"] == "PRC-8810"
