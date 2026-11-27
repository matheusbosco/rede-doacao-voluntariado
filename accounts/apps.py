"""Apresenta o app accounts ao registro de aplicações do Django."""
from django.apps import AppConfig


class AccountsConfig(AppConfig):
    """Registra o app de contas e define o tipo padrão das chaves primárias."""
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'
