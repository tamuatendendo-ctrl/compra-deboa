# Runbook de ativação — GARIMPEIRO Preview

Este procedimento ativa a estrutura de testes sem tocar no site de produção. O PR #5 continua draft; não faça merge como parte desta configuração.

## 1. Criar o banco D1 de Preview

1. No Cloudflare Dashboard, abra **Workers & Pages → D1 SQL Database**.
2. Crie um banco separado, por exemplo `compra-deboa-preview`.
3. No projeto Pages `compra-deboa`, abra **Settings → Functions → D1 database bindings**.
4. Adicione o binding `DB` para o ambiente **Preview** e selecione o banco recém-criado.
5. Não associe esse banco ao ambiente Production.

## 2. Aplicar as migrations no banco Preview

Com Wrangler autenticado na conta Cloudflare, execute na raiz do repositório:

```bash
npx wrangler d1 execute compra-deboa-preview --remote --file=migrations/0001_garimpeiro.sql
npx wrangler d1 execute compra-deboa-preview --remote --file=migrations/0002_discovery_leads.sql
npx wrangler d1 execute compra-deboa-preview --remote --file=migrations/0003_affiliate_owner_confirmation.sql
npx wrangler d1 execute compra-deboa-preview --remote --file=migrations/0004_admin_sessions.sql
npx wrangler d1 execute compra-deboa-preview --remote --file=migrations/0005_marketplace_match_tasks.sql
npx wrangler d1 execute compra-deboa-preview --remote --file=migrations/0006_publication_telegram.sql
```

Se as migrations 0001–0005 já foram aplicadas no Preview, a nova migration 0006 pode ser aplicada pelo workflow manual **Garimpeiro - aplicar migration 0006 no Preview**. Para isso, configure os GitHub Actions Secrets `CLOUDFLARE_API_TOKEN` e `CLOUDFLARE_ACCOUNT_ID`, abra Actions, selecione o workflow e clique em Run workflow. A migration 0006 é de execução única; não a execute novamente depois de aplicada.
 
Se o banco tiver outro nome, substitua `compra-deboa-preview`. A ordem é obrigatória: as migrations 0003, 0004 e 0005 adicionam, respectivamente, a confirmação declaratória de titularidade do link, as sessões administrativas e a fila de correspondência por marketplace. Não pule nenhuma migration.

## 3. Configurar autenticação do Pages Preview

No projeto Pages, em **Settings → Environment variables**, selecione o ambiente **Preview** e crie:

- `ADMIN_TOKEN`: segredo aleatório forte, exclusivo do Preview.

Não reutilize token de produção e não o coloque no repositório.

## 4. Configurar GitHub Actions Secrets

No GitHub, abra **Settings → Secrets and variables → Actions** e crie:

| Secret | Valor |
|---|---|
| `GARIMPEIRO_API_URL` | URL base HTTPS do deployment Preview, sem caminho, query ou barra final (usada pelos workflows de Preview) |
| `GARIMPEIRO_ADMIN_TOKEN` | O mesmo valor de `ADMIN_TOKEN` do Pages Preview |
| `GARIMPEIRO_ADMIN_TOKEN_PRODUCTION` | O mesmo valor de `ADMIN_TOKEN` do Pages Production; usado exclusivamente pelo dispatcher Telegram de Produção |
| `CLOUDFLARE_API_TOKEN` | Token Cloudflare com permissão de editar D1 (necessário apenas para o workflow de migration) |
| `CLOUDFLARE_ACCOUNT_ID` | ID da conta Cloudflare (necessário apenas para o workflow de migration) |
| `GARIMPEIRO_ALLOWED_DOMAINS` | Domínios autorizados para coleta automatizada, separados por vírgula |
| `TELEGRAM_BOT_TOKEN` | Token do bot criado no BotFather (somente GitHub Actions) |
| `TELEGRAM_CHAT_ID` | ID do canal/grupo privado que receberá as ofertas |

