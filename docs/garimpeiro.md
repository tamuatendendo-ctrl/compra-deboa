# Garimpeiro Compra de Boa — fundação técnica

## Objetivo
Adicionar coleta, histórico de preços, validação e publicação automática de ofertas sem substituir de imediato a vitrine estática existente.

## Estado atual do site
- Front-end estático em Cloudflare Pages.
- Produtos iniciais estão no HTML de `index.html`.
- Um JSON chamado `catalogo-shopee-teste-250.json` é carregado por `script.js`; apesar do nome, contém 298 itens: 272 Shopee, 12 Mercado Livre e 14 Amazon.
- Cada item do JSON possui `id`, `title`, `price`, `originalPrice`, `discount`, `rating`, `image`, `affiliateUrl`, `category`, `categoryLabel` e `store`.
- `search.js` filtra os cards já inseridos no DOM; `share-products.js` cria links compartilháveis; `affiliate-tracking.js` envia eventos ao GTM.
- `functions/produto/[slug].js` gera metadados Open Graph lendo o HTML estático e o JSON. A integração futura deverá incluir produtos do banco nessa rota.

## Arquitetura aprovada para implementação
1. Coletor Python executado por GitHub Actions em agenda configurável.
2. Adaptadores de descoberta independentes, usando feeds RSS/Atom, fontes públicas autorizadas, dados estruturados e, quando configurado, provedor externo de busca. O projeto não possui acesso às APIs oficiais da Amazon, Shopee ou Mercado Livre; nenhuma etapa pode depender delas.
3. Validador determinístico: preço final, frete, cupom, disponibilidade, reputação do vendedor e histórico observado.
4. Cloudflare Pages Functions como API do site, com binding D1.
5. Cloudflare D1 como fonte persistente para produtos, observações de preço, ofertas, eventos de publicação e execuções de coleta.
6. Publicação automática apenas após validação, score mínimo configurado e link afiliado verificado. Oferta sem link válido permanece em `pending_affiliate`; não existe publicação sem link afiliado.

## Modelo de dados
A migração `migrations/0001_garimpeiro.sql` cria:
- `products`: identidade estável por marketplace + ID externo; `affiliate_url` pode ficar nulo enquanto o link afiliado não estiver associado.
- `affiliate_links`: vínculo individual entre `product_key` e URL afiliada, com URL única global, marketplace, ID externo quando conhecido, origem e estado de verificação (`pending`, `verified`, `invalid`, `revoked`). O ID externo pode ficar nulo quando o identificador do catálogo é interno/sintético e ainda não foi confirmado pelo redirecionamento.
- `price_observations`: histórico próprio de preço, frete, cupom, preço final e disponibilidade.
- `offers`: ciclo de vida da oportunidade e resultado da validação.
- `publication_events`: trilha de auditoria das publicações e retiradas.
- `source_runs`: observabilidade das coletas.

A migração adicional `migrations/0002_discovery_leads.sql` cria `discovery_leads`, uma fila persistente de oportunidades encontradas pelo motor, com score, origem, sinais, produto estruturado e estado de revisão (`new`, `reviewed`, `ignored`). Reingestões atualizam os dados da oportunidade sem sobrescrever o estado de revisão.

Não se presume histórico anterior à implantação. A comparação de 30/90 dias só poderá ser considerada confiável depois de acumular observações suficientes ou integrar fonte histórica legítima.

## Reimportação segura do catálogo
- O importador preserva `verified` somente quando a URL afiliada e o ID externo continuam idênticos aos já verificados no D1.
- Se URL ou ID mudar, o vínculo volta para `pending` e `verified_at` é limpo; uma alteração no catálogo nunca herda a verificação do link anterior.

## Fluxo de links afiliados e publicação

