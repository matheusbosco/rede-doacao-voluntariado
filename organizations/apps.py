"""Apresenta o app organizations ao registro de aplicações do Django."""
from django.apps import AppConfig


class OrganizationsConfig(AppConfig):
    """Registra o app de ONGs e define o tipo padrão das chaves primárias."""
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'organizations'
