"""Monta o CSV do relatório com números locais e proteção contra fórmulas nos campos de texto."""
import csv
from io import StringIO

from django.utils import timezone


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
