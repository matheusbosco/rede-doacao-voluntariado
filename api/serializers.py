"""Serializers da API: validam o JSON que chega e montam o JSON que sai.

Fazem na API o papel que os formulários fazem nas telas. O arquivo está dividido por assunto."""
from django.forms.models import model_to_dict
from drf_spectacular.utils import extend_schema_field, PolymorphicProxySerializer
from rest_framework import serializers

from accounts.models import User
from campaigns.forms import CampanhaForm
from campaigns.models import Campanha
from contributions.models import Contribuicao
from integrations.ufs import UFS
from organizations.forms import OngForm
from organizations.models import Ong, Postagem


# --- Base ---
# Define serializers de entrada estrita e adapta os formulários das telas para a validação da API.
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


# --- Conta e login ---
# Define serializers, que validam os campos JSON de autenticação e descrevem os dados públicos e privados da conta.
class CadastroEntrada(Entrada):
    """Recebe os dados do cadastro e as duas senhas; os campos write_only não aparecem na saída."""
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    password_confirm = serializers.CharField(write_only=True, trim_whitespace=False)


class LoginEntrada(Entrada):
    """Recebe usuário e senha sem retirar espaços da senha digitada."""
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class UsuarioBasico(serializers.ModelSerializer):
    """Expõe apenas ID, nome de usuário e primeiro nome na resposta de cadastro ou entrada."""
    class Meta:
        """Configura o ModelSerializer: escolhe User e os campos expostos na resposta básica."""
        model = User
        fields = ("id", "username", "first_name")


class MeuUsuario(UsuarioBasico):
    """Acrescenta ao perfil próprio sobrenome, e-mail e ID da ONG, quando ela existir."""
    ong_id = serializers.IntegerField(source="ong.pk", read_only=True, default=None, allow_null=True)

    class Meta(UsuarioBasico.Meta):
        """Estende a configuração Meta herdada com os campos privados do titular."""
        fields = (*UsuarioBasico.Meta.fields, "last_name", "email", "ong_id")


class CSRFResposta(serializers.Serializer):
    """Descreve o token que o cliente deve reenviar ao fazer operações com proteção CSRF."""
    csrf_token = serializers.CharField()


# --- Filtros das listas ---
# Define serializers que validam os parâmetros de consulta e restringem as opções de filtro e ordenação.
class ListaFiltro(Entrada):
    """Aceita página positiva e tamanho entre 1 e 100 para as listas da API."""
    page = serializers.IntegerField(required=False, min_value=1)
    page_size = serializers.IntegerField(required=False, min_value=1, max_value=100)


class BuscaFiltro(ListaFiltro):
    """Acrescenta a busca textual opcional e limitada a 100 caracteres."""
    q = serializers.CharField(required=False, allow_blank=True, max_length=100)


class OngFiltro(BuscaFiltro):
    """Acrescenta localização e as opções de ordenação da lista de ONGs."""
    cidade = serializers.CharField(required=False, max_length=100, allow_blank=True)
    bairro = serializers.CharField(required=False, max_length=100, allow_blank=True)
    uf = serializers.ChoiceField(required=False, choices=UFS)
    ordering = serializers.ChoiceField(required=False, choices=("nome", "-atualizada_em"))


class AdminOngFiltro(ListaFiltro):
    """Valida a lista da equipe e usa pendente como estado padrão da fila."""
    status = serializers.ChoiceField(required=False, choices=Ong.Status.choices, default="pendente")
    ordering = serializers.ChoiceField(required=False, choices=("criada_em", "nome"))


class CampanhaFiltro(OngFiltro):
    """Acrescenta os filtros de campanha pública e substitui as opções de ordenação herdadas."""
    ong_id = serializers.IntegerField(required=False, min_value=1)
    tipo = serializers.ChoiceField(required=False, choices=Campanha.Tipo.choices)
    status = serializers.ChoiceField(required=False, choices=("ativa", "pausada", "encerrada"))
    disponivel = serializers.BooleanField(required=False)
    ordering = serializers.ChoiceField(required=False, choices=("-criada_em", "data_fim", "titulo"))


class PainelCampanhaFiltro(CampanhaFiltro):
    """Permite ao painel filtrar também pelo estado rascunho, ausente na busca pública."""
    status = serializers.ChoiceField(required=False, choices=Campanha.Status.choices)


class PostagemFiltro(BuscaFiltro):
    """Valida os vínculos e as opções de ordenação na busca de notícias."""
    ong_id = serializers.IntegerField(required=False, min_value=1)
    campanha_id = serializers.IntegerField(required=False, min_value=1)
    ordering = serializers.ChoiceField(required=False, choices=("-criada_em", "titulo"))


class PainelPostagemFiltro(PostagemFiltro):
    """Permite distinguir notícias publicadas de rascunhos no painel da ONG."""
    publicada = serializers.BooleanField(required=False)


