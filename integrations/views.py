"""Entrega a consulta de CEP com sessão, limite por usuário e os erros do contrato legado."""
import time

from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from drf_spectacular.utils import OpenApiExample, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError

from .viacep import CepInvalido, CepNaoEncontrado, ViaCepIndisponivel, consultar_cep

LIMITE_POR_MINUTO = 10


def _erro(status: int, codigo: str, mensagem: str, **cabecalhos) -> JsonResponse:
    """Monta o erro legado de CEP e converte nomes de cabeçalho com sublinhado para hífen."""
    resposta = JsonResponse({"erro": {"codigo": codigo, "mensagem": mensagem}}, status=status)
    for nome, valor in cabecalhos.items():
        resposta[nome.replace("_", "-")] = valor
    return resposta


def _excedeu_limite(usuario_id: int) -> int | None:
    """Conta consultas numa janela fixa de um minuto por usuário e devolve a espera quando o
    limite foi excedido."""
    agora = int(time.time())
    janela = agora // 60
    chave = f"cep:{usuario_id}:{janela}"
    # A chave inclui o minuto; 70 segundos cobrem toda a janela e permitem descartar contadores antigos.
    cache.add(chave, 0, timeout=70)
    if cache.incr(chave) > LIMITE_POR_MINUTO:
        return (janela + 1) * 60 - agora
    return None


# O decorator aceita apenas GET antes de executar a consulta de endereço.
@require_GET
def consulta_cep(request, cep):
    """Exige usuário logado, aplica o limite e traduz os resultados do cliente ViaCEP para
    respostas JSON."""
    if not request.user.is_authenticated:
        return _erro(403, "autenticacao_necessaria", "Entre para consultar o CEP.")
    espera = _excedeu_limite(request.user.pk)
    if espera is not None:
        return _erro(429, "limite_excedido", "Muitas consultas. Tente novamente em instantes.",
                     Retry_After=str(espera))
    try:
        return JsonResponse(consultar_cep(cep))
    except CepInvalido as erro:
        return _erro(400, "validacao", str(erro))
    except CepNaoEncontrado:
        return _erro(404, "cep_nao_encontrado", "CEP não encontrado. Confira o número ou informe o endereço.")
    except ViaCepIndisponivel:
        return _erro(503, "endereco_indisponivel",
                     "Não foi possível consultar o CEP agora. Preencha o endereço manualmente.")


# Um serializer descreve os campos JSON; aqui ele serve para documentar o erro no OpenAPI.
erro_cep_schema = inline_serializer(name="ErroCEPLegado", fields={
    "erro": inline_serializer(name="DetalheErroCEP", fields={
        "codigo": serializers.CharField(), "mensagem": serializers.CharField(),
    }),
})


class ConsultaCepAPIView(APIView):
    """Adapta a view de CEP ao DRF e documenta seu contrato sem alterar os erros legados."""
    http_method_names = ["get"]
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    # Throttle limita a frequência de requisições; aqui a contagem já acontece em _excedeu_limite.
    throttle_classes = []

    # Este decorator descreve a operação no OpenAPI, incluindo respostas e exemplo.
    @extend_schema(
        summary="Consultar CEP com sessão (10 consultas por minuto)", tags=["Endereços"],
        auth=[{"cookieAuth": []}],
        description="Contrato legado: erros de CEP mantêm codigo e mensagem, sem campos. Limite por usuário com Retry-After.",
        responses={200: inline_serializer(name="EnderecoCEP", fields={
            campo: serializers.CharField() for campo in ("cep", "logradouro", "bairro", "cidade", "uf", "origem")
        }), **{status: erro_cep_schema for status in (400, 403, 404, 429, 503)}},
        examples=[OpenApiExample("Endereço", value={"cep": "01001000", "logradouro": "Praça da Sé", "bairro": "Sé", "cidade": "São Paulo", "uf": "SP", "origem": "cache"}, response_only=True)],
    )
    def get(self, request, cep):
        """Recusa parâmetros extras para o usuário autenticado e encaminha a requisição Django à
        view legada."""
        if request.user.is_authenticated and request.query_params:
            raise ValidationError({campo: ["Parâmetro desconhecido."] for campo in request.query_params})
        return consulta_cep(request._request, cep)
