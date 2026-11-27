"""Atende o cadastro e a consulta de ONGs em JSON e as decisões administrativas da equipe."""
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError

from accounts.models import User
from organizations.forms import OngForm
from organizations.models import Ong
from organizations.services import ConflitoEstado, analisar_ong, reenviar_ong
from api.exceptions import ErroAPI
from api.permissions import Equipe
from api.schema import documentar
from api.serializers.base import Entrada, formulario, validar
from api.serializers.filtros import AdminOngFiltro, OngFiltro
from api.serializers.ongs import AnaliseEntrada, OngEntrada, OngPrivada, OngPublica

from .base import BaseView


class OngsView(BaseView):
    """Oferece busca pública de ONGs aprovadas e cadastro autenticado de uma ONG pendente."""
    filtro = OngFiltro

    # O decorator descreve a operação no OpenAPI; serializers separam os campos públicos, privados e de
    # entrada.
    @documentar("Listar ONGs aprovadas", "ONGs", OngPublica, filtros=OngFiltro, lista=True)
    def get(self, request):
        """Filtra perfis aprovados por texto e localização e devolve somente os campos públicos."""
        consulta = Ong.objects.filter(status="aprovada")
        if busca := self.filtros.get("q"):
            # __icontains procura um trecho sem distinguir maiúsculas; | aceita qualquer um dos campos.
            consulta = consulta.filter(Q(nome__icontains=busca) | Q(descricao__icontains=busca) | Q(causa__icontains=busca))
        for campo in ("cidade", "bairro", "uf"):
            if valor := self.filtros.get(campo):
                consulta = consulta.filter(**{campo if campo == "uf" else f"{campo}__icontains": valor})
        return self.paginar(self.ordenar(consulta, "nome"), OngPublica)

    @documentar("Cadastrar minha ONG para análise", "ONGs", OngPrivada, OngEntrada, status=201,
        exemplo={"nome": "Amigos", "descricao": "Apoio social", "causa": "Educação", "email_contato": "contato@example.org", "cep": "01001000", "logradouro": "Praça da Sé", "numero": "10", "bairro": "Sé", "cidade": "São Paulo", "uf": "SP", "instrucoes_recebimento": "Agende a entrega."})
    def post(self, request):
        """Cria a ONG pendente para o usuário logado após conferir, sob trava, que ele ainda não
        possui outra."""
        dados = validar(OngEntrada, request.data)
        with transaction.atomic():
            # Trava o usuário, pois ainda não há ONG para travar; dois cadastros simultâneos precisam passar
            # pela checagem em sequência.
            User.objects.select_for_update().get(pk=request.user.pk)
            if Ong.objects.filter(responsavel=request.user).exists():
                raise ErroAPI("possui_dependentes", "Você já possui uma ONG.", 409)
            ong = formulario(OngForm, dados, Ong(responsavel=request.user)).save()
        return Response(OngPrivada(ong).data, status=201)


class OngView(BaseView):
    """Combina consulta pública com edição e exclusão restritas ao responsável."""
    @documentar("Consultar ONG aprovada", "ONGs", OngPublica)
    def get(self, request, pk):
        """Devolve os dados públicos da ONG aprovada ou responde 404."""
        return Response(OngPublica(get_object_or_404(Ong, pk=pk, status="aprovada")).data)

    @documentar("Editar minha ONG", "ONGs", OngPrivada, OngEntrada, exemplo={"nome": "Novo nome"})
    def patch(self, request, pk):
        """Edita a ONG do dono sob trava, reaproveitando o formulário que pode devolvê-la para
        análise."""
        dados = validar(OngEntrada, request.data, parcial=True)
        with transaction.atomic():
            # Relê e trava a ONG até gravar a edição; o filtro do responsável devolve 404 para quem não é
            # dono.
            ong = get_object_or_404(Ong.objects.select_for_update(), pk=pk, responsavel=request.user)
            ong = formulario(OngForm, dados, ong).save()
        return Response(OngPrivada(ong).data)

    @documentar("Excluir minha ONG sem dependências", "ONGs", entrada=Entrada, status=204, exemplo={})
    def delete(self, request, pk):
        """Tenta excluir a ONG do responsável e deixa as dependências serem tratadas pelo
        contrato de erros."""
        validar(Entrada, request.data)
        get_object_or_404(Ong, pk=pk, responsavel=request.user).delete()
        return Response(status=204)


class PainelOngView(BaseView):
    """Exige sessão para apresentar o cadastro privado da ONG do próprio usuário."""
    protegida = True

    @documentar("Consultar dados privados da minha ONG", "ONGs", OngPrivada)
    def get(self, request):
        """Devolve os dados privados da ONG vinculada à sessão, ou 404 se ela não existir."""
        return Response(OngPrivada(self.minha_ong()).data)


class ReenviarView(BaseView):
    """Recebe o pedido do responsável para reapresentar sua ONG à equipe."""
    protegida = True

    @documentar("Reenviar ONG recusada para análise", "ONGs", OngPrivada, Entrada, exemplo={})
    def post(self, request, pk):
        """Confere a propriedade e pede ao serviço para devolver uma ONG recusada ao estado
        pendente."""
        validar(Entrada, request.data)
        ong = get_object_or_404(Ong, pk=pk, responsavel=request.user)
        return Response(OngPrivada(reenviar_ong(ong)).data)


class AdminOngsView(BaseView):
    """Restringe à equipe a lista de cadastros privados para análise."""
    filtro = AdminOngFiltro

    def get_permissions(self):
        """Substitui a permissão padrão pela exigência de usuário autenticado da equipe."""
        return [Equipe()]

    @documentar("Listar ONGs para análise da equipe", "Administração", OngPrivada, filtros=AdminOngFiltro, lista=True)
    def get(self, request):
        """Lista as ONGs no estado validado pelo filtro, com pendente como padrão."""
        consulta = Ong.objects.filter(status=self.filtros["status"])
        return self.paginar(self.ordenar(consulta, "criada_em"), OngPrivada)


class AnaliseView(AdminOngsView):
    """Reutiliza a permissão da equipe para aceitar apenas pedidos POST de análise."""
    http_method_names = ["post"]
    filtro = None

    @documentar("Aprovar ou recusar ONG pendente", "Administração", OngPrivada, AnaliseEntrada,
        exemplo={"decisao": "recusar", "motivo": "Confira o endereço."})
    def post(self, request, pk):
        """Aplica a decisão pelo serviço e converte motivos inválidos em erros de campo,
        preservando conflitos de estado."""
        dados = validar(AnaliseEntrada, request.data)
        get_object_or_404(Ong, pk=pk)
        try:
            ong = analisar_ong(pk, request.user, **dados)
        except ConflitoEstado:
            raise
        except ValueError as erro:
            raise ValidationError({"motivo": [str(erro)]}) from erro
        return Response(OngPrivada(ong).data)
