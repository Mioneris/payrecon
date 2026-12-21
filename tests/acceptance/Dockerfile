# Acceptance runner: black box against the dev compose, only Docker on the host (D-0007).
#   docker compose --profile acceptance run --rm acceptance
# The image carries dependencies only. The tests are mounted by compose: `compose run` does not rebuild an existing
# image, so baked tests would go stale.

FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /acceptance
# Verbosity comes from pytest.ini (-v): the test name is the scenario in the report.
CMD ["pytest"]
