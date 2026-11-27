"""Atende os formulários de contribuição, as listas do doador e da ONG e traduz os resultados dos serviços em mensagens de tela."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from campaigns.models import Campanha
from campaigns.services import ConflitoEstado
from organizations.models import Ong

from .forms import ContribuicaoForm, FiltroContribuicaoForm, FiltroRecebidasForm
from .models import Contribuicao
from .services import avaliar_contribuicao, cancelar_contribuicao, criar_contribuicao, editar_contribuicao


# O decorator exige sessão; require_http_methods limita esta view a GET e POST.
@login_required
@require_http_methods(["GET", "POST"])
def criar(request, pk):
    """Abre a declaração para a campanha disponível e registra os dados válidos usando o usuário
    da sessão."""
    campanha = get_object_or_404(Campanha.objects.select_related("ong"), pk=pk)
    if campanha.ong.responsavel_id == request.user.pk or not campanha.disponivel:
        raise Http404
    form = ContribuicaoForm(request.POST if request.method == "POST" else None, tipo=campanha.tipo)
    if request.method == "POST" and form.is_valid():
        try:
            criar_contribuicao(request.user, campanha, form.cleaned_data)
        except (ValidationError, PermissionDenied) as erro:
            form.add_error(None, "; ".join(erro.messages) if isinstance(erro, ValidationError) else str(erro))
        else:
            messages.success(request, "Contribuição declarada. Aguarde a análise da ONG.")
            return redirect("contribuicao-minhas")
    return render(request, "contributions/formulario.html", {"form": form, "campanha": campanha})


@login_required
@require_http_methods(["GET", "POST"])
def editar(request, pk):
    # 404 e não 403: assim ninguém descobre se a contribuição de outro usuário existe.
    """Exibe os dados da declaração do autor e envia a edição ao serviço, que reconfere o estado
    ao gravar."""
    contribuicao = get_object_or_404(Contribuicao.objects.select_related("campanha"), pk=pk, autor=request.user)
    if contribuicao.status != "declarada":
        messages.error(request, "Somente contribuições declaradas podem ser editadas.")
        return redirect("contribuicao-minhas")
    inicial = {campo: getattr(contribuicao, campo) for campo in ("valor", "quantidade", "observacao")}
    form = ContribuicaoForm(request.POST if request.method == "POST" else None, tipo=contribuicao.tipo, initial=inicial)
    if request.method == "POST" and form.is_valid():
        try:
            editar_contribuicao(pk, request.user, form.cleaned_data)
        except (ValidationError, ConflitoEstado) as erro:
            form.add_error(None, "; ".join(erro.messages) if isinstance(erro, ValidationError) else str(erro))
        else:
            messages.success(request, "Contribuição atualizada.")
            return redirect("contribuicao-minhas")
    return render(request, "contributions/formulario.html", {"form": form, "campanha": contribuicao.campanha, "contribuicao": contribuicao})


@login_required
@require_POST
def cancelar(request, pk):
    """Confere a autoria pela URL e solicita o cancelamento sem excluir o histórico."""
    get_object_or_404(Contribuicao, pk=pk, autor=request.user)
    try:
        cancelar_contribuicao(pk, request.user)
    except ConflitoEstado as erro:
        messages.error(request, str(erro))
    else:
        messages.success(request, "Contribuição cancelada.")
    return redirect("contribuicao-minhas")


@login_required
@require_POST
def avaliar(request, pk):
    # O filtro percorre contribuição, campanha e ONG até o responsável; terceiros recebem 404.
    """Confere que a contribuição pertence à ONG do usuário e encaminha a ação de análise ao
    serviço."""
    get_object_or_404(Contribuicao, pk=pk, campanha__ong__responsavel=request.user)
    try:
        avaliar_contribuicao(pk, request.user, request.POST.get("acao", ""), request.POST.get("motivo", ""))
    except (ValidationError, ConflitoEstado) as erro:
        messages.error(request, "; ".join(erro.messages) if isinstance(erro, ValidationError) else str(erro))
    else:
        messages.success(request, "Contribuição analisada.")
    return redirect("contribuicao-painel")


# --- Listas ---
# Monta as listas de contribuições do doador e de recebimentos da ONG.
def renderizar_lista(request, contribuicoes, form, recebidas=False):
    """Aplica filtros e pagina a consulta recebida; no painel, mostra declaradas e aceitas quando
    não há estado escolhido."""
    if form.is_valid():
        dados = form.cleaned_data
        for campo in ("tipo", "campanha"):
            if dados.get(campo):
                contribuicoes = contribuicoes.filter(**{campo: dados[campo]})
        if dados["status"] and dados["status"] != "todos":
            contribuicoes = contribuicoes.filter(status=dados["status"])
        # Sem escolha de estado, o painel prioriza o que ainda aguarda análise ou realização.
        elif recebidas and not dados["status"]:
            contribuicoes = contribuicoes.filter(status__in=["declarada", "aceita"])
    else:
        contribuicoes = contribuicoes.none()
    pagina = Paginator(contribuicoes.order_by("-criada_em", "-pk"), 20).get_page(request.GET.get("page"))
    parametros = request.GET.copy()
    parametros.pop("page", None)
    return render(request, "contributions/lista.html", {
        "pagina": pagina, "form": form, "recebidas": recebidas, "filtros": parametros.urlencode(),
    })


# O decorator exige sessão antes de a view consultar os dados do usuário.
@login_required
@require_GET
def minhas(request):
    """Consulta apenas as contribuições declaradas pelo usuário logado, em qualquer estado."""
    contribuicoes = Contribuicao.objects.select_related("campanha").filter(autor=request.user)
    return renderizar_lista(request, contribuicoes, FiltroContribuicaoForm(request.GET))


@login_required
@require_GET
def painel(request):
    """Consulta as contribuições de todas as campanhas da ONG do responsável logado."""
    ong = Ong.objects.filter(responsavel=request.user).first()
    if not ong:
        messages.info(request, "Cadastre uma ONG para acessar as contribuições recebidas.")
        return redirect("ong-nova")
    # select_related traz os vínculos na mesma consulta; campanha__ong percorre a relação até a ONG.
    contribuicoes = Contribuicao.objects.select_related("campanha", "autor").filter(campanha__ong=ong)
    return renderizar_lista(request, contribuicoes, FiltroRecebidasForm(request.GET, ong=ong), recebidas=True)
