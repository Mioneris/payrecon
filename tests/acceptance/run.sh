#!/bin/sh
# Acceptance of payrecon in one command, on a host with Docker and compose only (D-0007, D-0041):
#   tests/acceptance/run.sh          the stand, the suite, then a real restart of shop-api while a webhook is due
#   tests/acceptance/run.sh load ... the load ladder (D-0042) with the host's CPU and the database sampled alongside,
#                                    then the plans of the hot reads; arguments after `load` go to `python -m load`
# The compose project, image tag and ports come from .env and the environment, as for `docker compose` itself.
# The last line is `acceptance: PASS` or `acceptance: FAIL`; the exit code is non-zero on any failure.
set -eu
cd "$(dirname "$0")/../.."

phase() {
    # One phase of `python -m restart` in the acceptance container: its state line goes to stdout.
    docker compose --profile acceptance run --rm -T "$@"
}

shop_started_at() {
    docker inspect --format '{{.State.StartedAt}}' "$(docker compose ps -q shop-api)"
}

restart_scenario() {
    # `set -e` does not hold inside a function called from `||`: every step checks itself.
    echo "== restart of shop-api while the operator delivers (D-0041)" >&2
    state=$(phase acceptance python -m restart arrange) || return 1
    started_before=$(shop_started_at) || return 1
    docker compose stop shop-api || return 1
    # --no-deps: without it compose would start the stopped shop for the run's dependencies.
    state=$(phase --no-deps acceptance python -m restart confirm "$state") || return 1
    docker compose up -d --wait --no-deps shop-api || return 1
    started_after=$(shop_started_at) || return 1
    # The proof of a new process: the token survives a restart now (a shared signing key, D-0043).
    if [ "$started_before" = "$started_after" ]; then
        echo "restart: FAILED: shop-api was not restarted (started at $started_before)" >&2
        return 1
    fi
    echo "restart: shop-api started at $started_before, again at $started_after" >&2
    phase acceptance python -m restart verify "$state" >/dev/null || return 1
}

psql() {
    # psql of the stand's database, with the credentials the postgres container itself was started with.
    docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 "$@"' psql "$@"
}

sample_cpu() {
    while :; do
        docker stats --no-stream --format '{{.Name}};{{.CPUPerc}};{{.MemUsage}}' >>"$1" 2>/dev/null || true
        sleep 2
    done
}

sample_db() {
    while :; do
        psql -At -F ';' -c "SELECT to_char(now(), 'HH24:MI:SS'), coalesce(nullif(application_name, ''), '?'),
            coalesce(state, '?'), coalesce(wait_event_type || ':' || wait_event, '-'), count(*)
            FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()
            GROUP BY 1, 2, 3, 4" >>"$1" 2>/dev/null || true
        sleep 2
    done
}

load_run() {
    echo "== host: $(nproc) cores; $(uptime)"
    echo "== running containers by compose project (other stands share this host):"
    docker ps --format '{{.Label "com.docker.compose.project"}}' | sort | uniq -c
    busy=$(docker ps --format '{{.Names}}' | grep -E 'acceptance|load|qa-runner' || true)
    [ -z "$busy" ] || printf '== WARNING: other runs in progress:\n%s\n' "$busy"

    samples=$(mktemp -d)
    psql -q -c 'SELECT pg_stat_reset()' >/dev/null
    sample_cpu "$samples/cpu" &
    cpu_pid=$!
    sample_db "$samples/db" &
    db_pid=$!
    load_status=0
    docker compose --profile load run --rm --build load "$@" || load_status=1
    kill "$cpu_pid" "$db_pid" 2>/dev/null || true
    wait "$cpu_pid" "$db_pid" 2>/dev/null || true

    echo "== CPU of containers during the run, % of one core (docker stats every ~2 s): max / mean"
    awk -F ';' '{ sub(/%/, "", $2); v = $2 + 0; n[$1]++; s[$1] += v; if (v > m[$1]) m[$1] = v }
        END { for (c in n) printf "%-45s %7.1f %7.1f\n", c, m[c], s[c] / n[c] }' "$samples/cpu" | sort -k2 -rn | head -25
    echo "== database sessions of the stand (pg_stat_activity every ~2 s): peak by application and state"
    awk -F ';' '{ k = $2 " " $3; t[$1 SUBSEP k] += $5 }
        END { for (x in t) { split(x, p, SUBSEP); if (t[x] > peak[p[2]]) peak[p[2]] = t[x] }
              for (k in peak) printf "%-40s %5d\n", k, peak[k] }' "$samples/db" | sort
    echo "== peak of active sessions waiting, by wait_event_type:wait_event"
    awk -F ';' '$4 != "-" && $3 == "active" { w[$1 SUBSEP $4] += $5 }
        END { for (x in w) { split(x, p, SUBSEP); if (w[x] > peak[p[2]]) peak[p[2]] = w[x] }
              for (k in peak) printf "%-32s %5d\n", k, peak[k] }' "$samples/db" | sort -k2 -rn
    echo "== the hot reads and their plans (tests/acceptance/sql/hot_plans.sql)"
    psql <tests/acceptance/sql/hot_plans.sql || load_status=1
    rm -rf "$samples"
    return "$load_status"
}

# Whatever happens, the shop is left running.
trap 'docker compose up -d --wait --no-deps shop-api >/dev/null 2>&1 || true' EXIT
trap 'exit 130' INT TERM

# What the load needs: both APIs and their background roles (postgres, nats and the migrations come as their
# dependencies). The SPA and the short-TTL operator only take CPU from the measurement.
LOAD_SERVICES="shop-api shop-worker shop-scheduler paymock-api paymock-worker paymock-scheduler"
LOAD_IDLE="frontend paymock-api-short-ttl"

if [ "${1:-}" = "load" ]; then
    shift
    # shellcheck disable=SC2086 # the lists are words on purpose
    docker compose up -d --build --wait $LOAD_SERVICES || exit 1
    # shellcheck disable=SC2086
    docker compose --profile acceptance stop $LOAD_IDLE >/dev/null 2>&1 || true
    if load_run "$@"; then
        echo "load: PASS"
        exit 0
    fi
    echo "load: FAIL"
    exit 1
fi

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