1. O coletor cria uma chave interna estável (`product_key`) para cada produto e registra o ID externo somente quando ele for identificável com segurança.
2. Cada link afiliado é associado a um único `product_key`; a URL também é única no banco. O catálogo atual pode ser importado para alimentar essa tabela.
3. Links encurtados precisam ser resolvidos e comparados com o produto de destino. Formato de URL ou presença de um ID no caminho não bastam para confirmar a correspondência.
4. Sem vínculo válido, a oferta recebe status `pending_affiliate` e aparece na fila de revisão manual com produto, preço, imagem e marketplace.
5. Após inserir e verificar o link, a oferta volta ao fluxo de score/aprovação e pode ser publicada automaticamente.
6. O cadastro de produto e a associação do link afiliado são etapas distintas. A descoberta externa não gera nem valida atribuição de afiliado.

**Regra invariável:** a rotina de publicação deve bloquear qualquer oferta sem URL afiliada verificada. Não converter automaticamente um link comum de produto em link afiliado.

## Segurança e operação
- Nenhuma chave, token ou segredo deve ser versionado no Git.
- Não existem credenciais de API oficial dos marketplaces no projeto. Credenciais de provedores externos de busca, se contratados/configurados, devem ficar em GitHub Actions Secrets; o segredo de ingestão do Preview fica em Cloudflare Secrets.
- Endpoints de escrita exigem autenticação por segredo e validação de payload.
- A API pública do catálogo deve retornar somente ofertas ativas e aprovadas para exibição.
- Falhas de coleta não devem apagar nem despublicar em massa ofertas válidas.
- A implantação inicial deve ocorrer em ambiente de teste; não habilitar publicação automática na produção até concluir testes de preço, deduplicação, expiração e links.

## Compatibilidade a preservar
- Classes e atributos usados pelos filtros: `.catalog-product`, `data-categories`, `data-store`.
- Botão de afiliado: `.offer-button` com `rel="sponsored"`.
- Rastreamento GTM: evento `affiliate_link_click`.
- Slugs e previews Open Graph em `/produto/<slug>`.
- Busca, filtros, ordenação, paginação e compartilhamento.

## Próximas etapas operacionais (dependem do ambiente)

1. Provisionar/selecionar um D1 de preview e configurar o binding Pages `DB`.
2. Criar o secret `ADMIN_TOKEN` no ambiente Preview e aplicar, nesta ordem, todas as migrations `0001` a `0005`: base do Garimpeiro, fila de leads, confirmação declaratória de titularidade afiliada, sessões administrativas e fila de correspondência por marketplace.
3. Executar `scripts/import_affiliate_catalog.py` e importar o SQL gerado no D1.
4. Executar `scripts/verify_affiliate_catalog.py` para validar destinos; revisar manualmente os vínculos que permanecerem pendentes ou inválidos.
5. Configurar uma fonte independente de dados de anúncios/preços (se houver credencial de provedor externo) ou manter a localização assistida; enviar observações somente depois de validar produto, anúncio, preço e disponibilidade.
6. Validar ingestão, avaliação e vitrine dinâmica no preview; definir política de expiração e agendamento.
7. Implementar/validar o passo de publicação automática apenas depois de definir a fonte de dados, validade das ofertas e controles operacionais.

## Testes e barreiras de publicação
- A suíte `tests/test_garimpeiro.py` valida a importação integral do catálogo, unicidade de URLs, bloqueio de publicação com link pendente, consistência marketplace/ID e publicação após verificação.
- O workflow `.github/workflows/garimpeiro-tests.yml` executa os testes em pushes da branch de desenvolvimento e em pull requests para `main`.
- Triggers no próprio D1 impedem associar um link a produto de outro marketplace/ID e impedem inserir ou atualizar uma oferta para `published` sem link afiliado `verified`.
- Última execução confirmada no GitHub Actions: validação de sintaxe Python, sintaxe das Pages Functions, testes Node e testes Python/SQLite concluídos com sucesso. A migration ainda precisa ser aplicada no D1 de preview para validar a integração real.

