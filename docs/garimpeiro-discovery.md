# Garimpeiro — motor de descoberta

## O que o motor faz

O coletor padrão consulta diretamente a listagem pública do Gatry e o feed RSS de ofertas do Mercado Livre publicado pelo Derrubou: `https://derrubou.com.br/feed/loja/mercado-livre.xml`. O Derrubou oferece esse link explicitamente como “Seguir por RSS”; o coletor lê somente o feed e não abre as páginas de oferta do site. Feeds RSS/Atom adicionais continuam configuráveis. As consultas padrão do Google News estão desativadas (DEFAULT_QUERIES vazio); a resolução de links Google News permanece no código legado para feeds personalizados, mas não é uma fonte ativa por padrão. O parser RSS/Atom extrai descrições sanitizadas para tentar identificar preços que não aparecem no título. O Pelando documenta feeds RSS públicos, mas o runner do GitHub Actions recebeu HTTP 403; por isso não foram habilitados e nenhuma proteção foi contornada. Promobit foi excluído da coleta automatizada por restrições ao uso de crawlers/bots. O coletor Gatry não abre links externos: extrai título, URL da promoção, preço identificado no card e uma indicação textual de marketplace, quando existe.

Na execução de referência de 02/12/2026, foram gerados 38 leads: 20 do Gatry e 18 do RSS do Derrubou. Todos os 38 tinham preço detectado; score médio 80,5 e 38 em alta prioridade para revisão. A indicação de marketplace foi Amazon em 10, Mercado Livre em 22 e Shopee em 1; 5 não tinham indicação. Nenhuma observação estruturada de produto foi extraída e nenhuma oferta foi publicada. Esses números são de uma execução específica, não uma garantia de desempenho futuro.

O campo `marketplace_hint` registra apenas a loja indicada pelo card ou pelo RSS por loja (Gatry e Derrubou, por exemplo). Ele é preservado na fila e destacado na tela de localização para priorizar a pesquisa, mas nunca cria correspondência, produto ou link afiliado automaticamente. A confirmação continua exigindo conferência do anúncio exato no marketplace.

A busca externa complementar aceita Tavily Search (preferencial) e SerpApi (fallback). Com `TAVILY_API_KEY`, executa no máximo uma consulta básica por execução, priorizando leads com marca/modelo/especificações e alternando entre até 10 leads qualificados, com filtro rígido para os domínios Amazon Brasil, Shopee Brasil e Mercado Livre Brasil; o plano gratuito atual da Tavily informa 1.000 créditos mensais sem cartão. Se Tavily não estiver configurada, `SERPAPI_API_KEY` mantém o adaptador Google existente. Os resultados localizam páginas indexadas, mas não confirmam preço atual, estoque, vendedor, variante ou atribuição afiliada.

Quando o domínio da página está explicitamente autorizado, o coletor procura dados estruturados Schema.org Product/Offer em JSON-LD e, como alternativa, metadados públicos Open Graph/itemprop. Uma observação de produto só é criada quando há, simultaneamente, identidade verificável em um dos três marketplaces (URL/ID reconhecível), nome do produto e uma Offer explícita com preço em BRL e disponibilidade `InStock`. Preço isolado no título, descrição ou no objeto Product, moeda ausente e estoque ausente/desconhecido/indisponível não geram observação: o resultado permanece apenas como lead para revisão. Se houver várias Offers, é selecionada uma que cumpra todos esses requisitos. O coletor respeita robots.txt, exige HTTPS, bloqueia hosts/IPs não públicos, fixa o IP público validado na conexão TLS para mitigar DNS rebinding e bloqueia redirects de coleta para fora da allowlist. Não executa JavaScript da página e não tenta contornar login, CAPTCHA, paywall, bloqueios ou mecanismos anti-bot.

O motor reconhece identificadores de Amazon Brasil (ASIN), Mercado Livre (MLB) e Shopee quando estão disponíveis na URL ou nos dados estruturados. Também considera a URL de Offer quando o Product não informa sua própria URL. Extrai nota agregada do produto quando disponível e classifica categorias com base no título.

