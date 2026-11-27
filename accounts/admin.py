"""Disponibiliza o usuário do DAI no painel administrativo com as telas de usuário do Django."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User

admin.site.register(User, UserAdmin)