## Endpoints iniciais
- `GET /api/offers`: retorna apenas ofertas com status `published`, produto ativo, link afiliado `verified` e `expires_at` explícito ainda vigente. Ofertas sem prazo de expiração não são exibidas. Resposta limitada a 100 itens e cache público curto.
- `GET /api/admin/affiliate-links`: lista links pendentes com paginação por `after_id` e `limit` (1 a 500); exige `Authorization: Bearer <ADMIN_TOKEN>` e não armazena o segredo no repositório.
- `POST /api/admin/ingest-leads`: persiste até 100 leads descobertos por lote, sem aprovar ou publicar.
- `GET /api/admin/leads`: consulta fila de leads por estado de revisão e score, com paginação estável.
- `POST /api/admin/review-lead`: marca um lead como novo, revisado ou ignorado; não cria produto nem publica.
- `GET /api/admin/price-history`: consulta observações de preço de um produto por janela de até 365 dias.
- `GET /api/admin/source-performance`: agrega volume, score médio, leads prioritários e triagem por domínio.
- `POST /api/admin/expire-offers`: expira ofertas publicadas cujo `expires_at` já venceu; converte o valor com `datetime()` para comparar corretamente timestamps ISO 8601 e UTC; exige `Authorization: Bearer <ADMIN_TOKEN>`. Não publica nem aprova ofertas.
- Todos os endpoints administrativos exigem `ADMIN_TOKEN`, binding `DB` quando consultam o banco e host Cloudflare Pages Preview; as APIs administrativas rejeitam chamadas em produção no próprio servidor.
- A fila é somente leitura nesta etapa. O endpoint `POST /api/admin/ingest-observations` aceita lotes autenticados de até 100 observações, valida marketplace/ID externo/preço/estoque/timestamp e grava produto + histórico no D1. Ele não cria ofertas aprovadas nem publica produtos.
- O front-end consulta `GET /api/offers` depois de carregar o catálogo estático, acrescenta somente ofertas publicadas pela API e evita duplicar produto por chave/título. Se D1/API estiver indisponível ou não houver ofertas publicadas, a vitrine estática permanece funcionando como fallback. A validação ponta a ponta depende do D1 de preview.

## Motor de avaliação de ofertas
O módulo `scripts/offer_engine.py` calcula preço final (incluindo frete e cupom), desconto contra referência, comparação com mediana do histórico, disponibilidade, reputação do vendedor e estado do link afiliado.
- Política inicial conservadora: mínimo de 5 observações históricas, desconto mínimo de 15% contra referência e 10% contra mediana histórica, disponibilidade confirmada, score mínimo 70 e observação de preço com até 24 horas. Sem timestamp ou com dado vencido, não aprova.
- Esses parâmetros são configuráveis por `OfferPolicy`; a idade do preço é informada por `latest_price_observation_age_hours`. Os thresholds são provisórios e devem ser calibrados com dados reais antes da ativação.
- Sem histórico suficiente ou preço de referência, a oferta permanece `candidate`; sem link verificado, fica `pending_affiliate`.
- O motor nunca publica diretamente: sempre retorna `publishable=false`. A publicação continua sujeita à API e às travas do banco.
- Testes unitários cobrem descontos, frete/cupom, estoque, histórico e bloqueio de afiliado.

## Verificador de destino afiliado
O módulo `scripts/affiliate_verifier.py` compara o ID externo esperado com o identificador encontrado na URL final já resolvida:
- Amazon: ASIN em rotas `/dp/` ou `/gp/product/`.
- Mercado Livre: identificador MLB na URL de produto.
- Shopee: ID do item em rotas `/product/<shop_id>/<item_id>` ou `-i.<shop_id>.<item_id>`.
- Domínios desconhecidos, URLs encurtadas ainda não resolvidas, IDs ausentes e formatos ambíguos permanecem pendentes.
- Divergência inequívoca de ID retorna `invalid`; igualdade exata retorna `verified`.
- O módulo não faz requisições HTTP e não segue redirects. Ele só pode receber uma URL final obtida por uma etapa de rede segura. Assim, não marca links como verificados por mera semelhança de host.