Cada lead recebe pontuação heurística de 0 a 100 com base em sinais promocionais, categoria, identidade específica, preço detectado, origem e idade da publicação. Gatry e Derrubou recebem peso adicional por serem fontes dedicadas a ofertas; leads com preço detectado, categoria e identidade reconhecível podem atingir prioridade alta para revisão manual (75 pontos). O score prioriza a fila de revisão e não comprova desconto no marketplace. Feeds personalizados são consultados em round-robin para que a primeira fonte não monopolize o limite de resultados. A coleta direta atual habilita Gatry e o RSS explícito do Derrubou para Mercado Livre; hardMOB permanece desativado até haver acesso público compatível com as regras da fonte. Resultados editoriais (reviews, análises, notícias) recebem penalização. URLs são canonicalizadas para reduzir duplicidade por parâmetros de rastreamento. A pontuação prioriza a fila de revisão; não comprova desconto nem substitui a análise de histórico de preços. Antes de entrar na fila, o título precisa conter sinal promocional, categoria física reconhecida e ao menos um identificador específico além da categoria genérica. A identidade é validada por uma lista explícita de marcas reconhecidas, modelos alfanuméricos, famílias comerciais conhecidas e padrões de linha/modelo (como RTX 5070 ou Core i5); palavras descritivas genéricas como "gamer", "grande", "moderno" ou capacidades isoladas não contam como identidade. Menções genéricas como “ar-condicionado inverter de 12 mil BTUs na Black Friday” ou “cupom air fryer” sem marca/modelo são descartadas, mesmo que tragam preço na descrição. O filtro também exclui guias, rankings, matérias e listas editoriais. Essa triagem é heurística: pode reduzir cobertura de ofertas legítimas com títulos curtos, mas evita promover conteúdo editorial ou categorias genéricas como produtos identificados.

A identidade de produto extrai marca, modelo, capacidade e variante. Correspondências de modelo entre marketplaces são geradas como candidatos para revisão; mesclagem automática só é considerada segura quando há o mesmo identificador do marketplace. Assim, versões Pro/Ultra/Plus e capacidades distintas não são unificadas por aproximação.

## Arquivos

- scripts/discovery_engine.py: pesquisa feeds RSS/Atom configurados, valida domínios, respeita robots.txt, extrai descrições e JSON-LD e normaliza produtos.
- scripts/tavily_marketplace_search.py: adaptador opcional de busca web via Tavily; pesquisa no máximo um lead por execução, prioriza produtos identificáveis e alterna entre até 10 leads qualificados, avalia título e snippet para detectar variantes e só gera observações com preço BRL/estoque explícitos em dados públicos permitidos.
- scripts/serpapi_marketplace_search.py: adaptador Google via SerpApi mantido como fallback.
- scripts/discover_offers.py: CLI que gera leads.json, observations.json e summary.json, incluindo métricas por fonte, categoria e status.
- scripts/product_identity.py: normalização de marca/modelo/capacidade/variante e comparação conservadora de identidades, sem mesclagem automática por título.
- scripts/price_intelligence.py: baseline de preços com mediana, menor/maior valor observado, desconto contra histórico e detecção de referência inflada.
- scripts/analyze_price_history.py: CLI para gerar relatório histórico por produto a partir de observações JSON, excluindo a observação atual do baseline.
- product_match_candidates.json: pares de produtos com modelo/variante compatíveis entre fontes, apenas para revisão manual.
- scripts/ingest_observations.py: envia observações normalizadas ao endpoint administrativo de Preview.
- scripts/ingest_leads.py: envia leads descobertos para a fila persistente no D1 de Preview.
- scripts/smoke_test_preview.py: smoke test read-only de cinco endpoints administrativos do Preview, incluindo a fila de correspondência por marketplace e a persistência de marketplace hints.
- migrations/0001_garimpeiro.sql a migrations/0005_marketplace_match_tasks.sql: schema base, fila de leads, confirmação declaratória de titularidade, sessões administrativas e tarefas de correspondência por marketplace.
- scripts/gatry_collector.py: coleta direta e conservadora de cards públicos do Gatry, sem abrir links externos.
- Feed Derrubou: RSS por loja explicitamente oferecido pelo site; a integração atual usa apenas a página/feed do Mercado Livre e não navega páginas de oferta.
- scripts/marketplace_search_tasks.py: gera pacote JSON de revisão com links de pesquisa manual nos três marketplaces e preserva a indicação de marketplace como pista não confirmada. O workflow anexa esse pacote ao artifact de cada execução.
- functions/api/admin/marketplace-tasks.js: cria tarefas individuais ou em lote (até 30 leads por chamada, três marketplaces por lead), sem marcar correspondências como confirmadas.
- O painel permite preparar em lote as pesquisas dos até 100 leads exibidos na página atual. A preparação cria/atualiza tarefas pendentes; a conferência do anúncio exato continua humana e independente por marketplace.
- functions/api/admin/ingest-leads.js, leads.js e review-lead.js: ingestão, consulta e revisão dos leads, todos autenticados e limitados ao Preview.
- functions/api/admin/source-performance.js: métricas agregadas por domínio (volume, score médio, prioridade alta e triagem manual).
- tests/test_discovery.py: testes de preços BRL, identidade de marketplace, extração de Product, nota, categorias, pontuação, canonicalização e robots.txt.
- admin/garimpeiro.html e admin/garimpeiro.js: painel administrativo com acesso restrito ao Preview, consulta de filas, verificação individual de links, avaliação por lotes, expiração e consulta do histórico de preços por produto.
- functions/api/admin/price-history.js: endpoint autenticado e Preview-only para consultar observações de preço de um produto por até 365 dias.
- .github/workflows/garimpeiro-discovery-preview.yml: execução manual, por push nas mudanças do coletor e agenda a cada quatro horas, com artefato de auditoria e ingestão somente no Preview. O cron do GitHub só roda quando o workflow está no branch padrão; enquanto o PR estiver na branch feature, use o acionamento manual ou o gatilho de push.

