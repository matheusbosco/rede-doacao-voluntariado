"""Views da API REST: recebem a requisição em JSON, chamam os mesmos serviços das telas e devolvem JSON.

O arquivo está dividido por assunto; a BaseView no início concentra permissões, validação, paginação e limites."""
from django.contrib.auth import authenticate, login, logout
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiTypes
from rest_framework import serializers
from rest_framework.exceptions import MethodNotAllowed, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.forms import CadastroForm
from accounts.models import User
from api.exceptions import ErroAPI
from api.pagination import Paginacao
from api.permissions import Autenticado, Equipe, SessaoAuthentication
from api.schema import documentar
from api.serializers import (
    AdminOngFiltro,
    AnaliseEntrada,
    AvaliacaoEntrada,
    CadastroEntrada,
    CampanhaEntrada,
    CampanhaFiltro,
    CampanhaResposta,
    ContribuicaoDetalhe,
    ContribuicaoEdicao,
    ContribuicaoEntrada,
    ContribuicaoFiltro,
    ContribuicaoRecebida,
    ContribuicaoResposta,
    CSRFResposta,
    Entrada,
    EstadoEntrada,
    formulario,
    LoginEntrada,
    MeuUsuario,
    OngEntrada,
    OngFiltro,
    OngPrivada,
    OngPublica,
    PainelCampanhaFiltro,
    PainelPostagemFiltro,
    PostagemEntrada,
    PostagemFiltro,
    PostagemResposta,
    RelatorioFiltro,
    RelatorioResposta,
    UsuarioBasico,
    validar,
)
from api.throttles import Cadastro, Escrita, LeituraPublica, Login, Usuario
from campaigns.forms import CampanhaForm
from campaigns.models import Campanha, anotar_totais
from campaigns.services import mudar_estado
from contributions.models import Contribuicao
from contributions.services import (
    avaliar_contribuicao,
    cancelar_contribuicao,
    criar_contribuicao,
    editar_contribuicao,
)
from organizations.forms import OngForm
from organizations.models import Ong, Postagem
from organizations.postagens import PostagemForm
from organizations.services import analisar_ong, ConflitoEstado, reenviar_ong
from reports.forms import RelatorioForm
from reports.relatorio import consultar_relatorio, gerar_csv


# --- Base ---
# Centraliza permissões, validação de parâmetros, paginação e limites das views da API.
class BaseView(APIView):
    """Compartilha o atendimento do DRF entre recursos, com sessão nas escritas e leitura pública
    por padrão."""
    http_method_names = ["get", "post", "patch", "delete"]
    protegida = False
    mutacao_anonima = False
    filtro = None
    # Throttles limitam a frequência de chamadas; cada classe decide se a requisição entra no seu contador.
    throttle_classes = [LeituraPublica, Usuario, Escrita]

    def get_permissions(self):
        """Exige sessão nas views protegidas e nas escritas que não autorizam acesso anônimo."""
        exige_sessao = self.protegida or (self.request.method != "GET" and not self.mutacao_anonima)
        return [Autenticado() if exige_sessao else AllowAny()]

    def initial(self, request, *args, **kwargs):
        """Confere método, CSRF, permissões e filtros antes do handler. Rejeita parâmetros
        desconhecidos ou repetidos."""
        if request.method.lower() not in self.http_method_names or not hasattr(self, request.method.lower()):
            raise MethodNotAllowed(request.method)
        # A sessão valida CSRF de usuários autenticados durante a autenticação.
        # Visitantes também devem validá-lo antes de login ou cadastro.
        if self.mutacao_anonima and request.method == "POST":
            SessaoAuthentication().enforce_csrf(request)
        super().initial(request, *args, **kwargs)
        self.filtros = validar(self.filtro, request.query_params.dict()) if self.filtro and request.method == "GET" else {}
        permitidos = set(self.filtro().fields) if self.filtro and request.method == "GET" else set()
        extras = set(request.query_params) - permitidos
        if extras:
            raise serializers.ValidationError({campo: ["Parâmetro desconhecido."] for campo in sorted(extras)})
        repetidos = [campo for campo in request.query_params if len(request.query_params.getlist(campo)) > 1]
        if repetidos:
            raise serializers.ValidationError({campo: ["Informe o parâmetro uma única vez."] for campo in repetidos})

    def check_throttles(self, request):
        """Exige objeto JSON nas escritas antes de aplicar os limites de frequência do DRF."""
        if request.method in ("POST", "PATCH", "DELETE") and not isinstance(request.data, dict):
            raise serializers.ValidationError({"non_field_errors": ["Envie um objeto JSON."]})
        super().check_throttles(request)

    def paginar(self, consulta, serializer):
        """Recorta a consulta e monta a resposta paginada com os campos do serializer escolhido."""
        pagina = Paginacao()
        # O serializer transforma os objetos desta página nos campos JSON da resposta.
        objetos = pagina.paginate_queryset(consulta, self.request, view=self)
        return pagina.get_paginated_response(serializer(objetos, many=True).data)

    def minha_ong(self):
        """Busca a ONG do usuário da sessão e responde 404 quando ele não tem cadastro."""
        return get_object_or_404(Ong, responsavel=self.request.user)

    def ordenar(self, consulta, padrao):
        # O desempate por pk mantém a ordem previsível quando vários registros têm o mesmo valor principal.
        """Aplica a ordenação validada e usa a chave primária para desempatar resultados."""
        return consulta.order_by(self.filtros.get("ordering", padrao), "pk")


