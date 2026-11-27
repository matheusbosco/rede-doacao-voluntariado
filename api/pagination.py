"""Define o tamanho e a validação das páginas nas listagens JSON."""
from rest_framework.pagination import PageNumberPagination
from rest_framework.exceptions import ValidationError


class Paginacao(PageNumberPagination):
    """Usa 20 registros por padrão e aceita páginas com até 100 registros, escolhidas por
    page_size."""
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_page_size(self, request):
        """Exige um inteiro ASCII entre 1 e 100, em vez de corrigir silenciosamente uma entrada
        inválida."""
        valor = request.query_params.get("page_size", "20")
        if not valor.isascii() or not valor.isdigit() or not 1 <= int(valor) <= 100:
            raise ValidationError({"page_size": ["Informe um inteiro entre 1 e 100."]})
        return int(valor)
