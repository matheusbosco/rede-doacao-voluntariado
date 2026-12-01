# Relatório de segurança — DAI

Data: 01/12/2026 · Versão analisada: branch `main` · Ambiente: execução local (o professor dispensou a publicação; a demonstração é feita localmente)

## 1. Resumo

| Análise | Ferramenta | Resultado |
|---|---|---|
| Estática (SAST) | Bandit 1.9.4 | 0 achados de severidade média ou alta; 4 baixos, todos falsos positivos |
| Dinâmica (DAST) | OWASP ZAP (baseline, imagem `zaproxy:stable`) | Antes: 1 médio, 6 baixos. Depois da correção: 0 médio, 5 baixos (explicados) |
| Testes automatizados | runner do Django | 279 testes passando, incluindo permissões, CSRF, concorrência e escape de HTML |

A única correção de código feita a partir destas análises foi acrescentar os cabeçalhos `Content-Security-Policy`, `Permissions-Policy` e `Cross-Origin-Resource-Policy` ([config/cabecalhos.py](../../config/cabecalhos.py)).

## 2. Análise estática (SAST) com Bandit

Comando (o mesmo do CI, em `.github/workflows/ci.yml`):

```bash
python -m bandit -r accounts config integrations organizations campaigns contributions reports api -x "*/tests*"
```

O CI guarda o relatório completo em JSON como artefato e reprova o build se houver achado médio ou alto (`-ll`).

| Severidade | Quantidade |
|---|---|
| Alta | 0 |
| Média | 0 |
| Baixa | 4 |

Os 4 achados baixos são do tipo B105 (possível senha fixa no código):

| Local | Texto apontado | Análise |
|---|---|---|
| `api/examples.py` | `"token emitido pelo servidor"` | Texto de exemplo da documentação OpenAPI, não é um segredo. Falso positivo. |
| `api/views.py` (3 vezes) | `"Frase segura! 2026"` | Senha de exemplo exibida no Swagger para mostrar o formato do cadastro. Não existe conta com ela. Falso positivo. |

Nenhum segredo real está no código: `SECRET_KEY`, `DATABASE_URL` e a senha das contas de demonstração vêm de variáveis de ambiente.

## 3. Análise dinâmica (DAST) com OWASP ZAP

### Como foi feito

O ZAP rodou em Docker, na mesma rede do container da aplicação local, contra `http://127.0.0.1:8000/ongs/`, com spider tradicional e AJAX por 3 minutos e regras passivas (`zap-baseline.py`). É um teste não destrutivo, feito na nossa própria aplicação.

Os relatórios completos estão em [zap-antes.html](zap-antes.html) e [zap-depois.html](zap-depois.html).

### Primeira rodada

58 regras passaram. Alertas:

| Risco | Alerta | Situação |
|---|---|---|
| Médio | Content Security Policy (CSP) não definida | **Corrigido** |
| Baixo | Permissions-Policy não definida | **Corrigido** |
| Baixo | Cross-Origin-Resource-Policy ausente | **Corrigido** nas respostas do Django |
| Baixo | Cookie sem HttpOnly | Aceito (ver 3.1) |
| Baixo | Cross-Origin-Embedder-Policy ausente | Aceito (ver 3.1) |
| Baixo | Cabeçalho `Server` mostra versão | Só no servidor de desenvolvimento (ver 3.1) |
| Baixo | X-Content-Type-Options ausente | Só em `/static/` no servidor de desenvolvimento (ver 3.1) |
| Informativo | Requisição de autenticação, sessão, cache, atributo controlável pelo usuário | Sem ação (ver 3.1) |

### Correção aplicada

Middleware [config/cabecalhos.py](../../config/cabecalhos.py), registrado logo depois do `SecurityMiddleware`:

- `Content-Security-Policy: default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`. Scripts, estilos e imagens só podem vir do próprio site. Os templates não têm script nem estilo inline, então não foi preciso liberar `'unsafe-inline'`. As páginas `/api/docs/` e `/api/redoc/` ficam sem essa política, porque o Swagger e o Redoc carregam arquivos de CDN e usam script inline.
- `Permissions-Policy: camera=(), microphone=(), geolocation=()`. O site não usa esses recursos do navegador.
- `Cross-Origin-Resource-Policy: same-origin`. Outros sites não podem embutir os arquivos do DAI.