# --- Conta e login ---
# Atende cadastro, entrada, saída e consulta do perfil pela API com sessão Django e proteção CSRF.
class CSRFView(BaseView):
    # O decorator acrescenta a descrição OpenAPI; os serializers validam entradas ou montam os campos JSON.
    """Oferece o token CSRF e provoca a emissão do cookie necessário às próximas operações."""
    @documentar("Obter cookie e token CSRF", "Autenticação", CSRFResposta)
    def get(self, request):
        """Pede ao Django um token CSRF e o devolve no corpo JSON."""
        return Response({"csrf_token": get_token(request)})


class CadastroView(BaseView):
    """Permite cadastrar uma conta sem sessão prévia, com CSRF e limite próprio de tentativas."""
    mutacao_anonima = True
    # Throttle limita a frequência; o cadastro soma seu limite por IP aos controles herdados.
    throttle_classes = [*BaseView.throttle_classes, Cadastro]

    @documentar("Cadastrar usuário sem iniciar sessão", "Autenticação", UsuarioBasico, CadastroEntrada, status=201,
        exemplo={"username": "maria", "email": "maria@example.org", "first_name": "Maria", "password": "Frase segura! 2026", "password_confirm": "Frase segura! 2026"})
    def post(self, request):
        """Adapta os nomes das senhas ao formulário de cadastro e devolve a conta criada sem
        iniciar sessão."""
        dados = validar(CadastroEntrada, request.data)
        dados["password1"] = dados.pop("password")
        dados["password2"] = dados.pop("password_confirm")
        form = CadastroForm(dados)
        if not form.is_valid():
            nomes = {"password1": "password", "password2": "password_confirm"}
            raise ValidationError({nomes.get(campo, campo): list(erros) for campo, erros in form.errors.items()})
        return Response(UsuarioBasico(form.save()).data, status=201)


class LoginView(BaseView):
    """Permite abrir uma sessão com usuário e senha, com limite por IP e username."""
    mutacao_anonima = True
    throttle_classes = [*BaseView.throttle_classes, Login]

    @documentar("Entrar com sessão Django", "Autenticação", UsuarioBasico, LoginEntrada,
        exemplo={"username": "maria", "password": "Frase segura! 2026"})
    def post(self, request):
        """Autentica as credenciais e inicia a sessão, ou informa a mesma falha para usuário e
        senha incorretos."""
        dados = validar(LoginEntrada, request.data)
        usuario = authenticate(request=request, **dados)
        if usuario is None:
            raise ErroAPI("credenciais_invalidas", "Usuário ou senha inválidos.")
        login(request, usuario)
        return Response(UsuarioBasico(usuario).data)


class LogoutView(BaseView):
    """Exige sessão para encerrar a autenticação do próprio cliente."""
    protegida = True

    @documentar("Encerrar sessão", "Autenticação", entrada=Entrada, status=204, exemplo={})
    def post(self, request):
        """Aceita corpo vazio, encerra a sessão e responde 204 sem conteúdo."""
        validar(Entrada, request.data)
        logout(request)
        return Response(status=204)


class MeView(BaseView):
    """Entrega ao usuário autenticado os dados privados da própria conta."""
    protegida = True

    @documentar("Consultar meu perfil", "Autenticação", MeuUsuario)
    def get(self, request):
        """Serializa o perfil da sessão atual, incluindo e-mail e vínculo com ONG quando existir."""
        return Response(MeuUsuario(request.user).data)


# --- ONGs ---
# Atende o cadastro e a consulta de ONGs em JSON e as decisões administrativas da equipe.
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


