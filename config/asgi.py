"""Expõe a aplicação ASGI para servidores capazes de atender o Django pela interface assíncrona."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_asgi_application()
