"""Process settings, composed from kit sections that read the platform environment convention.

``Settings`` is what every role reads. A role reads the rest itself when it starts — the API its ``ApiSettings``, the
worker its ``WorkerSettings``, the scheduler its ``SchedulerSettings`` — so no process depends on variables it never
uses.
"""

import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Final

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from kit.settings import HttpSettings, LoggingSettings, NatsSettings, PostgresSettings, from_env
from shop.application.use_cases.reconciliation import ReconciliationPolicy

_ED25519_SEED: Final = re.compile(r"[0-9a-fA-F]{64}")


class DemoAuthSettings(BaseSettings):
    """Tokens of the demo sign-in and the key they are signed with (D-0043).

    The key is the 32-byte Ed25519 seed in hex, one for every worker and replica of the API, so a token signed by one
    is accepted by all and survives a restart. No default: the dev compose sets a dev value, elsewhere the process
    refuses to start without one. The rest has defaults.
    """

    # A refused value is not echoed: the error would print the secret to the log.
    model_config = SettingsConfigDict(env_prefix="DEMO_AUTH_", extra="ignore", hide_input_in_errors=True)

    signing_seed: SecretStr
    issuer: str = "payrecon-shop"
    audience: str = "payrecon-shop"
    token_ttl_s: int = Field(default=86_400, ge=1)
    leeway_s: int = Field(default=10, ge=0)

    @field_validator("signing_seed")
    @classmethod
    def _seed_is_32_bytes_in_hex(cls, value: SecretStr) -> SecretStr:
        if not _ED25519_SEED.fullmatch(value.get_secret_value()):
            msg = "must be the 32-byte Ed25519 seed as 64 hex characters"
            raise ValueError(msg)
        return value


class OperatorSettings(BaseSettings):
    """The payment operator the shop is a merchant of (paymock): where it is and the shop's key.

    No defaults: the key is the operator's and the dev compose sets it. Timeouts are an assumption (as paymock's
    delivery, B8), not checked with a source.
    """

    model_config = SettingsConfigDict(env_prefix="OPERATOR_", extra="ignore")

    api_url: AnyHttpUrl
    api_key: SecretStr = Field(min_length=1)
    timeout_s: float = Field(default=5.0, gt=0)
    connect_timeout_s: float = Field(default=2.0, gt=0)


class OperatorWebhookSettings(BaseSettings):
    """The secret the operator signs its webhook with: only the role that receives it reads it."""

    model_config = SettingsConfigDict(env_prefix="OPERATOR_", extra="ignore")

    webhook_secret: SecretStr = Field(min_length=16)


class PanelSettings(BaseSettings):
    """The key of the shop's panel (D-0033): a Bearer secret, as paymock's merchant key. The dev compose sets it."""

    model_config = SettingsConfigDict(env_prefix="SHOP_PANEL_", extra="ignore")

    key: SecretStr = Field(min_length=16)


class ReconciliationSettings(BaseSettings):
    """How the reconciliation reads the operator's feed (B8: assumptions with numbers, not checked with a source).

    A minute between scheduled runs closes a lost webhook within about 70 s; ten seconds of grace let a live delivery
    (paymock's dispatcher, 1 s, and its first attempt, up to 7 s) credit by itself. The overlap is one page; ten pages
    bound a run, as paymock's dispatcher bounds its batches; the lease outlives ten pages at the operator's timeout.
    The qa stand narrows the interval and the grace.
    """

    model_config = SettingsConfigDict(env_prefix="SHOP_RECONCILIATION_", extra="ignore")

    interval_s: int = Field(default=60, ge=1)
    grace_s: int = Field(default=10, ge=0)
    overlap: int = Field(default=100, ge=0)
    page_size: int = Field(default=100, ge=1, le=100)
    max_pages: int = Field(default=10, ge=1)
    lease_s: int = Field(default=300, ge=1)

    def policy(self) -> ReconciliationPolicy:
        return ReconciliationPolicy(
            grace=timedelta(seconds=self.grace_s),
            overlap=self.overlap,
            page_size=self.page_size,
            max_pages=self.max_pages,
            lease=timedelta(seconds=self.lease_s),
        )


class InboxSettings(BaseSettings):
    """Purge of the inbox marks (D-0030): the kit's defaults for a consumer, every five minutes."""

    model_config = SettingsConfigDict(env_prefix="SHOP_INBOX_", extra="ignore")

    retention_days: int = Field(default=14, ge=1)
    purge_batch: int = Field(default=1000, ge=1)
    purge_interval_s: int = Field(default=300, ge=1)


@dataclass(frozen=True, slots=True)
class Settings:
    """Every role: the database and logging."""

    postgres: PostgresSettings
    logging: LoggingSettings


@dataclass(frozen=True, slots=True)
class ApiSettings:
    """The API role only: the listener, the demo sign-in, the operator and its webhook, the panel and its runs."""

    http: HttpSettings
    demo_auth: DemoAuthSettings
    operator: OperatorSettings
    operator_webhook: OperatorWebhookSettings
    panel: PanelSettings
    reconciliation: ReconciliationSettings


@dataclass(frozen=True, slots=True)
class WorkerSettings:
    """The worker role only: the task stream, the operator's feed, the scheduled runs and the purge."""

    nats: NatsSettings
    operator: OperatorSettings
    reconciliation: ReconciliationSettings
    inbox: InboxSettings


@dataclass(frozen=True, slots=True)
class SchedulerSettings:
    """The scheduler role only: the task stream and the intervals it kicks the tasks by."""

    nats: NatsSettings
    reconciliation: ReconciliationSettings
    inbox: InboxSettings


def load_settings() -> Settings:
    return Settings(postgres=from_env(PostgresSettings), logging=from_env(LoggingSettings))


def load_api_settings() -> ApiSettings:
    return ApiSettings(
        http=from_env(HttpSettings),
        demo_auth=from_env(DemoAuthSettings),
        operator=from_env(OperatorSettings),
        operator_webhook=from_env(OperatorWebhookSettings),
        panel=from_env(PanelSettings),
        reconciliation=from_env(ReconciliationSettings),
    )


def load_worker_settings() -> WorkerSettings:
    return WorkerSettings(
        nats=from_env(NatsSettings),
        operator=from_env(OperatorSettings),
        reconciliation=from_env(ReconciliationSettings),
        inbox=from_env(InboxSettings),
    )


def load_scheduler_settings() -> SchedulerSettings:
    return SchedulerSettings(
        nats=from_env(NatsSettings), reconciliation=from_env(ReconciliationSettings), inbox=from_env(InboxSettings)
    )