# --- Campanhas ---
# Atende as consultas e a gestão de campanhas em JSON, reutilizando formulário e serviço das telas.
def consulta_campanhas():
    """Carrega a ONG junto de cada campanha e acrescenta os totais confirmados na mesma consulta."""
    return anotar_totais(Campanha.objects.select_related("ong"))


class CampanhasView(BaseView):
    """Oferece a lista pública e a criação autenticada de rascunhos para uma ONG aprovada."""
    filtro = CampanhaFiltro
    painel = False

    # O decorator descreve o endpoint no OpenAPI; serializers definem os campos JSON e os filtros aceitos.
    @documentar("Listar campanhas públicas", "Campanhas", CampanhaResposta, filtros=CampanhaFiltro, lista=True)
    def get(self, request):
        """Aplica a visibilidade pública ou do painel, filtra os resultados e devolve uma página
        de campanhas."""
        consulta = consulta_campanhas()
        if self.painel:
            consulta = consulta.filter(ong=self.minha_ong())
        else:
            consulta = consulta.filter(ong__status="aprovada").exclude(status="rascunho")
        if busca := self.filtros.get("q"):
            # __icontains busca um trecho sem distinguir maiúsculas no título ou na descrição.
            consulta = consulta.filter(Q(titulo__icontains=busca) | Q(descricao__icontains=busca))
        for campo in ("ong_id", "tipo", "status"):
            if valor := self.filtros.get(campo):
                consulta = consulta.filter(**{campo: valor})
        for campo in ("cidade", "bairro", "uf"):
            if valor := self.filtros.get(campo):
                consulta = consulta.filter(**{f"ong__{campo}" if campo == "uf" else f"ong__{campo}__icontains": valor})
        if "disponivel" in self.filtros:
            hoje = timezone.localdate()
            # __lte e __gte incluem os limites do período; ~disponiveis abaixo seleciona o complemento dessa
            # condição.
            disponiveis = Q(status="ativa", ong__status="aprovada", data_inicio__lte=hoje, data_fim__gte=hoje)
            consulta = consulta.filter(disponiveis if self.filtros["disponivel"] else ~disponiveis)
        return self.paginar(self.ordenar(consulta, "-criada_em"), CampanhaResposta)

    @documentar("Criar campanha como rascunho", "Campanhas", CampanhaResposta, CampanhaEntrada, status=201,
        exemplo={"titulo": "Cestas", "descricao": "Alimentos", "tipo": "item", "unidade": "cesta", "meta": "100.00", "data_inicio": "2026-10-06", "data_fim": "2026-10-16"})
    def post(self, request):
        """Vincula o rascunho à ONG aprovada do usuário e valida os campos pelo formulário
        compartilhado."""
        dados = validar(CampanhaEntrada, request.data)
        with transaction.atomic():
            ong = self.minha_ong()
            if ong.status != "aprovada":
                raise PermissionDenied("A ONG precisa de aprovação.")
            # A ONG vem da sessão e o estado padrão é rascunho; esses campos não são aceitos do cliente.
            campanha = formulario(CampanhaForm, dados, Campanha(ong=ong)).save()
        return Response(CampanhaResposta(campanha).data, status=201)


class PainelCampanhasView(CampanhasView):
    """Reutiliza a listagem com sessão obrigatória e inclui os rascunhos da própria ONG."""
    http_method_names = ["get"]
    protegida = True
    painel = True
    filtro = PainelCampanhaFiltro

    @documentar("Listar minhas campanhas, incluindo rascunhos", "Campanhas", CampanhaResposta, filtros=PainelCampanhaFiltro, lista=True)
    def get(self, request):
        """Executa a lista herdada com os filtros e a visibilidade privada configurados nesta
        classe."""
        return super().get(request)


class CampanhaView(BaseView):
    """Permite consultar uma campanha pública e editar ou excluir uma campanha do próprio
    responsável."""
    @documentar("Consultar campanha pública", "Campanhas", CampanhaResposta)
    def get(self, request, pk):
        """Devolve a campanha apenas quando a ONG está aprovada e o estado não é rascunho."""
        campanha = get_object_or_404(consulta_campanhas().filter(ong__status="aprovada").exclude(status="rascunho"), pk=pk)
        return Response(CampanhaResposta(campanha).data)

    @documentar("Editar minha campanha", "Campanhas", CampanhaResposta, CampanhaEntrada, exemplo={"meta": "150.00"})
    def patch(self, request, pk):
        """Atualiza os campos enviados pelo dono enquanto mantém a campanha travada durante a
        validação."""
        dados = validar(CampanhaEntrada, request.data, parcial=True)
        with transaction.atomic():
            # Trava só a campanha, coordenando a edição com novas contribuições. O filtro do dono faz
            # terceiros receberem 404.
            campanha = get_object_or_404(Campanha.objects.select_for_update(of=("self",)), pk=pk, ong__responsavel=request.user)
            campanha = formulario(CampanhaForm, dados, campanha).save()
        return Response(CampanhaResposta(campanha).data)

    @documentar("Excluir campanha sem contribuições", "Campanhas", entrada=Entrada, status=204, exemplo={})
    def delete(self, request, pk):
        """Exclui a campanha do responsável se suas dependências permitirem e responde sem
        conteúdo."""
        validar(Entrada, request.data)
        get_object_or_404(Campanha, pk=pk, ong__responsavel=request.user).delete()
        return Response(status=204)


