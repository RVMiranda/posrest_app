import os

from .base import *  # noqa: F403

DEBUG = True
ORDER_SENT_ITEM_CANCELLATION_ENABLED = os.environ.get("ORDER_SENT_ITEM_CANCELLATION_ENABLED", "true") == "true"
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
