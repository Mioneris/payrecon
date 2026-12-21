#!/bin/sh
# Acceptance of payrecon in one command, on a host with Docker and compose only (D-0007, D-0041):
#   tests/acceptance/run.sh          the stand, the suite, then a real restart of shop-api while a webhook is due
# The compose project, image tag and ports come from .env and the environment, as for `docker compose` itself.
# The last line is `acceptance: PASS` or `acceptance: FAIL`; the exit code is non-zero on any failure.
set -eu
cd "$(dirname "$0")/../.."

phase() {
    # One phase of `python -m restart` in the acceptance container: its state line goes to stdout.
    docker compose --profile acceptance run --rm -T "$@"
}

restart_scenario() {
    # `set -e` does not hold inside a function called from `||`: every step checks itself.
    echo "== restart of shop-api while the operator delivers (D-0041)" >&2
    state=$(phase acceptance python -m restart arrange) || return 1
    docker compose stop shop-api || return 1
    # --no-deps: without it compose would start the stopped shop for the run's dependencies.
    state=$(phase --no-deps acceptance python -m restart confirm "$state") || return 1
    docker compose up -d --wait --no-deps shop-api || return 1
    phase acceptance python -m restart verify "$state" >/dev/null || return 1
}

# Whatever happens, the shop is left running.
trap 'docker compose up -d --wait --no-deps shop-api >/dev/null 2>&1 || true' EXIT
trap 'exit 130' INT TERM

status=0
if ! docker compose up -d --build --wait; then
    echo "acceptance: FAIL (the stand did not start)"
    exit 1
fi
docker compose --profile acceptance run --rm --build acceptance || status=1
restart_scenario || status=1

if [ "$status" -eq 0 ]; then
    echo "acceptance: PASS"
else
    echo "acceptance: FAIL"
fi
exit "$status"
