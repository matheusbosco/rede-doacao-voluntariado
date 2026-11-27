"""Define ONGs e postagens, com regras para análise administrativa e publicação."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxLengthValidator, RegexValidator, URLValidator
from django.db import models

from integrations.ufs import UFS


class Ong(models.Model):
    """Guarda o perfil e o endereço de uma ONG ligada a um único responsável, além da análise da
    equipe."""
    class Status(models.TextChoices):
        """Usa TextChoices para reunir os estados gravados e os rótulos de análise da ONG."""
        PENDENTE = "pendente", "Pendente"
        APROVADA = "aprovada", "Aprovada"
        RECUSADA = "recusada", "Recusada"

    # OneToOneField limita cada usuário a uma ONG; PROTECT impede excluir o responsável enquanto ela
    # existir.
    responsavel = models.OneToOneField(
        # related_name permite acessar a ONG pelo usuário, com usuario.ong.
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="ong"
    )
    nome = models.CharField("nome", max_length=150)
    descricao = models.TextField("descrição", validators=[MaxLengthValidator(5000)])
    causa = models.CharField("causa", max_length=80)
    cnpj = models.CharField(
        "CNPJ", max_length=14, unique=True, null=True, blank=True,
        validators=[RegexValidator(r"\A[0-9]{14}\Z", "Informe um CNPJ com 14 dígitos.")],
    )
    email_contato = models.EmailField("e-mail de contato")
    telefone = models.CharField("telefone", max_length=20, blank=True)
    site = models.URLField("site", blank=True, validators=[URLValidator(schemes=["http", "https"])])
    cep = models.CharField(
        "CEP", max_length=8,
        validators=[RegexValidator(r"\A[0-9]{8}\Z", "Informe um CEP com 8 dígitos.")],
    )
    logradouro = models.CharField("logradouro", max_length=200)
    numero = models.CharField("número", max_length=20)
    complemento = models.CharField("complemento", max_length=120, blank=True)
    bairro = models.CharField("bairro", max_length=100)
    cidade = models.CharField("cidade", max_length=100)
    uf = models.CharField("UF", max_length=2, choices=[(uf, uf) for uf in UFS])
    instrucoes_recebimento = models.TextField(
        "instruções de recebimento", validators=[MaxLengthValidator(2000)]
    )
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDENTE)
    analisada_por = models.ForeignKey(
        # PROTECT preserva o analista referenciado; related_name="+" não cria acesso reverso para esta
        # relação.
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    analisada_em = models.DateTimeField(null=True, blank=True)
    motivo_analise = models.CharField(max_length=500, blank=True)
    criada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        """Configura índices e restrições de banco para manter estado e dados de análise
        coerentes."""
        indexes = [
            models.Index(fields=["uf", "cidade", "bairro"], name="ong_localizacao_idx"),
            models.Index(fields=["status", "nome"], name="ong_status_nome_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    # Esta CheckConstraint exige analista e data para aprovada ou recusada, e proíbe esses
                    # dados em pendente.
                    models.Q(status="pendente", analisada_por__isnull=True, analisada_em__isnull=True)
                    | models.Q(status__in=["aprovada", "recusada"],
                               analisada_por__isnull=False, analisada_em__isnull=False)
                ),
                name="ong_analise_coerente",
            ),
            models.CheckConstraint(
                # A condição impede uma ONG recusada de ficar sem motivo no banco.
                condition=~models.Q(status="recusada") | ~models.Q(motivo_analise=""),
                name="ong_recusa_com_motivo",
            ),
        ]

    def save(self, *args, **kwargs):
        """Grava a ausência de CNPJ como NULL, permitindo várias ONGs sem esse identificador
        único."""
        if not self.cnpj:
            self.cnpj = None
        super().save(*args, **kwargs)

    def __str__(self):
        """Identifica a ONG pelo nome nas representações de texto e seletores do Django."""
        return self.nome


class Postagem(models.Model):
    # PROTECT impede apagar a ONG enquanto suas notícias existem.
    """Guarda uma notícia da ONG, com publicação opcional e vínculo facultativo com uma campanha."""
    ong = models.ForeignKey(Ong, on_delete=models.PROTECT, related_name="postagens")
    campanha = models.ForeignKey(
        # SET_NULL preserva a notícia se a campanha for excluída, retirando apenas o vínculo.
        "campaigns.Campanha", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="postagens",
    )
    titulo = models.CharField("título", max_length=150)
    conteudo = models.TextField("conteúdo", validators=[MaxLengthValidator(5000)])
    publicada = models.BooleanField("publicada", default=False)
    criada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        """Configura o índice usado nas consultas de postagens por ONG e publicação."""
        indexes = [models.Index(fields=["ong", "publicada"], name="postagem_ong_publicada_idx")]

    def clean(self):
        """Exige campanha da mesma ONG e bloqueia a publicação com campanha em rascunho ou ONG
        não aprovada."""
        erros = {}
        if self.campanha_id:
            if self.campanha.ong_id != self.ong_id:
                erros["campanha"] = "A campanha deve pertencer à mesma ONG da postagem."
            elif self.publicada and self.campanha.status == "rascunho":
                erros["campanha"] = "Não é possível publicar com uma campanha em rascunho."
        if self.publicada and self.ong_id and self.ong.status != Ong.Status.APROVADA:
            erros["publicada"] = "A ONG precisa de aprovação para publicar postagens."
        if erros:
            raise ValidationError(erros)

    def __str__(self):
        """Identifica a postagem pelo título nos seletores e representações de texto."""
        return self.titulo
