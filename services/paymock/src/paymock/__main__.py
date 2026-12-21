"""Process entrypoint: ``python -m paymock <role>``. One image, the role picks what the process runs."""

import sys
from enum import StrEnum

import uvicorn

from kit.logging import configure_logging
from paymock.bootstrap.container import SERVICE
from paymock.bootstrap.http import create_app
from paymock.bootstrap.settings import load_api_settings, load_settings


class Role(StrEnum):
    API = "api"


def main(argv: list[str]) -> None:
    role = Role(argv[1]) if len(argv) > 1 else Role.API
    settings = load_settings()
    configure_logging(service=f"{SERVICE}-{role}", level=settings.logging.level)
    match role:
        case Role.API:
            api = load_api_settings()
            uvicorn.run(
                create_app(settings, api),
                host=api.http.host,
                port=api.http.port,
                timeout_keep_alive=api.http.keep_alive_s,
                log_config=None,
                access_log=False,
            )


if __name__ == "__main__":
    main(sys.argv)