### Verificação em lote pelo computador
- `scripts/verify_affiliate_catalog.py` percorre todas as páginas de links pendentes e chama `POST /api/admin/verify-affiliate` individualmente para cada vínculo.
- Configure `GARIMPEIRO_API_URL` com a URL HTTPS do preview e `GARIMPEIRO_ADMIN_TOKEN` com o secret `ADMIN_TOKEN`; o script não grava nem imprime o token.
- O script apenas verifica destinos. Links sem ID externo ou com redirecionamento não reconhecido continuam `pending`; divergências inequívocas ficam `invalid`. Nenhuma oferta é publicada.

### Verificação online controlada
- `POST /api/admin/verify-affiliate` recebe `{ "link_id": <id> }` e exige `Authorization: Bearer <ADMIN_TOKEN>`.
- O endpoint tenta resolver redirects manualmente, com limite de seis requisições e timeout por chamada.
- Cada salto HTTPS precisa permanecer em hosts previamente permitidos do marketplace correspondente; não segue redirects para hosts arbitrários.
- Só atualiza para `verified` quando o ID extraído da URL final coincide exatamente com o ID externo armazenado.
- Destino divergente vira `invalid`; erro de rede, bloqueio, host intermediário não permitido, URL sem padrão reconhecido ou ID externo ausente permanecem `pending`.
- Essa verificação é propositalmente conservadora: alguns links legítimos podem exigir revisão manual se o marketplace usar uma cadeia de redirects fora da allowlist.


## Ingestão autenticada de observações
- `POST /api/admin/ingest-observations` exige `Authorization: Bearer <ADMIN_TOKEN>` e binding D1 `DB`.
- Corpo: `{ "observations": [...] }`, com 1 a 100 itens por chamada.
- Campos obrigatórios por item: `marketplace`, `external_id`, `title`, `price`, `source`; opcionais: `reference_price`, `shipping_price`, `coupon_discount`, `product_rating` (0 a 5), `availability`, `observed_at`, `image_url`, `category`, `category_label`.
- ID externo é validado por padrão de marketplace. Preços precisam ser números finitos e não negativos; cupom não pode superar preço + frete; imagem precisa usar HTTPS.
- A operação grava/atualiza o produto e insere a observação de preço. Duplicatas com mesma chave (produto, timestamp, origem) são ignoradas.
- O endpoint deliberadamente não avalia nem publica ofertas. A aprovação ainda depende de histórico, frescor, estoque, preço de referência e link afiliado verificado.
- O endpoint não coleta dados de marketplace por conta própria. Adaptadores só devem ser ativados quando houver fonte/API autorizada e termos de uso documentados.


### Ingestão em lote pelo computador
- `scripts/ingest_observations.py --input observacoes.json` envia um JSON local com observações normalizadas para `POST /api/admin/ingest-observations`, em lotes de até 100 registros.
- Usa `GARIMPEIRO_API_URL` e `GARIMPEIRO_ADMIN_TOKEN`, valida que o destino pertence ao domínio Compra de Boa/Cloudflare Pages e não imprime o token.
- A API valida os dados e grava produto/histórico; o processo não aprova nem publica ofertas.

## Expiração de ofertas
- A rotina autenticada `POST /api/admin/expire-offers` atualiza para `expired` ofertas com status `published` e `expires_at <= datetime('now')`.
- O endpoint é idempotente: uma oferta expirada deixa de corresponder ao filtro na chamada seguinte.
- A API pública também exige `expires_at` não nulo e futuro, convertendo ISO 8601 com `datetime()` antes da comparação; portanto, uma oferta sem prazo explícito não é exibida mesmo antes da rotina de limpeza.
- O workflow `.github/workflows/garimpeiro-expire-preview.yml` agenda a expiração a cada hora, mas atua exclusivamente em URLs `*.compra-deboa.pages.dev`. Só executa quando os secrets `GARIMPEIRO_API_URL` e `GARIMPEIRO_ADMIN_TOKEN` estiverem configurados no GitHub Actions; sem eles, apenas registra aviso e não faz chamadas. Como o PR permanece draft, o agendamento horário só passa a rodar quando o workflow estiver no branch padrão; antes disso, pode ser acionado manualmente por `workflow_dispatch` selecionando a branch de desenvolvimento.