## Configuração

Secrets opcionais no GitHub:

- GARIMPEIRO_SEARCH_QUERIES: opcional, uma consulta por linha para feeds Google News personalizados. Não há consultas Google News padrão ativas; sem este secret e sem feeds extras, a descoberta usa o coletor direto do Gatry e o RSS padrão do Derrubou para Mercado Livre.
- TAVILY_API_KEY: opcional e preferencial; habilita uma consulta básica por execução, em rotação, com filtro para os três marketplaces. O plano gratuito informado pela Tavily oferece 1.000 créditos/mês sem cartão; cada busca básica consome crédito.
- SERPAPI_API_KEY: opcional; fallback Google se `TAVILY_API_KEY` estiver ausente. Limites e custos dependem do plano vigente; a execução não consome buscas se ambos os secrets estiverem ausentes.
- GARIMPEIRO_EXTRA_FEEDS: URLs HTTPS de feeds RSS/Atom adicionais, uma por linha; o workflow encaminha este secret ao coletor.
- GARIMPEIRO_ALLOWED_DOMAINS: domínios autorizados para leitura de páginas, separados por vírgula.
- GARIMPEIRO_API_URL e GARIMPEIRO_ADMIN_TOKEN: endpoint e token do Preview para ingestão.

Sem allowlist, o motor continua pesquisando e gera leads, mas não acessa páginas externas para extrair dados de produto. Feeds adicionais são consultados no host HTTPS explicitamente informado e não podem redirecionar para domínios fora do host permitido.

## Quando um produto é cadastrado

A observação só é normalizada quando os dados estruturados permitem identificar, sem ambiguidade, marketplace suportado, ID externo, título e preço em BRL. O avaliador também compara o preço de referência com a mediana histórica: se a referência superar em mais de 25% a mediana, a oportunidade recebe alerta `preco_referencia_suspeito` e não pode ser aprovada. A observação pode então ser enviada ao endpoint de ingestão já existente, que cadastra ou atualiza o produto e registra o histórico.

O produto descoberto não recebe link afiliado automaticamente. Sem link individual verificado, continua inelegível para publicação. O motor não aprova nem publica ofertas e não cria links afiliados.

