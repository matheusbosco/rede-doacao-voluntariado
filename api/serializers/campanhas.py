"""Define serializers para validar entradas JSON de campanha e apresentar seus dados e totais."""
from rest_framework import serializers

from campaigns.forms import CampanhaForm
from campaigns.models import Campanha

from .base import Entrada, EntradaModelo


class CampanhaResposta(serializers.ModelSerializer):
    """Expõe os dados da campanha e as medidas calculadas, sem aceitar escrita nesses resultados."""
    ong_id = serializers.IntegerField(read_only=True)
    total_confirmado = serializers.DecimalField(max_digits=24, decimal_places=2, read_only=True)
    percentual_meta = serializers.DecimalField(max_digits=30, decimal_places=2, read_only=True)
    disponivel = serializers.BooleanField(read_only=True)

    class Meta:
        """Configura o ModelSerializer: escolhe o modelo e os campos devolvidos pela API."""
        model = Campanha
        fields = ("id", "ong_id", "titulo", "descricao", "tipo", "unidade", "meta", "data_inicio", "data_fim", "status", "total_confirmado", "percentual_meta", "disponivel", "criada_em", "atualizada_em")


class CampanhaEntrada(EntradaModelo):
    """Aceita os mesmos campos editáveis do formulário de campanha usado nas telas."""
    class Meta:
        """Reaproveita a seleção de campos do CampanhaForm para a entrada JSON."""
        model = Campanha
        fields = CampanhaForm.Meta.fields


class EstadoEntrada(Entrada):
    """Aceita somente as ações previstas para o ciclo de publicação de uma campanha."""
    acao = serializers.ChoiceField(choices=("publicar", "pausar", "reativar", "encerrar"))
