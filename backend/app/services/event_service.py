"""Async RabbitMQ (aio-pika) event bus with durable queues, DLQ, and local fallback."""

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
import json
import logging
from threading import Lock, Thread
from types import SimpleNamespace
from typing import Any
import uuid

import aio_pika
from aio_pika import DeliveryMode, ExchangeType, Message

from app.core.config import get_settings

logger = logging.getLogger("fleetpass.events")

EXCHANGE_NAME = "fleetpass.events"
MAIN_QUEUE = "fleetpass.events.queue"
DLX_EXCHANGE = "fleetpass.events.dlx"
DLQ_QUEUE = "fleetpass.events.dlq"
MAX_RETRIES = 3

CANONICAL_EVENT_TYPES: dict[str, str] = {
    "booking.created": "BookingCreated",
    "booking.cancelled": "BookingCancelled",
    "inspection.pickup_submitted": "PickupInspectionCompleted",
    "inspection.return_submitted": "ReturnInspectionCompleted",
    "damage.detected": "DamageDetected",
    "DamageReviewRequired": "DamageReviewRequired",
    "vehicle.returned": "VehicleReturned",
    "VehicleReturned": "VehicleReturned",
    "receipt.generated": "DepositReleaseRequested",
    "receipt.reviewed": "DepositReleased",
}

ROUTING_KEY_MAP: dict[str, str] = {
    "VehicleReturned": "vehicle.returned",
    "DamageReviewRequired": "damage.review_required",
    "AiComparisonHumanReviewed": "ai_inspection.human_reviewed",
    "DigitalUnlockRequested": "digital_key.requested",
    "DigitalUnlockSucceeded": "digital_key.unlocked",
    "DigitalUnlockFailed": "digital_key.failed",
    "VehicleLocked": "digital_key.locked",
    "ManualUnlockOverride": "digital_key.override",
    "LicenceVerified": "licence.verified",
    "LicenceSubmitted": "licence.submitted",
}


def normalize_routing_key(event_type: str) -> str:
    """Return a clean dot-delimited AMQP topic routing key for domain events."""
    return ROUTING_KEY_MAP.get(event_type, event_type)


def declare_topology(channel) -> None:
    """Declare topic exchange, main queue, and dead-letter exchange/queue on a channel."""
    channel.exchange_declare(
        exchange=EXCHANGE_NAME,
        exchange_type="topic",
        durable=True,
    )
    channel.exchange_declare(
        exchange=DLX_EXCHANGE,
        exchange_type="direct",
        durable=True,
    )
    channel.queue_declare(queue=DLQ_QUEUE, durable=True)
    channel.queue_bind(
        queue=DLQ_QUEUE,
        exchange=DLX_EXCHANGE,
        routing_key="dead-letter",
    )
    channel.queue_declare(
        queue=MAIN_QUEUE,
        durable=True,
        arguments={
            "x-dead-letter-exchange": DLX_EXCHANGE,
            "x-dead-letter-routing-key": "dead-letter",
        },
    )
    channel.queue_bind(
        queue=MAIN_QUEUE,
        exchange=EXCHANGE_NAME,
        routing_key="#",
    )


def process_delivery(
    channel,
    method,
    properties,
    body: bytes,
    handler: Callable[[dict[str, Any]], None],
    max_retries: int = MAX_RETRIES,
) -> str:
    """Process one delivery synchronously with manual ACK, bounded retries, and DLQ routing."""
    headers = dict(getattr(properties, "headers", None) or {})
    retry_count = int(headers.get("x-retry-count", 0))

    try:
        decoded = json.loads(body.decode("utf-8"))
        handler(decoded)
        channel.basic_ack(delivery_tag=method.delivery_tag)
        return "acked"
    except Exception as exc:
        logger.warning(
            "Event handler failed (attempt %d/%d): %s",
            retry_count + 1,
            max_retries,
            type(exc).__name__,
        )
        if retry_count + 1 < max_retries:
            next_headers = {**headers, "x-retry-count": retry_count + 1}
            channel.basic_publish(
                exchange="",
                routing_key=MAIN_QUEUE,
                body=body,
                properties=SimpleNamespace(
                    delivery_mode=2,
                    content_type="application/json",
                    headers=next_headers,
                ),
            )
            channel.basic_ack(delivery_tag=method.delivery_tag)
            return "retried"

        channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
        return "dead-lettered"


