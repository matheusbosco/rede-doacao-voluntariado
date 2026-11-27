"""Define serializers que validam os parâmetros de consulta e restringem as opções de filtro e
ordenação."""
from rest_framework import serializers

from campaigns.models import Campanha
from contributions.models import Contribuicao
from integrations.ufs import UFS
from organizations.models import Ong

from .base import Entrada


class ListaFiltro(Entrada):
    """Aceita página positiva e tamanho entre 1 e 100 para as listas da API."""
    page = serializers.IntegerField(required=False, min_value=1)
    page_size = serializers.IntegerField(required=False, min_value=1, max_value=100)


class BuscaFiltro(ListaFiltro):
    """Acrescenta a busca textual opcional e limitada a 100 caracteres."""
    q = serializers.CharField(required=False, allow_blank=True, max_length=100)


class OngFiltro(BuscaFiltro):
    """Acrescenta localização e as opções de ordenação da lista de ONGs."""
    cidade = serializers.CharField(required=False, max_length=100, allow_blank=True)
    bairro = serializers.CharField(required=False, max_length=100, allow_blank=True)
    uf = serializers.ChoiceField(required=False, choices=UFS)
    ordering = serializers.ChoiceField(required=False, choices=("nome", "-atualizada_em"))


class AdminOngFiltro(ListaFiltro):
    """Valida a lista da equipe e usa pendente como estado padrão da fila."""
    status = serializers.ChoiceField(required=False, choices=Ong.Status.choices, default="pendente")
    ordering = serializers.ChoiceField(required=False, choices=("criada_em", "nome"))


class CampanhaFiltro(OngFiltro):
    """Acrescenta os filtros de campanha pública e substitui as opções de ordenação herdadas."""
    ong_id = serializers.IntegerField(required=False, min_value=1)
    tipo = serializers.ChoiceField(required=False, choices=Campanha.Tipo.choices)
    status = serializers.ChoiceField(required=False, choices=("ativa", "pausada", "encerrada"))
    disponivel = serializers.BooleanField(required=False)
    ordering = serializers.ChoiceField(required=False, choices=("-criada_em", "data_fim", "titulo"))


class PainelCampanhaFiltro(CampanhaFiltro):
    """Permite ao painel filtrar também pelo estado rascunho, ausente na busca pública."""
    status = serializers.ChoiceField(required=False, choices=Campanha.Status.choices)


class PostagemFiltro(BuscaFiltro):
    """Valida os vínculos e as opções de ordenação na busca de notícias."""
    ong_id = serializers.IntegerField(required=False, min_value=1)
    campanha_id = serializers.IntegerField(required=False, min_value=1)
    ordering = serializers.ChoiceField(required=False, choices=("-criada_em", "titulo"))


class PainelPostagemFiltro(PostagemFiltro):
    """Permite distinguir notícias publicadas de rascunhos no painel da ONG."""
    publicada = serializers.BooleanField(required=False)


class ContribuicaoFiltro(ListaFiltro):
    """Valida os filtros por campanha, tipo e estado das contribuições do usuário ou da ONG."""
    campanha_id = serializers.IntegerField(required=False, min_value=1)
    tipo = serializers.ChoiceField(required=False, choices=Campanha.Tipo.choices)
    status = serializers.ChoiceField(required=False, choices=Contribuicao.Status.choices)
    ordering = serializers.ChoiceField(required=False, choices=("-criada_em", "criada_em"))


class RelatorioFiltro(Entrada):
    """Exige as duas datas e aceita campanha e tipo, deixando as regras do período para o
    formulário."""
    inicio = serializers.DateField()
    fim = serializers.DateField()
    campanha_id = serializers.IntegerField(required=False, min_value=1)
    tipo = serializers.ChoiceField(required=False, choices=Campanha.Tipo.choices)