class PainelCampanhaView(BaseView):
    """Oferece ao responsável a consulta de uma campanha própria, inclusive em rascunho."""
    protegida = True

    @documentar("Consultar minha campanha, incluindo rascunho", "Campanhas", CampanhaResposta)
    def get(self, request, pk):
        """Consulta a campanha pelos filtros de ID e responsável e devolve seus dados e totais."""
        campanha = get_object_or_404(consulta_campanhas(), pk=pk, ong__responsavel=request.user)
        return Response(CampanhaResposta(campanha).data)


class EstadoView(BaseView):
    """Recebe ações autenticadas de mudança de estado para campanhas do responsável."""
    protegida = True

    @documentar("Publicar, pausar, reativar ou encerrar campanha", "Campanhas", CampanhaResposta, EstadoEntrada,
        exemplo={"acao": "publicar"})
    def post(self, request, pk):
        """Valida a ação e deixa o serviço conferir o estado atual antes de aplicar a transição."""
        dados = validar(EstadoEntrada, request.data)
        campanha = get_object_or_404(Campanha, pk=pk, ong__responsavel=request.user)
        return Response(CampanhaResposta(mudar_estado(campanha, **dados)).data)


# --- Postagens ---
# Atende a leitura pública e a gestão autenticada de notícias em JSON usando o formulário das telas.
def salvar_postagem(dados, postagem):
    """Adapta campanha_id ao formulário e devolve erros com o nome do campo usado pela API antes
    de salvar."""
    if "campanha_id" in dados:
        dados["campanha"] = dados.pop("campanha_id")
    try:
        form = formulario(PostagemForm, dados, postagem)
    except ValidationError as erro:
        raise ValidationError({"campanha_id" if campo == "campanha" else campo: mensagens
            for campo, mensagens in erro.detail.items()}) from erro
    return form.save()


class PostagensView(BaseView):
    """Oferece a lista pública e a criação de notícias por responsável de ONG aprovada."""
    filtro = PostagemFiltro
    painel = False

    # O decorator descreve o endpoint no OpenAPI; serializers definem os campos JSON e os filtros.
    @documentar("Listar postagens publicadas", "Postagens", PostagemResposta, filtros=PostagemFiltro, lista=True)
    def get(self, request):
        """Aplica a visibilidade pública ou do painel e os filtros antes de paginar as notícias."""
        consulta = Postagem.objects.all()
        consulta = consulta.filter(ong=self.minha_ong()) if self.painel else consulta.filter(publicada=True, ong__status="aprovada")
        if busca := self.filtros.get("q"):
            # __icontains procura o trecho sem distinguir maiúsculas no título ou no conteúdo.
            consulta = consulta.filter(Q(titulo__icontains=busca) | Q(conteudo__icontains=busca))
        for campo in ("ong_id", "campanha_id", "publicada"):
            if campo in self.filtros:
                consulta = consulta.filter(**{campo: self.filtros[campo]})
        return self.paginar(self.ordenar(consulta, "-criada_em"), PostagemResposta)

    @documentar("Criar postagem da minha ONG", "Postagens", PostagemResposta, PostagemEntrada, status=201,
        exemplo={"titulo": "Novidades", "conteudo": "Recebemos doações.", "publicada": True})
    def post(self, request):
        """Vincula a notícia à ONG aprovada da sessão e deixa o formulário validar publicação e
        campanha."""
        dados = validar(PostagemEntrada, request.data)
        ong = self.minha_ong()
        if ong.status != "aprovada":
            raise PermissionDenied("A ONG precisa de aprovação para criar postagens.")
        return Response(PostagemResposta(salvar_postagem(dados, Postagem(ong=ong))).data, status=201)


