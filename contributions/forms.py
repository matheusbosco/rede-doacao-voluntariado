"""Define os campos da declaração e os filtros das contribuições enviadas e recebidas."""
from django import forms

from campaigns.models import Campanha

from .models import Contribuicao


class ContribuicaoForm(forms.Form):
    """Recebe a medida e a observação; deixa ao serviço a validação das regras da campanha."""
    valor = forms.DecimalField(label="Valor declarado (BRL)", max_digits=12, decimal_places=2)
    quantidade = forms.DecimalField(label="Quantidade", max_digits=12, decimal_places=2)
    observacao = forms.CharField(label="Observação", max_length=500, required=False, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, tipo, **kwargs):
        """Retira o campo que não se aplica ao tipo: dinheiro usa valor, os demais usam
        quantidade."""
        super().__init__(*args, **kwargs)
        self.fields.pop("quantidade" if tipo == "dinheiro" else "valor")


class FiltroContribuicaoForm(forms.Form):
    """Valida os filtros por tipo e estado na lista de contribuições."""
    tipo = forms.ChoiceField(label="Tipo", choices=[("", "Todos")] + Campanha.Tipo.choices, required=False)
    status = forms.ChoiceField(label="Status", choices=[("", "Todos")] + Contribuicao.Status.choices, required=False)


class FiltroRecebidasForm(FiltroContribuicaoForm):
    """Acrescenta a campanha e distingue o filtro padrão de pendências da opção de mostrar todos
    os estados."""
    status = forms.ChoiceField(label="Status", choices=[("", "Aguardando análise ou realização"), ("todos", "Todos")] + Contribuicao.Status.choices, required=False)
    campanha = forms.ModelChoiceField(label="Campanha", queryset=Campanha.objects.none(), required=False)

    def __init__(self, *args, ong, **kwargs):
        """Limita as opções de campanha às que pertencem à ONG que está consultando."""
        super().__init__(*args, **kwargs)
        self.fields["campanha"].queryset = ong.campanhas.order_by("titulo", "pk")
