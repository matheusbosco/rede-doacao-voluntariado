"""Atende declarações e análises em JSON, limitando os dados ao autor ou à ONG que os recebe."""
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.response import Response

from campaigns.models import Campanha
from contributions.models import Contribuicao
from contributions.services import avaliar_contribuicao, cancelar_contribuicao, criar_contribuicao, editar_contribuicao
from api.schema import documentar
from api.serializers.base import Entrada, validar
from api.serializers.contribuicoes import (
    AvaliacaoEntrada, ContribuicaoDetalhe, ContribuicaoEdicao, ContribuicaoEntrada, ContribuicaoRecebida, ContribuicaoResposta,
)
from api.serializers.filtros import ContribuicaoFiltro

from .base import BaseView


def consulta_contribuicoes():
    """Carrega campanha, ONG e autor junto das contribuições para a resposta não consultar cada
    vínculo separadamente."""
    return Contribuicao.objects.select_related("campanha__ong", "autor")


class ContribuicoesView(BaseView):
    """Exige sessão para listar contribuições e declarar uma nova oferta a uma campanha pública."""
    protegida = True
    filtro = ContribuicaoFiltro
    painel = False

    # O decorator descreve a operação no OpenAPI; serializers validam entradas e montam os campos de saída.
    @documentar("Listar minhas contribuições", "Contribuições", ContribuicaoResposta, filtros=ContribuicaoFiltro, lista=True)
    def get(self, request):
        """Lista envios do usuário ou recebimentos da ONG, escolhendo a resposta com contato
        apenas para o painel."""
        consulta = consulta_contribuicoes()
        consulta = consulta.filter(campanha__ong=self.minha_ong()) if self.painel else consulta.filter(autor=request.user)
        for campo in ("campanha_id", "tipo", "status"):
            if campo in self.filtros:
                consulta = consulta.filter(**{campo: self.filtros[campo]})
        serializer = ContribuicaoRecebida if self.painel else ContribuicaoResposta
        return self.paginar(self.ordenar(consulta, "-criada_em"), serializer)

    @documentar("Declarar contribuição sem processar pagamento", "Contribuições", ContribuicaoResposta, ContribuicaoEntrada,
        status=201, exemplo={"campanha_id": 1, "tipo": "item", "quantidade": "2.00", "observacao": "Entrego amanhã."})
    def post(self, request):
        """Valida a declaração e busca a campanha pública antes de o serviço conferir
        disponibilidade e autoria."""
        dados = validar(ContribuicaoEntrada, request.data)
        campanha = get_object_or_404(Campanha.objects.filter(ong__status="aprovada").exclude(status="rascunho"), pk=dados.pop("campanha_id"))
        return Response(ContribuicaoResposta(criar_contribuicao(request.user, campanha, dados)).data, status=201)


class PainelContribuicoesView(ContribuicoesView):
    """Reutiliza a lista para mostrar apenas as contribuições recebidas pela ONG da sessão."""
    http_method_names = ["get"]
    painel = True

    @documentar("Listar contribuições recebidas pela minha ONG", "Contribuições", ContribuicaoRecebida, filtros=ContribuicaoFiltro, lista=True)
    def get(self, request):
        """Executa a consulta herdada com o modo de recebimentos e a resposta com contato do
        doador."""
        return super().get(request)


class ContribuicaoView(BaseView):
    """Permite consultar uma contribuição envolvida com o usuário ou editar uma declaração de sua
    autoria."""
    protegida = True

    @documentar("Consultar contribuição própria ou recebida", "Contribuições", ContribuicaoDetalhe)
    def get(self, request, pk):
        """Libera o detalhe ao autor ou responsável e inclui contato do doador apenas para o
        responsável."""
        contribuicao = get_object_or_404(consulta_contribuicoes().filter(
            # Q combina condições com OU; quem não é autor nem responsável recebe 404 sem descobrir o
            # registro.
            Q(autor=request.user) | Q(campanha__ong__responsavel=request.user)), pk=pk)
        # O contato do doador é útil à ONG para combinar a realização e fica fora da resposta ao autor.
        serializer = ContribuicaoRecebida if contribuicao.campanha.ong.responsavel_id == request.user.pk else ContribuicaoResposta
        return Response(serializer(contribuicao).data)

    @documentar("Editar minha contribuição declarada", "Contribuições", ContribuicaoResposta, ContribuicaoEdicao,
        exemplo={"quantidade": "3.00"})
    def patch(self, request, pk):
        """Aceita edição parcial do autor e deixa o serviço revalidar o estado sob trava."""
        dados = validar(ContribuicaoEdicao, request.data, parcial=True)
        get_object_or_404(Contribuicao, pk=pk, autor=request.user)
        return Response(ContribuicaoResposta(editar_contribuicao(pk, request.user, dados)).data)


class CancelarView(BaseView):
    """Recebe o pedido autenticado de cancelamento de uma contribuição própria."""
    protegida = True

    @documentar("Cancelar minha contribuição", "Contribuições", ContribuicaoResposta, Entrada, exemplo={})
    def post(self, request, pk):
        """Confere a autoria e chama o serviço de cancelamento, mantendo o registro no histórico."""
        validar(Entrada, request.data)
        get_object_or_404(Contribuicao, pk=pk, autor=request.user)
        return Response(ContribuicaoResposta(cancelar_contribuicao(pk, request.user)).data)


class AvaliacaoView(BaseView):
    """Recebe a análise de uma contribuição destinada à ONG do usuário."""
    protegida = True

    @documentar("Aceitar, confirmar ou recusar contribuição recebida", "Contribuições", ContribuicaoResposta, AvaliacaoEntrada,
        exemplo={"acao": "confirmar"})
    def post(self, request, pk):
        """Confere o vínculo com a ONG e encaminha ação e motivo às regras de avaliação do
        serviço."""
        dados = validar(AvaliacaoEntrada, request.data)
        get_object_or_404(Contribuicao, pk=pk, campanha__ong__responsavel=request.user)
        return Response(ContribuicaoResposta(avaliar_contribuicao(pk, request.user, **dados)).data)
