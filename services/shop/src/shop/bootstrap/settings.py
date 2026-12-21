"""Process settings, composed from kit sections that read the platform environment convention.

``Settings`` is what every role reads. A role reads the rest itself when it starts — the API its ``ApiSettings`` —
so no process depends on variables it never uses.
"""

from dataclasses import dataclass

from pydantic import Field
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


@dataclass(frozen=True, slots=True)
class Settings:
    """Every role: the database and logging."""

    postgres: PostgresSettings
    logging: LoggingSettings


@dataclass(frozen=True, slots=True)
class ApiSettings:
    """The API role only: the listener and the demo sign-in."""

    http: HttpSettings
    demo_auth: DemoAuthSettings


def load_settings() -> Settings:
    return Settings(postgres=from_env(PostgresSettings), logging=from_env(LoggingSettings))


def load_api_settings() -> ApiSettings:
    return ApiSettings(http=from_env(HttpSettings), demo_auth=from_env(DemoAuthSettings))
