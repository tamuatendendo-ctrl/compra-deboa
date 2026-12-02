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
2. Adaptadores independentes por marketplace, priorizando APIs oficiais e credenciais de afiliado autorizadas.
3. Validador determinístico: preço final, frete, cupom, disponibilidade, reputação do vendedor e histórico observado.
4. Cloudflare Pages Functions como API do site, com binding D1.
5. Cloudflare D1 como fonte persistente para produtos, observações de preço, ofertas, eventos de publicação e execuções de coleta.
6. Publicação automática apenas após validação e score mínimo configurado; o estado inicial é sempre candidato, nunca publicado automaticamente sem regras explícitas.

## Modelo de dados
A migração `migrations/0001_garimpeiro.sql` cria:
- `products`: identidade estável por marketplace + ID externo e URL afiliada.
- `price_observations`: histórico próprio de preço, frete, cupom, preço final e disponibilidade.
- `offers`: ciclo de vida da oportunidade e resultado da validação.
- `publication_events`: trilha de auditoria das publicações e retiradas.
- `source_runs`: observabilidade das coletas.

Não se presume histórico anterior à implantação. A comparação de 30/90 dias só poderá ser considerada confiável depois de acumular observações suficientes ou integrar fonte histórica legítima.

## Segurança e operação
- Nenhuma chave, token ou segredo deve ser versionado no Git.
- Credenciais de marketplace ficam em GitHub Actions Secrets; segredo de ingestão/API fica em Cloudflare Secrets.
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

## Próximas entregas de implementação
1. Criar endpoints Pages Functions para ingestão autenticada e leitura pública de ofertas.
2. Adaptar a vitrine para consumir a API sem duplicar produtos já presentes no HTML/JSON.
3. Criar o coletor e adaptadores dos marketplaces com credenciais e limites documentados.
4. Implementar score, validação, expiração e publicação em modo de teste.
5. Ativar agendamento e publicação automática após validação operacional.