## Limitações e restrições de integração

- **Não há acesso às APIs oficiais da Amazon, Shopee ou Mercado Livre.** A arquitetura e o cronograma não podem depender de credenciais ou aprovações desses marketplaces. Essa é uma restrição atual do projeto, não uma pendência operacional.
- Google News RSS permanece desativado por padrão porque os resultados anteriores eram predominantemente notícias e matérias editoriais, não anúncios de produtos. Só pode ser reativado com consultas/feed personalizados e passa pelos filtros editoriais.
- O parser de preço prioriza valores explícitos com `R# Garimpeiro — motor de descoberta

## O que o motor faz

O coletor padrão consulta diretamente a listagem pública do Gatry e o feed RSS de ofertas do Mercado Livre publicado pelo Derrubou: `https://derrubou.com.br/feed/loja/mercado-livre.xml`. O Derrubou oferece esse link explicitamente como “Seguir por RSS”; o coletor lê somente o feed e não abre as páginas de oferta do site. Feeds RSS/Atom adicionais continuam configuráveis. As consultas padrão do Google News estão desativadas (DEFAULT_QUERIES vazio); a resolução de links Google News permanece no código legado para feeds personalizados, mas não é uma fonte ativa por padrão. O parser RSS/Atom extrai descrições sanitizadas para tentar identificar preços que não aparecem no título. O Pelando documenta feeds RSS públicos, mas o runner do GitHub Actions recebeu HTTP 403; por isso não foram habilitados e nenhuma proteção foi contornada. Promobit foi excluído da coleta automatizada por restrições ao uso de crawlers/bots. O coletor Gatry não abre links externos: extrai título, URL da promoção, preço identificado no card e uma indicação textual de marketplace, quando existe.

Na execução de referência de 02/12/2026, foram gerados 38 leads: 20 do Gatry e 18 do RSS do Derrubou. Todos os 38 tinham preço detectado; score médio 80,5 e 38 em alta prioridade para revisão. A indicação de marketplace foi Amazon em 10, Mercado Livre em 22 e Shopee em 1; 5 não tinham indicação. Nenhuma observação estruturada de produto foi extraída e nenhuma oferta foi publicada. Esses números são de uma execução específica, não uma garantia de desempenho futuro.

O campo `marketplace_hint` registra apenas a loja indicada pelo card da fonte (Gatry, por exemplo). Ele é preservado na fila e destacado na tela de localização para priorizar a pesquisa, mas nunca cria correspondência, produto ou link afiliado automaticamente. A confirmação continua exigindo conferência do anúncio exato no marketplace.

O adaptador SerpApi é uma camada opcional de descoberta adicional. Quando a chave própria estiver configurada, faz no máximo uma consulta Google por execução, alternando os leads; filtra os resultados para links diretos nos domínios Amazon Brasil, Shopee Brasil e Mercado Livre Brasil. Isso localiza páginas indexadas, mas não confirma preço atual, estoque, vendedor, variante ou atribuição afiliada.

Quando o domínio da página está explicitamente autorizado, o coletor procura dados estruturados Schema.org Product/Offer em JSON-LD. Uma observação de produto só é criada quando há, simultaneamente, identidade verificável em um dos três marketplaces (URL/ID reconhecível), nome do produto e uma Offer explícita com preço em BRL e disponibilidade `InStock`. Preço isolado no título, descrição ou no objeto Product, moeda ausente e estoque ausente/desconhecido/indisponível não geram observação: o resultado permanece apenas como lead para revisão. Se houver várias Offers, é selecionada uma que cumpra todos esses requisitos. O coletor respeita robots.txt, exige HTTPS, bloqueia hosts/IPs não públicos, fixa o IP público validado na conexão TLS para mitigar DNS rebinding e bloqueia redirects de coleta para fora da allowlist. Não executa JavaScript da página e não tenta contornar login, CAPTCHA, paywall, bloqueios ou mecanismos anti-bot.

O motor reconhece identificadores de Amazon Brasil (ASIN), Mercado Livre (MLB) e Shopee quando estão disponíveis na URL ou nos dados estruturados. Também considera a URL de Offer quando o Product não informa sua própria URL. Extrai nota agregada do produto quando disponível e classifica categorias com base no título.

