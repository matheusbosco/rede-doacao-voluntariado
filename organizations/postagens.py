"""Reúne os formulários e as telas de consulta e gestão das notícias das ONGs."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from campaigns.models import Campanha

from .models import Ong, Postagem


class PostagemForm(forms.ModelForm):
    """Edita título, conteúdo, campanha vinculada e opção de publicação de uma notícia."""
    class Meta:
        """Configura o ModelForm: associa os campos editáveis ao modelo Postagem."""
        model = Postagem
        fields = ("titulo", "conteudo", "campanha", "publicada")

    def __init__(self, *args, **kwargs):
        """Oferece somente campanhas da ONG que já está ligada à postagem."""
        super().__init__(*args, **kwargs)
        # O queryset define as opções do campo e também rejeita um ID de campanha de outra ONG enviado à
        # mão.
        self.fields["campanha"].queryset = Campanha.objects.filter(ong_id=self.instance.ong_id).order_by("titulo", "pk")


class BuscaPostagemForm(forms.Form):
    """Valida a busca por texto e oferece apenas ONGs aprovadas como filtro."""
    q = forms.CharField(label="Buscar", max_length=100, required=False)
    ong = forms.ModelChoiceField(label="ONG", queryset=Ong.objects.filter(status=Ong.Status.APROVADA).order_by("nome", "pk"), required=False)


# O decorator restringe a view a GET; as ações do painel também usam login_required para exigir sessão.
@require_GET
def lista(request):
    """Lista notícias publicadas por ONGs aprovadas, com busca e paginação."""
    form = BuscaPostagemForm(request.GET)
    postagens = Postagem.objects.select_related("ong").filter(publicada=True, ong__status=Ong.Status.APROVADA)
    if form.is_valid():
        if form.cleaned_data["q"]:
            busca = form.cleaned_data["q"]
            # __icontains procura o trecho sem distinguir maiúsculas no título ou no conteúdo.
            postagens = postagens.filter(Q(titulo__icontains=busca) | Q(conteudo__icontains=busca))
        if form.cleaned_data["ong"]:
            postagens = postagens.filter(ong=form.cleaned_data["ong"])
    else:
        postagens = postagens.none()
    pagina = Paginator(postagens.order_by("-criada_em", "-pk"), 20).get_page(request.GET.get("page"))
    parametros = request.GET.copy()
    parametros.pop("page", None)
    return render(request, "organizations/postagens_lista.html", {"form": form, "pagina": pagina, "filtros": parametros.urlencode()})


@require_GET
def detalhe(request, pk):
    """Abre uma notícia apenas quando ela está publicada e sua ONG segue aprovada."""
    postagem = get_object_or_404(
        Postagem.objects.select_related("ong", "campanha"), pk=pk,
        publicada=True, ong__status=Ong.Status.APROVADA,
    )
    return render(request, "organizations/postagem_detalhe.html", {"postagem": postagem})


@login_required
@require_GET
def painel(request):
    """Mostra ao responsável todas as notícias da própria ONG, incluindo as não publicadas."""
    ong = Ong.objects.filter(responsavel=request.user).first()
    if not ong:
        messages.info(request, "Cadastre uma ONG para acessar suas postagens.")
        return redirect("ong-nova")
    return render(request, "organizations/postagens_painel.html", {
        "ong": ong, "postagens": ong.postagens.order_by("-criada_em", "-pk"),
    })


@login_required
@require_http_methods(["GET", "POST"])
def nova(request):
    """Cria uma postagem vinculada à ONG aprovada do usuário e valida os campos pelo formulário."""
    ong = Ong.objects.filter(responsavel=request.user).first()
    if not ong:
        messages.info(request, "Cadastre uma ONG para criar postagens.")
        return redirect("ong-nova")
    if ong.status != Ong.Status.APROVADA:
        messages.error(request, "A ONG precisa de aprovação para criar postagens.")
        return redirect("postagem-painel")
    # A ONG já vem da sessão; o formulário não deixa o usuário escolher outra como autora da notícia.
    form = PostagemForm(request.POST if request.method == "POST" else None, instance=Postagem(ong=ong))
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Postagem criada.")
        return redirect("postagem-painel")
    return render(request, "organizations/postagem_formulario.html", {"form": form})


@login_required
@require_http_methods(["GET", "POST"])
def editar(request, pk):
    # O filtro pelo responsável responde 404 para notícias de outras ONGs, sem revelar sua existência.
    """Permite ao dono alterar a notícia e impede publicar se a ONG perdeu a aprovação."""
    postagem = get_object_or_404(Postagem.objects.select_related("ong"), pk=pk, ong__responsavel=request.user)
    if request.method == "POST" and request.POST.get("publicada") and postagem.ong.status != Ong.Status.APROVADA:
        messages.error(request, "A ONG precisa de aprovação para publicar postagens.")
        return redirect("postagem-painel")
    form = PostagemForm(request.POST if request.method == "POST" else None, instance=postagem)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Postagem atualizada.")
        return redirect("postagem-painel")
    return render(request, "organizations/postagem_formulario.html", {"form": form, "postagem": postagem})


@login_required
@require_POST
def excluir(request, pk):
    """Remove uma notícia apenas quando ela pertence à ONG do usuário logado."""
    postagem = get_object_or_404(Postagem, pk=pk, ong__responsavel=request.user)
    postagem.delete()
    messages.success(request, "Postagem excluída.")
    return redirect("postagem-painel")
