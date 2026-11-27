"""Oferece uma verificação pública de que a aplicação responde, sem consultar o banco."""
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET


# Métodos recusados retornam 405 mesmo sem token CSRF.
# Decorators envolvem a view: require_GET limita a GET e csrf_exempt dispensa token nesta checagem pública.
@require_GET
@csrf_exempt
def health(request):
    """Responde somente com o estado ok para a checagem de disponibilidade da aplicação."""
    return JsonResponse({"status": "ok"})
