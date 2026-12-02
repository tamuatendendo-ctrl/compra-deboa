# Garimpeiro — motor de descoberta

## O que o motor faz

O motor pesquisa feeds RSS públicos do Google News com consultas em português e também pode consumir feeds RSS/Atom adicionais configurados. Cada resultado vira um lead com título, URL, fonte, domínio e eventual preço identificado no título.

Quando o domínio da página está explicitamente autorizado, o coletor procura dados estruturados Schema.org Product/Offer em JSON-LD. O coletor respeita robots.txt, exige HTTPS, bloqueia hosts/IPs não públicos e redirects para fora da allowlist. Não executa JavaScript da página e não tenta contornar login, CAPTCHA, paywall, bloqueios ou mecanismos anti-bot.

O motor reconhece identificadores de Amazon Brasil (ASIN), Mercado Livre (MLB) e Shopee quando estão disponíveis na URL ou nos dados estruturados. Também considera a URL de Offer quando o Product não informa sua própria URL.

## Arquivos

- scripts/discovery_engine.py: pesquisa RSS, valida domínios, respeita robots.txt, extrai JSON-LD e normaliza produtos.
- scripts/discover_offers.py: CLI que gera leads.json, observations.json e summary.json.
- scripts/ingest_observations.py: envia observações normalizadas ao endpoint administrativo de Preview.
- tests/test_discovery.py: testes de preços BRL, identidade de marketplace, extração de Product e robots.txt.
- .github/workflows/garimpeiro-discovery-preview.yml: execução manual ou a cada quatro horas, com artefato de auditoria e ingestão somente no Preview.

## Configuração

Secrets opcionais no GitHub:

- GARIMPEIRO_SEARCH_QUERIES: uma consulta por linha; se ausente, usa consultas padrão em português.
- GARIMPEIRO_EXTRA_FEEDS: URLs HTTPS de feeds RSS/Atom adicionais, uma por linha.
- GARIMPEIRO_ALLOWED_DOMAINS: domínios autorizados para leitura de páginas, separados por vírgula.
- GARIMPEIRO_API_URL e GARIMPEIRO_ADMIN_TOKEN: endpoint e token do Preview para ingestão.

Sem allowlist, o motor continua pesquisando e gera leads, mas não acessa páginas externas para extrair dados de produto. Feeds adicionais são consultados no host HTTPS explicitamente informado e não podem redirecionar para domínios fora do host permitido.

## Quando um produto é cadastrado

A observação só é normalizada quando os dados estruturados permitem identificar, sem ambiguidade, marketplace suportado, ID externo, título e preço em BRL. A observação pode então ser enviada ao endpoint de ingestão já existente, que cadastra ou atualiza o produto e registra o histórico.

O produto descoberto não recebe link afiliado automaticamente. Sem link individual verificado, continua inelegível para publicação. O motor não aprova nem publica ofertas e não cria links afiliados.

## Limitações

- Google News RSS é uma fonte de descoberta/indexação, não uma busca exaustiva no catálogo de cada marketplace.
- Muitas páginas não expõem JSON-LD Product/Offer; nesses casos, o resultado fica como lead para revisão e não é cadastrado com dados incompletos.
- A cobertura e a qualidade dependem das consultas, dos feeds, da indexação e dos domínios que autorizarem leitura automatizada.
- APIs oficiais não são requisito. Feeds e páginas públicas autorizadas são fontes alternativas; uma API poderá ser adicionada futuramente como outro adaptador.

## Execução local

    python scripts/discover_offers.py --output-dir artifacts/discovery

Para enviar observações estruturadas ao ambiente de teste, configure GARIMPEIRO_API_URL e GARIMPEIRO_ADMIN_TOKEN e execute:

    python scripts/ingest_observations.py --input artifacts/discovery/observations.json

A CLI de ingestão valida que o destino pertence ao domínio Cloudflare Pages Preview. Ela grava produtos e histórico, mas não aprova nem publica ofertas.
