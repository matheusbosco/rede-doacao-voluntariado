"""Define autenticação por sessão, checagem CSRF e permissões de acesso da API."""
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import CSRFCheck, SessionAuthentication
from rest_framework.permissions import BasePermission
from rest_framework.exceptions import NotAuthenticated, PermissionDenied

from .exceptions import ErroAPI


class SessaoAuthentication(SessionAuthentication):
    """Usa a sessão do Django e devolve um erro CSRF com o código público esperado pela API."""
    def enforce_csrf(self, request):
        """Executa a checagem CSRF do DRF e converte uma recusa em erro padronizado da aplicação."""
        verificacao = CSRFCheck(lambda requisicao: None)
        verificacao.process_request(request)
        motivo = verificacao.process_view(request, None, (), {})
        if motivo:
            raise ErroAPI("csrf_invalido", "Token CSRF ausente ou inválido.", 403)


class Autenticado(BasePermission):
    """Exige usuário com sessão iniciada para liberar o acesso à view."""
    def has_permission(self, request, view):
        """Interrompe o acesso anônimo com o erro específico de autenticação necessária."""
        if not request.user.is_authenticated:
            raise NotAuthenticated()
        return True


class Equipe(Autenticado):
    """Acrescenta a exigência de is_staff à permissão de usuário autenticado."""
    def has_permission(self, request, view):
        """Confere primeiro a sessão e depois se o usuário pertence à equipe."""
        super().has_permission(request, view)
        if not request.user.is_staff:
            raise PermissionDenied()
        return True


class SegurancaSessao(OpenApiAuthenticationExtension):
    """Descreve no OpenAPI os cookies de sessão e o cabeçalho CSRF usados pela API."""
    target_class = "api.permissions.SessaoAuthentication"
    name = ["sessao", "csrf"]

    def get_security_requirement(self, auto_schema):
        """Indica quais credenciais a documentação deve exigir conforme o método e o acesso
        anônimo da view."""
        if auto_schema.method in ("POST", "PATCH", "DELETE"):
            if auto_schema.view.mutacao_anonima:
                return {"csrf": []}
            return {"sessao": [], "csrf": []}
        return {"sessao": []}

    def get_security_definition(self, auto_schema):
        """Descreve onde o cliente envia a sessão e o token CSRF nas requisições."""
        return [
            {"type": "apiKey", "in": "cookie", "name": "sessionid"},
            {"type": "apiKey", "in": "header", "name": "X-CSRFToken",
             "description": "Obtenha o cookie e o token em /api/v1/auth/csrf/. Obrigatório nas mutações."},
        ]