Opcionalmente, configure:

- `GARIMPEIRO_EXTRA_FEEDS`: URLs RSS/Atom adicionais, uma por linha.
- `GARIMPEIRO_SEARCH_QUERIES`: consultas adicionais/substitutas, uma por linha.

Não inclua Promobit na allowlist. Não inclua domínios que proíbam automação ou que não permitam a coleta em seus robots.txt. O coletor não contorna bloqueios HTTP 403, CAPTCHA ou mecanismos anti-bot.

## 5. Validar a conexão sem alterar dados

No PowerShell:

```powershell
$env:GARIMPEIRO_ADMIN_TOKEN = "<token-preview>"
python scripts/smoke_test_preview.py --url "https://feature-garimpeiro-foundatio.compra-deboa.pages.dev"
```

O smoke test faz somente cinco chamadas GET autenticadas:
- fila de ofertas;
- links afiliados pendentes;
- leads descobertos;
- desempenho das fontes;
- fila de correspondências por marketplace.

Use a URL estável da branch Preview para validar o código mais recente; URLs imutáveis de deployments anteriores podem não conter rotas recém-adicionadas.

Ele não cria, atualiza, verifica nem publica registros.

## 6. Executar a descoberta e confirmar ingestão

1. Abra o PR #5 e aguarde o deployment Preview do Cloudflare Pages.
2. Confirme que o smoke test retorna cinco verificações aprovadas.
3. No GitHub Actions, abra **Garimpeiro discovery (preview only)** e execute manualmente ou faça push de uma alteração no branch.
4. Confira o artifact `garimpeiro-discovery-report` e os arquivos `summary.json`, `leads.json`, `observations.json` e `product_match_candidates.json`.
5. Se os secrets estiverem configurados, o workflow enviará leads e observações estruturadas somente para o Preview.
6. Abra `/admin/garimpeiro.html` no deployment Preview para revisar leads e links afiliados.

## 7. O que ainda exige revisão humana

- Confirmar que os domínios configurados permitem coleta automatizada e que os dados extraídos estão corretos.
- Verificar os links afiliados e garantir correspondência do ID externo.
- Revisar as oportunidades antes de qualquer decisão de publicação.
- Confirmar a política comercial e os critérios de desconto antes de habilitar qualquer publicação.

**Segurança:** não aplicar migrations no banco de produção, não configurar o binding Preview para apontar ao banco Production e não fazer merge do PR até a validação ponta a ponta estar concluída.


## 8. Aprovar e publicar uma oferta no site

1. No painel, abra o lead e localize o anúncio correspondente.
2. Informe a URL pública da página do produto, imagem (opcional), preço atual, preço de referência e frete.
3. Use os atalhos de portal de afiliados exibidos no próprio painel para gerar o link na sua conta; cole o link e confirme a titularidade.
4. Registre o produto. O link aparece na fila de links afiliados.
5. Clique em **Verificar**. O destino precisa apontar para o ID exato do produto cadastrado.
6. A fila de ofertas passa a permitir **Aprovar oferta** quando a economia nominal for de pelo menos R$ 20, existir página de produto e o link estiver verificado.
7. Clique em **Publicar no site**. A oferta é publicada por 48 horas por padrão e passa a aparecer na vitrine dinâmica em `/api/offers` e no site `https://compradeboa.com/`.
8. A publicação cria automaticamente uma entrega pendente para o Telegram.

O sistema não consulta checkout nem exige menor preço do mercado. A avaliação comercial usa o preço da página do produto e a economia nominal contra o preço de referência. A aprovação e a publicação são ações manuais no painel.

## 9. Distribuição Telegram

