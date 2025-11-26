# Ajuste de Estoque (Django + Firebird)

Aplicação web (Django 5) para apoio a ajustes de estoque integrada ao banco Firebird do Ello. O projeto expõe:
- Interface web simples para busca e ajuste por produto e por lote.
- API REST (DRF) para consulta de produtos/estoques e operação de inventários/lotes.
- Integração com Firebird via `fdb`, lendo a configuração do arquivo `ello.ini` do Ello.

## Visão Geral
- Backend: Django + Django REST Framework, CORS liberado em DEV.
- Banco (produção/integração): Firebird (configurado via `C:\Ello\Windows\ello.ini`).
- Banco (dev local): SQLite apenas para metadados do Django (não para dados de estoque).
- Estáticos: servidos via WhiteNoise; PWA básico com manifest e service worker.

Estrutura de apps:
- `core`: conexão Firebird e carregamento de configuração `ello.ini`.
- `estoque`: endpoints REST (produtos, inventários/lotes, ajustes, usuários, almoxarifados).
- `web`: páginas HTML simples (`/`, `/lotes/`).

## Requisitos
- Python 3.11+ (recomendado)
- Firebird client disponível (biblioteca Python `fdb` instalada via `pip`).
- Acesso ao arquivo `ello.ini` do Ello em Windows.

## Instalação
1) Crie e ative um ambiente virtual
- Windows (PowerShell):
  - `python -m venv .venv`
  - `.\.venv\Scripts\Activate.ps1`

2) Instale dependências
- `pip install -r requirements.txt`
- (opcional p/ dev) `pip install -r dev-requirements.txt`

3) Configure o Django
- Opcional: crie um `.env` na raiz para ajustes locais (ex.: DEBUG, SECRET_KEY):
```
DJANGO_SECRET_KEY=dev-insecure-change-me
DEBUG=True
```

4) Garanta o arquivo de configuração do Ello (Firebird)
- O projeto procura automaticamente por `ello.ini` (veja `core/config_loader.py`) nos locais abaixo, nesta ordem:
  - `C:\Ello\Windows\ello.ini` (caminho principal esperado)
  - `C:\Ello\ello.ini`
  - `C:\Ello\Dados\ello.ini`
  - `C:\Program Files\Ello\ello.ini`
  - `C:\Program Files (x86)\Ello\ello.ini`
  - `%USERPROFILE%\ello.ini`
- O arquivo deve conter ao menos:
```
[Dados]
# Exemplo servidor local
# database=C:\\Ello\\Dados\\NOME_DO_BANCO.ELLO
# Ou remoto (host:path)
# database=192.168.0.10:C:\\Ello\\Dados\\NOME_DO_BANCO.ELLO
```
- Usuário/senha padrão utilizados: `SYSDBA/masterkey` (ajuste em `core/config_loader.py` se necessário).

## Executar (Desenvolvimento)
- Aplique migrações do Django (SQLite para metadados/admin):
  - `python manage.py migrate`
- Rode o servidor de desenvolvimento:
  - `python manage.py runserver`
  - OU usando o script com logs mais amigáveis:
    - `python run_server.py`
- Acesse:
  - Interface web: `http://localhost:8000/`
  - Página de lotes: `http://localhost:8000/lotes/`
  - Admin Django: `http://localhost:8000/admin/`

Observação: as consultas de estoque/produtos e operações de lote acessam o Firebird via `ello.ini`. Sem o arquivo válido ou sem acesso ao DB, estas rotas retornarão erro.

## Endpoints Principais (API)
Base: `http://localhost:8000/`

- Saúde:
  - `GET /api/estoque/health/` → `{ "status": "ok" }`

- Usuários (origem: TGERUSUARIO):
  - `GET /api/usuarios/` → lista usuários ativos.
  - `POST /api/usuarios/auth/` → body `{ "username": "SUPORTE", "password": "..." }` ou `{ "id": 1, "password": "..." }`.

- Empresas e Almoxarifados:
  - `GET /api/empresas/` → lista de empresas.
  - `GET /api/estoque/almoxarifados/` → lista de almoxarifados.

