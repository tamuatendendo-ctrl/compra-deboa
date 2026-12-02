# Garimpeiro — descoberta web

## O que o motor faz

O motor pesquisa feeds RSS públicos (Google News) com consultas em português e também pode ler feeds RSS/Atom configurados. Para cada resultado, registra um lead com título, URL, domínio e eventual preço detectado no título.

Quando o domínio da página está explicitamente autorizado, o coletor lê o HTML e procura dados estruturados Schema.org `Product` / `Offer` em JSON-LD. Não executa JavaScript da página e não tenta contornar login, CAPTCHA, paywall, bloqueios ou mecanismos anti-bot.

## Arquivos

- `scripts/discovery_engine.py`: pesquisa RSS, valida domínios, extrai JSON-LD e normaliza produtos.
- `scripts/discover_offers.py`: CLI que gera `leads.json`, `observations.json` e `summary.json`.
- `tests/test_discovery.py`: testes unitários de preços BRL, identidade de marketplace e extração de Product.
- `.github/workflows/garimpeiro-discovery-preview.yml`: execução manual ou a cada quatro horas, com artefato de auditoria e ingestão somente no Preview.

## Configuração

Secrets/variáveis opcionais no GitHub:

- `GARIMPEIRO_SEARCH_QUERIES`: uma consulta por linha; se ausente, usa consultas padrão em português.
- `GARIMPEIRO_EXTRA_FEEDS`: URLs HTTPS de feeds RSS/Atom adicionais, uma por linha.
- `GARIMPEIRO_ALLOWED_DOMAINS`: domínios autorizados para leitura de páginas, separados por vírgula.
- `GARIMPEIRO_API_URL` e `GARIMPEIRO_ADMIN_TOKEN`: endpoint e token do Preview para ingestão.

Sem allowlist, o motor continua pesquisando e gera leads, mas não acessa páginas externas. Feeds adicionais são consultados no host HTTPS explicitamente informado e não podem redirecionar para domínios fora do host permitido.

## Quando um produto é cadastrado

A observação só é normalizada quando o JSON-LD permite identificar, sem ambiguidade, marketplace suportado (Amazon BR, Mercado Livre ou Shopee), ID externo, título e preço em BRL. A observação é enviada ao endpoint de ingestão já existente, que cadastra/atualiza o produto e registra o histórico.

O produto descoberto não recebe link afiliado automaticamente. Sem link individual verificado, continua inelegível para publicação. O motor não aprova nem publica ofertas e não cria links afiliados.

## Limitações honestas

- Google News RSS é uma fonte de descoberta/indexação, não uma busca exaustiva no catálogo de cada marketplace.
- Muitas páginas não expõem JSON-LD Product/Offer; nesses casos, o resultado fica como lead para revisão e não é cadastrado com dados incompletos.
- A cobertura e a qualidade dependem das consultas, dos feeds, da indexação e dos domínios que autorizarem leitura automatizada.
- APIs oficiais não são requisito. Feeds e páginas públicas autorizadas são fontes alternativas; uma API poderá ser adicionada futuramente como outro adaptador.

## Execução local

```bash
python scripts/discover_offers.py --output-dir artifacts/discovery
python scripts/ingest_observations.py --input artifacts/discovery/observations.json
```

A segunda etapa só é necessária quando houver observações normalizadas e as variáveis de Preview estiverem configuradas. A CLI de ingestão valida que o destino pertence ao domínio Cloudflare Pages Preview.