- O workflow `.github/workflows/garimpeiro-telegram.yml` consulta a fila a cada 5 minutos quando estiver no branch padrão e também pode ser executado manualmente.
- O script `scripts/telegram_dispatch.py` envia a imagem e os dados da oferta para o canal/grupo configurado e confirma a entrega na API.
- É necessário criar o bot no BotFather, adicioná-lo como administrador do canal/grupo e configurar `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` nos GitHub Actions Secrets.
- Enquanto o PR estiver em branch de desenvolvimento, execute o workflow por `workflow_dispatch`; o agendamento do GitHub Actions só passa a rodar quando o workflow estiver no branch padrão.
- O dispatcher está direcionado explicitamente à API `https://compradeboa.com` e usa `GARIMPEIRO_ADMIN_TOKEN_PRODUCTION` (mapeado internamente para `GARIMPEIRO_ADMIN_TOKEN`). Não execute esse workflow antes de o código estar implantado em Produção e a API de Produção estar validada.


## 10. Ativação controlada em produção

As rotas administrativas foram preparadas para aceitar o domínio `compradeboa.com` somente quando a variável `GARIMPEIRO_PRODUCTION_ENABLED=true` estiver configurada no ambiente Production do Cloudflare Pages. O padrão continua bloqueado.

Antes de ativar:
1. Revisar e validar o Preview antes de autorizar o merge do PR.
2. Associar o binding `DB` do ambiente Production ao D1 exclusivo `compra-deboa-production`.
3. Aplicar as migrations `0001` a `0006` no D1 de Produção, na ordem documentada. **Estado atual: concluído e verificado pelo workflow de migrations.**
4. Configurar no ambiente Production `ADMIN_TOKEN` (segredo forte e exclusivo) e `GARIMPEIRO_PRODUCTION_ENABLED=true`. **Estado atual: configurado.**
5. Nos GitHub Actions Secrets, manter `GARIMPEIRO_ADMIN_TOKEN` para Preview e `GARIMPEIRO_ADMIN_TOKEN_PRODUCTION` com o mesmo valor do `ADMIN_TOKEN` de Produção. Manter também `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID`. **Estado atual: secrets presentes, conforme conferência do painel.**
6. Após o merge e novo deploy, validar `https://compradeboa.com/admin/garimpeiro.html` com o token de Produção e executar smoke test autenticado read-only.
7. Só depois da validação, publicar uma oferta de teste controlada e executar manualmente o workflow Telegram; confirmar a mensagem no canal/grupo. O agendamento é de 5 minutos e só roda automaticamente no branch padrão.

A variável `GARIMPEIRO_PRODUCTION_ENABLED` já está configurada no ambiente Production, mas só terá efeito sobre as rotas quando a versão deste branch for implantada. Até o deploy, não há ativação operacional do painel Garimpeiro em Produção. O site público continua independente e só lista ofertas publicadas no D1 de produção.

## 11. Transferência controlada da oferta Nike existente

O preflight read-only do Preview identificou a oferta **Tênis Nike Precision 8 Low Masculino** (`auto:mercado-livre:MLB73480457`) já publicada, com link afiliado verificado, titularidade confirmada, economia de R$ 178,95 e entrega Telegram pendente.

Após o merge e o deploy da versão que contém o workflow:
1. Abra **Actions → Garimpeiro - transferir oferta Nike aprovada para Production**.
2. Execute **Run workflow** e informe exatamente `TRANSFERIR_NIKE_APROVADA` no campo de confirmação.
3. O workflow verifica novamente a oferta no Preview, confere os IDs dos dois bancos D1 e transfere produto, link afiliado, observações, eventos de publicação e estado da fila Telegram.
4. A oferta preserva o status `published`; a entrega Telegram continua `pending` para ser distribuída pelo dispatcher de Produção.
5. Confirme no log `TRANSFERENCIA_CONCLUIDA` e valide a oferta na API pública de Produção.

A transferência não dispara uma nova mensagem nem republica a oferta. A entrega Telegram será enviada pelo workflow de distribuição, após o deploy e a validação da API de Produção.