class ContribuicaoFiltro(ListaFiltro):
    """Valida os filtros por campanha, tipo e estado das contribuições do usuário ou da ONG."""
    campanha_id = serializers.IntegerField(required=False, min_value=1)
    tipo = serializers.ChoiceField(required=False, choices=Campanha.Tipo.choices)
    status = serializers.ChoiceField(required=False, choices=Contribuicao.Status.choices)
    ordering = serializers.ChoiceField(required=False, choices=("-criada_em", "criada_em"))


class RelatorioFiltro(Entrada):
    """Exige as duas datas e aceita campanha e tipo, deixando as regras do período para o
    formulário."""
    inicio = serializers.DateField()
    fim = serializers.DateField()
    campanha_id = serializers.IntegerField(required=False, min_value=1)
    tipo = serializers.ChoiceField(required=False, choices=Campanha.Tipo.choices)


# --- ONGs ---
# Define serializers para os campos JSON da ONG, separando dados públicos e dados do responsável ou da equipe.
class Endereco(serializers.Serializer):
    """Agrupa os campos de endereço da ONG em um objeto JSON próprio."""
    cep = serializers.CharField()
    logradouro = serializers.CharField()
    numero = serializers.CharField()
    complemento = serializers.CharField()
    bairro = serializers.CharField()
    cidade = serializers.CharField()
    uf = serializers.CharField()


class OngPublica(serializers.ModelSerializer):
    # source="*" passa a ONG inteira ao serializer de endereço, pois os campos ficam no mesmo modelo.
    """Expõe perfil, contato e endereço, sem CNPJ nem dados da análise administrativa."""
    endereco = Endereco(source="*")

    class Meta:
        """Configura o ModelSerializer: escolhe Ong e os campos que podem aparecer publicamente."""
        model = Ong
        fields = ("id", "nome", "descricao", "causa", "email_contato", "telefone", "site", "endereco", "instrucoes_recebimento")


class OngPrivada(OngPublica):
    """Acrescenta CNPJ, estado e dados da análise à representação usada pelo dono e pela equipe."""
    class Meta(OngPublica.Meta):
        """Estende os campos públicos com os dados privados de cadastro e análise."""
        fields = (*OngPublica.Meta.fields, "cnpj", "status", "motivo_analise", "criada_em", "atualizada_em")


class OngEntrada(EntradaModelo):
    """Recebe os campos editáveis da ONG e deixa a normalização de CEP, CNPJ e UF para o
    formulário."""
    cep = serializers.CharField(max_length=9)
    cnpj = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    uf = serializers.CharField(max_length=2)

    class Meta:
        """Reaproveita os campos do OngForm e deixa a checagem do CNPJ com o formulário."""
        model = Ong
        fields = OngForm.Meta.fields
        extra_kwargs = {"cnpj": {"validators": []}}


class AnaliseEntrada(Entrada):
    """Aceita aprovação ou recusa e um motivo cuja obrigatoriedade o serviço confere."""
    decisao = serializers.ChoiceField(choices=("aprovar", "recusar"))
    motivo = serializers.CharField(max_length=500, required=False, allow_blank=True)


# --- Campanhas ---
# Define serializers para validar entradas JSON de campanha e apresentar seus dados e totais.
class CampanhaResposta(serializers.ModelSerializer):
    """Expõe os dados da campanha e as medidas calculadas, sem aceitar escrita nesses resultados."""
    ong_id = serializers.IntegerField(read_only=True)
    total_confirmado = serializers.DecimalField(max_digits=24, decimal_places=2, read_only=True)
    percentual_meta = serializers.DecimalField(max_digits=30, decimal_places=2, read_only=True)
    disponivel = serializers.BooleanField(read_only=True)

    class Meta:
        """Configura o ModelSerializer: escolhe o modelo e os campos devolvidos pela API."""
        model = Campanha
        fields = ("id", "ong_id", "titulo", "descricao", "tipo", "unidade", "meta", "data_inicio", "data_fim", "status", "total_confirmado", "percentual_meta", "disponivel", "criada_em", "atualizada_em")


class CampanhaEntrada(EntradaModelo):
    """Aceita os mesmos campos editáveis do formulário de campanha usado nas telas."""
    class Meta:
        """Reaproveita a seleção de campos do CampanhaForm para a entrada JSON."""
        model = Campanha
        fields = CampanhaForm.Meta.fields


class EstadoEntrada(Entrada):
    """Aceita somente as ações previstas para o ciclo de publicação de uma campanha."""
    acao = serializers.ChoiceField(choices=("publicar", "pausar", "reativar", "encerrar"))