Cada lead recebe pontuação heurística de 0 a 100 com base em sinais promocionais, categoria, identidade específica, preço detectado, origem e idade da publicação. O Gatry recebe peso adicional por ser uma listagem direta de promoções; leads com preço detectado, categoria e identidade reconhecível podem atingir prioridade alta para revisão manual (75 pontos). O score prioriza a fila de revisão e não comprova desconto no marketplace. Feeds personalizados são consultados em round-robin para que a primeira fonte não monopolize o limite de resultados. A coleta direta atual habilita Gatry e o RSS explícito do Derrubou para Mercado Livre; hardMOB permanece desativado até haver acesso público compatível com as regras da fonte. Resultados editoriais (reviews, análises, notícias) recebem penalização. URLs são canonicalizadas para reduzir duplicidade por parâmetros de rastreamento. A pontuação prioriza a fila de revisão; não comprova desconto nem substitui a análise de histórico de preços. Antes de entrar na fila, o título precisa conter sinal promocional, categoria física reconhecida e ao menos um identificador específico além da categoria genérica. A identidade é validada por uma lista explícita de marcas reconhecidas, modelos alfanuméricos, famílias comerciais conhecidas e padrões de linha/modelo (como RTX 5070 ou Core i5); palavras descritivas genéricas como "gamer", "grande", "moderno" ou capacidades isoladas não contam como identidade. Menções genéricas como “ar-condicionado inverter de 12 mil BTUs na Black Friday” ou “cupom air fryer” sem marca/modelo são descartadas, mesmo que tragam preço na descrição. O filtro também exclui guias, rankings, matérias e listas editoriais. Essa triagem é heurística: pode reduzir cobertura de ofertas legítimas com títulos curtos, mas evita promover conteúdo editorial ou categorias genéricas como produtos identificados.

A identidade de produto extrai marca, modelo, capacidade e variante. Correspondências de modelo entre marketplaces são geradas como candidatos para revisão; mesclagem automática só é considerada segura quando há o mesmo identificador do marketplace. Assim, versões Pro/Ultra/Plus e capacidades distintas não são unificadas por aproximação.

## Arquivos

- scripts/discovery_engine.py: pesquisa feeds RSS/Atom configurados, valida domínios, respeita robots.txt, extrai descrições e JSON-LD e normaliza produtos.
- scripts/serpapi_marketplace_search.py: adaptador opcional de busca Google via SerpApi; pesquisa no máximo um lead por execução em rotação, aceita somente links diretos dos três marketplaces e registra candidatos para conferência, sem gerar observações ou publicar.
- scripts/discover_offers.py: CLI que gera leads.json, observations.json e summary.json, incluindo métricas por fonte, categoria e status.
- scripts/product_identity.py: normalização de marca/modelo/capacidade/variante e comparação conservadora de identidades, sem mesclagem automática por título.
- scripts/price_intelligence.py: baseline de preços com mediana, menor/maior valor observado, desconto contra histórico e detecção de referência inflada.
- scripts/analyze_price_history.py: CLI para gerar relatório histórico por produto a partir de observações JSON, excluindo a observação atual do baseline.
- product_match_candidates.json: pares de produtos com modelo/variante compatíveis entre fontes, apenas para revisão manual.
- scripts/ingest_observations.py: envia observações normalizadas ao endpoint administrativo de Preview.
- scripts/ingest_leads.py: envia leads descobertos para a fila persistente no D1 de Preview.
- scripts/smoke_test_preview.py: smoke test read-only de cinco endpoints administrativos do Preview, incluindo a fila de correspondência por marketplace e a persistência de marketplace hints.
- migrations/0001_garimpeiro.sql a migrations/0005_marketplace_match_tasks.sql: schema base, fila de leads, confirmação declaratória de titularidade, sessões administrativas e tarefas de correspondência por marketplace.
- scripts/gatry_collector.py: coleta direta e conservadora de cards públicos do Gatry, sem abrir links externos.
- Feed Derrubou: RSS por loja explicitamente oferecido pelo site; a integração atual usa apenas a página/feed do Mercado Livre e não navega páginas de oferta.
- scripts/marketplace_search_tasks.py: gera links de pesquisa manual nos três marketplaces e preserva a indicação de marketplace como pista não confirmada.
- functions/api/admin/ingest-leads.js, leads.js e review-lead.js: ingestão, consulta e revisão dos leads, todos autenticados e limitados ao Preview.
- functions/api/admin/source-performance.js: métricas agregadas por domínio (volume, score médio, prioridade alta e triagem manual).
- tests/test_discovery.py: testes de preços BRL, identidade de marketplace, extração de Product, nota, categorias, pontuação, canonicalização e robots.txt.
- admin/garimpeiro.html e admin/garimpeiro.js: painel administrativo com acesso restrito ao Preview, consulta de filas, verificação individual de links, avaliação por lotes, expiração e consulta do histórico de preços por produto.
- functions/api/admin/price-history.js: endpoint autenticado e Preview-only para consultar observações de preço de um produto por até 365 dias.
- .github/workflows/garimpeiro-discovery-preview.yml: execução manual, por push nas mudanças do coletor e agenda a cada quatro horas, com artefato de auditoria e ingestão somente no Preview. O cron do GitHub só roda quando o workflow está no branch padrão; enquanto o PR estiver na branch feature, use o acionamento manual ou o gatilho de push.

