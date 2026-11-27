"""Lê o corpo JSON das requisições com um limite de tamanho antes da interpretação."""
from io import BytesIO

from rest_framework.parsers import JSONParser

from .exceptions import ErroAPI


class JSONLimitado(JSONParser):
    """Adapta o parser JSON do DRF para recusar corpos com mais de 64 KiB."""
    def parse(self, stream, media_type=None, parser_context=None):
        # O byte extra permite detectar excesso sem carregar um corpo arbitrariamente grande na memória.
        """Lê até um byte além do limite, recusa excesso e entrega o conteúdo permitido ao parser
        JSON."""
        conteudo = stream.read(65537)
        if len(conteudo) > 65536:
            raise ErroAPI("validacao", "O corpo JSON deve ter no máximo 64 KiB.", 413)
        return super().parse(BytesIO(conteudo), media_type, parser_context)
