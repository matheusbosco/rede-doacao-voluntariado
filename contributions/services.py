"""Aplica as regras de declaração, edição, cancelamento e avaliação compartilhadas pela tela e
pela API."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from campaigns.models import Campanha
from campaigns.services import ConflitoEstado
from organizations.models import Ong

from .models import Contribuicao


class AcaoIncompativel(ConflitoEstado):
    """Distingue uma ação que não existe para o tipo, como aceitar uma contribuição em dinheiro."""


def preencher_dados(contribuicao, dados):
    """Valida os campos aceitos do cliente e o modelo completo sem permitir trocar o tipo da
    campanha."""
    if dados.get("tipo", contribuicao.tipo) != contribuicao.tipo:
        raise ValidationError("O tipo deve ser o mesmo da campanha.")
    for campo in ("valor", "quantidade", "observacao"):
        if campo in dados:
            valor = contribuicao._meta.get_field(campo).clean(dados[campo], contribuicao)
            setattr(contribuicao, campo, valor)
    contribuicao.full_clean()


def criar_contribuicao(autor, campanha, dados):
    """Registra a declaração de um doador para uma campanha disponível. Relê e trava a campanha
    antes da checagem e impede o responsável de contribuir para a própria ONG."""
    if not autor.is_authenticated:
        raise PermissionDenied("Entre para contribuir.")
    with transaction.atomic():
        # Relê o estado do banco e trava campanha e ONG até o fim da transação, para validar a
        # disponibilidade atual.
        campanha = Campanha.objects.select_related("ong").select_for_update().get(pk=campanha.pk)
        if campanha.ong.responsavel_id == autor.pk:
            raise PermissionDenied("O responsável não pode contribuir para sua própria ONG.")
        if not campanha.disponivel:
            raise ValidationError("Esta campanha não está disponível para novas contribuições.")
        # Autor e tipo vêm da sessão e da campanha, não dos campos enviados pelo cliente.
        contribuicao = Contribuicao(campanha=campanha, autor=autor, tipo=campanha.tipo)
        preencher_dados(contribuicao, dados)
        contribuicao.save()
    return contribuicao


def editar_contribuicao(contribuicao_id, autor, dados):
    """Altera medida e observação apenas do autor, enquanto a contribuição ainda está declarada."""
    with transaction.atomic():
        # A trava cobre só a contribuição e impede que edição e análise usem o mesmo estado antigo.
        contribuicao = Contribuicao.objects.select_related("campanha").select_for_update(of=("self",)).get(pk=contribuicao_id)
        if not autor.is_authenticated or contribuicao.autor_id != autor.pk:
            raise PermissionDenied("Somente o autor pode editar a contribuição.")
        if contribuicao.status != Contribuicao.Status.DECLARADA:
            raise ConflitoEstado("Somente contribuições declaradas podem ser editadas.")
        preencher_dados(contribuicao, dados)
        contribuicao.save(update_fields=["valor", "quantidade", "observacao", "atualizada_em"])
    return contribuicao


def cancelar_contribuicao(contribuicao_id, autor):
    """Permite ao autor cancelar uma declaração ou uma contribuição já aceita, sem apagar o
    registro."""
    with transaction.atomic():
        # Relê com trava para o cancelamento não sobrescrever uma análise concorrente.
        contribuicao = Contribuicao.objects.select_for_update().get(pk=contribuicao_id)
        if not autor.is_authenticated or contribuicao.autor_id != autor.pk:
            raise PermissionDenied("Somente o autor pode cancelar a contribuição.")
        if contribuicao.status not in (Contribuicao.Status.DECLARADA, Contribuicao.Status.ACEITA):
            raise ConflitoEstado("Esta contribuição não pode ser cancelada no estado atual.")
        contribuicao.status = Contribuicao.Status.CANCELADA
        contribuicao.save(update_fields=["status", "atualizada_em"])
    return contribuicao


def avaliar_contribuicao(contribuicao_id, responsavel, acao, motivo=""):
    """Aplica a análise do responsável de uma ONG aprovada. Dinheiro confirma direto; itens e
    horas exigem aceite antes da confirmação, e toda recusa pede motivo."""
    with transaction.atomic():
        # Carrega a ONG pelas relações e trava só a contribuição para serializar as mudanças de estado.
        contribuicao = Contribuicao.objects.select_related("campanha__ong").select_for_update(of=("self",)).get(pk=contribuicao_id)
        ong = contribuicao.campanha.ong
        if not responsavel.is_authenticated or ong.responsavel_id != responsavel.pk:
            raise PermissionDenied("Somente o responsável da ONG pode analisar a contribuição.")
        if ong.status != Ong.Status.APROVADA:
            raise ValidationError("A ONG precisa de aprovação para analisar contribuições.")
        dinheiro = contribuicao.tipo == Campanha.Tipo.DINHEIRO
        if dinheiro and acao == "aceitar":
            raise AcaoIncompativel("Contribuições em dinheiro não têm etapa de aceite.")
        transicoes = {
            "aceitar": (["declarada"] if not dinheiro else [], "aceita"),
            "confirmar": (["declarada"] if dinheiro else ["aceita"], "confirmada"),
            "recusar": (["declarada", "aceita"], "recusada"),
        }
        if acao not in transicoes or contribuicao.status not in transicoes[acao][0]:
            raise ConflitoEstado("Esta ação não é permitida no estado atual da contribuição.")
        motivo = motivo.strip()
        if acao == "recusar" and not motivo:
            raise ValidationError("Informe o motivo da recusa.")
        if len(motivo) > 500:
            raise ValidationError("O motivo deve ter no máximo 500 caracteres.")
        contribuicao.status = transicoes[acao][1]
        contribuicao.avaliada_por = responsavel
        contribuicao.avaliada_em = timezone.now()
        contribuicao.motivo_avaliacao = motivo
        contribuicao.full_clean()
        contribuicao.save(update_fields=["status", "avaliada_por", "avaliada_em", "motivo_avaliacao", "atualizada_em"])
    return contribuicao