# --- Postagens ---
# Define serializers para validar entradas JSON de notícias e apresentar seus vínculos com ONG e campanha.
class PostagemResposta(serializers.ModelSerializer):
    """Expõe a notícia e os IDs dos vínculos, sem permitir alterá-los por esta representação de
    saída."""
    ong_id = serializers.IntegerField(read_only=True)
    campanha_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        """Configura o ModelSerializer: escolhe Postagem e os campos da resposta."""
        model = Postagem
        fields = ("id", "ong_id", "campanha_id", "titulo", "conteudo", "publicada", "criada_em", "atualizada_em")


class PostagemEntrada(EntradaModelo):
    """Recebe conteúdo e publicação, aceitando campanha_id opcional e nulo."""
    campanha_id = serializers.IntegerField(required=False, allow_null=True, min_value=1)

    class Meta:
        """Escolhe os campos editáveis da entrada e mantém a ONG fora dos dados do cliente."""
        model = Postagem
        fields = ("titulo", "conteudo", "campanha_id", "publicada")


# --- Contribuições ---
# Define serializers para as declarações JSON e distingue a resposta do doador daquela entregue à ONG.
class ContribuicaoEntrada(Entrada):
    """Recebe campanha, tipo, medida e observação para declarar uma contribuição."""
    campanha_id = serializers.IntegerField(min_value=1)
    tipo = serializers.ChoiceField(choices=Campanha.Tipo.choices)
    valor = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    quantidade = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    observacao = serializers.CharField(max_length=500, required=False, allow_blank=True)


class ContribuicaoEdicao(ContribuicaoEntrada):
    """Reutiliza os campos da declaração, retirando campanha_id para impedir a troca de campanha."""
    campanha_id = None


class AvaliacaoEntrada(Entrada):
    """Valida a ação de análise e o texto opcional do motivo antes de chamar o serviço."""
    acao = serializers.ChoiceField(choices=("aceitar", "confirmar", "recusar"))
    motivo = serializers.CharField(max_length=500, required=False, allow_blank=True)


class ContribuicaoResposta(serializers.ModelSerializer):
    """Expõe medida, estado e resultado da análise sem dados pessoais do autor."""
    campanha_id = serializers.IntegerField(read_only=True)

    class Meta:
        """Configura o ModelSerializer: lista os campos da contribuição devolvidos pela API."""
        model = Contribuicao
        fields = ("id", "campanha_id", "tipo", "valor", "quantidade", "observacao", "status", "motivo_avaliacao", "avaliada_em", "criada_em", "atualizada_em")


class ContatoAutor(serializers.Serializer):
    """Descreve o nome e o e-mail que a ONG recebe para combinar a contribuição."""
    nome = serializers.CharField()
    email = serializers.EmailField()


class ContribuicaoRecebida(ContribuicaoResposta):
    # SerializerMethodField monta o campo chamando get_contato_autor para cada objeto.
    """Acrescenta o contato do autor à resposta destinada ao responsável da ONG."""
    contato_autor = serializers.SerializerMethodField()

    # O decorator informa ao OpenAPI o formato do campo calculado, sem alterar seu valor.
    @extend_schema_field(ContatoAutor)
    def get_contato_autor(self, obj):
        """Usa o nome completo ou o username como alternativa e inclui o e-mail do autor."""
        return {"nome": obj.autor.get_full_name() or obj.autor.username, "email": obj.autor.email}

    class Meta(ContribuicaoResposta.Meta):
        """Estende os campos da resposta comum com o contato do autor."""
        fields = (*ContribuicaoResposta.Meta.fields, "contato_autor")


# A documentação aceita as duas respostas; a view escolhe entre elas conforme quem está consultando.
ContribuicaoDetalhe = PolymorphicProxySerializer(
    component_name="ContribuicaoDetalhe",
    serializers=[ContribuicaoResposta, ContribuicaoRecebida],
    resource_type_field_name=None,
)


# --- Relatórios ---
# Define serializers que apresentam o relatório em JSON com uma linha independente para cada campanha.
class LinhaRelatorio(serializers.Serializer):
    """Descreve a meta, o total confirmado e as contagens por estado de uma campanha."""
    campanha_id = serializers.IntegerField(source="id")
    titulo = serializers.CharField()
    tipo = serializers.CharField()
    unidade = serializers.CharField()
    meta = serializers.DecimalField(max_digits=12, decimal_places=2)
    total_confirmado = serializers.DecimalField(max_digits=24, decimal_places=2)
    declaradas = serializers.IntegerField()
    aceitas = serializers.IntegerField()
    confirmadas = serializers.IntegerField()
    recusadas = serializers.IntegerField()
    canceladas = serializers.IntegerField()


class RelatorioResposta(serializers.Serializer):
    """Reúne período, instante de geração, critério de seleção e linhas das campanhas no
    relatório."""
    inicio = serializers.DateField()
    fim = serializers.DateField()
    gerado_em = serializers.DateTimeField()
    criterio_periodo = serializers.CharField(default="criacao_contribuicao")
    campanhas = LinhaRelatorio(many=True)
