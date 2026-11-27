"""Aponta tela, exportação CSV e impressão para a mesma view de relatório com formatos
diferentes."""
from django.urls import path

from .views import relatorio

urlpatterns = [
    path("painel/relatorios/", relatorio, name="relatorio-painel"),
    path("painel/relatorios/exportar/", relatorio, {"formato": "csv"}, name="relatorio-exportar"),
    path("painel/relatorios/imprimir/", relatorio, {"formato": "imprimir"}, name="relatorio-imprimir"),
]
