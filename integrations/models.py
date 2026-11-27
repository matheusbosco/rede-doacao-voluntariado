"""Define a tabela auxiliar que guarda respostas válidas de endereço até sua expiração."""
from django.db import models


class CacheCep(models.Model):
    """Guarda uma resposta positiva por CEP; o cliente ViaCEP define a validade de 24 horas."""

    cep = models.CharField(max_length=8, primary_key=True)
    logradouro = models.CharField(max_length=200, blank=True)
    bairro = models.CharField(max_length=100, blank=True)
    cidade = models.CharField(max_length=100)
    uf = models.CharField(max_length=2)
    expira_em = models.DateTimeField()
