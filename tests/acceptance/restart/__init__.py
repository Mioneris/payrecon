"""A real restart of ``shop-api`` while the operator delivers a webhook (D-0041): ``python -m restart <phase>``.

The host stops and starts the shop (``tests/acceptance/run.sh``); the phases run in the acceptance container between
those steps and pass their state on as one JSON line of stdout.
"""
