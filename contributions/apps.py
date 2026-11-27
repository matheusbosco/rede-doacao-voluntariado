"""Apresenta o app contributions ao registro de aplicações do Django."""
from django.apps import AppConfig


class ContributionsConfig(AppConfig):
    """Registra o app de contribuições e define o tipo padrão das chaves primárias."""
    default_auto_field = "django.db.models.BigAutoField"
    name = "contributions"
