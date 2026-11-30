"""ASGI config for dr_saadat."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "dr_saadat.config.settings")

application = get_asgi_application()
