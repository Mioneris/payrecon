"""Settings sections shared by services, read from the platform's environment convention.

The deploy chart (``charts/microservice``, helper ``ms.datastoreEnv``) hands every service the same flat variables:
``POSTGRES_HOST/PORT/USER/PASSWORD/DB``, ``REDIS_HOST/PORT/DB``, ``NATS_HOST/PORT``. Each section here is its own
``BaseSettings`` with that prefix, so the names match the chart exactly and no service invents its own spelling.

A service composes the sections it needs explicitly in bootstrap::

    @dataclass(frozen=True, slots=True)
    class Settings:
        postgres: PostgresSettings
        redis: RedisSettings

    def load_settings() -> Settings:
        return Settings(postgres=from_env(PostgresSettings), redis=from_env(RedisSettings))

A field without a default is required: the process refuses to start instead of running with a guessed value.
Secrets are ``SecretStr``. Unknown variables are ignored: the pod environment is shared by many concerns.
"""

from datetime import timedelta
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def _seconds(value: object) -> object:
    # The environment is text: "900" is read as 900 seconds, which pydantic's own timedelta parsing refuses.
    return timedelta(seconds=int(value)) if isinstance(value, str | int) else value


Seconds = Annotated[timedelta, BeforeValidator(_seconds)]
"""A duration given in the environment as a whole number of seconds: ``ORDERS_STOCK_WAIT_S=900``.

The variable keeps its technical unit, the field its business name: ``stock_wait: Seconds``.
"""


def from_env[S: BaseSettings](section: type[S]) -> S:
    """Instantiate a section from the process environment (fields are populated by pydantic-settings)."""
    return section()  # pyright: ignore[reportCallIssue] - required fields come from the environment


class PostgresSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="POSTGRES_", extra="ignore")

    host: str
    port: int = 5432
    db: str
    user: str
    password: SecretStr
    pool_size: int = Field(default=10, ge=1)
    max_overflow: int = Field(default=10, ge=0)
    # How long a unit of work waits for a free connection of the pool; past it an HTTP request gets 503 overloaded
    # (kit.http.errors). Below HTTP_READ_TIMEOUT_S, so a read gets that answer, not 504; above lock_timeout_ms, so a
    # connection held by a statement waiting for a lock is not enough to refuse.
    pool_timeout_s: float = Field(default=5.0, gt=0)
    statement_timeout_ms: int = Field(default=15_000, ge=1)
    # How long a statement waits for rows another transaction holds; past it the unit of work gives up as busy
    # (503 + Retry-After) instead of queueing behind a hot row. A service sets it lower where an answer has a
    # deadline (a bid: under a second), consumers keep the default — their refusal is just retried.
    lock_timeout_ms: int = Field(default=2_000, ge=1)
    connect_timeout_s: float = Field(default=5.0, gt=0)


class RedisSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REDIS_", extra="ignore")

    host: str
    port: int = 6379
    db: int = Field(default=0, ge=0)
    password: SecretStr | None = None
    # Every authenticated request reads its revocation mark, so a burst of requests is a burst of Redis commands.
    # Past this many connections a command waits for a free one; past the timeout it is refused. redis-py's own pool
    # refuses at once (MaxConnectionsError at 100) — under load that turned a busy moment into 500s.
    max_connections: int = Field(default=100, ge=1)
    pool_timeout_s: float = Field(default=2.0, gt=0)


class NatsSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NATS_", extra="ignore")

    host: str
    port: int = 4222
    # PubAck wait for relay publishes; also bounds how long the relay keeps its claim transaction open.
    publish_timeout_s: float = Field(default=2.0, gt=0)

    @property
    def servers(self) -> list[str]:
        return [f"nats://{self.host}:{self.port}"]


class RelaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RELAY_", extra="ignore")

    batch_size: int = Field(default=100, ge=1)
    # Fallback when a commit notification is lost (LISTEN connection down): the longest delay of an event.
    poll_interval_s: float = Field(default=5.0, gt=0)
    # Sent events are kept this long for investigation, then purged in batches.
    retention_days: int = Field(default=7, ge=1)
    purge_batch: int = Field(default=1000, ge=1)
    purge_interval_s: float = Field(default=300.0, gt=0)


class ConsumerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CONSUMER_", extra="ignore")

    # Inbox marks outlive any redelivery of their event by far, then are purged in batches.
    inbox_retention_days: int = Field(default=14, ge=1)
    purge_batch: int = Field(default=1000, ge=1)
    purge_interval_s: float = Field(default=300.0, gt=0)


class AuthSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AUTH_", extra="ignore")

    issuer: str
    audience: str
    # kid -> Ed25519 public key in PEM, given as JSON. Several keys at once allow rotation without downtime.
    public_keys: dict[str, str] = Field(min_length=1)
    leeway_s: int = Field(default=10, ge=0)


class HttpSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HTTP_", extra="ignore")

    host: str = "0.0.0.0"  # noqa: S104 - the container listens on all interfaces
    port: int = 8000
    # Explicit origins only: "*" together with credentials is never allowed.
    cors_origins: list[str] = Field(default_factory=list[str])
    # Requests one worker serves at once; past it a request is refused at once with 503 instead of queueing. Equal to
    # the Redis pool (REDIS_MAX_CONNECTIONS): the refusal comes before a starved pool turns requests into 500s.
    max_in_flight: int = Field(default=100, ge=1)
    # Processes of the API role (uvicorn workers on one socket). Each has its own max_in_flight and its own database
    # pool, so the role holds up to workers x (pool_size + max_overflow) connections.
    workers: int = Field(default=1, ge=1)
    # A GET or HEAD that has not started its answer by then gets 504; a write is never cut off.
    read_timeout_s: float = Field(default=10.0, gt=0)
    # Idle keep-alive kept above the ingress upstream keep-alive (60 s by default): otherwise the proxy reuses a
    # connection the server has just closed and the client gets a 502.
    keep_alive_s: int = Field(default=75, ge=1)
    # A longer request body is refused with 413: a body is held in memory whole, and it is read before the token is
    # checked. A service whose own contract allows longer bodies declares its own default.
    max_body_bytes: int = Field(default=64 * 1024, ge=1)


class LoggingSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LOG_", extra="ignore")

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