class PainelPostagensView(PostagensView):
    """Reutiliza a lista com sessão obrigatória e acesso aos rascunhos da própria ONG."""
    http_method_names = ["get"]
    protegida = True
    painel = True
    filtro = PainelPostagemFiltro

    @documentar("Listar minhas postagens, incluindo rascunhos", "Postagens", PostagemResposta, filtros=PainelPostagemFiltro, lista=True)
    def get(self, request):
        """Executa a listagem herdada com os filtros e a visibilidade do painel."""
        return super().get(request)


class PostagemView(BaseView):
    """Combina a consulta pública de notícia com edição e exclusão restritas ao dono da ONG."""
    @documentar("Consultar postagem publicada", "Postagens", PostagemResposta)
    def get(self, request, pk):
        """Devolve uma notícia publicada por ONG aprovada ou responde 404."""
        postagem = get_object_or_404(Postagem, pk=pk, publicada=True, ong__status="aprovada")
        return Response(PostagemResposta(postagem).data)

    @documentar("Editar minha postagem", "Postagens", PostagemResposta, PostagemEntrada, exemplo={"publicada": True})
    def patch(self, request, pk):
        """Edita parcialmente a notícia do responsável, mantendo a linha travada enquanto valida
        e grava."""
        dados = validar(PostagemEntrada, request.data, parcial=True)
        with transaction.atomic():
            # Trava a notícia até concluir a edição; o filtro do dono retorna 404 para terceiros.
            postagem = get_object_or_404(Postagem.objects.select_for_update(of=("self",)), pk=pk, ong__responsavel=request.user)
            postagem = salvar_postagem(dados, postagem)
        return Response(PostagemResposta(postagem).data)

    @documentar("Excluir minha postagem", "Postagens", entrada=Entrada, status=204, exemplo={})
    def delete(self, request, pk):
        """Remove a notícia da ONG do usuário e responde 204 sem conteúdo."""
        validar(Entrada, request.data)
        get_object_or_404(Postagem, pk=pk, ong__responsavel=request.user).delete()
        return Response(status=204)


class PainelPostagemView(BaseView):
    """Exige sessão para consultar uma notícia própria, incluindo a não publicada."""
    protegida = True

    @documentar("Consultar minha postagem, incluindo rascunho", "Postagens", PostagemResposta)
    def get(self, request, pk):
        """Busca o detalhe pelo ID e pelo responsável, sem aplicar o filtro público de
        publicação."""
        postagem = get_object_or_404(Postagem, pk=pk, ong__responsavel=request.user)
        return Response(PostagemResposta(postagem).data)


# --- Contribuições ---
# Atende declarações e análises em JSON, limitando os dados ao autor ou à ONG que os recebe.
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


# --- Relatórios ---
# Entrega o relatório privado em JSON ou CSV, usando a mesma consulta e validação das telas.
class RelatorioView(BaseView):
    """Exige sessão para consultar por período as campanhas da ONG do usuário."""
    protegida = True
    filtro = RelatorioFiltro
    exportar = False

    # O decorator descreve a operação no OpenAPI; os serializers validam filtros e apresentam o relatório
    # JSON.
    @documentar("Consultar relatório por criação da contribuição", "Relatórios", RelatorioResposta, filtros=RelatorioFiltro)
    def get(self, request):
        """Valida período e campanha pelo formulário compartilhado e consulta os totais. O modo
        da view escolhe entre JSON e o mesmo CSV da tela."""
        ong = self.minha_ong()
        filtros = dict(self.filtros)
        if "campanha_id" in filtros:
            filtros["campanha"] = filtros.pop("campanha_id")
        form = RelatorioForm(filtros, ong=ong)
        if not form.is_valid():
            raise ValidationError({"campanha_id" if campo == "campanha" else campo: list(erros) for campo, erros in form.errors.items()})
        linhas = consultar_relatorio(ong, form.cleaned_data)
        gerado_em = timezone.now()
        if self.exportar:
            resposta = HttpResponse(gerar_csv(linhas, form.cleaned_data, gerado_em), content_type="text/csv; charset=utf-8")
            resposta["Content-Disposition"] = 'attachment; filename="relatorio-campanhas.csv"'
            return resposta
        return Response(RelatorioResposta({**form.cleaned_data, "gerado_em": gerado_em,
            "criterio_periodo": "criacao_contribuicao", "campanhas": linhas}).data)


class ExportarRelatorioView(RelatorioView):
    """Reutiliza o relatório com o modo de download CSV ativado."""
    exportar = True

    @documentar("Exportar o mesmo CSV do relatório da tela", "Relatórios", resposta=OpenApiTypes.BINARY, filtros=RelatorioFiltro, mime="text/csv")
    def get(self, request):
        """Executa a consulta herdada e documenta a resposta como arquivo CSV."""
        return super().get(request)
