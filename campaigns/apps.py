"""Apresenta o app campaigns ao registro de aplicações do Django."""
from django.apps import AppConfig


class CampaignsConfig(AppConfig):
    """Registra o app de campanhas e define o tipo padrão das chaves primárias."""
    default_auto_field = "django.db.models.BigAutoField"
    name = "campaigns"
