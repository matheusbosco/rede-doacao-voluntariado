"""Define serializers de entrada estrita e adapta os formulários das telas para a validação da
API."""
from django.forms.models import model_to_dict
from rest_framework import serializers


class Estrito:
    """Acrescenta aos serializers a rejeição de campos desconhecidos ou marcados só para leitura."""
    def to_internal_value(self, data):
        """Exige um objeto JSON, confere as chaves permitidas e só então converte seus valores."""
        if not isinstance(data, dict):
            raise serializers.ValidationError({"non_field_errors": ["Envie um objeto JSON."]})
        extras = set(data) - {nome for nome, campo in self.fields.items() if not campo.read_only}
        if extras:
            raise serializers.ValidationError({nome: ["Campo desconhecido ou protegido."] for nome in sorted(extras)})
        return super().to_internal_value(data)


class Entrada(Estrito, serializers.Serializer):
    """Combina a entrada estrita com campos declarados manualmente, sem depender de um modelo."""
    pass


class EntradaModelo(Estrito, serializers.ModelSerializer):
    # Os formulários existentes fazem a validação única do modelo e das regras.
    """Combina a entrada estrita com campos inferidos de um modelo do Django."""
    def get_validators(self):
        """Deixa a lista de validadores gerais vazia para a validação continuar nos formulários
        existentes."""
        return []


def validar(serializer, dados, parcial=False):
    """Executa o serializer de entrada e devolve os dados convertidos, ou interrompe a view com
    os erros."""
    entrada = serializer(data=dados, partial=parcial)
    entrada.is_valid(raise_exception=True)
    return entrada.validated_data


def formulario(classe, dados, instancia=None, **kwargs):
    """Monta e valida o formulário usado pela tela, convertendo erros para o DRF. Na edição,
    mescla os valores atuais com os campos enviados."""
    if instancia is not None and instancia.pk:
        iniciais = model_to_dict(instancia, fields=classe.Meta.fields)
        # Em um PATCH, campos ausentes mantêm o valor atual; o formulário continua recebendo um conjunto
        # completo.
        dados = {**iniciais, **dados}
    form = classe(data=dados, instance=instancia, **kwargs) if instancia is not None else classe(data=dados, **kwargs)
    if not form.is_valid():
        raise serializers.ValidationError({campo: list(erros) for campo, erros in form.errors.items()})
    return form