Dois testes novos em [config/tests.py](../../config/tests.py) conferem os cabeçalhos e a exceção do Swagger. Depois da correção, todas as telas foram abertas no navegador sem erro de console, e o Swagger carregou as 39 operações.

### Segunda rodada

O alerta médio desapareceu. Restaram 5 baixos e 4 informativos, analisados abaixo.

### 3.1 Alertas restantes e justificativa

| Alerta | Onde | Por que não foi alterado |
|---|---|---|
| Cookie sem HttpOnly | Cookie `csrftoken` | Intencional. O JavaScript precisa ler o token CSRF para enviar nas requisições da API. A documentação do Django explica que marcar esse cookie como HttpOnly não traz ganho de segurança. O cookie de sessão (`sessionid`) já é HttpOnly. |
| Cross-Origin-Embedder-Policy ausente | Páginas HTML | O DAI não usa recursos que exigem isolamento entre origens (como `SharedArrayBuffer`). Ativar a política poderia bloquear recursos sem benefício. |
| Cross-Origin-Resource-Policy e X-Content-Type-Options ausentes | `/static/` | No modo de desenvolvimento, o `runserver` entrega os arquivos estáticos sem passar pelos middlewares. Em produção, o WhiteNoise entrega esses arquivos dentro da cadeia de middlewares, e os dois cabeçalhos são aplicados. |
| `Server` mostra versão | Todas as respostas | O cabeçalho `WSGIServer/0.2 CPython/3.12` vem do `runserver`, que é só para desenvolvimento. A configuração de produção usa Gunicorn. |
| Informativos: autenticação, sessão, conteúdo armazenável | Login, cadastro, páginas | O ZAP só registra que encontrou essas funções. Não indicam falha. |
| Atributo HTML controlável pelo usuário (possível XSS) | Busca de ONGs e login | Os valores da busca voltam no próprio campo, mas o template do Django escapa o HTML automaticamente. Há teste que confere o escape de marcação em conteúdo enviado pelo usuário. |

## 4. Controles de segurança do sistema

| Risco (OWASP Top 10) | Controle no DAI |
|---|---|
| Controle de acesso quebrado | Consultas filtradas pelo dono (`get_object_or_404(..., responsavel=request.user)`): objeto de outro usuário responde 404. Ação sem permissão responde 403. Fila de análise só para a equipe. Testes cobrem tela e API. |
| Falhas de criptografia | Senhas com o hash padrão do Django. Em produção: HTTPS obrigatório, cookies `Secure` e HSTS configurável. |
| Injeção (SQL) | Consultas pelo ORM, que usa parâmetros. Não há SQL montado com texto do usuário. |
| Injeção (XSS) | Escape automático dos templates e CSP que bloqueia script de outra origem. |
| Injeção em planilha | O CSV prefixa com apóstrofo os textos que começam com `=`, `+`, `-` ou `@`. |
| CSRF | `CsrfViewMiddleware` nas telas e token exigido também nos POSTs da API, inclusive login e cadastro. |
| Configuração insegura | `DEBUG` desligado por padrão; sem `SECRET_KEY` o sistema não sobe fora do modo de desenvolvimento; `ALLOWED_HOSTS` explícito; `X-Frame-Options: DENY`. |
| Autenticação | Validadores de senha do Django; limite de 5 tentativas de login por minuto na API. |
| Integridade dos dados | `CheckConstraint` no banco, `transaction.atomic` e `select_for_update` nas mudanças de estado, `PROTECT` nas chaves estrangeiras. |
| Registro e monitoramento | Logs com formato que esconde senhas, tokens e credenciais de URL ([config/logging.py](../../config/logging.py)). |
| Requisições a servidor externo (ViaCEP) | Endereço fixo, sem seguir redirecionamentos, timeout de 2 s para conexão e 3 s para leitura, validação da resposta e limite de 10 consultas por minuto. |

## 5. Limitações conhecidas

- O limite de requisições usa o cache local de cada processo. Com vários processos, cada um conta separado.
- Não há recuperação de senha nem bloqueio de conta após muitas tentativas pelas telas (o limite de login vale para a API).
- No cadastro de ONG pelas telas, dois envios simultâneos do mesmo usuário podem gerar um erro 500 na segunda requisição. O banco impede a segunda ONG (`OneToOneField`), então não há dado inconsistente.
- O Swagger e o Redoc carregam arquivos de uma CDN externa.
- A análise dinâmica foi passiva (baseline). Não foi feito teste ativo de ataque nem teste autenticado com o ZAP.
