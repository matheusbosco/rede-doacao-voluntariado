"""Define o usuário que o DAI usa no lugar do modelo padrão de autenticação do Django."""
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Acrescenta e-mail único e nome ao usuário do Django, que já oferece senha e permissões."""

    email = models.EmailField("e-mail", unique=True)
    first_name = models.CharField("nome", max_length=150)

    REQUIRED_FIELDS = ["email", "first_name"]

    def save(self, *args, **kwargs):
        """Retira espaços das pontas e grava o e-mail em minúsculas antes de salvar a conta."""
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)
