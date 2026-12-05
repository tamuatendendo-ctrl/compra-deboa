# GARIMPEIRO — fluxo sem APIs de marketplace

## Premissa operacional

O GARIMPEIRO não possui acesso às APIs de afiliados nem às APIs de catálogo da Amazon, Shopee ou Mercado Livre. Portanto, não deve chamar, simular ou depender desses serviços.

## Fluxo

1. Registrar oportunidades encontradas em fontes auxiliares (Gatry e hardMOB) pela captura manual no painel: título, URL e preço anunciado opcional.
2. O registro cria um lead com origem identificada e status de captura manual. Não acessa a página da comunidade, não confirma preço e não publica produto.
3. Gerar uma tarefa de pesquisa para cada oportunidade, com links de busca pré-preenchidos nos três marketplaces.
4. Uma pessoa abre as buscas, identifica o anúncio exato e registra URL, ID do produto, preço atual, vendedor e disponibilidade.
5. A pessoa gera o link de afiliado dentro do painel oficial do marketplace, usando a própria conta, e o insere no GARIMPEIRO.
6. O verificador confere se o link redireciona para o mesmo ID de produto. Essa conferência confirma o destino, mas não prova por si só a atribuição de comissão à conta; a origem/identificador de afiliado também precisa ser conferido.
7. Somente depois da validação do produto e do link a oportunidade pode avançar para aprovação.

## Regras

- Amazon, Shopee e Mercado Livre são os únicos marketplaces elegíveis para monetização.
- Gatry e hardMOB são fontes auxiliares de descoberta, nunca destino de publicação. O fluxo atual aceita captura manual; não presume autorização para scraping automatizado.
- Não usar APIs inexistentes ou não autorizadas, scraping de páginas protegidas, CAPTCHA bypass ou contorno de bloqueios.
- Uma busca de marketplace não é evidência de correspondência. O anúncio e a variante precisam ser conferidos.
- Sem link de afiliado próprio, válido e associado ao produto exato: status permanece pendente e publicação bloqueada.
- Não afirmar que o link gera comissão apenas porque abre o produto correto; a atribuição deve ser conferida no painel de afiliados.

## Artefato

Cada execução gera `marketplace_search_tasks.json`, com uma tarefa por lead e URLs de busca em Amazon, Shopee e Mercado Livre.

O artefato não cria links de afiliado nem aprova produtos. Ele reduz o trabalho de localizar os anúncios e explicita os campos que ainda precisam de validação humana.


## Captura manual no painel

A seção **Captura manual de oportunidade** aceita a origem (Gatry, hardMOB ou outra), o título, a URL HTTPS e o preço anunciado opcional. O lead é enviado à fila de revisão com score inicial neutro de 50 e sinais `captura_manual` e `revisao_humana`.

Esse score não significa que a oferta foi verificada. O preço informado é apenas um dado declarado pelo operador; a conferência do anúncio, da variante, do preço atual e da disponibilidade ocorre na etapa de pesquisa do marketplace.
## Fila persistente de correspondência por marketplace

A migration `0005_marketplace_match_tasks.sql` cria uma tarefa independente por combinação de lead e marketplace (Amazon, Shopee e Mercado Livre). A criação é idempotente: repetir a ação não duplica tarefas.

Estados:
- `pending`: pesquisa ainda não iniciada.
- `searching`: operador iniciou a pesquisa.
- `no_match`: não encontrou anúncio compatível.
- `candidate_registered`: anúncio e dados comerciais foram cadastrados; link afiliado aguarda verificação.
- `verified`: o verificador confirmou que o destino do link corresponde ao ID do produto.
- `rejected`: operador descartou a correspondência.

A API `/api/admin/marketplace-tasks` permite criar e consultar tarefas e atualizar somente estados operacionais do operador (`searching`, `no_match`, `rejected`). Os estados `candidate_registered` e `verified` são controlados pelo fluxo de cadastro e verificação, não pelo navegador.

A verificação de destino não confirma atribuição de comissão. A confirmação de titularidade continua sendo uma declaração do operador e deve ser conferida no painel oficial do programa de afiliados.

Antes de usar a fila no Preview, aplicar `0005_marketplace_match_tasks.sql` ao banco D1 `compra-deboa-preview`. Não aplicar em produção nem em bancos de outros projetos.
