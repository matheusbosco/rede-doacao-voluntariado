"""Publica as rotas JSON de autenticação, ONGs, campanhas, postagens, contribuições e relatórios."""
from django.urls import path

from . import views

app_name = "api"
urlpatterns = [
    path("auth/csrf/", views.CSRFView.as_view(), name="csrf"),
    path("auth/cadastro/", views.CadastroView.as_view(), name="cadastro"),
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
    path("auth/me/", views.MeView.as_view(), name="me"),
    path("ongs/", views.OngsView.as_view(), name="ongs"),
    path("ongs/<int:pk>/", views.OngView.as_view(), name="ong"),
    path("ongs/<int:pk>/reenviar/", views.ReenviarView.as_view(), name="reenviar"),
    path("painel/ong/", views.PainelOngView.as_view(), name="painel-ong"),
    path("admin/ongs/", views.AdminOngsView.as_view(), name="admin-ongs"),
    path("admin/ongs/<int:pk>/analise/", views.AnaliseView.as_view(), name="analise"),
    path("campanhas/", views.CampanhasView.as_view(), name="campanhas"),
    path("campanhas/<int:pk>/", views.CampanhaView.as_view(), name="campanha"),
    path("campanhas/<int:pk>/estado/", views.EstadoView.as_view(), name="estado"),
    path("painel/campanhas/", views.PainelCampanhasView.as_view(), name="painel-campanhas"),
    path("painel/campanhas/<int:pk>/", views.PainelCampanhaView.as_view(), name="painel-campanha"),
    path("postagens/", views.PostagensView.as_view(), name="postagens"),
    path("postagens/<int:pk>/", views.PostagemView.as_view(), name="postagem"),
    path("painel/postagens/", views.PainelPostagensView.as_view(), name="painel-postagens"),
    path("painel/postagens/<int:pk>/", views.PainelPostagemView.as_view(), name="painel-postagem"),
    path("contribuicoes/", views.ContribuicoesView.as_view(), name="contribuicoes"),
    path("contribuicoes/<int:pk>/", views.ContribuicaoView.as_view(), name="contribuicao"),
    path("contribuicoes/<int:pk>/cancelar/", views.CancelarView.as_view(), name="cancelar"),
    path("contribuicoes/<int:pk>/avaliacao/", views.AvaliacaoView.as_view(), name="avaliacao"),
    path("painel/contribuicoes/", views.PainelContribuicoesView.as_view(), name="painel-contribuicoes"),
    path("relatorios/campanhas/", views.RelatorioView.as_view(), name="relatorio"),
    path("relatorios/campanhas/exportar/", views.ExportarRelatorioView.as_view(), name="exportar"),
]
