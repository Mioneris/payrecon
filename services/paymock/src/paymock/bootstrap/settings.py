"""Process settings, composed from kit sections that read the platform environment convention.

``Settings`` is what every role reads. A role reads the rest itself when it starts — the API its ``ApiSettings``,
the worker its ``WorkerSettings``, the scheduler ``NatsSettings`` — so no process depends on variables it never uses:
the API neither talks to NATS nor holds the webhook secret.
"""

import uuid
from dataclasses import dataclass
from typing import Annotated

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from kit.settings import HttpSettings, LoggingSettings, NatsSettings, PostgresSettings, from_env
from paymock.domain.deliveries import DEFAULT_RETRY_DELAYS_S, RetrySchedule


class MerchantSettings(BaseSettings):
    """The one merchant of the operator: configuration, not a row (B14). The dev compose sets dev values."""

    model_config = SettingsConfigDict(env_prefix="PAYMOCK_MERCHANT_", extra="ignore")

    id: uuid.UUID
    api_key: SecretStr = Field(min_length=1)


class PaymentSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PAYMOCK_PAYMENT_", extra="ignore")

    # How long a payment can be paid (assumption: half an hour); the qa stand sets seconds.
    ttl_s: int = Field(default=1_800, ge=1)


class MerchantWebhookSettings(BaseSettings):
    """Where the merchant takes webhooks and the secret they are signed with (the worker only)."""

    model_config = SettingsConfigDict(env_prefix="PAYMOCK_MERCHANT_WEBHOOK_", extra="ignore")

    url: AnyHttpUrl
    secret: SecretStr = Field(min_length=16)


class WebhookDeliverySettings(BaseSettings):
    """Timeouts and retries of a delivery (B8: assumptions, not checked with a source); the qa stand sets seconds."""

    model_config = SettingsConfigDict(env_prefix="PAYMOCK_WEBHOOK_", extra="ignore")

    timeout_s: float = Field(default=5.0, gt=0)
    connect_timeout_s: float = Field(default=2.0, gt=0)
    # Pauses after attempts 1..n as a JSON list; one attempt more than pauses.
    retry_delays_s: tuple[Annotated[int, Field(ge=1)], ...] = DEFAULT_RETRY_DELAYS_S

    def schedule(self) -> RetrySchedule:
        return RetrySchedule(delays_s=self.retry_delays_s)


@dataclass(frozen=True, slots=True)
class Settings:
    """Every role: the database and logging."""

    postgres: PostgresSettings
    logging: LoggingSettings


@dataclass(frozen=True, slots=True)
class ApiSettings:
    """The API role only: the listener, the merchant and its payments; the retry schedule the journal shows."""

    http: HttpSettings
    merchant: MerchantSettings
    payment: PaymentSettings
    delivery: WebhookDeliverySettings


@dataclass(frozen=True, slots=True)
class WorkerSettings:
    """The worker role only: the task stream, the merchant's webhook endpoint, timeouts and retries."""

    nats: NatsSettings
    webhook: MerchantWebhookSettings
    delivery: WebhookDeliverySettings


def load_settings() -> Settings:
    return Settings(postgres=from_env(PostgresSettings), logging=from_env(LoggingSettings))


def load_api_settings() -> ApiSettings:
    return ApiSettings(
        http=from_env(HttpSettings),
        merchant=from_env(MerchantSettings),
        payment=from_env(PaymentSettings),
        delivery=from_env(WebhookDeliverySettings),
    )


def load_worker_settings() -> WorkerSettings:
    return WorkerSettings(
        nats=from_env(NatsSettings),
        webhook=from_env(MerchantWebhookSettings),
        delivery=from_env(WebhookDeliverySettings),
    )
