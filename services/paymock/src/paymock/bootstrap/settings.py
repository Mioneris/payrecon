"""Process settings, composed from kit sections that read the platform environment convention.

``Settings`` is what every role reads. A role reads the rest itself when it starts — the API its ``ApiSettings`` —
so no process depends on variables it never uses.
"""

import uuid
from dataclasses import dataclass

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from kit.settings import HttpSettings, LoggingSettings, PostgresSettings, from_env


class MerchantSettings(BaseSettings):
    """The one merchant of the operator: configuration, not a row (B14). The dev compose sets dev values."""

    model_config = SettingsConfigDict(env_prefix="PAYMOCK_MERCHANT_", extra="ignore")

    id: uuid.UUID
    api_key: SecretStr = Field(min_length=1)


class PaymentSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PAYMOCK_PAYMENT_", extra="ignore")

    # How long a payment can be paid (assumption: half an hour); the qa stand sets seconds.
    ttl_s: int = Field(default=1_800, ge=1)


@dataclass(frozen=True, slots=True)
class Settings:
    """Every role: the database and logging."""

    postgres: PostgresSettings
    logging: LoggingSettings


@dataclass(frozen=True, slots=True)
class ApiSettings:
    """The API role only: the listener, the merchant and its payments."""

    http: HttpSettings
    merchant: MerchantSettings
    payment: PaymentSettings


def load_settings() -> Settings:
    return Settings(postgres=from_env(PostgresSettings), logging=from_env(LoggingSettings))


def load_api_settings() -> ApiSettings:
    return ApiSettings(
        http=from_env(HttpSettings), merchant=from_env(MerchantSettings), payment=from_env(PaymentSettings)
    )
