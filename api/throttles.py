"""Define throttles, que limitam a frequência por IP ou usuário conforme as taxas de settings."""
from hashlib import sha256

from rest_framework.throttling import SimpleRateThrottle


class LeituraPublica(SimpleRateThrottle):
    """Aplica o escopo de leitura pública somente a GET de visitantes sem sessão."""
    scope = "publica"

    def get_cache_key(self, request, view):
        """Separa o contador de leitura pelo IP do visitante e dispensa os demais casos."""
        if request.user.is_authenticated or request.method != "GET":
            return None
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class Usuario(SimpleRateThrottle):
    """Aplica o limite geral às requisições de usuários autenticados."""
    scope = "usuario"

    def get_cache_key(self, request, view):
        """Usa o ID da conta para compartilhar seu contador entre requisições autenticadas."""
        if not request.user.is_authenticated:
            return None
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}


class Escrita(Usuario):
    """Acrescenta um contador de escrita ao limite geral do usuário."""
    scope = "escrita"

    def get_cache_key(self, request, view):
        """Reutiliza a chave por usuário nas operações que não sejam GET."""
        return None if request.method == "GET" else super().get_cache_key(request, view)


class Login(SimpleRateThrottle):
    """Separa tentativas de entrada pela combinação de IP e nome de usuário normalizado."""
    scope = "login"

    def get_cache_key(self, request, view):
        """Calcula a chave do contador sem guardar o nome de usuário em texto na própria chave."""
        nome = str(request.data.get("username", "")).strip().casefold()
        # O hash combina IP e nome em tamanho fixo; a senha não participa da chave.
        ident = sha256(f"{self.get_ident(request)}:{nome}".encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": ident}


class Cadastro(SimpleRateThrottle):
    """Limita tentativas de cadastro por IP, independentemente da conta informada."""
    scope = "cadastro"

    def get_cache_key(self, request, view):
        """Agrupa as tentativas de cadastro feitas a partir do mesmo endereço de rede."""
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}