async def declare_topology_async(
    channel: aio_pika.abc.AbstractChannel,
) -> tuple[
    aio_pika.abc.AbstractExchange,
    aio_pika.abc.AbstractQueue,
    aio_pika.abc.AbstractExchange,
    aio_pika.abc.AbstractQueue,
]:
    """Declare durable topic exchange, main queue, and dead-letter exchange/queue via aio-pika."""
    main_exchange = await channel.declare_exchange(
        EXCHANGE_NAME, ExchangeType.TOPIC, durable=True
    )
    dlx_exchange = await channel.declare_exchange(
        DLX_EXCHANGE, ExchangeType.DIRECT, durable=True
    )
    dlq_queue = await channel.declare_queue(DLQ_QUEUE, durable=True)
    await dlq_queue.bind(dlx_exchange, routing_key="dead-letter")

    main_queue = await channel.declare_queue(
        MAIN_QUEUE,
        durable=True,
        arguments={
            "x-dead-letter-exchange": DLX_EXCHANGE,
            "x-dead-letter-routing-key": "dead-letter",
        },
    )
    await main_queue.bind(main_exchange, routing_key="#")
    return main_exchange, main_queue, dlx_exchange, dlq_queue


async def process_async_delivery(
    message: aio_pika.abc.AbstractIncomingMessage,
    handler: Callable[[dict[str, Any]], Awaitable[None] | None],
    *,
    retry_exchange: aio_pika.abc.AbstractExchange | None = None,
    max_retries: int = MAX_RETRIES,
) -> str:
    """Handle one aio-pika message with manual ACK, bounded retries, and DLQ dead-lettering."""
    headers = dict(message.headers or {})
    retry_count = int(headers.get("x-retry-count", 0))

    try:
        decoded = json.loads(message.body.decode("utf-8"))
        result = handler(decoded)
        if asyncio.iscoroutine(result) or isinstance(result, Awaitable):
            await result
        await message.ack()
        return "acked"
    except Exception as exc:
        logger.warning(
            "Async RabbitMQ consumer failed (attempt %d/%d): %s",
            retry_count + 1,
            max_retries,
            type(exc).__name__,
        )
        if retry_count + 1 < max_retries and retry_exchange is not None:
            next_headers = {**headers, "x-retry-count": retry_count + 1}
            retry_msg = Message(
                body=message.body,
                delivery_mode=DeliveryMode.PERSISTENT,
                content_type="application/json",
                headers=next_headers,
                message_id=message.message_id,
            )
            await retry_exchange.publish(retry_msg, routing_key=MAIN_QUEUE)
            await message.ack()
            return "retried"

        await message.nack(requeue=False)
        return "dead-lettered"


