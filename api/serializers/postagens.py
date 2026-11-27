"""Define serializers para validar entradas JSON de notícias e apresentar seus vínculos com ONG e
campanha."""
from rest_framework import serializers

from organizations.models import Postagem

from .base import EntradaModelo


class PostagemResposta(serializers.ModelSerializer):
    """Expõe a notícia e os IDs dos vínculos, sem permitir alterá-los por esta representação de
    saída."""
    ong_id = serializers.IntegerField(read_only=True)
    campanha_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        """Configura o ModelSerializer: escolhe Postagem e os campos da resposta."""
        model = Postagem
        fields = ("id", "ong_id", "campanha_id", "titulo", "conteudo", "publicada", "criada_em", "atualizada_em")


class PostagemEntrada(EntradaModelo):
    """Recebe conteúdo e publicação, aceitando campanha_id opcional e nulo."""
    campanha_id = serializers.IntegerField(required=False, allow_null=True, min_value=1)

    class Meta:
        """Escolhe os campos editáveis da entrada e mantém a ONG fora dos dados do cliente."""
        model = Postagem
        fields = ("titulo", "conteudo", "campanha_id", "publicada")
