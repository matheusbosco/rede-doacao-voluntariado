"""Acrescenta cabeçalhos de segurança que o Django 5.2 ainda não envia sozinho.

Apareceram como alerta no teste dinâmico com o OWASP ZAP: Content-Security-Policy,
Permissions-Policy e Cross-Origin-Resource-Policy.
"""

# Só o próprio site pode fornecer scripts, estilos, imagens e destinos de formulário.
# Os templates do DAI não têm script nem estilo inline, então não é preciso liberar 'unsafe-inline'.
CSP = "; ".join([
    "default-src 'self'",
    "img-src 'self' data:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])

# Swagger e Redoc carregam scripts de uma CDN e usam script inline; a CSP rígida quebraria essas páginas.
SEM_CSP = ("/api/docs/", "/api/redoc/")


class CabecalhosSeguranca:
    """Middleware: roda em toda resposta e acrescenta os cabeçalhos, sem trocar os que já existirem."""

    def __init__(self, get_response):
        """O Django chama uma vez ao subir, passando a próxima etapa da cadeia de middlewares."""
        self.get_response = get_response

    def __call__(self, request):
        """Deixa a view responder e depois completa os cabeçalhos da resposta."""
        resposta = self.get_response(request)
        if not request.path.startswith(SEM_CSP):
            resposta.headers.setdefault("Content-Security-Policy", CSP)
        # O DAI não usa câmera, microfone nem localização do navegador.
        resposta.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        # Outros sites não podem embutir os arquivos do DAI nas páginas deles.
        resposta.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        return resposta