- Produtos e Estoque:
  - `GET /api/estoque/produtos/?query=TEXT&empresa=1&idalmox=1[,2]` → busca produtos (com saldos).
  - `GET /api/estoque/produtos/<idproduto>/?empresa=1&idalmox=1[,2]` → detalhe + estoque(s) do produto.
  - `GET /api/estoque/produtos/<idproduto>/estoque/?empresa=1` → linhas de `TESTPRODUTOESTOQUE`.
  - `GET /api/estoque/produtos/<idproduto>/saldo_provisorio/?empresa=1&idalmox=1[,99]` → saldos atual/pendente/provisório.

- Inventários/Lotes:
  - `POST /api/estoque/inventario/` → cria inventário. Body:
    ```json
    {"empresa":1,"idalmox":1,"usuario_id":1,"usuario_label":"SUPORTE","motivo":"texto"}
    ```
  - `GET /api/estoque/lotes/?limit=50&empresa=1[&situacao=ABERTO|EFETIVADO]` → últimos inventários/lotes.
  - `GET /api/estoque/lotes/<idinventario>/movimentos/?empresa=1` → movimentos do lote.
  - `POST /api/estoque/lotes/editar/` → editar itens do lote. Body:
    ```json
    {"empresa":1,"idinventario":123,"actions":[{"action":"update","idmovimento":10,"qtde":5},{"action":"delete","idmovimento":11}]}
    ```
  - `POST /api/estoque/lotes/efetivar/` → efetiva o lote. Body `{ "empresa":1, "idinventario":123, "usuario_label":"opcional" }`.
  - `POST /api/estoque/lotes/cancelar/` → cancela o lote. Body `{ "empresa":1, "idinventario":123, "usuario_label":"opcional" }`.
  - `POST /api/estoque/ajustar_lote/` → ajuste em lote. Body:
    ```json
    {
      "empresa":1,
      "idalmox":1,
      "usuario_id":1,
      "usuario_label":"SUPORTE",
      "motivo":"Texto opcional",
      "items":[{"idproduto":100,"qtde":5},{"idproduto":101,"qtde":-2}]
    }
    ```

Observações importantes:
- Muitas funções acessam tabelas como `TESTPRODUTO`, `TESTPRODUTOESTOQUE`, `TESTPRODUTOMOVIMENTO`, `TESTINVENTARIO`, `TGERUSUARIO`, `TGEREMPRESA` — precisam existir e estar coerentes no banco Firebird.
- Autenticação de usuário suporta formatos em claro, `X...` (algoritmo XOR identificado) e hashes comuns (md5/sha1/sha256) conforme implementado em `estoque/firebird_ops.py`.

## Interface Web
- `web/templates/web/index.html`: SPA simples com busca por produto, ajuste de quantidades e PWA básico.
- `web/templates/web/lotes.html`: visualização/checagem de lotes e movimentos.

## Configuração (Django)
- Arquivo principal: `config/settings.py`.
  - `DEBUG`, `SECRET_KEY`: controláveis via `.env`.
  - `STATICFILES` com WhiteNoise.
  - `LANGUAGE_CODE=pt-br`, `TIME_ZONE=America/Cuiaba`.
- URLs raiz: `config/urls.py` (inclui `web.urls` e `estoque.urls`).

## Scripts Úteis
- `run_server.py`: inicialização com logs e detecção de IP local (útil em binários/pyinstaller).
- `generate_icons.py`, `build.py`: utilitários para empacotamento/ícones (se aplicável ao seu fluxo).

## Testes
- Exemplos em `estoque/tests/` (ex.: `test_firebird_ops.py`). Para rodar:
  - `python manage.py test estoque`

## Troubleshooting
- "Arquivo ello.ini não encontrado": verifique caminhos esperados ou ajuste `core/config_loader.py`.
- Erros de conexão Firebird: valide host/porta/arquivo `.ELLO` e credenciais.
- Estáticos não carregam em produção: rode `python manage.py collectstatic` e confirme `STATIC_ROOT`.

## Licença
- Uso interno. Ajuste conforme política do seu projeto.
