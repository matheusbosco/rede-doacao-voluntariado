"""Consulta o ViaCEP com endereço fixo, valida a resposta e reaproveita resultados por 24 horas."""
import logging
import re
from datetime import timedelta

import requests
from django.utils import timezone

from .models import CacheCep
from .ufs import UFS

logger = logging.getLogger(__name__)

URL = "https://viacep.com.br/ws/{cep}/json/"
# Os prazos de conexão e leitura evitam que uma consulta sem resposta mantenha a requisição esperando
# indefinidamente.
TIMEOUT = (2, 3)  # conexão, leitura (segundos)
VALIDADE_CACHE = timedelta(hours=24)


class CepInvalido(ValueError):
    """Indica que a entrada não tem o formato de CEP aceito pela consulta."""
    pass


class CepNaoEncontrado(Exception):
    """Distingue um CEP inexistente de uma falha no serviço externo."""
    pass


class ViaCepIndisponivel(Exception):
    """Sinaliza falha de rede, status inesperado ou dados que não passam pela validação da
    resposta."""
    pass


def normalizar_cep(valor: str) -> str:
    """Aceita oito dígitos com hífen opcional e retira espaços externos e o hífen."""
    if not isinstance(valor, str) or not re.fullmatch(r"[0-9]{5}-?[0-9]{3}", valor.strip()):
        raise CepInvalido("Informe um CEP com 8 dígitos.")
    return valor.strip().replace("-", "")


def _texto(dados: dict, campo: str, *, obrigatorio: bool, maximo: int) -> str:
    """Confere tipo, tamanho e preenchimento de um campo textual recebido do ViaCEP."""
    valor = dados.get(campo)
    if not isinstance(valor, str):
        raise ViaCepIndisponivel(f"campo {campo} inválido")
    valor = valor.strip()
    if len(valor) > maximo:
        raise ViaCepIndisponivel(f"campo {campo} muito longo")
    if obrigatorio and not valor:
        raise ViaCepIndisponivel(f"campo {campo} ausente")
    return valor


def _buscar_externo(cep: str) -> dict:
    """Busca o CEP no host fixo e confere status, JSON, campos e correspondência com o CEP
    solicitado."""
    try:
        resposta = requests.get(
            # Não segue redirecionamentos: a consulta deve permanecer no endereço fixo do ViaCEP.
            URL.format(cep=cep), timeout=TIMEOUT, allow_redirects=False,
            headers={"Accept": "application/json"},
        )
    except requests.RequestException as erro:
        logger.warning("viacep: falha de rede (%s)", type(erro).__name__)
        raise ViaCepIndisponivel("falha de rede") from erro

    if resposta.status_code != 200:
        logger.warning("viacep: status %s", resposta.status_code)
        raise ViaCepIndisponivel(f"status {resposta.status_code}")

    try:
        dados = resposta.json()
    except ValueError as erro:
        logger.warning("viacep: resposta que não é JSON")
        raise ViaCepIndisponivel("resposta inválida") from erro
    if not isinstance(dados, dict):
        raise ViaCepIndisponivel("resposta inválida")

    if dados.get("erro") in (True, "true"):
        raise CepNaoEncontrado(cep)

    cep_resposta = _texto(dados, "cep", obrigatorio=True, maximo=9)
    if not re.fullmatch(r"[0-9]{5}-?[0-9]{3}", cep_resposta):
        raise ViaCepIndisponivel("CEP da resposta inválido")
    cep_resposta = cep_resposta.replace("-", "")
    uf = _texto(dados, "uf", obrigatorio=True, maximo=2).upper()
    # Recusa endereço de outro CEP e UF fora da lista antes de guardar a resposta.
    if cep_resposta != cep or uf not in UFS:
        raise ViaCepIndisponivel("resposta divergente")
    return {
        "cep": cep,
        "logradouro": _texto(dados, "logradouro", obrigatorio=False, maximo=200),
        "bairro": _texto(dados, "bairro", obrigatorio=False, maximo=100),
        "cidade": _texto(dados, "localidade", obrigatorio=True, maximo=100),
        "uf": uf,
    }


def consultar_cep(valor: str) -> dict:
    """Reutiliza o endereço ainda válido ou consulta o ViaCEP e atualiza o cache, informando a
    origem do resultado."""
    cep = normalizar_cep(valor)
    # __gt significa maior que: só reutiliza o cache cuja expiração ainda está no futuro.
    em_cache = CacheCep.objects.filter(cep=cep, expira_em__gt=timezone.now()).first()
    if em_cache:
        return {
            "cep": cep, "logradouro": em_cache.logradouro, "bairro": em_cache.bairro,
            "cidade": em_cache.cidade, "uf": em_cache.uf, "origem": "cache",
        }

    dados = _buscar_externo(cep)
    CacheCep.objects.update_or_create(
        cep=cep, defaults={**{k: v for k, v in dados.items() if k != "cep"},
                           "expira_em": timezone.now() + VALIDADE_CACHE},
    )
    return {**dados, "origem": "viacep"}