## Configuração

Secrets opcionais no GitHub:

- GARIMPEIRO_SEARCH_QUERIES: opcional, uma consulta por linha para feeds Google News personalizados. Não há consultas Google News padrão ativas; sem este secret e sem feeds extras, a descoberta usa o coletor direto do Gatry.
- SERPAPI_API_KEY: opcional; habilita uma consulta de busca Google por execução, em rotação, usando o provedor externo SerpApi. O plano gratuito divulgado oferece 250 buscas/mês; a execução não consome buscas se o secret estiver ausente.
- GARIMPEIRO_EXTRA_FEEDS: URLs HTTPS de feeds RSS/Atom adicionais, uma por linha; o workflow encaminha este secret ao coletor.
- GARIMPEIRO_ALLOWED_DOMAINS: domínios autorizados para leitura de páginas, separados por vírgula.
- GARIMPEIRO_API_URL e GARIMPEIRO_ADMIN_TOKEN: endpoint e token do Preview para ingestão.

Sem allowlist, o motor continua pesquisando e gera leads, mas não acessa páginas externas para extrair dados de produto. Feeds adicionais são consultados no host HTTPS explicitamente informado e não podem redirecionar para domínios fora do host permitido.

## Quando um produto é cadastrado

A observação só é normalizada quando os dados estruturados permitem identificar, sem ambiguidade, marketplace suportado, ID externo, título e preço em BRL. O avaliador também compara o preço de referência com a mediana histórica: se a referência superar em mais de 25% a mediana, a oportunidade recebe alerta `preco_referencia_suspeito` e não pode ser aprovada. A observação pode então ser enviada ao endpoint de ingestão já existente, que cadastra ou atualiza o produto e registra o histórico.

O produto descoberto não recebe link afiliado automaticamente. Sem link individual verificado, continua inelegível para publicação. O motor não aprova nem publica ofertas e não cria links afiliados.

## Limitações e restrições de integração

