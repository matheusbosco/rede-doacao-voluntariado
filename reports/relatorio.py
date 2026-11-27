"""Consulta do relatório e geração do CSV.

A mesma consulta serve a tela, a impressão, o CSV e a API."""
import csv
from datetime import datetime, time, timedelta, timezone as fuso
from io import StringIO
from zoneinfo import ZoneInfo

from django.db.models import Count, Q
from django.utils import timezone

from campaigns.models import anotar_totais
from contributions.models import Contribuicao


# --- Consulta ---
# Agrupa contribuições por campanha e estado dentro do período pedido pelo responsável.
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


# --- CSV ---
# Monta o CSV do relatório com números locais e proteção contra fórmulas nos campos de texto.
def texto_seguro(valor):
    """Prefixa com apóstrofo textos que uma planilha poderia interpretar como fórmula."""
    texto = str(valor)
    return "'" + texto if texto.startswith(("=", "+", "-", "@")) else texto


def gerar_csv(linhas, filtros, gerado_em):
    """Produz o CSV completo em UTF-8, com separador de ponto e vírgula, período e instante de
    geração."""
    saida = StringIO(newline="")
    escritor = csv.writer(saida, delimiter=";")
    campos = ("titulo", "tipo", "unidade", "meta", "total_confirmado", "declaradas", "aceitas", "confirmadas", "recusadas", "canceladas")
    escritor.writerow((*campos, "inicio", "fim", "gerado_em"))
    for linha in linhas:
        valores = []
        for campo in campos:
            valor = linha[campo]
            if campo in ("titulo", "tipo", "unidade"):
                valor = texto_seguro(valor)
            elif campo in ("meta", "total_confirmado"):
                valor = format(valor, ".2f").replace(".", ",")
            valores.append(valor)
        escritor.writerow((*valores, filtros["inicio"].isoformat(), filtros["fim"].isoformat(), timezone.localtime(gerado_em).isoformat()))
    # O BOM inicial ajuda programas de planilha a reconhecer os acentos em UTF-8.
    return ("\ufeff" + saida.getvalue()).encode("utf-8")