class EventService:
    """Publishes & consumes FleetPass domain events using async aio-pika + local fallback."""

    def __init__(self, max_local_events: int = 100) -> None:
        self._local_log: deque[dict[str, Any]] = deque(maxlen=max_local_events)
        self._processed_ids: deque[str] = deque(maxlen=500)
        self._consumers: list[Callable[[dict[str, Any]], None]] = []

        self._loop_lock = Lock()
        self._broker_loop: asyncio.AbstractEventLoop | None = None
        self._broker_thread: Thread | None = None
        self._io_lock: asyncio.Lock | None = None

        self._conn: aio_pika.abc.AbstractRobustConnection | None = None
        self._channel: aio_pika.abc.AbstractRobustChannel | None = None
        self._exchange: aio_pika.abc.AbstractExchange | None = None
        self._main_queue: aio_pika.abc.AbstractQueue | None = None
        self._dlq_queue: aio_pika.abc.AbstractQueue | None = None
        self._consumer_tag: str | None = None
        self._broker_url_cached: str = ""

        self._published_count = 0
        self._consumed_count = 0
        self._dlq_count = 0
        self._last_consumed_at: str | None = None
        self._last_error: str | None = None

    def register_consumer(self, handler: Callable[[dict[str, Any]], None]) -> None:
        if handler not in self._consumers:
            self._consumers.append(handler)

    def dispatch_event(self, event: dict[str, Any]) -> bool:
        """Execute registered domain consumers once per unique event_id (idempotent)."""
        event_id = str(event.get("event_id") or "")
        if event_id and event_id in self._processed_ids:
            logger.info("Duplicate event skipped idempotently: %s", event_id)
            return False
        if event_id:
            self._processed_ids.append(event_id)

        for consumer in self._consumers:
            try:
                consumer(event)
            except Exception as exc:
                logger.warning(
                    "Local event consumer error (%s): %s",
                    event.get("event_type"),
                    type(exc).__name__,
                )
        return True

    def _ensure_broker_loop(self) -> asyncio.AbstractEventLoop:
        """Lazily start a dedicated asyncio loop thread for persistent aio-pika connections."""
        with self._loop_lock:
            if (
                self._broker_loop is not None
                and self._broker_thread is not None
                and self._broker_thread.is_alive()
            ):
                return self._broker_loop

            loop = asyncio.new_event_loop()
            ready = Lock()
            ready.acquire()

            def _runner() -> None:
                asyncio.set_event_loop(loop)
                self._io_lock = asyncio.Lock()
                ready.release()
                loop.run_forever()

            thread = Thread(target=_runner, name="fleetpass-rabbitmq-loop", daemon=True)
            thread.start()
            ready.acquire()
            ready.release()
            self._broker_loop = loop
            self._broker_thread = thread
            return loop

    def _run_on_broker_loop(self, coro: Awaitable[Any], timeout: float = 8.0) -> Any:
        loop = self._ensure_broker_loop()
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        return future.result(timeout=timeout)

    async def _await_on_broker_loop(self, coro: Awaitable[Any], timeout: float = 8.0) -> Any:
        loop = self._ensure_broker_loop()
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        return await asyncio.wait_for(asyncio.wrap_future(future), timeout=timeout)

    async def _close_broker_handles_async(self) -> None:
        if self._main_queue is not None and self._consumer_tag:
            try:
                await self._main_queue.cancel(self._consumer_tag)
            except Exception:
                pass
        self._consumer_tag = None
        if self._channel is not None and not self._channel.is_closed:
            try:
                await self._channel.close()
            except Exception:
                pass
        if self._conn is not None and not self._conn.is_closed:
            try:
                await self._conn.close()
            except Exception:
                pass
        self._channel = None
        self._conn = None
        self._exchange = None
        self._main_queue = None
        self._dlq_queue = None

    async def _ensure_broker_ready_async(self, *, start_consumer: bool = False) -> bool:
        settings = get_settings()
        if not settings.is_rabbitmq_configured:
            return False

        url = settings.rabbitmq_url.strip()
        if self._io_lock is None:
            self._io_lock = asyncio.Lock()

        async with self._io_lock:
            if (
                self._conn is not None
                and not self._conn.is_closed
                and self._channel is not None
                and not self._channel.is_closed
                and self._exchange is not None
                and self._main_queue is not None
                and self._broker_url_cached == url
            ):
                if start_consumer and self._consumer_tag is None:
                    self._consumer_tag = await self._main_queue.consume(
                        self._handle_incoming_message, no_ack=False
                    )
                return True

            if self._broker_url_cached and self._broker_url_cached != url:
                await self._close_broker_handles_async()

            self._conn = await aio_pika.connect_robust(
                url,
                timeout=8.0,
                happy_eyeballs_delay=0.25,
                reconnect_interval=5.0,
                client_properties={"connection_name": "fleetpass-backend"},
            )
            self._channel = await self._conn.channel(publisher_confirms=True)
            await self._channel.set_qos(prefetch_count=10)
            (
                self._exchange,
                self._main_queue,
                _dlx,
                self._dlq_queue,
            ) = await declare_topology_async(self._channel)
            self._broker_url_cached = url
            self._last_error = None

            if start_consumer and self._consumer_tag is None:
                self._consumer_tag = await self._main_queue.consume(
                    self._handle_incoming_message, no_ack=False
                )
            return True

    async def _handle_incoming_message(
        self, message: aio_pika.abc.AbstractIncomingMessage
    ) -> None:
        default_exchange = self._channel.default_exchange if self._channel else None
        outcome = await process_async_delivery(
            message,
            self._consume_decoded_event,
            retry_exchange=default_exchange,
            max_retries=MAX_RETRIES,
        )
        if outcome == "acked":
            self._consumed_count += 1
            self._last_consumed_at = datetime.now(timezone.utc).isoformat()
        elif outcome == "dead-lettered":
            self._dlq_count += 1

    def _consume_decoded_event(self, event: dict[str, Any]) -> None:
        self.dispatch_event(event)

    async def start(self) -> bool:
        """Connect to RabbitMQ and start the durable background consumer if configured."""
        settings = get_settings()
        if not settings.is_rabbitmq_configured:
            return False
        try:
            ready = await self._await_on_broker_loop(
                self._ensure_broker_ready_async(start_consumer=True), timeout=10.0
            )
            if ready:
                logger.info(
                    "RabbitMQ connected (exchange=%s queue=%s consumer_active=%s)",
                    EXCHANGE_NAME,
                    MAIN_QUEUE,
                    bool(self._consumer_tag),
                )
            return bool(ready)
        except Exception as exc:
            self._last_error = type(exc).__name__
            logger.warning("RabbitMQ startup skipped (%s); fallback active.", self._last_error)
            return False

    async def stop(self) -> None:
        """Close RabbitMQ consumer, channel, and robust connection gracefully."""
        if self._broker_loop is not None and self._broker_loop.is_running():
            try:
                await self._await_on_broker_loop(
                    self._close_broker_handles_async(), timeout=5.0
                )
            except Exception as exc:
                logger.warning("RabbitMQ shutdown error: %s", type(exc).__name__)
            with self._loop_lock:
                if self._broker_loop is not None:
                    self._broker_loop.call_soon_threadsafe(self._broker_loop.stop)
                if self._broker_thread is not None:
                    self._broker_thread.join(timeout=2.0)
                self._broker_loop = None
                self._broker_thread = None

    def _build_event_envelope(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        event_id: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        canonical_type = CANONICAL_EVENT_TYPES.get(event_type, event_type)
        routing_key = normalize_routing_key(event_type)
        event = {
            "event_id": event_id or str(uuid.uuid4()),
            "event_type": event_type,
            "canonical_event": canonical_type,
            "routing_key": routing_key,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            "payload": payload,
            "broker_persisted": False,
            "transport": "local-event-log",
        }
        return event, routing_key

    async def _publish_to_broker_async(
        self, event: dict[str, Any], routing_key: str
    ) -> bool:
        ready = await self._ensure_broker_ready_async(start_consumer=False)
        if not ready or self._exchange is None:
            return False

        msg = Message(
            body=json.dumps(event, default=str).encode("utf-8"),
            delivery_mode=DeliveryMode.PERSISTENT,
            content_type="application/json",
            message_id=event["event_id"],
            timestamp=datetime.now(timezone.utc),
            headers={"canonical_event": event["canonical_event"]},
        )
        await self._exchange.publish(msg, routing_key=routing_key)
        self._published_count += 1
        self._last_error = None
        return True

    async def publish_async(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        event_id: str | None = None,
    ) -> dict[str, Any]:
        """Publish an event asynchronously via aio-pika, falling back cleanly if unavailable."""
        event, routing_key = self._build_event_envelope(
            event_type, payload, event_id=event_id
        )
        settings = get_settings()
        if settings.is_rabbitmq_configured:
            try:
                ok = await self._await_on_broker_loop(
                    self._publish_to_broker_async(event, routing_key), timeout=8.0
                )
                if ok:
                    event["broker_persisted"] = True
                    event["transport"] = "rabbitmq"
            except Exception as exc:
                self._last_error = type(exc).__name__
                logger.warning(
                    "RabbitMQ publish failed (%s); recorded locally only: %s",
                    event_type,
                    self._last_error,
                )

        self._local_log.appendleft(event)
        self.dispatch_event(event)
        return event

    def publish(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        event_id: str | None = None,
    ) -> dict[str, Any]:
        """Publish an event via aio-pika broker loop (or local-event-log fallback)."""
        event, routing_key = self._build_event_envelope(
            event_type, payload, event_id=event_id
        )
        settings = get_settings()
        if settings.is_rabbitmq_configured:
            try:
                ok = self._run_on_broker_loop(
                    self._publish_to_broker_async(event, routing_key), timeout=8.0
                )
                if ok:
                    event["broker_persisted"] = True
                    event["transport"] = "rabbitmq"
            except Exception as exc:
                self._last_error = type(exc).__name__
                logger.warning(
                    "RabbitMQ publish failed (%s); recorded locally only: %s",
                    event_type,
                    self._last_error,
                )

        self._local_log.appendleft(event)
        self.dispatch_event(event)
        logger.info(
            "Event %s (%s) transport=%s persisted=%s",
            event_type,
            event["canonical_event"],
            event["transport"],
            event["broker_persisted"],
        )
        return event

    async def _consume_once_broker_async(
        self,
        handler: Callable[[dict[str, Any]], Awaitable[None] | None],
        *,
        queue_name: str = MAIN_QUEUE,
        timeout: float = 3.0,
    ) -> str:
        ready = await self._ensure_broker_ready_async(start_consumer=False)
        if not ready or self._channel is None:
            return "unconfigured"
        queue = self._main_queue if queue_name == MAIN_QUEUE else await self._channel.get_queue(queue_name)
        if queue is None:
            return "empty"
        message = await queue.get(fail=False, timeout=timeout)
        if message is None:
            return "empty"
        outcome = await process_async_delivery(
            message,
            handler,
            retry_exchange=self._channel.default_exchange,
            max_retries=MAX_RETRIES,
        )
        if outcome == "acked":
            self._consumed_count += 1
            self._last_consumed_at = datetime.now(timezone.utc).isoformat()
        elif outcome == "dead-lettered":
            self._dlq_count += 1
        return outcome

    async def consume_once_async(
        self,
        handler: Callable[[dict[str, Any]], Awaitable[None] | None],
        *,
        queue_name: str = MAIN_QUEUE,
        timeout: float = 3.0,
    ) -> str | None:
        """Pull and process one message from RabbitMQ asynchronously."""
        settings = get_settings()
        if not settings.is_rabbitmq_configured:
            return None
        return await self._await_on_broker_loop(
            self._consume_once_broker_async(handler, queue_name=queue_name, timeout=timeout),
            timeout=timeout + 5.0,
        )

    def consume_once(
        self,
        handler: Callable[[dict[str, Any]], Awaitable[None] | None],
        *,
        queue_name: str = MAIN_QUEUE,
        timeout: float = 3.0,
    ) -> str | None:
        """Pull and process one message from RabbitMQ synchronously."""
        settings = get_settings()
        if not settings.is_rabbitmq_configured:
            return None
        return self._run_on_broker_loop(
            self._consume_once_broker_async(handler, queue_name=queue_name, timeout=timeout),
            timeout=timeout + 5.0,
        )

    async def _ping_broker_async(self) -> dict[str, Any]:
        ready = await self._ensure_broker_ready_async(start_consumer=False)
        connected = bool(
            ready
            and self._conn is not None
            and not self._conn.is_closed
            and self._channel is not None
            and not self._channel.is_closed
        )
        return {
            "configured": True,
            "connected": connected,
            "mode": "rabbitmq",
            "status": "connected" if connected else "unreachable",
            "exchange": EXCHANGE_NAME,
            "queue": MAIN_QUEUE,
            "dlq": DLQ_QUEUE,
            "consumer_active": bool(self._consumer_tag and connected),
            "published_count": self._published_count,
            "consumed_count": self._consumed_count,
            "dlq_count": self._dlq_count,
            "last_consumed_at": self._last_consumed_at,
        }

    def ping(self) -> dict[str, Any]:
        """Return safe RabbitMQ connection and consumer status without exposing URLs or secrets."""
        settings = get_settings()
        if not settings.is_rabbitmq_configured:
            return {
                "configured": False,
                "connected": False,
                "mode": "local-event-log",
                "status": "unconfigured",
                "consumer_active": False,
                "published_count": self._published_count,
                "consumed_count": self._consumed_count,
                "dlq_count": self._dlq_count,
            }
        try:
            return self._run_on_broker_loop(self._ping_broker_async(), timeout=8.0)
        except Exception as exc:
            self._last_error = type(exc).__name__
            logger.warning("RabbitMQ ping failed: %s", self._last_error)
            return {
                "configured": True,
                "connected": False,
                "mode": "rabbitmq",
                "status": "unreachable",
                "error": self._last_error,
                "exchange": EXCHANGE_NAME,
                "queue": MAIN_QUEUE,
                "dlq": DLQ_QUEUE,
                "consumer_active": False,
                "published_count": self._published_count,
                "consumed_count": self._consumed_count,
                "dlq_count": self._dlq_count,
            }

    def recent_events(self, limit: int = 25) -> list[dict[str, Any]]:
        return list(self._local_log)[:limit]


event_service = EventService()


def _default_notification_consumer(event: dict[str, Any]) -> None:
    """Propagate critical domain events into Fleet Manager / Customer notification feeds."""
    from app.services.notification_service import notification_service

    etype = event.get("canonical_event") or event.get("event_type")
    payload = event.get("payload") or {}
    if etype in {"DamageDetected", "DamageReviewRequired", "DigitalUnlockFailed"}:
        notification_service.push(
            target_role="fleet_manager",
            event_type=etype,
            title=f"Attention Needed: {etype}",
            message=str(payload.get("summary") or payload.get("reason") or etype),
            user_id=payload.get("user_id"),
        )
    elif etype in {
        "VehicleUnlocked",
        "DepositReleaseRequested",
        "DepositReleased",
        "LicenceVerified",
    }:
        notification_service.push(
            target_role="customer",
            event_type=etype,
            title=etype,
            message=str(payload.get("summary") or f"Workflow event {etype} recorded."),
            user_id=payload.get("user_id"),
        )


event_service.register_consumer(_default_notification_consumer)
