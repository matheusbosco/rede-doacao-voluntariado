"""Define a campanha, as regras de seus campos, as medidas exibidas nas telas e na API e o cálculo dos totais confirmados."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxLengthValidator
from django.db import models
from django.db.models import Case, DecimalField, F, Q, Sum, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone

from organizations.models import Ong


class Campanha(models.Model):
    """Vincula uma meta em dinheiro, itens ou horas a uma ONG e a um período de arrecadação."""
    class Tipo(models.TextChoices):
        """Usa TextChoices para reunir os valores gravados no banco e seus rótulos de exibição."""
        DINHEIRO = "dinheiro", "Dinheiro"
        ITEM = "item", "Item"
        HORAS = "horas", "Horas"

    class Status(models.TextChoices):
        """Enumera os estados usados no ciclo de publicação da campanha."""
        RASCUNHO = "rascunho", "Rascunho"
        ATIVA = "ativa", "Ativa"
        PAUSADA = "pausada", "Pausada"
        ENCERRADA = "encerrada", "Encerrada"

    # PROTECT impede excluir uma ONG com campanhas; related_name permite consultá-las por ong.campanhas.
    ong = models.ForeignKey(Ong, on_delete=models.PROTECT, related_name="campanhas")
    titulo = models.CharField("título", max_length=150)
    descricao = models.TextField("descrição", validators=[MaxLengthValidator(5000)])
    tipo = models.CharField("tipo", max_length=8, choices=Tipo.choices)
    unidade = models.CharField("unidade", max_length=30)
    meta = models.DecimalField("meta", max_digits=12, decimal_places=2)
    data_inicio = models.DateField("data de início")
    data_fim = models.DateField("data de fim")
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.RASCUNHO)
    criada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        """Configura índices e restrições que o banco aplica aos registros de campanha."""
        indexes = [
            models.Index(fields=["ong", "status"], name="campanha_ong_status_idx"),
            models.Index(fields=["tipo", "status"], name="campanha_tipo_status_idx"),
        ]
        constraints = [
            # CheckConstraint impede meta zero ou negativa no banco; __gt significa maior que.
            models.CheckConstraint(condition=models.Q(meta__gt=0), name="campanha_meta_positiva"),
            models.CheckConstraint(
                # __gte significa maior ou igual; F compara com a data inicial da própria linha, impedindo
                # fim anterior.
                condition=models.Q(data_fim__gte=models.F("data_inicio")),
                name="campanha_datas_coerentes",
            ),
        ]

    def clean(self):
        """Confere meta, unidade e datas. Depois da primeira contribuição, impede mudar tipo ou
        unidade."""
        erros = {}
        if self.meta is not None and self.meta <= 0:
            erros["meta"] = "A meta deve ser maior que zero."
        if self.tipo == self.Tipo.ITEM and self.meta is not None and self.meta % 1:
            erros["meta"] = "A meta de itens deve ser inteira."
        unidades = {self.Tipo.DINHEIRO: "BRL", self.Tipo.HORAS: "hora"}
        if self.tipo in unidades and self.unidade != unidades[self.tipo]:
            erros["unidade"] = f"Para este tipo, a unidade deve ser {unidades[self.tipo]}."
        if self.data_inicio and self.data_fim and self.data_fim < self.data_inicio:
            erros["data_fim"] = "A data de fim não pode ser anterior à data de início."
        if self.pk and self.contribuicoes.exists():
            # Relê os valores gravados para comparar com a edição que ainda está só na memória.
            original = Campanha.objects.only("tipo", "unidade").get(pk=self.pk)
            for campo in ("tipo", "unidade"):
                if getattr(self, campo) != getattr(original, campo):
                    erros[campo] = "Tipo e unidade não podem mudar após uma contribuição."
        if erros:
            raise ValidationError(erros)

    @property
    def total_confirmado(self):
        """Expõe o total como atributo com @property; usa a anotação da consulta ou calcula o
        valor no banco."""

        if "_total_confirmado" in self.__dict__:
            return self._total_confirmado
        return anotar_totais(Campanha.objects.filter(pk=self.pk)).values_list("total_confirmado", flat=True).get()

    @total_confirmado.setter
    def total_confirmado(self, valor):
        # A anotação da listagem evita uma consulta por campanha.
        """Recebe o total anotado pelo ORM e o guarda para a property não repetir a consulta."""
        self._total_confirmado = valor

    @property
    def percentual_meta(self):
        """Calcula quanto da meta já foi confirmado, sem limitar o resultado a 100%."""
        return self.total_confirmado / self.meta * 100

    @property
    def disponivel(self):
        """Aceita novas contribuições somente se a campanha está ativa, no prazo e com a ONG
        aprovada."""
        hoje = timezone.localdate()
        return (
            self.status == self.Status.ATIVA and self.ong.status == Ong.Status.APROVADA
            and self.data_inicio <= hoje <= self.data_fim
        )

    @property
    def motivo_indisponibilidade(self):
        """Escolhe a primeira razão que impede contribuir ou devolve texto vazio quando está
        disponível."""
        if self.ong.status != Ong.Status.APROVADA:
            return "ONG não aprovada"
        if self.status == self.Status.RASCUNHO:
            return "Rascunho"
        if self.status == self.Status.PAUSADA:
            return "Pausada"
        if self.status == self.Status.ENCERRADA:
            return "Encerrada"
        if not self.data_inicio <= timezone.localdate() <= self.data_fim:
            return "Fora do prazo"
        return ""

    def __str__(self):
        """Usa o título como identificação da campanha nas representações de texto do Django."""
        return self.titulo


# --- Totais ---
# Acrescenta às consultas de campanha a soma das contribuições confirmadas.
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
