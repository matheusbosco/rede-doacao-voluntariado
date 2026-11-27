"""Apresenta o app de integrações ao registro de aplicações do Django."""
from django.apps import AppConfig


class IntegrationsConfig(AppConfig):
    """Registra o app e define o tipo padrão das chaves primárias."""
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'integrations'
