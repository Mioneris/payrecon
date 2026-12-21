"""Process settings, composed from kit sections that read the platform environment convention.

``Settings`` is what every role reads. A role reads the rest itself when it starts — the API its ``ApiSettings`` —
so no process depends on variables it never uses.
"""

from dataclasses import dataclass

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from kit.settings import HttpSettings, LoggingSettings, PostgresSettings, from_env


class DemoAuthSettings(BaseSettings):
    """Tokens of the demo sign-in. The signing key is not a setting: the API generates it in memory (D-0013).

    Every field has a default, so a clean clone starts without an environment.
    """

    model_config = SettingsConfigDict(env_prefix="DEMO_AUTH_", extra="ignore")

    issuer: str = "payrecon-shop"
    audience: str = "payrecon-shop"
    token_ttl_s: int = Field(default=86_400, ge=1)
    leeway_s: int = Field(default=10, ge=0)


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


@dataclass(frozen=True, slots=True)
class Settings:
    """Every role: the database and logging."""

    postgres: PostgresSettings
    logging: LoggingSettings


@dataclass(frozen=True, slots=True)
class ApiSettings:
    """The API role only: the listener, the demo sign-in, the payment operator and its webhook."""

    http: HttpSettings
    demo_auth: DemoAuthSettings
    operator: OperatorSettings
    operator_webhook: OperatorWebhookSettings


def load_settings() -> Settings:
    return Settings(postgres=from_env(PostgresSettings), logging=from_env(LoggingSettings))


def load_api_settings() -> ApiSettings:
    return ApiSettings(
        http=from_env(HttpSettings),
        demo_auth=from_env(DemoAuthSettings),
        operator=from_env(OperatorSettings),
        operator_webhook=from_env(OperatorWebhookSettings),
    )
