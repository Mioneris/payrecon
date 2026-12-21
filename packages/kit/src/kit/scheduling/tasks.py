"""Task broker of a service: JetStream stream ``<SERVICE>_TASKS``, subject ``tasks.<service>``, one durable consumer.

- Work-queue retention: a task leaves the stream once a worker acknowledged it.
- A duplicate window: a task kicked twice under one ``Nats-Msg-Id`` (two scheduler replicas by mistake) runs once.
- The subject lives outside ``<service>.>`` on purpose: that prefix belongs to the service's event stream, and two
  streams cannot share subjects.
- The broker declares its stream itself (taskiq-nats), but does not update an existing one: a changed config means
  recreating the stream.
"""

from nats.js.api import ConsumerConfig, RetentionPolicy, StreamConfig
from taskiq_nats import PullBasedJetStreamBroker

from kit.messaging.broker import DEFAULT_DUPLICATE_WINDOW_S
from kit.scheduling.middleware import TaskContextMiddleware, TaskRetryMiddleware
from kit.scheduling.policy import TaskRetryPolicy
from kit.settings import NatsSettings


def tasks_subject(service: str) -> str:
    return f"tasks.{service}"


def tasks_stream(service: str) -> str:
    return f"{service.upper()}_TASKS"


def create_task_broker(
    settings: NatsSettings,
    *,
    service: str,
    retry: TaskRetryPolicy | None = None,
) -> PullBasedJetStreamBroker:
    policy = retry or TaskRetryPolicy()
    subject, stream, durable = tasks_subject(service), tasks_stream(service), f"{service}-tasks"
    broker = PullBasedJetStreamBroker(
        settings.servers,
        subject=subject,
        stream_name=stream,
        durable=durable,
        stream_config=StreamConfig(
            name=stream,
            subjects=[subject],
            retention=RetentionPolicy.WORK_QUEUE,
            duplicate_window=DEFAULT_DUPLICATE_WINDOW_S,
        ),
        consumer_config=ConsumerConfig(durable_name=durable, ack_wait=policy.ack_wait_s),
        max_reconnect_attempts=-1,
    )
    broker.add_middlewares(TaskContextMiddleware(), TaskRetryMiddleware(policy))
    return broker
