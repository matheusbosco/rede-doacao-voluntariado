"""Define serializers para os campos JSON da ONG, separando dados públicos e dados do responsável
ou da equipe."""
from rest_framework import serializers

from organizations.forms import OngForm
from organizations.models import Ong

from .base import Entrada, EntradaModelo


class Endereco(serializers.Serializer):
    """Agrupa os campos de endereço da ONG em um objeto JSON próprio."""
    cep = serializers.CharField()
    logradouro = serializers.CharField()
    numero = serializers.CharField()
    complemento = serializers.CharField()
    bairro = serializers.CharField()
    cidade = serializers.CharField()
    uf = serializers.CharField()


class OngPublica(serializers.ModelSerializer):
    # source="*" passa a ONG inteira ao serializer de endereço, pois os campos ficam no mesmo modelo.
    """Expõe perfil, contato e endereço, sem CNPJ nem dados da análise administrativa."""
    endereco = Endereco(source="*")

    class Meta:
        """Configura o ModelSerializer: escolhe Ong e os campos que podem aparecer publicamente."""
        model = Ong
        fields = ("id", "nome", "descricao", "causa", "email_contato", "telefone", "site", "endereco", "instrucoes_recebimento")


class OngPrivada(OngPublica):
    """Acrescenta CNPJ, estado e dados da análise à representação usada pelo dono e pela equipe."""
    class Meta(OngPublica.Meta):
        """Estende os campos públicos com os dados privados de cadastro e análise."""
        fields = (*OngPublica.Meta.fields, "cnpj", "status", "motivo_analise", "criada_em", "atualizada_em")


class OngEntrada(EntradaModelo):
    """Recebe os campos editáveis da ONG e deixa a normalização de CEP, CNPJ e UF para o
    formulário."""
    cep = serializers.CharField(max_length=9)
    cnpj = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    uf = serializers.CharField(max_length=2)

    class Meta:
        """Reaproveita os campos do OngForm e deixa a checagem do CNPJ com o formulário."""
        model = Ong
        fields = OngForm.Meta.fields
        extra_kwargs = {"cnpj": {"validators": []}}


class AnaliseEntrada(Entrada):
    """Aceita aprovação ou recusa e um motivo cuja obrigatoriedade o serviço confere."""
    decisao = serializers.ChoiceField(choices=("aprovar", "recusar"))
    motivo = serializers.CharField(max_length=500, required=False, allow_blank=True)
