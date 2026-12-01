"""Configura os apps, o banco, a API e a implantação do DAI a partir das variáveis de ambiente."""
import os
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(nome: str, padrao: bool = False) -> bool:
    """Interpreta como verdadeiro 1, true, yes ou on, sem distinguir maiúsculas e espaços
    externos."""
    return os.environ.get(nome, str(padrao)).strip().lower() in ("1", "true", "yes", "on")


def env_lista(nome: str) -> list[str]:
    """Separa a variável por vírgulas, retira espaços externos e descarta itens vazios."""
    return [item.strip() for item in os.environ.get(nome, "").split(",") if item.strip()]


DEBUG = env_bool("DEBUG", False)

# Em produção a chave é obrigatória; só em DEBUG existe um valor de desenvolvimento.
SECRET_KEY = os.environ.get("SECRET_KEY") or ("dev-only-insecure-key" if DEBUG else None)
if not SECRET_KEY:
    raise RuntimeError("Defina a variável de ambiente SECRET_KEY.")

ALLOWED_HOSTS = env_lista("ALLOWED_HOSTS") or (["localhost", "127.0.0.1"] if DEBUG else [])
CSRF_TRUSTED_ORIGINS = env_lista("CSRF_TRUSTED_ORIGINS")
hostname_render = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
if hostname_render:
    if hostname_render not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(hostname_render)
    origem_render = f"https://{hostname_render}"
    if origem_render not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(origem_render)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "api",
    "accounts",
    "integrations",
    "organizations",
    "campaigns",
    "contributions",
    "reports",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # CSP, Permissions-Policy e Cross-Origin-Resource-Policy, apontados pelo teste com o OWASP ZAP.
    "config.cabecalhos.CabecalhosSeguranca",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    # O middleware confere o token CSRF para impedir que outro site envie ações usando a sessão do
    # visitante.
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": dj_database_url.config(env="DATABASE_URL", conn_max_age=60, conn_health_checks=True)
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "painel"
LOGOUT_REDIRECT_URL = "login"

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["api.permissions.SessaoAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["api.permissions.Autenticado"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["api.parsers.JSONLimitado"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "api.exceptions.tratar_excecao",
    "DEFAULT_PAGINATION_CLASS": "api.pagination.Paginacao",
    "PAGE_SIZE": 20,
    # Decimais saem como texto no JSON para preservar as casas sem depender do ponto flutuante do cliente.
    "COERCE_DECIMAL_TO_STRING": True,
    # Throttles limitam a frequência por IP ou usuário; estes valores são usados pelos escopos de
    # api.throttles.
    "DEFAULT_THROTTLE_RATES": {
        "publica": "60/min", "usuario": "120/min", "escrita": "30/min",
        "login": "5/min", "cadastro": "5/min",
    },
}
# Este cache fica na memória de cada processo; seus contadores não são compartilhados entre processos.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
SPECTACULAR_SETTINGS = {
    "TITLE": "DAI — API v1",
    "DESCRIPTION": "ONGs, campanhas e contribuições declaradas. Sessão Django e CSRF nas mutações. Nenhum pagamento é processado.",
    "VERSION": "1.0.0",
    "SERVE_PERMISSIONS": ["rest_framework.permissions.AllowAny"],
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "OngStatusEnum": [("pendente", "Pendente"), ("aprovada", "Aprovada"), ("recusada", "Recusada")],
        "CampanhaStatusEnum": [("rascunho", "Rascunho"), ("ativa", "Ativa"), ("pausada", "Pausada"), ("encerrada", "Encerrada")],
        "CampanhaPublicaStatusEnum": ["ativa", "pausada", "encerrada"],
        "ContribuicaoStatusEnum": [("declarada", "Declarada"), ("aceita", "Aceita"), ("confirmada", "Confirmada"), ("recusada", "Recusada"), ("cancelada", "Cancelada")],
    },
}

if not DEBUG:
    # Reconhece o HTTPS informado pelo proxy de implantação para evitar redirecionar novamente uma conexão
    # já protegida.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    # O health check interno pode usar HTTP; somente /health/ fica isento.
    SECURE_REDIRECT_EXEMPT = [r"^health/$"]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "0"))
    SECURE_CONTENT_TYPE_NOSNIFF = True
    LOGGING = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"seguro": {"()": "config.logging.FormatoSeguro"}},
        "handlers": {
            "console": {
                "class": "logging.StreamHandler", "stream": "ext://sys.stdout",
                "level": "WARNING", "formatter": "seguro",
            },
        },
        "root": {"handlers": ["console"], "level": "WARNING"},
        "loggers": {
            "django": {"handlers": [], "level": "WARNING", "propagate": True},
            "django.server": {"handlers": [], "level": "WARNING", "propagate": True},
        },
    }
