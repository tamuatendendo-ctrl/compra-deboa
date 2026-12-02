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
```

Se o banco tiver outro nome, substitua `compra-deboa-preview`. A ordem é obrigatória: as migrations 0003, 0004 e 0005 adicionam, respectivamente, a confirmação declaratória de titularidade do link, as sessões administrativas e a fila de correspondência por marketplace. Não pule nenhuma migration.

## 3. Configurar autenticação do Pages Preview

No projeto Pages, em **Settings → Environment variables**, selecione o ambiente **Preview** e crie:

- `ADMIN_TOKEN`: segredo aleatório forte, exclusivo do Preview.

Não reutilize token de produção e não o coloque no repositório.

## 4. Configurar GitHub Actions Secrets

No GitHub, abra **Settings → Secrets and variables → Actions** e crie:

| Secret | Valor |
|---|---|
| `GARIMPEIRO_API_URL` | URL base HTTPS do deployment Preview, sem caminho, query ou barra final |
| `GARIMPEIRO_ADMIN_TOKEN` | O mesmo valor de `ADMIN_TOKEN` do Pages Preview |
| `GARIMPEIRO_ALLOWED_DOMAINS` | Domínios autorizados para coleta automatizada, separados por vírgula |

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
2. Confirme que o smoke test retorna quatro verificações aprovadas.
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
