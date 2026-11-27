"""Define os campos de edição de campanha e os filtros das listagens pública e do painel."""
from django import forms
from django.utils import timezone

from integrations.ufs import UFS

from .models import Campanha


class CampanhaForm(forms.ModelForm):
    """Edita os dados da campanha sem permitir que o visitante escolha a ONG ou altere o estado."""
    class Meta:
        """Configura o ModelForm: escolhe o modelo, os campos editáveis e os controles de data."""
        model = Campanha
        fields = ("titulo", "descricao", "tipo", "unidade", "meta", "data_inicio", "data_fim")
        widgets = {
            "data_inicio": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "data_fim": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def clean_data_fim(self):
        """Recusa data final no passado em campanhas novas, sem aplicar essa restrição à edição."""
        fim = self.cleaned_data["data_fim"]
        if self.instance._state.adding and fim < timezone.localdate():
            raise forms.ValidationError("A data de fim não pode estar no passado.")
        return fim


class BuscaCampanhaForm(forms.Form):
    """Valida os filtros públicos, oferecendo apenas estados que não sejam rascunho."""
    q = forms.CharField(label="Buscar", max_length=100, required=False)
    cidade = forms.CharField(label="Cidade", max_length=100, required=False)
    bairro = forms.CharField(label="Bairro", max_length=100, required=False)
    uf = forms.ChoiceField(label="UF", choices=[("", "Todas")] + [(uf, uf) for uf in UFS], required=False)
    tipo = forms.ChoiceField(label="Tipo", choices=[("", "Todos")] + Campanha.Tipo.choices, required=False)
    status = forms.ChoiceField(
        label="Status", required=False,
        choices=[("", "Todos")] + [par for par in Campanha.Status.choices if par[0] != "rascunho"],
    )
    disponivel = forms.BooleanField(label="Disponível hoje", required=False)
    ordenacao = forms.ChoiceField(
        label="Ordenação", required=False,
        choices=[("", "Mais recentes"), ("-criada_em", "Mais recentes"), ("data_fim", "Data de fim")],
    )


class FiltroPainelCampanhaForm(forms.Form):
    """Permite filtrar o painel por qualquer estado, incluindo os rascunhos do responsável."""
    status = forms.ChoiceField(label="Status", choices=[("", "Todos")] + Campanha.Status.choices, required=False)