- **Não há acesso às APIs oficiais da Amazon, Shopee ou Mercado Livre.** A arquitetura e o cronograma não podem depender de credenciais ou aprovações desses marketplaces. Essa é uma restrição atual do projeto, não uma pendência operacional.
, escolhe o preço atual em títulos com preço anterior e preço promocional, e ignora números isolados de modelo, RAM, capacidade ou Hz.
- Muitas páginas não expõem JSON-LD Product/Offer; nesses casos, o resultado fica como lead para revisão e não é cadastrado com dados incompletos.
- A cobertura e a qualidade dependem das consultas, dos feeds, da indexação e dos domínios que autorizarem leitura automatizada.
- A pesquisa de anúncios pode abrir buscas externas nos sites dos marketplaces para conferência humana. O sistema não deve apresentar essas páginas como resultados estruturados, nem afirmar que encontrou preço, estoque ou vendedor sem evidência efetivamente coletada. A preparação em lote somente cria tarefas e URLs de busca; não acessa anúncios, não valida correspondências e não registra preços.
- O adaptador SerpApi é opcional e usa o mecanismo Google Search para localizar páginas indexadas nos domínios dos marketplaces. Exige uma chave própria de SerpApi; não exige credenciais dos marketplaces. O adaptador faz no máximo uma consulta por execução, rotaciona os leads e só aceita links diretos com domínio de marketplace. A chave ainda precisa ser configurada no secret SERPAPI_API_KEY; sem ela, a rotina permanece desativada. O plano gratuito divulgado é de 250 buscas/mês. A indexação não garante cobertura completa, preço atualizado ou estoque.
- Não fazer scraping de páginas de marketplace nem contornar login, CAPTCHA, paywall, robots.txt ou mecanismos anti-bot. Só coletar páginas quando houver autorização explícita e os controles de acesso permitirem.
- A geração do link afiliado continua manual pelo portal correspondente. Nenhum provedor de busca cria ou comprova atribuição de afiliado.

## Painel administrativo Preview

Abra `/admin/garimpeiro.html` no subdomínio Cloudflare Pages Preview. Na fila de ofertas, use **Ver histórico** para consultar observações e estatísticas dos últimos 90 dias do produto. O painel recusa chamadas administrativas fora de `*.compra-deboa.pages.dev`. Os próprios endpoints administrativos também rejeitam no servidor qualquer host fora de Preview, mesmo que alguém tente chamá-los diretamente. Os testes automatizados cobrem os endpoints administrativos e confirmam o bloqueio em produção. O token é informado pelo operador e permanece somente na memória da página. O painel consulta ofertas, leads e links pendentes; permite marcar leads como revisados/ignorados, comparar desempenho das fontes, verificar links individualmente, executar avaliação em lotes, consultar histórico de preços e expirar ofertas vencidas no Preview. A fila de ofertas exibida é limitada aos primeiros 100 registros por consulta.

A avaliação pode marcar uma oportunidade como `approved`, mas não publica ofertas. A verificação de link compara o ID final com o produto. A expiração só atua em ofertas publicadas vencidas.

## Execução local

    python scripts/discover_offers.py --output-dir artifacts/discovery

Para gerar um relatório de preços a partir de observações já exportadas:

    python scripts/analyze_price_history.py --input artifacts/discovery/observations.json --output artifacts/price-intelligence.json

Para enviar leads e observações estruturadas ao ambiente de teste, configure GARIMPEIRO_API_URL e GARIMPEIRO_ADMIN_TOKEN e execute:

    python scripts/ingest_leads.py --input artifacts/discovery/leads.json

Em seguida, as observações estruturadas podem ser enviadas com:

    python scripts/ingest_observations.py --input artifacts/discovery/observations.json

A CLI de ingestão valida que o destino pertence ao domínio Cloudflare Pages Preview. Ela grava produtos e histórico, mas não aprova nem publica ofertas.


## Detecção conservadora de leads duplicados

- `scripts/lead_deduplication.py` compara leads por marca reconhecida, família de categoria e alta sobreposição dos tokens do título.
- Quando os dois títulos trazem códigos de modelo diferentes ou cores explicitamente conflitantes, o par não é sugerido como duplicata.
- A detecção é apenas um alerta de revisão: não apaga, funde, altera preço, escolhe vencedor ou muda status. O painel administrativo exibe um aviso amarelo com a origem e o preço do possível par; os dois registros continuam separados e revisáveis.
- Cada execução gera `duplicate_lead_candidates.json` no artifact e inclui `duplicate_lead_candidates` no resumo. O coletor também anexa aos leads uma lista curta de pares suspeitos, limitada a cinco referências e títulos truncados para caber no limite de ingestão.
- Exemplo observado na execução de 02/12/2026: Britânia Air Fryer Oven 11L 1800W, encontrada no Derrubou e no Gatry, com valores de R$ 459,00 e R$ 329,00. O caso é sinalizado para revisão, preservando as duas origens e os dois preços.
- Testes cobrem duplicata entre fontes, divergência de cor, códigos de modelo distintos, marcas/categorias diferentes e títulos vazios.


