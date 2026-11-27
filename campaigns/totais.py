"""Acrescenta às consultas de campanha a soma das contribuições confirmadas."""
from decimal import Decimal

from django.db.models import Case, DecimalField, F, Q, Sum, Value, When
from django.db.models.functions import Coalesce


def anotar_totais(campanhas, filtro=Q()):
    """Soma a medida de cada campanha em uma consulta: valor para dinheiro, quantidade para itens
    ou horas. Aceita um filtro extra, como o período do relatório."""
    # Case escolhe qual coluna somar; F aponta para os campos das contribuições ligadas à campanha.
    medida = Case(
        When(tipo="dinheiro", then=F("contribuicoes__valor")),
        default=F("contribuicoes__quantidade"),
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )
    # annotate acrescenta o total a cada campanha; Coalesce troca a soma nula por zero quando nada foi
    # confirmado.
    return campanhas.annotate(total_confirmado=Coalesce(
        Sum(medida, filter=filtro & Q(contribuicoes__status="confirmada")),
        Value(Decimal("0.00")), output_field=DecimalField(max_digits=12, decimal_places=2),
    ))
