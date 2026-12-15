(() => {
  "use strict";
  const productionHost = location.hostname === "compradeboa.com";
  const environmentName = productionHost ? "produção" : "Preview";
  const previewHost = location.protocol === "https:" && (
    (location.hostname.endsWith(".compra-deboa.pages.dev") && location.hostname !== "compra-deboa.pages.dev") ||
    location.hostname === "compradeboa.com"
  );
  const $ = (id) => document.getElementById(id);
  let token = "";
  let leadCursor = null;
  let leadCursorStack = [];
  let leadPage = 1;
  let loadedLeads = [];
  let offersCursor = null, offersCursorStack = [], offersPage = 1;
  let linksCursor = null, linksCursorStack = [], linksPage = 1;
  const selectedLeadStorageKey = "garimpeiro_selected_marketplace_lead";
  function readSelectedLead() {
    for (const store of [localStorage, sessionStorage]) {
      try {
        const raw = store.getItem(selectedLeadStorageKey);
        if (raw) {
          const value = JSON.parse(raw);
          if (value && typeof value.lead_id === "string" && value.lead_id.trim() && typeof value.title === "string" && value.title.trim()) return value;
        }
      } catch {}
    }
    return null;
  }
  function rememberSelectedLead(lead) {
    const value = {lead_id:String(lead.lead_id || ""),title:String(lead.title || ""),product:lead.product || null};
    if (!value.lead_id || !value.title) return;
    const raw = JSON.stringify(value);
    for (const store of [localStorage, sessionStorage]) {
      try { store.setItem(selectedLeadStorageKey, raw); } catch {}
    }
    try {
      const url = new URL(location.href);
      url.hash = "marketplace-lead=" + encodeURIComponent(value.lead_id);
      history.replaceState(null, "", url);
    } catch {}
  }
  function clearSelectedLead() {
    for (const store of [localStorage, sessionStorage]) {
      try { store.removeItem(selectedLeadStorageKey); } catch {}
    }
    try { history.replaceState(null, "", location.pathname + location.search); } catch {}
  }
  async function restoreSelectedLead() {
    let leadId = "";
    try {
      const match = location.hash.match(/^#marketplace-lead=([a-f0-9]{64})$/i);
      if (match) leadId = match[1].toLowerCase();
    } catch {}
    const saved = readSelectedLead();
    if (!leadId && saved) leadId = saved.lead_id;
    if (leadId && /^[a-f0-9]{64}$/.test(leadId)) {
      const data = await api("/api/admin/marketplace-tasks?lead_id=" + encodeURIComponent(leadId));
      const first = (data.tasks || [])[0];
      const title = first && first.lead_title || (saved && saved.lead_id === leadId ? saved.title : "");
      if (title) {
        await showMarketplaceTask({lead_id:leadId,title,product:saved && saved.lead_id === leadId ? saved.product : null});
        return;
      }
    }
    if (saved && saved.lead_id && saved.title) await showMarketplaceTask(saved);
  }
  function marketplaceSearchQueries(title) {
    const original = String(title || "").replace(/\s+/g, " ").trim()
      .replace(/\s*[-|–—]\s*(marketplace|oferta|promoção|promocao|gatry|hardmob).*$/i, "")
      .replace(/\s+(?:por|a partir de|de)\s*R\$\s*[\d.,]+.*$/i, "")
      .replace(/\s+(?:no pix|à vista|a vista|com cupom|cupom|promoção|promocao|oferta|imperdível|imperdivel|frete grátis|frete gratis).*$/i, "")
      .trim();
    const categoryPrefixes = [
      /^s[ée]rum facial\s+/i, /^creme facial\s+/i, /^hidratante facial\s+/i,
      /^perfume (?:feminino|masculino|unissex)\s+/i, /^papel (?:a4|reciclado)\s+/i,
      /^mochila\s+/i, /^fone de ouvido\s+/i, /^smartphone\s+/i,
      /^celular\s+/i, /^cafeteira\s+/i, /^air fryer\s+/i,
    ];
    let concise = original;
    for (const prefix of categoryPrefixes) {
      const candidate = concise.replace(prefix, "").trim();
      if (candidate && candidate.split(/\s+/).length >= 2) { concise = candidate; break; }
    }
    return [...new Set([original, concise])].filter(Boolean).slice(0, 2);
  }
  const env = $("environment");
  const message = $("message");
  const protectedButtons = ["refresh", "evaluate", "expire", "leads-batch-prepare", "diagnose-product"];
  const money = (value) => value == null ? "—" : Number(value).toLocaleString("pt-BR", {style:"currency",currency:"BRL"});
  const setMessage = (text, type = "") => { message.textContent = text; message.className = "notice" + (type ? " " + type : ""); };
  const telegramFeedback = (result) => {
    if (result.telegram_triggered === true) return " GitHub Actions acionado; a entrega será processada agora.";
    const reason = String(result.telegram_trigger_reason || "motivo_nao_informado");
    return " Oferta na fila do Telegram, mas o disparo imediato falhou (" + reason + ").";
  };
  const setConnected = (value) => {
    protectedButtons.forEach(id => $(id).disabled = !value || (id === "leads-batch-prepare" && loadedLeads.length === 0));
    $("disconnect").disabled = !value;
    $("connect").disabled = value;
  };
  const api = async (path, options = {}) => {
    const response = await fetch(path, {
      ...options,
      headers: {"Content-Type":"application/json", ...(options.headers || {})},
      credentials:"same-origin",
      cache:"no-store",
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error([data.error || ("HTTP " + response.status), data.stage ? "etapa=" + data.stage : "", data.detail || ""].filter(Boolean).join(" · "));
    return data;
  };
  async function diagnoseProduct() {
    const button = $("diagnose-product");
    const output = $("diagnostic-result");
    const productKey = $("diagnostic-product-key").value.trim();
    if (!/^(amazon|mercado-livre|shopee):[A-Z0-9_-]{4,100}$/i.test(productKey)) {
      output.textContent = "Chave inválida. Use marketplace:ID, por exemplo mercado-livre:MLB73480457.";
      output.className = "notice error small";
      return;
    }
    button.disabled = true;
    output.textContent = "Consultando o banco D1 de " + environmentName + "…";
    output.className = "notice small";
    try {
      const data = await api("/api/admin/diagnose-marketplace-product?product_key=" + encodeURIComponent(productKey));
      const product = data.product;
      const lines = [
        "CHAVE: " + data.product_key,
        "PRODUTO: " + (data.found ? "ENCONTRADO" : "NÃO ENCONTRADO"),
        product ? "Título: " + (product.title || "—") : "",
        product ? "ID externo: " + (product.external_id || "—") : "",
        "",
        "LINKS DE AFILIADO: " + data.affiliate_links.length,
        ...data.affiliate_links.map((link,index) =>
          (index+1) + ". Status: " + link.verification_status +
          " | ID: " + link.id +
          " | Titular confirmado: " + (link.affiliate_owner_confirmed ? "sim" : "não") +
          " | Verificado em: " + (link.verified_at || "—") +
          " | URL: " + (link.affiliate_url || "—")
        ),
        "",
        "OFERTAS: " + data.offers.length,
        ...data.offers.map((offer,index) =>
          (index+1) + ". Status: " + offer.status +
          " | Preço: " + money(offer.current_price) +
          " | Referência: " + money(offer.reference_price) +
          " | Atualizada: " + (offer.updated_at || "—") +
          " | Offer ID: " + offer.offer_id
        ),
        "",
        "TAREFAS DE MARKETPLACE: " + data.marketplace_tasks.length,
        ...data.marketplace_tasks.map((task,index) =>
          (index+1) + ". " + task.marketplace + " | " + task.status +
          " | Atualizada: " + (task.updated_at || "—")
        ),
        "",
        "Consulta somente leitura: " + (data.diagnostic_read_only ? "sim" : "não")
      ].filter(line => line !== "");
      output.textContent = lines.join("\n");
      output.className = "notice small " + (
        data.affiliate_links.some(link => link.verification_status === "invalid") ? "error" :
        data.affiliate_links.some(link => link.verification_status === "verified") ? "success" : ""
      );
    } catch (error) {
      output.textContent = "Falha no diagnóstico: " + error.message;
      output.className = "notice error small";
    } finally {
      button.disabled = false;
    }
  }
  const cell = (row, value) => {
    const td = document.createElement("td");
    td.textContent = value == null ? "—" : String(value);
    row.appendChild(td);
    return td;
  };
  const median = (values) => {
    const sorted = [...values].sort((a,b) => a-b);
    if (!sorted.length) return null;
    const middle = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
  };
  async function showPriceHistory(productKey, title) {
    const panel = $("history-panel");
    panel.style.display = "block";
    $("history-product").textContent = title + " — " + productKey + " — últimos 90 dias";
    $("history-message").textContent = "Consultando histórico…";
    $("history-body").replaceChildren();
    try {
      const data = await api("/api/admin/price-history?product_key=" + encodeURIComponent(productKey) + "&days=90&limit=1000");
      const observations = data.observations || [];
      const values = observations.map(item => Number(item.final_price)).filter(value => Number.isFinite(value) && value > 0);
      $("history-count").textContent = values.length;
      $("history-median").textContent = money(median(values));
      $("history-min").textContent = money(values.length ? Math.min(...values) : null);
      $("history-max").textContent = money(values.length ? Math.max(...values) : null);
      $("history-message").textContent = observations.length
        ? "Histórico consultado. A mediana usa somente as observações retornadas neste período."
        : "Nenhuma observação encontrada para este produto nos últimos 90 dias.";
      for (const item of observations) {
        const tr = document.createElement("tr");
        let date = item.observed_at || "—";
        try { date = new Date(String(item.observed_at).replace(" ", "T") + (String(item.observed_at).endsWith("Z") ? "" : "Z")).toLocaleString("pt-BR"); } catch {}
        cell(tr,date);
        cell(tr,money(item.price));
        cell(tr,money(item.original_price));
        cell(tr,money(item.shipping_price));
        cell(tr,money(item.final_price));
        cell(tr,item.availability);
        cell(tr,item.source);
        $("history-body").appendChild(tr);
      }
      if (!observations.length) {
        const tr=document.createElement("tr"); cell(tr,"Sem observações."); $("history-body").appendChild(tr);
      }
      panel.scrollIntoView({behavior:"smooth",block:"start"});
    } catch(error) {
      $("history-message").textContent = "Não foi possível consultar o histórico: " + error.message;
      $("history-message").className = "notice error";
    }
  }
  const linkCell = (row, url, label) => {
    const td = document.createElement("td");
    try {
      const parsed = new URL(url);
      if (parsed.protocol === "https:") {
        const a = document.createElement("a");
        a.href = parsed.href; a.textContent = label || "Abrir link";
        a.target = "_blank"; a.rel = "noopener noreferrer"; td.appendChild(a);
      } else td.textContent = "URL não segura";
    } catch { td.textContent = "URL inválida"; }
    row.appendChild(td);
    return td;
  };
  async function showMarketplaceTask(lead) {
    rememberSelectedLead(lead);
    let marketplaceForm = null;
    const host=$("marketplace-tasks");host.replaceChildren();
    const marketplaceHint=lead.product&&lead.product.marketplace_hint;
    const hintLabels={amazon:"Amazon",shopee:"Shopee","mercado-livre":"Mercado Livre"};
    const title=document.createElement("p");
    title.textContent=lead.title+" — correspondência independente por marketplace."+
      (hintLabels[marketplaceHint]?" A fonte indicou "+hintLabels[marketplaceHint]+"; isso é apenas uma pista, não uma correspondência confirmada.":"");
    host.appendChild(title);
    const searchQueries=marketplaceSearchQueries((lead.product&&lead.product.title)||lead.title);
    const searchUrl=(marketplace,query)=>{
      const q=encodeURIComponent(query);
      if(marketplace==="amazon")return "https://www.amazon.com.br/s?k="+q;
      if(marketplace==="shopee")return "https://shopee.com.br/search?keyword="+q;
      return "https://lista.mercadolivre.com.br/"+q;
    };
    const labels={amazon:"Amazon",shopee:"Shopee","mercado-livre":"Mercado Livre"};
    try {
      const created=await api("/api/admin/marketplace-tasks",{method:"POST",body:JSON.stringify({action:"create",lead_id:lead.lead_id})});
      const tasks=created.tasks||[];
      const queue=document.createElement("div");queue.className="stats";queue.style.margin="12px 0";
      for(const task of tasks){
        const card=document.createElement("div");card.className="stat";
        const heading=document.createElement("strong");heading.style.fontSize="16px";
        heading.textContent=(labels[task.marketplace]||task.marketplace)+
          (task.marketplace===marketplaceHint?" · indicado pela fonte":"");
        if(task.marketplace===marketplaceHint){card.style.borderColor="#4b0d91";card.style.background="#f5effb";}
        card.appendChild(heading);
        const status=document.createElement("span");status.textContent="Status: "+task.status;card.appendChild(status);
        const searches=document.createElement("div");searches.style.display="grid";searches.style.gap="4px";searches.style.marginTop="8px";
        searchQueries.forEach((query,index)=>{
          const search=document.createElement("a");search.href=searchUrl(task.marketplace,query);search.target="_blank";search.rel="noopener noreferrer";
          search.textContent=index===0?"Busca por produto sem preço":"Busca alternativa (termos reduzidos)";
          searches.appendChild(search);
        });
        card.appendChild(searches);
        const controls=document.createElement("div");controls.className="actions";controls.style.marginTop="8px";
        const statusButtons=[];
        const locked=["candidate_registered","verified"].includes(task.status);
        for(const [value,label] of [["searching","Em pesquisa"],["no_match","Sem correspondência"]]){
          const button=document.createElement("button");button.className="secondary";button.textContent=label;button.disabled=locked;
          button.setAttribute("aria-pressed",String(task.status===value));
          button.addEventListener("click",async()=>{
            if(locked)return;
            statusButtons.forEach(item=>item.disabled=true);
            try{
              const result=await api("/api/admin/marketplace-tasks",{method:"POST",body:JSON.stringify({action:"update",lead_id:lead.lead_id,task_id:task.id,status:value})});
              if(!result.updated)throw new Error("O servidor não confirmou a atualização.");
              status.textContent="Status: "+result.status;
              statusButtons.forEach((item,index)=>item.setAttribute("aria-pressed",String((index===0?"searching":"no_match")===result.status)));
              setMessage(labels[task.marketplace]+": status atualizado para "+(value==="searching"?"Em pesquisa":"Sem correspondência")+".","success");
            }catch(error){setMessage("Falha ao atualizar fila: "+error.message,"error");}
            finally{statusButtons.forEach(item=>item.disabled=locked);}
          });
          statusButtons.push(button);
          controls.appendChild(button);
        }
        card.appendChild(controls);queue.appendChild(card);
      }
      host.appendChild(queue);
    } catch(error) {
      const err=document.createElement("p");err.className="notice error";err.textContent="Não foi possível carregar a fila de correspondências: "+error.message;host.appendChild(err);
    }
    const affiliatePortals={amazon:"https://associados.amazon.com.br/",shopee:"https://affiliate.shopee.com.br/","mercado-livre":"https://www.mercadolivre.com.br/l/afiliados-portal-do-afiliado"};
    const portalBar=document.createElement("div");portalBar.className="actions";portalBar.style.marginTop="12px";
    const portalLabel=document.createElement("strong");portalLabel.textContent="Gerar link de afiliado:";portalBar.appendChild(portalLabel);
    for(const [marketplace,label] of Object.entries(labels)){
      const portal=document.createElement("a");portal.href=affiliatePortals[marketplace];portal.target="_blank";portal.rel="noopener noreferrer";portal.textContent=label+" · abrir portal";portal.style.padding="8px 10px";portal.style.borderRadius="7px";portal.style.background="#eee8f4";portal.style.color="#35105b";portalBar.appendChild(portal);
    }
    host.appendChild(portalBar);
    const form=document.createElement("form");marketplaceForm=form;form.style.display="grid";form.style.gridTemplateColumns="repeat(auto-fit,minmax(190px,1fr))";form.style.gap="9px";form.style.marginTop="14px";
    const lookupWrap=document.createElement("div");lookupWrap.style.gridColumn="1 / -1";lookupWrap.style.display="grid";lookupWrap.style.gridTemplateColumns="minmax(0,1fr) auto";lookupWrap.style.gap="8px";lookupWrap.style.alignItems="end";
    const lookupLabel=document.createElement("label");lookupLabel.textContent="Cole a URL do anúncio para preencher os dados automaticamente";lookupLabel.style.display="grid";lookupLabel.style.gap="5px";
    const lookupUrl=document.createElement("input");lookupUrl.type="url";lookupUrl.placeholder="https://www.amazon.com.br/...";lookupUrl.autocomplete="url";lookupLabel.appendChild(lookupUrl);lookupWrap.appendChild(lookupLabel);
    const lookupButton=document.createElement("button");lookupButton.type="button";lookupButton.textContent="Buscar dados do produto";lookupWrap.appendChild(lookupButton);form.appendChild(lookupWrap);
    const lookupStatus=document.createElement("p");lookupStatus.className="small muted";lookupStatus.style.gridColumn="1 / -1";lookupStatus.textContent="O Garimpeiro identifica marketplace e ID pela URL e tenta obter nome, imagem e preço na página. Dados indisponíveis permanecem para conferência manual.";form.appendChild(lookupStatus);
    const add=(label,name,placeholder,type="text")=>{const w=document.createElement("label");w.textContent=label;w.style.display="grid";w.style.gap="5px";const x=document.createElement("input");x.name=name;x.placeholder=placeholder;x.type=type;if(type==="number"){x.step="0.01";x.min=name==="shipping_price"?"0":"0.01";}x.required=true;w.appendChild(x);form.appendChild(w);};
    const mw=document.createElement("label");mw.textContent="Marketplace";mw.style.display="grid";const sel=document.createElement("select");sel.name="marketplace";for(const [v,l] of [["amazon","Amazon"],["shopee","Shopee"],["mercado-livre","Mercado Livre"]]){const o=document.createElement("option");o.value=v;o.textContent=l;sel.appendChild(o)}mw.appendChild(sel);form.appendChild(mw);
    add("Título exato","title","Modelo e variante");add("ID do produto","external_id","ASIN / MLB / ID Shopee");add("URL do anúncio","product_url","https://...");add("Preço atual (R$)","current_price","2999.90","number");add("Preço anterior/de referência (R$)","original_price","3499.90","number");add("Frete (R$)","shipping_price","0","number");add("Vendedor","seller","Nome do vendedor");
    const imageLabel=document.createElement("label");imageLabel.textContent="Imagem do produto (opcional)";imageLabel.style.display="grid";imageLabel.style.gap="5px";const imageInput=document.createElement("input");imageInput.name="image_url";imageInput.type="url";imageInput.placeholder="https://...";imageLabel.appendChild(imageInput);form.appendChild(imageLabel);
    add("Seu link de afiliado","affiliate_url","Cole o link gerado no portal");const ownerLabel=document.createElement("label");ownerLabel.style.gridColumn="1 / -1";const owner=document.createElement("input");owner.type="checkbox";owner.required=true;owner.name="affiliate_owner_confirmed";ownerLabel.append(owner,document.createTextNode(" Confirmo que gerei este link no meu próprio painel de afiliado e que ele pertence à minha conta."));form.appendChild(ownerLabel);
    lookupButton.addEventListener("click",async()=>{
      const value=lookupUrl.value.trim();
      if(!value){lookupStatus.textContent="Cole primeiro a URL do anúncio.";lookupStatus.className="notice error small";return;}
      lookupButton.disabled=true;lookupButton.textContent="Buscando…";lookupStatus.textContent="Consultando a página do marketplace…";lookupStatus.className="small muted";
      try{
        const result=await api("/api/admin/resolve-product-url",{method:"POST",body:JSON.stringify({url:value})});
        sel.value=result.marketplace||"";
        const set=(name,val)=>{const field=form.elements.namedItem(name);if(field&&val!==undefined&&val!==null&&String(val)!=="")field.value=String(val);};
        set("external_id",result.external_id);
        set("product_url",result.product_url||value);
        set("title",result.title);
        set("current_price",result.current_price);
        set("seller",result.seller);
        set("image_url",result.image_url);
        const found=Object.entries(result.fields_found||{}).filter(([,ok])=>ok).map(([key])=>({title:"nome",image:"imagem",current_price:"preço"}[key]||key));
        lookupStatus.textContent=(found.length?"Dados preenchidos: "+found.join(", ")+". ":"")+
          "Marketplace: "+({amazon:"Amazon",shopee:"Shopee","mercado-livre":"Mercado Livre"}[result.marketplace]||result.marketplace)+
          ". ID: "+result.external_id+"."+
          (result.warning?" "+result.warning:" Confira os dados no anúncio antes de registrar.");
        lookupStatus.className=result.metadata_available?"notice success small":"notice small";
      }catch(error){lookupStatus.textContent="Não foi possível buscar os dados: "+error.message;lookupStatus.className="notice error small";}
      finally{lookupButton.disabled=false;lookupButton.textContent="Buscar dados do produto";}
    });
    const btn=document.createElement("button");btn.type="button";btn.textContent="Registrar produto e link pendente";form.appendChild(btn);
    const note=document.createElement("p");note.className="small muted";note.textContent="O registro vincula o anúncio ao marketplace selecionado. A tarefa só será marcada como verificada depois da verificação do destino do link. A confirmação de titularidade é declaratória e não comprova atribuição de comissão.";form.appendChild(note);
    form.addEventListener("submit",e=>{e.preventDefault();btn.click();});btn.addEventListener("click",async()=>{if(!form.reportValidity())return;btn.disabled=true;btn.textContent="Registrando…";try{const values=Object.fromEntries(new FormData(form).entries());values.affiliate_owner_confirmed=owner.checked;values.lead_id=lead.lead_id;const result=await api("/api/admin/register-marketplace-match",{method:"POST",body:JSON.stringify(values)});let verification={status:"pending",reason:"link_id_unavailable"};if(result.affiliate_link_id){try{verification=await api("/api/admin/verify-affiliate",{method:"POST",body:JSON.stringify({link_id:result.affiliate_link_id})});}catch(error){verification={status:"pending",reason:error.message||"verification_request_failed"};}}await loadData();await showMarketplaceTask(lead);const verificationMessage=verification.status==="verified"?"Link verificado para o produto "+verification.product_id+".":verification.status==="invalid"?"Link inválido: "+(verification.reason||"produto divergente")+".":"Link permanece pendente: "+(verification.reason||"não foi possível confirmar o destino")+(verification.blocked_host?" ("+verification.blocked_host+")":"")+".";setMessage("Produto cadastrado e oferta criada. "+verificationMessage+" Produto: "+result.product_key,verification.status==="verified"?"success":verification.status==="invalid"?"error":"");}catch(err){setMessage("Falha no cadastro: "+err.message,"error");btn.disabled=false;btn.textContent="Tentar novamente";}});
    host.appendChild(form);host.scrollIntoView({behavior:"smooth",block:"start"});
  }
  async function loadData(cursor = null, page = 1) {
    // Reconcilia silenciosamente vínculos já verificados que ficaram sem oferta
    // em versões anteriores. Isso não cria uma etapa operacional para o usuário.
    const linkParams = new URLSearchParams({limit:"20", after_id: linksCursor || "0", marketplace: $("links-marketplace").value, q: $("links-search").value.trim()});
    const links = await api("/api/admin/affiliate-links?" + linkParams.toString());
    $("links-page-info").textContent = "Página " + linksPage + " · " + (links.count || 0) + " links nesta página";
    $("links-prev").disabled = linksPage <= 1;
    $("links-next").disabled = !links.has_more;
    for (const link of (links.repairable || [])) {
      try {
        await api("/api/admin/verify-affiliate", {
          method: "POST",
          body: JSON.stringify({ link_id: link.id }),
        });
      } catch {
        // Mantém o painel utilizável; o vínculo continua visível no diagnóstico.
      }
    }
    const offerParams = new URLSearchParams({status: $("offers-status").value, limit:"20", after_offer_id: offersCursor || "", q: $("offers-search").value.trim()});
    const offers = await api("/api/admin/offers?" + offerParams.toString());
    $("offers-page-info").textContent = "Página " + offersPage + " · " + (offers.count || 0) + " ofertas nesta página";
    $("offers-prev").disabled = offersPage <= 1;
    $("offers-next").disabled = !offers.has_more;
    let leads = {leads:[]};
    let leadsError = null;
    try {
      const params = new URLSearchParams({
        review_status: $("leads-status").value,
        min_score: $("leads-min-score").value,
        limit: "20",
        q: $("leads-search").value.trim(),
        source: $("leads-source").value.trim().toLowerCase(),
      });
      if (cursor) { params.set("before_seen", cursor.seen); params.set("before_lead_id", cursor.lead_id); }
      leads = await api("/api/admin/leads?" + params.toString());
      loadedLeads = leads.leads || [];
      $("leads-batch-prepare").disabled = loadedLeads.length === 0;
      leadCursor = leads.next_cursor || null;
      leadPage = page;
      $("leads-page-info").textContent = "Página " + leadPage + " · " + (leads.count || 0) + " leads nesta página";
      $("leads-prev").disabled = leadPage <= 1;
      $("leads-next").disabled = !leadCursor;
    }
    catch(error) { leadsError = error; loadedLeads = []; $("leads-batch-prepare").disabled = true; }
    let sources = {sources:[]};
    let sourcesError = null;
    try { sources = await api("/api/admin/source-performance?days=" + encodeURIComponent($("sources-days").value)); }
    catch(error) { sourcesError = error; }
    $("count-all").textContent = offers.count ?? 0;
    $("count-approved").textContent = (offers.offers || []).filter(x => x.status === "approved").length;
    $("count-candidate").textContent = (offers.offers || []).filter(x => x.status === "candidate").length;
    $("count-pending").textContent = links.count ?? 0;
    $("count-leads").textContent = leadsError ? "—" : (leads.count ?? 0);
    $("count-published").textContent = (offers.offers || []).filter(x => x.status === "published").length;
    const offerBody = $("offers-body"); offerBody.replaceChildren();
    if (!(offers.offers || []).length) {
      const tr=document.createElement("tr"); cell(tr,"Nenhuma oferta na página consultada."); offerBody.appendChild(tr);
    } else for (const item of offers.offers) {
      const tr=document.createElement("tr");
      cell(tr,item.title);
      linkCell(tr,item.product_url,"Abrir página do produto");
      cell(tr,item.status);
      cell(tr,money(item.current_price));
      const savings=item.reference_price==null?null:Number(item.reference_price)-Number(item.current_price);
      cell(tr,savings==null?"—":money(savings));
      cell(tr,item.discount_percent==null?"—":Number(item.discount_percent).toFixed(1)+"%");
      linkCell(tr,item.affiliate_url,"Abrir afiliado");
      const actions=cell(tr,"");actions.className="actions";
      if(["candidate","pending_affiliate"].includes(item.status)&&item.affiliate_status==="verified"){
        const approve=document.createElement("button");approve.textContent="Aprovar e publicar";
        approve.addEventListener("click",async()=>{approve.disabled=true;try{
          await api("/api/admin/review-offer",{method:"POST",body:JSON.stringify({offer_id:item.offer_id,action:"approve"})});
          try {
            const result=await api("/api/admin/publish-offer",{method:"POST",body:JSON.stringify({offer_id:item.offer_id,})});
            await loadData();
            setMessage("Oferta aprovada e publicada no Compra de Boa."+telegramFeedback(result)+(result.expires_at ? " Expira em "+result.expires_at+"." : " Sem expiração automática."),result.telegram_triggered ? "success" : "error");
          } catch(publishError) {
            setMessage("Oferta aprovada, mas a publicação falhou: "+publishError.message+". Ela permanece aprovada para nova tentativa.","error");
          }
          await loadData();
        }catch(error){setMessage("Não foi possível aprovar: "+error.message,"error");approve.disabled=false;}});
        actions.appendChild(approve);
      }
      if(["candidate","pending_affiliate"].includes(item.status)&&item.affiliate_status==="pending"&&item.affiliate_url){
        const manual=document.createElement("button");manual.textContent="Aprovar manualmente e publicar";manual.className="primary";
        manual.title="Usa o link HTTPS do marketplace e sua confirmação de titularidade. A verificação automática continuará pendente.";
        manual.addEventListener("click",async()=>{
          const confirmed=window.confirm("Publicar esta oferta usando o link afiliado informado?\\n\\nA titularidade foi confirmada por você. A verificação automática do redirecionamento continuará como pendente.");
          if(!confirmed)return;
          manual.disabled=true;
          try{
            await api("/api/admin/review-offer",{method:"POST",body:JSON.stringify({offer_id:item.offer_id,action:"approve_manual"})});
            const result=await api("/api/admin/publish-offer",{method:"POST",body:JSON.stringify({offer_id:item.offer_id,})});
            await loadData();
            setMessage("Oferta publicada no Compra de Boa. Link afiliado aprovado manualmente; verificação automática permanece pendente."+telegramFeedback(result), result.telegram_triggered ? "success" : "error");
          }catch(error){
            setMessage("Não foi possível publicar: "+error.message,"error");
            manual.disabled=false;
          }
        });
        actions.appendChild(manual);
      }
      if(item.status==="approved"){
        const publish=document.createElement("button");publish.textContent="Publicar no site";
        publish.addEventListener("click",async()=>{publish.disabled=true;try{
          const result=await api("/api/admin/publish-offer",{method:"POST",body:JSON.stringify({offer_id:item.offer_id,})});
          await loadData();setMessage("Oferta publicada no Compra de Boa."+telegramFeedback(result)+(result.expires_at ? " Expira em "+result.expires_at+"." : " Sem expiração automática."),result.telegram_triggered ? "success" : "error");
        }catch(error){setMessage("Não foi possível publicar: "+error.message,"error");publish.disabled=false;}});
        actions.appendChild(publish);
      }
      if(item.status==="published"){
        const pill=document.createElement("span");pill.className="pill";
        const telegramBlocked=Number(item.telegram_attempts||0)>=5&&item.telegram_status!=="sent";
        pill.textContent="No site · Telegram: "+(item.telegram_status==="sent"?"enviado":telegramBlocked?"falhou após 5 tentativas":"na fila");
        if(telegramBlocked&&item.telegram_last_error)pill.title=String(item.telegram_last_error);
        actions.appendChild(pill);
        const resend=document.createElement("button");resend.className="secondary";resend.textContent="Reenviar Telegram";
        resend.title="Reenvia somente a mensagem e a foto ao Telegram. Não altera a publicação no site.";
        resend.addEventListener("click",async()=>{
          if(!window.confirm("Reenviar esta oferta somente ao Telegram, incluindo a foto do produto? A publicação no site não será alterada."))return;
          resend.disabled=true;resend.textContent="Enfileirando…";
          try{
            const result=await api("/api/admin/telegram-resend",{method:"POST",body:JSON.stringify({offer_id:item.offer_id})});
            await loadData();
            if(result.telegram_triggered===true){
              setMessage("Solicitação aceita pelo GitHub Actions. A mensagem ainda não foi confirmada como entregue no Telegram; acompanhe o status da oferta.", "success");
            }else{
              throw new Error("A oferta ficou na fila, mas o disparo imediato não foi confirmado.");
            }
          }catch(error){
            setMessage("Reenvio não confirmado: "+error.message+". A oferta permanece na fila; o cron poderá tentar novamente. A publicação no site não foi alterada.","error");
            resend.disabled=false;resend.textContent="Reenviar Telegram";
          }
        });
        actions.appendChild(resend);
      }
      const history=document.createElement("button");history.className="secondary";history.textContent="Histórico";history.disabled=!item.product_key;
      history.addEventListener("click",()=>showPriceHistory(item.product_key,item.title));actions.appendChild(history);
      const remove=document.createElement("button");remove.className="secondary";remove.textContent="Excluir produto";remove.disabled=!item.product_key;
      remove.addEventListener("click",async()=>{
        const confirmed=window.confirm(
          "EXCLUIR DEFINITIVAMENTE este produto?\n\n"+item.title+
          "\n\nSerão removidos o produto, todas as ofertas vinculadas, links de afiliado, histórico de preços e registros de publicação. Esta ação não pode ser desfeita."+
          "\n\nMensagens já enviadas ao Telegram não serão apagadas."
        );
        if(!confirmed)return;
        remove.disabled=true;
        try{
          const result=await api("/api/admin/delete-product",{method:"POST",body:JSON.stringify({product_key:item.product_key})});
          const telegramNote=result.telegram_messages_already_sent>0
            ?" Atenção: "+result.telegram_messages_already_sent+" mensagem(ns) já enviada(s) ao Telegram permanecem no canal."
            :"";
          setMessage("Produto excluído definitivamente: "+(result.title||item.title)+". Ofertas removidas: "+result.deleted_offers+"; links afiliados: "+result.deleted_affiliate_links+"; observações de preço: "+result.deleted_price_observations+"."+telegramNote,"success");
          await loadData();
        }catch(error){
          setMessage("Não foi possível excluir o produto: "+error.message,"error");
          remove.disabled=false;
        }
      });
      actions.appendChild(remove);
      offerBody.appendChild(tr);
    }
    const leadsBody = $("leads-body"); leadsBody.replaceChildren();
    if (leadsError) {
      const tr=document.createElement("tr"); cell(tr,"Fila de leads indisponível. Verifique se a migration 0002_discovery_leads.sql foi aplicada."); leadsBody.appendChild(tr);
    } else if (!(leads.leads || []).length) {
      const tr=document.createElement("tr"); cell(tr,"Nenhum lead novo para revisão."); leadsBody.appendChild(tr);
    } else for (const lead of leads.leads) {
      const tr=document.createElement("tr");
      const opportunityCell = linkCell(tr,lead.url,lead.title);
      if (lead.description) {
        const description = document.createElement("div");
        description.className = "small muted";
        description.textContent = lead.description;
        opportunityCell.appendChild(description);
      }
      const matchAssessment = lead.product && lead.product.match_assessment || lead.match_assessment;
      if (matchAssessment && typeof matchAssessment === "object") {
        const assessment = document.createElement("div");
        assessment.className = "small";
        assessment.style.marginTop = "6px";
        assessment.style.padding = "6px 8px";
        assessment.style.border = "1px solid #cfc5d7";
        assessment.style.borderRadius = "6px";
        const labels = {
          strong_candidate: "Candidato textual forte",
          manual_review: "Revisão manual necessária",
          variant_conflict: "Conflito de marca/modelo/variante",
          low_relevance: "Baixa relevância",
        };
        const matchLabel = matchAssessment.related_candidate
          ? "Alternativa relacionada — mesma categoria, produto/modelo diferente"
          : (labels[matchAssessment.status] || matchAssessment.status || "não classificado");
        assessment.textContent = "Triagem automática: " + matchLabel +
          " · " + Number(matchAssessment.score || 0) + "/100. Não é correspondência confirmada.";
        if (Array.isArray(matchAssessment.variant_conflicts) && matchAssessment.variant_conflicts.length) {
          const differences = matchAssessment.variant_conflicts.map(item => item.spec).join(", ");
          assessment.textContent += matchAssessment.related_candidate
            ? " Diferenças identificadas: " + differences + "."
            : " Conflitos: " + differences + ".";
        }
        opportunityCell.appendChild(assessment);
      }
      if (lead.product && lead.product.duplicate_review_required) {
        const warning = document.createElement("div");
        warning.className = "small";
        warning.style.marginTop = "6px";
        warning.style.padding = "6px 8px";
        warning.style.border = "1px solid #d97706";
        warning.style.borderRadius = "6px";
        warning.style.background = "#fffbeb";
        warning.style.color = "#92400e";
        warning.textContent = "Possível duplicidade — revisão necessária; nenhum lead foi mesclado.";
        for (const match of (lead.product.possible_duplicate_leads || []).slice(0, 5)) {
          const detail = document.createElement("div");
          detail.className = "small";
          const price = match.price == null ? "preço não informado" : money(match.price);
          detail.textContent = "Também encontrado: " + match.title + " (" + (match.source || "outra fonte") + "; " + price + ").";
          warning.appendChild(detail);
        }
        opportunityCell.appendChild(warning);
      }
      cell(tr,(lead.category || "outros") + " / " + (lead.source || lead.domain || "fonte desconhecida"));
      cell(tr,money(lead.detected_price));
      cell(tr,lead.discovery_score);
      cell(tr,lead.discovery_status);
      const actions=cell(tr,"");
      const locate=document.createElement("button"); locate.className="secondary"; locate.textContent="Localizar nos marketplaces"; locate.style.margin="2px";
      locate.addEventListener("click",()=>showMarketplaceTask(lead)); actions.appendChild(locate);
      for (const [status,label] of [["reviewed","Revisado"],["ignored","Ignorar"]]) {
        const button=document.createElement("button");
        button.className="secondary"; button.textContent=label; button.style.margin="2px";
        button.addEventListener("click", async () => {
          button.disabled=true;
          try {
            await api("/api/admin/review-lead",{method:"POST",body:JSON.stringify({lead_id:lead.lead_id,review_status:status})});
            setMessage("Lead atualizado: "+label.toLowerCase()+".","success");
            await loadData();
          } catch(error) { setMessage("Falha ao atualizar lead: "+error.message,"error"); button.disabled=false; }
        });
        actions.appendChild(button);
      }
      leadsBody.appendChild(tr);
    }
    const sourcesBody = $("sources-body"); sourcesBody.replaceChildren();
    if (sourcesError) {
      const tr=document.createElement("tr"); cell(tr,"Métricas de fontes indisponíveis: "+sourcesError.message); sourcesBody.appendChild(tr);
    } else if (!(sources.sources || []).length) {
      const tr=document.createElement("tr"); cell(tr,"Nenhum histórico de fontes nos últimos 30 dias."); sourcesBody.appendChild(tr);
    } else {
      const sourceQuery = $("sources-search").value.trim().toLowerCase();
      const sortKey = $("sources-sort").value;
      const filteredSources = (sources.sources || []).filter(item => String(item.domain || "").toLowerCase().includes(sourceQuery));
      filteredSources.sort((a,b) => Number(b[sortKey] || 0) - Number(a[sortKey] || 0));
      for (const source of filteredSources) {
      const tr=document.createElement("tr");
      cell(tr,source.domain);
      cell(tr,source.leads_total);
      cell(tr,source.average_score);
      cell(tr,source.high_priority_count);
      cell(tr,source.reviewed_count);
      cell(tr,source.ignored_count);
      cell(tr,source.last_seen_at);
      sourcesBody.appendChild(tr);
      }
    }
    const linkBody = $("links-body"); linkBody.replaceChildren();
    if (!(links.pending || []).length) {
      const tr=document.createElement("tr"); cell(tr,"Nenhum link pendente."); linkBody.appendChild(tr);
    } else for (const item of links.pending) {
      const tr=document.createElement("tr");
      const productCell=cell(tr,item.title);
      if(item.image_url){const image=document.createElement("img");image.src=item.image_url;image.alt="Imagem de "+item.title;image.loading="lazy";image.referrerPolicy="no-referrer";image.style.cssText="display:block;width:64px;height:64px;object-fit:contain;margin-top:6px;border:1px solid #eee;border-radius:6px";productCell.appendChild(image);}
      const ids=cell(tr,item.marketplace + " / anúncio: " + (item.external_id || "ID ausente") + (item.catalog_external_id && item.catalog_external_id!==item.external_id ? " · catálogo: "+item.catalog_external_id : ""));
      linkCell(tr,item.affiliate_url,"Abrir");
      const action=cell(tr,"");
      const button=document.createElement("button"); button.className="secondary"; button.textContent="Verificar";
      button.addEventListener("click", async () => {
        button.disabled=true; button.textContent="Verificando…";
        try {
          const result=await api("/api/admin/verify-affiliate",{method:"POST",body:JSON.stringify({link_id:item.id})});
          await loadData();
          setMessage("Link " + item.id + ": " + result.status + (result.reason ? " — " + result.reason : "") + (result.blocked_host ? " (" + result.blocked_host + ")" : ""), result.status==="verified"?"success":result.status==="invalid"?"error":"");
        } catch(error) { setMessage("Falha na verificação: " + error.message,"error"); button.disabled=false; button.textContent="Tentar novamente"; }
      });
      action.appendChild(button); linkBody.appendChild(tr);
    }
    if (leadsError || sourcesError) setMessage("Ofertas e links atualizados. Verifique a migration 0002_discovery_leads.sql e os endpoints de leads/fontes: "+(leadsError || sourcesError).message,"error");
    else setMessage("Dados atualizados. Até 100 leads por página; fontes filtráveis por período, domínio e indicador.", "success");
  }
  $("manual-lead-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button=$("manual-lead-submit");
    button.disabled=true;
    try {
      const title=$("manual-lead-title").value.trim();
      const url=new URL($("manual-lead-url").value.trim());
      if(url.protocol!=="https:" || url.username || url.password) throw new Error("Informe uma URL HTTPS pública e válida.");
      const priceText=$("manual-lead-price").value.trim();
      const price=priceText ? Number(priceText) : null;
      if(priceText && (!Number.isFinite(price) || price<=0)) throw new Error("Preço anunciado inválido.");
      const source=$("manual-lead-source").value;
      const identity=title.toLowerCase()+"|"+url.href;
      const digest=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(identity));
      const leadId=[...new Uint8Array(digest)].map(v=>v.toString(16).padStart(2,"0")).join("");
      await api("/api/admin/ingest-leads",{method:"POST",body:JSON.stringify({leads:[{
        lead_id:leadId,title,url:url.href,source:"captura_manual_"+source,domain:url.hostname.toLowerCase(),
        category:"outros",discovery_score:50,detected_price:price,published_at:null,age_hours:null,
        status:"manual_capture",signals:["captura_manual","revisao_humana"],product:null
      }]})});
      $("manual-lead-title").value=""; $("manual-lead-url").value=""; $("manual-lead-price").value="";
      leadCursorStack=[]; await loadData(null,1);
      setMessage("Oportunidade registrada na fila. Nenhum produto foi publicado; localize e valide o anúncio exato nos marketplaces.","success");
    } catch(error) { setMessage("Não foi possível registrar a oportunidade: "+error.message,"error"); }
    finally { button.disabled=false; }
  });

  $("offers-filter").addEventListener("click", async () => { offersCursor=null; offersCursorStack=[]; offersPage=1; try { await loadData(); } catch(error) { setMessage(error.message,"error"); } });
  $("links-filter").addEventListener("click", async () => { linksCursor=null; linksCursorStack=[]; linksPage=1; try { await loadData(); } catch(error) { setMessage(error.message,"error"); } });
  $("offers-next").addEventListener("click", async () => { const p=new URLSearchParams({status:$("offers-status").value,limit:"20",after_offer_id:offersCursor||"",q:$("offers-search").value.trim()}); try { const d=await api("/api/admin/offers?"+p.toString()); if(!d.next_cursor)return; offersCursorStack.push(offersCursor); offersCursor=d.next_cursor; offersPage++; await loadData(); } catch(error){setMessage(error.message,"error");} });
  $("offers-prev").addEventListener("click", async () => { if(offersPage<=1)return; offersCursor=offersCursorStack.pop()||null; offersPage--; try{await loadData();}catch(error){setMessage(error.message,"error");} });
  $("links-next").addEventListener("click", async () => { const p=new URLSearchParams({limit:"20",after_id:linksCursor||"0",marketplace:$("links-marketplace").value,q:$("links-search").value.trim()}); try { const d=await api("/api/admin/affiliate-links?"+p.toString()); if(!d.next_cursor)return; linksCursorStack.push(linksCursor); linksCursor=String(d.next_cursor); linksPage++; await loadData(); } catch(error){setMessage(error.message,"error");} });
  $("links-prev").addEventListener("click", async () => { if(linksPage<=1)return; linksCursor=linksCursorStack.pop()||null; linksPage--; try{await loadData();}catch(error){setMessage(error.message,"error");} });
  $("leads-filter").addEventListener("click", async () => { leadCursorStack=[]; try { await loadData(null,1); } catch(error) { setMessage(error.message,"error"); } });
  $("leads-batch-prepare").addEventListener("click", async () => {
    const ids=[...new Set(loadedLeads.map(lead=>lead.lead_id).filter(id=>/^[a-f0-9]{64}$/.test(id)))];
    if(!ids.length){setMessage("Nenhum lead válido na página atual para preparar.", "error");return;}
    const button=$("leads-batch-prepare");button.disabled=true;
    let prepared=0,taskCount=0;
    try{
      for(let offset=0;offset<ids.length;offset+=30){
        const result=await api("/api/admin/marketplace-tasks",{method:"POST",body:JSON.stringify({action:"create_batch",lead_ids:ids.slice(offset,offset+30)})});
        prepared+=result.lead_count||0;taskCount+=result.task_count||0;
      }
      setMessage("Pesquisa preparada para "+prepared+" leads: "+taskCount+" tarefas (Amazon, Shopee e Mercado Livre). Nenhum anúncio foi confirmado; abra cada lead para conferir os resultados.", "success");
    }catch(error){setMessage("Preparação em lote interrompida após "+prepared+" leads: "+error.message,"error");}
    finally{button.disabled=false;}
  });
  $("leads-next").addEventListener("click", async () => {
    if (!leadCursor) return;
    leadCursorStack.push(leadCursor);
    try { await loadData(leadCursor,leadPage+1); } catch(error) { leadCursorStack.pop(); setMessage(error.message,"error"); }
  });
  $("leads-prev").addEventListener("click", async () => {
    if (leadPage <= 1) return;
    leadCursorStack.pop();
    const previous = leadCursorStack.length ? leadCursorStack[leadCursorStack.length-1] : null;
    try { await loadData(previous,leadPage-1); } catch(error) { setMessage(error.message,"error"); }
  });
  $("sources-filter").addEventListener("click", async () => { try { await loadData(); } catch(error) { setMessage(error.message,"error"); } });
  $("close-history").addEventListener("click", () => { $("history-panel").style.display="none"; });
  $("connect").addEventListener("click", async () => {
    if (!previewHost) return;
    const suppliedToken=$("token").value.trim();
    if (!suppliedToken) { setMessage("Informe o token administrativo de " + environmentName + ".","error"); return; }
    $("connect").disabled=true;
    try {
      const response=await fetch("/api/admin/session/login",{method:"POST",headers:{"Content-Type":"application/json"},credentials:"same-origin",cache:"no-store",body:JSON.stringify({token:suppliedToken})});
      const result=await response.json().catch(()=>({}));
      if(!response.ok) throw new Error(result.error||("HTTP "+response.status));
      $("token").value="";
      await loadData();
      setConnected(true);
      await restoreSelectedLead();
      setMessage("Conectado. A sessão segura será lembrada neste navegador por até 7 dias.","success");
    } catch(error) {
      setConnected(false);
      setMessage("Não foi possível conectar: "+error.message,"error");
    } finally { $("token").value=""; $("connect").disabled=false; }
  });
  $("disconnect").addEventListener("click", async () => {
    try { await fetch("/api/admin/session/logout",{method:"POST",credentials:"same-origin",cache:"no-store"}); } catch {}
    setConnected(false);
    clearSelectedLead();
    $("marketplace-tasks").replaceChildren();
    $("count-all").textContent=$("count-approved").textContent=$("count-candidate").textContent=$("count-pending").textContent=$("count-leads").textContent="—";
    setMessage("Sessão encerrada neste navegador.");
  });
  $("diagnose-product").addEventListener("click", diagnoseProduct);
  $("refresh").addEventListener("click", async () => {
    const button = $("refresh");
    if (button.disabled) return;
    const originalLabel = button.textContent;
    button.disabled = true;
    button.textContent = "Atualizando…";
    setMessage("Consultando novamente ofertas, links afiliados, leads e indicadores…");
    try {
      await loadData();
      const refreshedAt = new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
      setMessage("Dados atualizados com sucesso às " + refreshedAt + ".", "success");
    } catch(error) {
      setMessage("Falha ao atualizar os dados: " + error.message, "error");
    } finally {
      button.textContent = originalLabel;
      button.disabled = false;
    }
  });
  $("evaluate").addEventListener("click", async () => {
    $("evaluate").disabled=true; let cursor=""; let total=0; let batches=0;
    try {
      do {
        const result=await api("/api/admin/evaluate-offers",{method:"POST",body:JSON.stringify({after_product_key:cursor})});
        total+=result.evaluated||0; batches++; cursor=result.next_cursor||"";
        setMessage("Avaliação em andamento: "+total+" produtos processados em "+batches+" lote(s).");
      } while(cursor && batches<100);
      await loadData();
      setMessage("Avaliação concluída: "+total+" produtos processados. Nenhuma oferta foi publicada.", "success");
    } catch(error) { setMessage("Avaliação interrompida: "+error.message,"error"); }
    finally { $("evaluate").disabled=false; }
  });
  $("expire").addEventListener("click", async () => {
    if (!confirm("Expirar somente ofertas publicadas e vencidas neste ambiente de " + environmentName + "?")) return;
    $("expire").disabled=true;
    try { const result=await api("/api/admin/expire-offers",{method:"POST",body:"{}"}); await loadData(); setMessage("Ofertas expiradas: "+(result.expired||0)+".","success"); }
    catch(error) { setMessage("Falha na expiração: "+error.message,"error"); }
    finally { $("expire").disabled=false; }
  });
  if (previewHost) {
    env.textContent=productionHost?"Ambiente de produção. Acesso administrativo depende de GARIMPEIRO_PRODUCTION_ENABLED=true e D1 de produção.":"Ambiente Preview detectado. A sessão administrativa é protegida por cookie seguro e expira em até 7 dias.";
    fetch("/api/admin/session/status",{credentials:"same-origin",cache:"no-store"})
      .then(async response => {
        if(!response.ok) throw new Error("Sessão ausente ou expirada");
        const status=await response.json();
        if(!status.authenticated) throw new Error("Sessão inválida");
        await loadData();
        setConnected(true);
        await restoreSelectedLead();
        setMessage("Sessão restaurada automaticamente neste navegador.","success");
      })
      .catch(() => { setConnected(false); setMessage("Conecte-se ao ambiente de " + environmentName + " para consultar os dados."); });
  } else {
    env.textContent="Bloqueado: este painel só funciona em um ambiente HTTPS autorizado do Compra de Boa. Nenhuma chamada administrativa será realizada.";
    env.classList.add("error"); $("connect").disabled=true;
  }
})();
