"""Define serializers, que validam os campos JSON de autenticação e descrevem os dados públicos e
privados da conta."""
from rest_framework import serializers

from accounts.models import User

from .base import Entrada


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
