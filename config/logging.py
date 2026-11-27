"""Formata os logs e substitui padrões de credenciais presentes nas mensagens e nos tracebacks."""
import logging
import re

# URLs com usuário e senha (postgres://usuario:senha@host) e pares chave=valor sensíveis.
_URL_COM_CREDENCIAL = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)[^\s/@:]+:[^\s/@]+@")
_PAR_SENSIVEL = re.compile(
    r"(?i)\b(password|passwd|senha|secret_key|secret|token|api_key|database_url)\b(\s*[=:]\s*)\S+"
)


def redigir(texto: str) -> str:
    """Substitui credenciais em URLs e valores associados às chaves sensíveis reconhecidas pelas
    expressões regulares."""
    texto = _URL_COM_CREDENCIAL.sub(r"\1[redigido]@", texto)
    return _PAR_SENSIVEL.sub(r"\1\2[redigido]", texto)


class FormatoSeguro(logging.Formatter):
    """Mantém o texto e o traceback do log, substituindo os padrões de credenciais reconhecidos
    por [redigido]."""

    def __init__(self, fmt="%(levelname)s %(name)s %(message)s", **kwargs):
        """Define o formato padrão com nível, nome do logger e mensagem, aceitando as opções do
        formatador."""
        super().__init__(fmt, **kwargs)

    def format(self, record):
        """Aplica as substituições ao texto já formatado, incluindo o traceback quando houver
        exceção."""
        return redigir(super().format(record))