## Guardas adicionais de expiração e integridade temporal
- O próprio D1 agora rejeita INSERT/UPDATE para `published` quando `expires_at` é nulo ou não pode ser interpretado como data.
- Uma oferta publicada também não pode perder sua expiração por UPDATE; primeiro deve sair do estado `published`.
- A ingestão normaliza `observed_at` para ISO 8601 UTC antes de gravar, rejeita timestamps inválidos e datas mais de cinco minutos no futuro.
- URLs de imagem recebidas pela ingestão têm limite de tamanho e continuam restritas a HTTPS.
- Os testes de banco cobrem publicação sem expiração e tentativa de remover a expiração de uma oferta publicada.


## Estrutura dos coletores
- `scripts/marketplace_collectors.py` define o contrato comum `MarketplaceCollector`, o resultado padronizado `CollectionResult` e o `CollectorRegistry`.
- Amazon, Mercado Livre e Shopee aparecem no registry, mas o registry padrão é vazio e retorna `disabled` para todos.
- Não existe requisição HTTP, scraping ou coleta implícita. Um adaptador real só poderá ser registrado explicitamente após a fonte autorizada, autenticação e limites de uso serem definidos.
- O coletor apenas retorna observações; persistência continua separada no endpoint autenticado de ingestão. Coletar não aprova nem publica ofertas.
- Testes cobrem o estado desabilitado padrão, registro explícito, prevenção de duplicidade e rejeição de marketplaces não suportados.


## Avaliação de ofertas a partir do D1
- `POST /api/admin/evaluate-offers` exige `Authorization: Bearer <ADMIN_TOKEN>` e o binding D1 `DB`.
- O endpoint busca a observação mais recente de cada produto, calcula histórico com até 30 observações anteriores (excluindo o preço atual) e avalia desconto contra preço de referência e mediana histórica, idade do preço, estoque, avaliação do produto e verificação do link afiliado.
- Processa até 100 produtos por chamada, em ordem de `product_key`. Para continuar, envie `after_product_key` com o valor de `next_cursor` retornado.
- Cria/atualiza ofertas com identificador determinístico `auto:<product_key>`, evitando duplicação a cada execução.
- Atualiza somente ofertas existentes em `candidate`, `pending_affiliate` ou `approved`; não reabre ofertas expiradas/rejeitadas nem sobrescreve publicadas.
- O resultado possível é `candidate`, `pending_affiliate` ou `approved`. A aprovação não publica: `publishable=false` e `published=0`.
- O avaliador JavaScript é independente e coberto por testes Node no CI, incluindo preço vencido/futuro, histórico insuficiente, cupom, estoque e link afiliado.
- O endpoint não foi executado contra D1 remoto; requer a migration aplicada e secret `ADMIN_TOKEN`.


### Avaliação completa em lotes pelo computador
- `scripts/evaluate_offers.py` percorre todos os produtos observados, seguindo automaticamente o cursor de `POST /api/admin/evaluate-offers` em lotes de até 100.
- Usa `GARIMPEIRO_API_URL` e `GARIMPEIRO_ADMIN_TOKEN`; valida o domínio antes de enviar o segredo.
- Resume aprovadas, candidatas e pendentes de afiliado. O script não publica ofertas.

## Revalidação de links afiliados
- O endpoint autenticado `POST /api/admin/verify-affiliate` também aceita links já `verified`, permitindo revalidar o destino individualmente.
- Se o destino ainda corresponder ao ID exato do produto, o vínculo permanece verificado e o horário de verificação é renovado.
- Se o destino passar a apontar para outro produto, o vínculo é marcado como `invalid`; a API pública deixa de exibir a oferta.
- Falhas transitórias de rede ou destinos não reconhecidos não promovem links pendentes e não revogam automaticamente um link previamente verificado.
- Links `invalid` e `revoked` continuam inelegíveis para revalidação automática; exigem correção explícita do vínculo.
- Testes Node cobrem os padrões de ID e a rejeição de hosts/protocolos não permitidos.


