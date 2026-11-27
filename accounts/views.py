"""Atende o cadastro de contas e a página inicial do usuário autenticado."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from .forms import CadastroForm


# Decorators envolvem a view: este aceita só GET e POST; login_required exige uma sessão.
@require_http_methods(["GET", "POST"])
def cadastro(request):
    """Exibe o cadastro ou cria a conta válida e encaminha a pessoa para a tela de entrada."""
    if request.user.is_authenticated:
        return redirect("painel")
    form = CadastroForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Conta criada. Entre com seu usuário e senha.")
        return redirect("login")
    return render(request, "accounts/cadastro.html", {"form": form})


@login_required
def painel(request):
    """Exibe o painel apenas para quem já iniciou uma sessão."""
    return render(request, "accounts/painel.html")
