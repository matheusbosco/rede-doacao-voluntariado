"""Agrupa contribuições por campanha e estado dentro do período pedido pelo responsável."""
from datetime import datetime, time, timedelta, timezone as fuso
from zoneinfo import ZoneInfo

from django.db.models import Count, Q

from campaigns.totais import anotar_totais
from contributions.models import Contribuicao


def consultar_relatorio(ong, filtros):
    """Seleciona pela data de criação em São Paulo e conta os estados atuais, sem dados dos
    autores. Cada campanha mantém sua própria medida; só as confirmadas entram no total."""
    sao_paulo = ZoneInfo("America/Sao_Paulo")
    inicio = datetime.combine(filtros["inicio"], time.min, sao_paulo).astimezone(fuso.utc)
    # Usa o início do dia seguinte como limite exclusivo, incluindo todo o último dia sem depender de
    # microssegundos.
    fim = datetime.combine(filtros["fim"] + timedelta(days=1), time.min, sao_paulo).astimezone(fuso.utc)
    campanhas = ong.campanhas.all()
    if filtros.get("campanha"):
        campanhas = campanhas.filter(pk=filtros["campanha"].pk)
    if filtros.get("tipo"):
        campanhas = campanhas.filter(tipo=filtros["tipo"])
    # __gte inclui o início; __lt exclui o fim. O caminho com __ consulta a data nas contribuições da
    # campanha.
    periodo = Q(contribuicoes__criada_em__gte=inicio, contribuicoes__criada_em__lt=fim)
    campanhas = anotar_totais(campanhas, periodo)
    contagens = {
        f"{status}s": Count("contribuicoes", filter=periodo & Q(contribuicoes__status=status))
        for status in Contribuicao.Status.values
    }
    # annotate acrescenta a contagem de cada estado; values entrega dicionários sem carregar autores.
    return list(campanhas.annotate(**contagens).order_by("titulo", "pk").values(
        "id", "titulo", "tipo", "unidade", "meta", "total_confirmado", *contagens,
    ))