## Validação de observações na entrada
- O endpoint de ingestão rejeita preço atual igual a zero ou negativo e preço de referência igual a zero; preço de referência ausente continua permitido, mas não pode sustentar desconto percentual.
- Os testes automatizados cobrem normalização UTC, cálculo de preço final, datas futuras, IDs, estoque, cupom e URLs de imagem.

## Fila administrativa de ofertas
- `GET /api/admin/offers` exige `Authorization: Bearer <ADMIN_TOKEN>` e binding D1 `DB`.
- Permite filtrar por `status` (`candidate`, `pending_affiliate`, `approved`, `published`, `expired`, `rejected` ou `all`), paginar com `after_offer_id` e ajustar `limit` entre 1 e 100.
- Retorna dados do produto, preço, score, motivos/validação, expiração e estado/link afiliado para inspeção operacional.
- Endpoint é estritamente somente leitura: não aprova, não rejeita, não altera links e não publica ofertas.
- A ordenação por `offer_id` mantém o cursor estável entre páginas; a resposta informa `next_cursor` e `has_more`.



## Avaliação de produto
- A nota do produto é armazenada em `products.rating`, separada de qualquer reputação de vendedor. A ingestão aceita `product_rating` somente como número entre 0 e 5; o importador do catálogo também valida e preserva o campo `rating`.
- A ausência de nota não impede, isoladamente, a avaliação, mas reduz o score e fica registrada nos motivos da validação. Nota de produto nunca é interpretada como nota do vendedor.


## Runbook de ativação do Preview

Consulte [garimpeiro-runbook.md](garimpeiro-runbook.md) para o passo a passo de criação do D1 Preview, aplicação das migrations, configuração dos secrets e execução do smoke test read-only.


## Fluxo operacional de publicação e distribuição (implementação 0006)

O ciclo comercial do GARIMPEIRO é: descoberta → revisão do lead → localização do anúncio → cadastro de produto, página e imagem → geração manual do link afiliado pelo operador dentro do painel → verificação do destino → aprovação manual da oferta → publicação no Compra de Boa → fila Telegram.

### Critério comercial
- O critério inicial é economia nominal de pelo menos R$ 20 entre preço de referência e preço atual.
- Não exige histórico mínimo, comparação com menor preço do mercado, consulta ao checkout ou validação de condições de pagamento no checkout.
- A página do produto é a referência operacional; o operador aprova manualmente no painel.
- A oferta publicada recebe expiração padrão de 48 horas.

### Publicação no site
- `POST /api/admin/review-offer` aprova/rejeita manualmente uma oferta.
- Aprovação exige página do produto, link afiliado verificado e economia nominal mínima de R$ 20.
- `POST /api/admin/publish-offer` publica somente ofertas aprovadas e cria os eventos de publicação e entrega Telegram.
- `GET /api/offers` entrega as ofertas publicadas e vigentes; o `script.js` já as injeta na vitrine dinâmica.
- A migration `0006_publication_telegram.sql` adiciona `products.product_url`, a fila `telegram_deliveries` e unicidade do evento de publicação no site.

### Telegram
- `GET/POST /api/admin/telegram-queue` consulta pendências e confirma mensagens enviadas.
- `scripts/telegram_dispatch.py` envia mensagem/foto com preço, economia, marketplace, link afiliado e link do Compra de Boa.
- `.github/workflows/garimpeiro-telegram.yml` agenda a distribuição a cada 15 minutos.
- Secrets necessários: `GARIMPEIRO_API_URL`, `GARIMPEIRO_ADMIN_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
- O agendamento só executa a partir do branch padrão do GitHub; em branch/PR, usar `workflow_dispatch`.

### Limites de implantação
O painel e as rotas administrativas continuam protegidos para Cloudflare Pages Preview. O código de publicação e distribuição está preparado, mas a ativação real exige aplicar as migrations no D1 correto, configurar secrets/bindings e promover o PR/deployment de forma controlada. Nenhum envio real ao Telegram ou publicação em produção é afirmado sem essas configurações.
