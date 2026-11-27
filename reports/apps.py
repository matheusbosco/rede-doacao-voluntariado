"""Apresenta o app reports ao registro de aplicações do Django."""
from django.apps import AppConfig


class ReportsConfig(AppConfig):
    """Registra o app de relatórios e define o tipo padrão das chaves primárias."""
    default_auto_field = "django.db.models.BigAutoField"
    name = "reports"
