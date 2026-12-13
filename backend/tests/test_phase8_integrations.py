"""Phase 8 tests: MongoDB honest fallback, RabbitMQ/event log, CDC webhook, legacy export."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core import security
from app.core.config import Settings
from app.main import app
from app.services import cache_service as cache_mod
from app.services import event_service as event_mod
from app.services import mongo_service as mongo_mod
from app.services import vehicle_service
from app.services.cache_service import cache_service
from app.services.event_service import EventService, event_service
from app.services.mongo_service import mongo_service

client = TestClient(app)


class _DummySupabase:
    def __init__(self, role="admin"):
        self.role = role
        self.auth = SimpleNamespace(
            get_user=lambda _t: SimpleNamespace(
                user=SimpleNamespace(
                    id="adm-1",
                    email="ops@example.com",
                    user_metadata={"role": role, "full_name": "Ops Lead"},
                )
            )
        )
        self.postgrest = SimpleNamespace(auth=lambda _t: None)
        self.storage = SimpleNamespace(_headers={})

    def table(self, name):
        rows = (
            [{"id": "adm-1", "email": "ops@example.com", "role": self.role}]
            if name == "profiles"
            else [
                {
                    "id": "v1",
                    "name": "BMW 330i",
                    "category": "Sedan",
                    "daily_rate": 89,
                    "hub": "Terminal A",
                    "plate": "NAV-4082",
                    "status": "Available",
                }
            ]
        )
        return SimpleNamespace(
            select=lambda *_a: SimpleNamespace(
                eq=lambda *_a: SimpleNamespace(
                    limit=lambda *_a: SimpleNamespace(
                        execute=lambda: SimpleNamespace(data=rows)
                    )
                ),
                order=lambda *_a, **_k: SimpleNamespace(
                    execute=lambda: SimpleNamespace(data=rows)
                ),
            )
        )


def test_mongo_never_pretends_persistence_when_unconfigured(monkeypatch):
    monkeypatch.setattr(
        mongo_mod,
        "get_settings",
        lambda: Settings(mongodb_uri="", mongodb_db="fleetpass"),
    )
    monkeypatch.setattr(mongo_service, "_client", None)
    status_res = mongo_service.ping()
    assert status_res["configured"] is False
    assert status_res["persisted"] is False

    insert_res = mongo_service.record_inspection_document({"stage": "pickup"})
    assert insert_res["persisted"] is False
    assert "not configured" in insert_res["reason"]


def test_mongo_service_crud_and_ai_bundle_with_mock_db(monkeypatch):
    inserted_docs = {}

    class _MockCollection:
        def __init__(self, name):
            self._name = name
            inserted_docs.setdefault(name, [])

        def create_index(self, *_args, **_kwargs):
            return "idx_ok"

        def insert_one(self, doc):
            inserted_docs[self._name].append(dict(doc))
            return SimpleNamespace(inserted_id=f"id-{len(inserted_docs[self._name])}")

        def find(self, *_args, **_kwargs):
            rows = list(inserted_docs[self._name])
            return SimpleNamespace(
                sort=lambda *_a, **_k: SimpleNamespace(
                    limit=lambda n: rows[:n]
                )
            )

    class _MockDb:
        def __getitem__(self, name):
            return _MockCollection(name)

        def command(self, cmd):
            return {"ok": 1.0} if cmd == "ping" else {}

    monkeypatch.setattr(
        mongo_mod,
        "get_settings",
        lambda: Settings(mongodb_uri="mongodb://mock-atlas", mongodb_db="fleetpass"),
    )
    monkeypatch.setattr(mongo_service, "_get_db", lambda: _MockDb())

    assert mongo_service.ping()["status"] == "connected"
    insp = mongo_service.record_inspection_document(
        {"stage": "pickup", "booking_id": "bk-1", "vehicle_id": "veh-1"}
    )
    assert insp["persisted"] is True
    photo = mongo_service.record_vehicle_photo(
        {"booking_id": "bk-1", "side": "front", "path": "u1/bk-1/pickup/front.jpg"}
    )
    assert photo["persisted"] is True
    assert mongo_service.record_ai_comparison_bundle(
        {"report_id": "AI-1", "booking_id": "bk-1"},
        {"audit_id": "AUD-1", "booking_id": "bk-1"},
    ) is True
    recent = mongo_service.list_recent_inspections(limit=5)
    assert len(recent) == 1
    assert recent[0]["booking_id"] == "bk-1"


def test_events_cdc_and_legacy_export(monkeypatch):
    cache_service.delete_prefix("vehicles:")
    fake = _DummySupabase(role="admin")
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _t: fake
    )
    monkeypatch.setattr(vehicle_service, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(
        event_mod,
        "get_settings",
        lambda: Settings(rabbitmq_url=""),
    )

    headers = {"Authorization": "Bearer admin-jwt"}

    # Publish an event -> falls back honestly to local-event-log when RabbitMQ unset
    evt = event_service.publish("booking.created", {"booking_id": "bk-test"})
    assert evt["broker_persisted"] is False
    assert evt["transport"] == "local-event-log"

    # Populate cache first, then trigger CDC webhook invalidation
    client.get("/api/v1/vehicles")
    cdc = client.post(
        "/api/v1/integrations/cdc/supabase",
        headers=headers,
        json={"type": "UPDATE", "table": "vehicles", "record": {"id": "v1"}},
    )
    assert cdc.status_code == 200
    assert cdc.json()["processed"] is True

    events_res = client.get("/api/v1/integrations/events", headers=headers)
    assert events_res.status_code == 200
    assert len(events_res.json()["events"]) >= 2

    legacy = client.get("/api/v1/integrations/legacy/fleet-export", headers=headers)
    assert legacy.status_code == 200
    assert legacy.json()["schema"] == "LEGACY_ERP_FLEET_V1"
    assert legacy.json()["records"][0]["UNIT_CODE"] == "NAV-4082"


def test_cache_ttl_expiration_and_invalidation():
    import time
    cache_service.delete_prefix("testttl:")
    cache_service.set_json("testttl:item", {"v": 1}, ttl_seconds=1)
    assert cache_service.get_json("testttl:item") == {"v": 1}
    time.sleep(1.15)
    assert cache_service.get_json("testttl:item") is None


def test_redis_cloud_client_ping_set_get_delete_and_fallback(monkeypatch):
    store = {}

    class _FakeRedis:
        def ping(self):
            return True

        def setex(self, key, _ttl, val):
            store[key] = val

        def get(self, key):
            return store.get(key)

        def scan_iter(self, match="*"):
            prefix = match[:-1] if match.endswith("*") else match
            return [k for k in list(store.keys()) if k.startswith(prefix)]

        def delete(self, *keys):
            for k in keys:
                store.pop(k, None)
            return len(keys)

    monkeypatch.setattr(
        cache_mod,
        "get_settings",
        lambda: Settings(redis_url="rediss://default:secret@mock-redis:6379"),
    )
    monkeypatch.setattr(cache_service, "_get_redis_client", lambda: _FakeRedis())

    ping_res = cache_service.ping()
    assert ping_res["connected"] is True
    assert ping_res["mode"] == "redis-cloud"

    cache_service.set_json("vehicles:probe", {"count": 6}, ttl_seconds=30)
    assert cache_service.get_json("vehicles:probe") == {"count": 6}
    cache_service.delete_prefix("vehicles:")
    assert cache_service.get_json("vehicles:probe") is None

    # Fallback keeps working if Redis client raises ConnectionError
    class _BrokenRedis:
        def ping(self):
            raise ConnectionError("offline")

        def setex(self, *_a):
            raise ConnectionError("offline")

        def get(self, *_a):
            raise ConnectionError("offline")

        def scan_iter(self, **_k):
            raise ConnectionError("offline")

    monkeypatch.setattr(cache_service, "_get_redis_client", lambda: _BrokenRedis())
    assert cache_service.ping()["status"] == "unreachable"
    cache_service.set_json("fallback:key", {"ok": True}, ttl_seconds=30)
    assert cache_service.get_json("fallback:key") == {"ok": True}


def test_rabbitmq_topology_ack_retry_and_dlq():
    from app.services.event_service import (
        DLX_EXCHANGE,
        MAIN_QUEUE,
        declare_topology,
        process_delivery,
    )

    calls = {"acks": [], "nacks": [], "published": [], "exchanges": [], "queues": []}

    class _FakeChannel:
        def exchange_declare(self, **kw):
            calls["exchanges"].append(kw["exchange"])

        def queue_declare(self, **kw):
            calls["queues"].append((kw["queue"], kw.get("arguments")))

        def queue_bind(self, **_kw):
            pass

        def basic_ack(self, delivery_tag):
            calls["acks"].append(delivery_tag)

        def basic_nack(self, delivery_tag, requeue=False):
            calls["nacks"].append((delivery_tag, requeue))

        def basic_publish(self, **kw):
            calls["published"].append(kw)

    ch = _FakeChannel()
    declare_topology(ch)
    assert DLX_EXCHANGE in calls["exchanges"]
    main_args = dict(calls["queues"])[MAIN_QUEUE]
    assert main_args["x-dead-letter-exchange"] == DLX_EXCHANGE

    # 1. Success -> acked
    res_ok = process_delivery(
        ch,
        SimpleNamespace(delivery_tag=1),
        SimpleNamespace(headers={}),
        b'{"event_type":"test"}',
        lambda _msg: None,
    )
    assert res_ok == "acked"
    assert 1 in calls["acks"]

    # 2. Failure below max retries -> retried
    def _fail(_msg):
        raise RuntimeError("transient")

    res_retry = process_delivery(
        ch,
        SimpleNamespace(delivery_tag=2),
        SimpleNamespace(headers={"x-retry-count": 0}),
        b'{"event_type":"test"}',
        _fail,
        max_retries=3,
    )
    assert res_retry == "retried"
    assert len(calls["published"]) == 1

    # 3. Failure at max retries -> dead-lettered (nack requeue=False)
    res_dlq = process_delivery(
        ch,
        SimpleNamespace(delivery_tag=3),
        SimpleNamespace(headers={"x-retry-count": 2}),
        b'{"event_type":"test"}',
        _fail,
        max_retries=3,
    )
    assert res_dlq == "dead-lettered"
    assert (3, False) in calls["nacks"]


def test_rabbitmq_async_aiopika_publish_consume_dlq_and_fallback(monkeypatch):
    import asyncio
    import json
    from app.services.event_service import (
        DLQ_QUEUE,
        DLX_EXCHANGE,
        EXCHANGE_NAME,
        MAIN_QUEUE,
        declare_topology_async,
        process_async_delivery,
    )

    recorded = {"exchanges": [], "queues": [], "binds": [], "published": [], "acks": 0, "nacks": []}

    class _FakeQueue:
        def __init__(self, name):
            self.name = name

        async def bind(self, exchange, routing_key=""):
            recorded["binds"].append((self.name, exchange.name, routing_key))

    class _FakeExchange:
        def __init__(self, name):
            self.name = name

        async def publish(self, message, routing_key=""):
            recorded["published"].append((self.name, routing_key, message.body, dict(message.headers or {})))

    class _FakeAsyncChannel:
        async def declare_exchange(self, name, exchange_type, durable=False):
            recorded["exchanges"].append((name, str(exchange_type), durable))
            return _FakeExchange(name)

        async def declare_queue(self, name, durable=False, arguments=None):
            recorded["queues"].append((name, durable, arguments))
            return _FakeQueue(name)

    async def _exercise_async():
        ch = _FakeAsyncChannel()
        ex, q, dlx, dlq = await declare_topology_async(ch)
        assert ex.name == EXCHANGE_NAME
        assert dlx.name == DLX_EXCHANGE
        assert q.name == MAIN_QUEUE
        assert dlq.name == DLQ_QUEUE
        assert any(name == MAIN_QUEUE and durable is True for name, durable, _ in recorded["queues"])

        class _FakeMsg:
            def __init__(self, body, headers=None, message_id="m-1"):
                self.body = body
                self.headers = headers or {}
                self.message_id = message_id

            async def ack(self):
                recorded["acks"] += 1

            async def nack(self, requeue=False):
                recorded["nacks"].append(requeue)

        seen = []
        ok_res = await process_async_delivery(
            _FakeMsg(b'{"event_type":"booking.created"}'),
            lambda payload: seen.append(payload["event_type"]),
            retry_exchange=ex,
        )
        assert ok_res == "acked"
        assert seen == ["booking.created"]

        def _boom(_p):
            raise ValueError("consumer error")

        retry_res = await process_async_delivery(
            _FakeMsg(b'{"event_type":"damage.detected"}', headers={"x-retry-count": 0}),
            _boom,
            retry_exchange=ex,
            max_retries=3,
        )
        assert retry_res == "retried"
        assert recorded["published"][-1][3]["x-retry-count"] == 1

        dlq_res = await process_async_delivery(
            _FakeMsg(b'{"event_type":"damage.detected"}', headers={"x-retry-count": 2}),
            _boom,
            retry_exchange=ex,
            max_retries=3,
        )
        assert dlq_res == "dead-lettered"
        assert recorded["nacks"] == [False]

    asyncio.run(_exercise_async())

    # Verify EventService domain events + honest fallback when RabbitMQ fails
    svc = EventService()
    monkeypatch.setattr(
        event_mod,
        "get_settings",
        lambda: Settings(rabbitmq_url="amqps://user:pass@mock-broker/vhost"),
    )

    queued_messages = []

    async def _fake_publish(event, routing_key):
        queued_messages.append((routing_key, json.dumps(event)))
        svc._published_count += 1
        return True

    async def _fake_consume(handler, **_kwargs):
        if not queued_messages:
            return "empty"
        _rk, raw = queued_messages.pop(0)
        handler(json.loads(raw))
        svc._consumed_count += 1
        return "acked"

    async def _fake_ping():
        return {
            "configured": True,
            "connected": True,
            "mode": "rabbitmq",
            "status": "connected",
            "exchange": EXCHANGE_NAME,
            "queue": MAIN_QUEUE,
            "dlq": DLQ_QUEUE,
            "consumer_active": True,
            "published_count": svc._published_count,
            "consumed_count": svc._consumed_count,
            "dlq_count": 0,
        }

    monkeypatch.setattr(svc, "_publish_to_broker_async", _fake_publish)
    monkeypatch.setattr(svc, "_consume_once_broker_async", _fake_consume)
    monkeypatch.setattr(svc, "_ping_broker_async", _fake_ping)

    for etype in (
        "booking.created",
        "inspection.pickup_submitted",
        "inspection.return_submitted",
        "damage.detected",
        "vehicle.returned",
    ):
        out = svc.publish(etype, {"booking_id": "bk-evt"})
        assert out["broker_persisted"] is True
        assert out["transport"] == "rabbitmq"

    consumed_events = []
    assert svc.consume_once(lambda ev: consumed_events.append(ev["canonical_event"])) == "acked"
    assert consumed_events == ["BookingCreated"]
    assert svc.ping()["status"] == "connected"

    # Simulated RabbitMQ outage -> graceful fallback without losing event
    async def _broken_publish(_event, _routing_key):
        raise ConnectionError("broker offline")

    monkeypatch.setattr(svc, "_publish_to_broker_async", _broken_publish)
    fallback_evt = svc.publish("booking.created", {"booking_id": "bk-fallback"})
    assert fallback_evt["broker_persisted"] is False
    assert fallback_evt["transport"] == "local-event-log"