## Qualidade de pesquisa em marketplaces (02/12/2026)

As consultas de localização removem preço e linguagem promocional, preservando marca, modelo e variante (por exemplo, tensão elétrica). A busca Tavily usa a mesma normalização e não exige correspondência literal do título completo. Valores de parcelas e descontos explicitamente associados ao frete são descartados pelo parser; quando não há preço total inequívoco, o preço permanece desconhecido. Resultados indexados continuam sendo candidatos: a página, a variante, o vendedor, o preço atual e a disponibilidade precisam de validação independente antes de qualquer aprovação.


A normalização e a validação conservadora de preços estão cobertas por testes automatizados para consultas com preço promocional, parcelas e descontos de frete.


A última correção do teste de timestamps usa uma referência relativa ao relógio do runner, evitando falsos resultados por datas fixas.


Os resultados de marketplace também recebem uma triagem textual conservadora de relevância. Ela compara tokens distintivos e especificações explícitas, sinaliza conflitos de tensão/capacidade e nunca marca um anúncio como correspondência confirmada; todos permanecem candidatos sujeitos a conferência.


A busca auxiliar em marketplaces aceita apenas páginas de produto com identificador reconhecível (por exemplo, ASIN, ID de anúncio/listing ou ID de produto), descartando páginas genéricas de busca e páginas de desafio de segurança. Preço só é extraído quando o texto contém marcador explícito `R$`; números sem moeda ficam desconhecidos. A triagem também bloqueia conflito explícito de marca, modelo, especificações ou tensão, mesmo quando há especificações genéricas em comum.


Quando uma página de produto identificada está acessível e seu `robots.txt` permite a leitura, o coletor tenta extrair JSON-LD público. Só gera observação estruturada se encontrar `Offer` explícita em BRL, disponibilidade `InStock` e identidade do marketplace coincidente com o ID da URL. Bloqueios de robots, desafios, redirecionamentos para outro produto e ausência de dados estruturados mantêm o registro como candidato; nenhuma barreira é contornada.


A triagem de variantes exige confirmação de cor quando a origem informa uma cor específica; ausência dessa informação rebaixa o resultado para revisão manual e cor divergente gera conflito. Páginas de interstício (navegador incompatível, verificação humana ou segurança) são descartadas. Trechos com múltiplos valores monetários sem relação explícita `por R$` ficam sem preço para evitar confundir preço Pix, preço cheio, parcelas ou frete.


## Atualização — 03/12/2026: Google Shopping como fonte primária

A decisão técnica vigente é usar Google Shopping via SerpApi como mecanismo principal de descoberta de anúncios; Tavily deixa de ser a fonte prioritária e permanece somente como fallback opcional.

- O adaptador SerpApi usa `engine=google_shopping`, localização Brasil e idioma português.
- A leitura é feita em `shopping_results`; resultados orgânicos do Google não são usados como substitutos do Shopping.
- Só entram como candidatos links HTTPS diretos em domínios da Amazon Brasil, Shopee Brasil ou Mercado Livre, com identificador de produto/anúncio reconhecível.
- Vendedor/origem e preço são capturados quando presentes. O preço só é tratado como BRL quando o retorno contém marcador explícito `R$`; valor numérico isolado não é convertido presumidamente para reais.
- Um candidato de Shopping não é oferta aprovada: identidade/variante, preço atual, frete e disponibilidade continuam sujeitos às validações existentes.
- O fluxo faz no máximo uma consulta SerpApi por execução, em rotação de leads qualificados.
- Para impedir consultas extras e custos não autorizados, Tavily fallback exige a variável explícita `GARIMPEIRO_ENABLE_TAVILY_FALLBACK=true`. Sem ela, Tavily não é consultada automaticamente.
- Não foram executadas consultas pagas reais nesta alteração; a validação de integração externa depende de execução controlada com a credencial já configurada e autorização de consumo.
