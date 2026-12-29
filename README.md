<div align="center">

<img src="static/icon.svg" width="72" alt="RadarDev">

# RadarDev

**Você cria. O radar revela o que conecta.**

Analytics para descobrir quais projetos do seu portfólio recebem atenção e quais visitas viram conexões.

![Python](https://img.shields.io/badge/Python-3.13-173c32?style=flat-square)
![FastAPI](https://img.shields.io/badge/API-FastAPI-173c32?style=flat-square)
![SQLite](https://img.shields.io/badge/Database-SQLite-173c32?style=flat-square)
[![Verificação](https://github.com/jottave1/RadarDev/actions/workflows/ci.yml/badge.svg)](https://github.com/jottave1/RadarDev/actions)
[![MIT](https://img.shields.io/badge/Licença-MIT-bdec86?style=flat-square)](LICENSE)

[Recursos](#recursos) · [Executar](#executar) · [Instalação do tracker](#instalação-do-tracker) · [Integrações](#integrações)

<img src="docs/images/inicio.png" width="100%" alt="Página inicial do RadarDev em verde e marfim">

</div>

## Sobre

O RadarDev transforma os eventos de um portfólio em uma leitura por projeto: quem chegou, quanto tempo ficou, quais trabalhos viu e qual foi o próximo clique. A interface tem uma identidade em verde floresta, superfícies claras e gráficos próprios.

Esta versão foi reconstruída com uma implementação nova em Python e JavaScript, API própria e persistência local. A execução não depende de Node, serviços de banco externos ou credenciais para explorar a demonstração.

## Recursos

- Conta local com senha e login opcional pelo GitHub.
- Vários portfólios por conta, com validação da origem que pode enviar eventos.
- Tracker sem cookies, identificação aleatória por carregamento e respeito a DNT/GPC.
- Detecção de cards de projetos e seções; contagem de atenção apenas com a aba visível.
- Registro de cliques em GitHub, demos, currículo e canais de contato.
- Relatórios por período: visitas diárias, atenção, ranking de projetos, ações e países.
- Links rastreados para candidaturas, com linha do tempo e aviso na primeira abertura.
- Exportação dos eventos em CSV e exclusão de portfólio com seus dados.
- Página de apoio com demonstração sem cobrança e integração opcional ao Stripe Checkout.
- Banco SQLite com índices, API OpenAPI e testes de integração.

<img src="docs/images/painel.png" width="100%" alt="Painel com visitas, atenção, projetos e jornada de conversão">

## Executar

Requisito: **Python 3.13**. Execute na pasta do projeto:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python server.py
```

No Linux/macOS, use `.venv/bin/python` nos dois últimos comandos.

Abra **http://localhost:8101** e clique em **Explorar demonstração**. Para começar com seus próprios dados, crie uma conta local e cadastre seu portfólio. Os bancos são criados automaticamente em `data/`.

Também é possível iniciar com Docker:

```bash
docker compose up --build
```

O Compose usa um volume persistente e expõe apenas a interface local do computador. Para configurar integrações no container, adicione as variáveis ao serviço ou um `env_file`; o arquivo `.env` não é copiado para a imagem.

## Instalação do tracker

1. Crie uma conta e adicione a **origem exata** do portfólio, como `https://meusite.com`.
2. Abra **Configurações** no painel e copie a tag gerada.
3. Cole antes de `</head>` no site monitorado.

```html
<script defer src="https://SEU-RADAR/t.js?site=ID_DO_PORTFOLIO"></script>

<article data-project="Meu projeto">
  <h2>Meu projeto</h2>
  <a href="https://github.com/seu-usuario/projeto">Código</a>
  <a href="https://demo.exemplo.com" data-track="demo">Abrir demo</a>
</article>

<a href="/curriculo.pdf" data-track="cv">Meu currículo</a>
```

O tracker também procura elementos `article`, títulos e `section[id]`. Os atributos permitem dar nomes explícitos. Atenção é enviada a cada 15 segundos e ao ocultar a página; um evento de permanência é enviado após 10 segundos ativos.

Para testar sem publicar um portfólio, abra **Portfólio de teste** no painel de demonstração, mantenha os cards visíveis por 15 segundos, clique nos botões e atualize o relatório. Use o painel e o portfólio na mesma origem (`localhost` ou `127.0.0.1`).

## Integrações

Copie `.env.example` para `.env`. Variáveis do sistema têm prioridade.

| Integração | Configuração | Comportamento sem credenciais |
| --- | --- | --- |
| GitHub OAuth | `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `PUBLIC_URL` | Login local disponível |
| E-mail | `SMTP_HOST`, porta, remetente e autenticação | Avisos ficam na tabela `mail` |
| Stripe | `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `PUBLIC_URL` | Apoio demonstrativo, sem transação |
| País por Cloudflare | `TRUST_CLOUDFLARE=1`, somente atrás do proxy confiável | País exibido como não identificado |

O callback OAuth é `PUBLIC_URL/auth/github/callback`. O webhook Stripe é `PUBLIC_URL/api/payments/webhook` e aceita notificações assinadas. O número do cartão é informado no checkout hospedado do Stripe, fora do servidor do projeto. Use chaves de teste durante o desenvolvimento.

OAuth, SMTP e Stripe precisam de contas do responsável pela instalação. Os testes locais não executam login real no GitHub, entrega real de e-mail ou pagamentos reais.

## Arquitetura

```text
static/             Interface, gráficos, tracker e portfólio de teste
server.py           Rotas, propriedade de sites, ingestão e agregações
core.py             Banco, sessões, senhas e fila de notificações
test_api.py         Testes de integração com banco temporário
data/               SQLite local; ignorado pelo Git
```

```mermaid
flowchart LR
    Portfolio[Portfólio + tracker] --> Events[API de eventos]
    Events --> DB[(SQLite)]
    Dashboard[Painel RadarDev] --> API[API autenticada]
    API --> DB
    DB --> Mail[Fila de e-mail]
    Mail --> SMTP[SMTP opcional]
```

Sessões são mantidas no servidor por 12 horas; o painel usa cookie HttpOnly. Eventos repetidos são deduplicados por nonce. O banco não armazena o IP dos visitantes. Os gráficos usam dias de calendário UTC; exportações incluem timestamps.

## Testes

```bash
python -m unittest -v
```

A suíte cobre coleta e deduplicação, agregação, primeira abertura de link, CSV, separação de contas, origem de eventos, preferências de privacidade e limites de payload. A interface também foi exercitada em Chrome com larguras de 1440 e 390 px.

<details><summary>Interface no celular</summary>
<img src="docs/images/mobile.png" width="340" alt="Painel responsivo do RadarDev no celular">
</details>

## Escopo desta versão

É uma aplicação de portfólio com banco local. Os exemplos iniciais são identificados como demonstração. Ela implementa os fluxos de analytics, mas não reproduz a infraestrutura de Cloudflare Workers, Analytics Engine ou os números de desempenho de outras implementações. O país depende do proxy configurado; sem ele, permanece desconhecido. Eventos vindos de navegadores são sinais analíticos, sujeitos a bloqueadores e manipulação.

Para uma instalação pública, configure HTTPS, `COOKIE_SECURE=1`, `PUBLIC_URL` e `DEMO_MODE=0`, use um banco novo, mantenha backup e execute um processo de aplicação. O worker de e-mail é local, com até cinco tentativas; não é uma fila distribuída. A retenção é administrada pelo responsável pelo banco.

## Licença

[MIT](LICENSE).
