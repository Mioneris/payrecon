"""Process entrypoint: ``python -m shop <role>``. One image, the role picks what the process runs."""

import sys
from enum import StrEnum
from typing import Final

import uvicorn

from kit.logging import configure_logging
from kit.messaging.process import run_until_signal
from shop.bootstrap import processes
from shop.bootstrap.container import SERVICE
from shop.bootstrap.http import create_app_from_env
from shop.bootstrap.settings import load_api_settings, load_scheduler_settings, load_settings, load_worker_settings

# uvicorn takes workers only with an import string; each worker calls the factory itself.
APP_FACTORY: Final = f"{create_app_from_env.__module__}:{create_app_from_env.__qualname__}"


class Role(StrEnum):
    API = "api"
    WORKER = "worker"
    SCHEDULER = "scheduler"


def main(argv: list[str]) -> None:
    role = Role(argv[1]) if len(argv) > 1 else Role.API
    settings = load_settings()
    configure_logging(service=f"{SERVICE}-{role}", level=settings.logging.level)
    match role:
        case Role.API:
            # Read here as well: a bad environment stops the process before any worker is spawned.
            api = load_api_settings()
            uvicorn.run(
                APP_FACTORY,
                factory=True,
                workers=api.http.workers,
                host=api.http.host,
                port=api.http.port,
                timeout_keep_alive=api.http.keep_alive_s,
                log_config=None,
                access_log=False,
            )
        case Role.WORKER:
            run_until_signal(processes.worker(settings, load_worker_settings()))
        case Role.SCHEDULER:
            run_until_signal(processes.scheduler(load_scheduler_settings()))


if __name__ == "__main__":
    main(sys.argv)
