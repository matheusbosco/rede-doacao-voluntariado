"""Define serializers para as declarações JSON e distingue a resposta do doador daquela entregue
à ONG."""
from rest_framework import serializers
from drf_spectacular.utils import PolymorphicProxySerializer, extend_schema_field

from campaigns.models import Campanha
from contributions.models import Contribuicao

from .base import Entrada


class ContribuicaoEntrada(Entrada):
    """Recebe campanha, tipo, medida e observação para declarar uma contribuição."""
    campanha_id = serializers.IntegerField(min_value=1)
    tipo = serializers.ChoiceField(choices=Campanha.Tipo.choices)
    valor = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    quantidade = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    observacao = serializers.CharField(max_length=500, required=False, allow_blank=True)


class ContribuicaoEdicao(ContribuicaoEntrada):
    """Reutiliza os campos da declaração, retirando campanha_id para impedir a troca de campanha."""
    campanha_id = None


class AvaliacaoEntrada(Entrada):
    """Valida a ação de análise e o texto opcional do motivo antes de chamar o serviço."""
    acao = serializers.ChoiceField(choices=("aceitar", "confirmar", "recusar"))
    motivo = serializers.CharField(max_length=500, required=False, allow_blank=True)


class ContribuicaoResposta(serializers.ModelSerializer):
    """Expõe medida, estado e resultado da análise sem dados pessoais do autor."""
    campanha_id = serializers.IntegerField(read_only=True)

    class Meta:
        """Configura o ModelSerializer: lista os campos da contribuição devolvidos pela API."""
        model = Contribuicao
        fields = ("id", "campanha_id", "tipo", "valor", "quantidade", "observacao", "status", "motivo_avaliacao", "avaliada_em", "criada_em", "atualizada_em")


class ContatoAutor(serializers.Serializer):
    """Descreve o nome e o e-mail que a ONG recebe para combinar a contribuição."""
    nome = serializers.CharField()
    email = serializers.EmailField()


class ContribuicaoRecebida(ContribuicaoResposta):
    # SerializerMethodField monta o campo chamando get_contato_autor para cada objeto.
    """Acrescenta o contato do autor à resposta destinada ao responsável da ONG."""
    contato_autor = serializers.SerializerMethodField()

    # O decorator informa ao OpenAPI o formato do campo calculado, sem alterar seu valor.
    @extend_schema_field(ContatoAutor)
    def get_contato_autor(self, obj):
        """Usa o nome completo ou o username como alternativa e inclui o e-mail do autor."""
        return {"nome": obj.autor.get_full_name() or obj.autor.username, "email": obj.autor.email}

    class Meta(ContribuicaoResposta.Meta):
        """Estende os campos da resposta comum com o contato do autor."""
        fields = (*ContribuicaoResposta.Meta.fields, "contato_autor")


# A documentação aceita as duas respostas; a view escolhe entre elas conforme quem está consultando.
ContribuicaoDetalhe = PolymorphicProxySerializer(
    component_name="ContribuicaoDetalhe",
    serializers=[ContribuicaoResposta, ContribuicaoRecebida],
    resource_type_field_name=None,
)
