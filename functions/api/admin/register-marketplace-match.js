import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../lib/admin_access.js";
import { evaluateObservedOffer } from "../../../scripts/offer_evaluator.js";
const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{"content-type":"application/json; charset=utf-8","cache-control":"no-store"}});
const M={
 amazon:{hosts:["amazon.com.br","www.amazon.com.br"],re:/\/(?:dp|gp\/product)\/([A-Z0-9]{10})(?:[/?]|$)/i},
 "mercado-livre":{hosts:["mercadolivre.com.br","www.mercadolivre.com.br","produto.mercadolivre.com.br"],re:/(?:^|[/_-])(MLB-?\d{6,})(?:[/?._-]|$)/i},
 shopee:{hosts:["shopee.com.br","www.shopee.com.br"],re:/(?:\/product\/\d+\/(\d+)|-i\.\d+\.(\d+))(?:[/?]|$)/i}
};
function preview(request, env) {
  try {
    const hostname = new URL(request.url).hostname.toLowerCase();
    const isPreview = hostname.endsWith(".compra-deboa.pages.dev") && hostname !== "compra-deboa.pages.dev";
    const isProduction = hostname === "compradeboa.com" && env?.GARIMPEIRO_PRODUCTION_ENABLED === "true";
    return isPreview || isProduction;
  } catch { return false; }
}
function auth(r,e){return adminTokenAuthorized(r,e)}
function marketplaceUrlIds(m,v){try{const u=new URL(v),c=M[m];if(u.protocol!=="https:"||!c?.hosts.includes(u.hostname.toLowerCase()))return [];const ids=[];if(m==="mercado-livre"){const path=decodeURIComponent(u.pathname).match(/(?:^|[/_-])(MLBU?\d{6,})(?:[/?._-]|$)/i);if(path)ids.push(path[1].toUpperCase());const filters=u.searchParams.get("pdp_filters")||"";const item=filters.match(/item_id\s*:?\s*(MLB-?\d{6,})/i);const wid=u.searchParams.get("wid")||"";const selected=(item?.[1]||wid).toUpperCase().replace("-","");if(/^MLB\d{6,}$/.test(selected))ids.push(selected);return [...new Set(ids)];}const x=decodeURIComponent(u.pathname).match(c.re);if(!x)return [];const id=m==="shopee"?(x[1]||x[2]):x[1];return id?[id.toUpperCase()]:[]}catch{return []}}
function validProductIdentity(m,id,url){try{const u=new URL(url),hosts=M[m]?.hosts;if(u.protocol!=="https:"||!hosts?.includes(u.hostname.toLowerCase()))return false;const value=String(id).toUpperCase();if(m==="mercado-livre")return /^MLB-?\d{6,}$/.test(value)||/^MLBU\d{6,}$/.test(value);if(m==="amazon")return /^[A-Z0-9]{10}$/.test(value);if(m==="shopee")return /^\d{6,}$/.test(value);return false}catch{return false}}
function parseMoney(value, fallback = NaN) {
  if (value === null || value === undefined || String(value).trim() === "") return fallback;
  if (typeof value === "number") return Number.isFinite(value) ? value : NaN;
  let raw = String(value).trim().replace(/\\s/g, "").replace(/^R\\$/i, "");
  if (raw.includes(",")) {
    raw = raw.replace(/\\./g, "").replace(",", ".");
  } else if (/^-?\\d{1,3}(?:\\.\\d{3})+$/.test(raw)) {
    raw = raw.replace(/\\./g, "");
  }
  const parsed = Number(raw);
  return Number.isFinite(parsed) ? parsed : NaN;
}
function affiliateAllowed(m,v){try{let u=new URL(v);if(u.protocol!=="https:")return false;let h={amazon:["link.amazon","amzn.to","amazon.com.br","www.amazon.com.br"],"mercado-livre":["meli.la","mercadolivre.com.br","www.mercadolivre.com.br","produto.mercadolivre.com.br"],shopee:["s.shopee.com.br","shopee.com.br","www.shopee.com.br"]};return h[m]?.includes(u.hostname.toLowerCase())||false}catch{return false}}
export async function onRequestPost({request,env}){
 if(!adminHostAllowed(request,env))return json({error:"preview_only"},403);if(!auth(request,env))return json({error:"unauthorized"},401);if(!env.DB)return json({error:"database_unavailable"},503);
 let b;try{b=await request.json()}catch{return json({error:"invalid_json"},400)}
 let m=String(b.marketplace||""),ownerConfirmed=b.affiliate_owner_confirmed===true,title=String(b.title||"").trim(),eid=String(b.external_id||"").trim().toUpperCase(),purl=String(b.product_url||""),imageUrl=String(b.image_url||""),aurl=String(b.affiliate_url||""),seller=String(b.seller||"").trim(),price=parseMoney(b.current_price),originalPrice=parseMoney(b.original_price),ship=parseMoney(b.shipping_price,0);
 if(!M[m])return json({error:"invalid_marketplace"},400);if(title.length<4||title.length>300)return json({error:"invalid_title"},400);if(!eid||eid.length>80||!validProductIdentity(m,eid,purl))return json({error:"invalid_product_identity"},400);if(!affiliateAllowed(m,aurl))return json({error:"affiliate_url_host_not_allowed"},400);if(!ownerConfirmed)return json({error:"affiliate_owner_confirmation_required"},400);if(!Number.isFinite(price)||price<=0||!Number.isFinite(originalPrice)||originalPrice<=price||!Number.isFinite(ship)||ship<0)return json({error:"invalid_price_or_reference_price"},400);if(seller.length>160)return json({error:"invalid_seller"},400);if(imageUrl){try{const image=new URL(imageUrl);if(image.protocol!=="https:"||image.username||image.password||imageUrl.length>2048)return json({error:"invalid_image_url"},400)}catch{return json({error:"invalid_image_url"},400)}}
 let leadId=String(b.lead_id||"");if(!/^[a-f0-9]{64}$/.test(leadId))return json({error:"invalid_lead_id"},400);
 let key=m+":"+eid;const affiliateId=eid;
 try{
  if(!await env.DB.prepare("SELECT lead_id FROM discovery_leads WHERE lead_id=?").bind(leadId).first())return json({error:"lead_not_found"},404);
  await env.DB.prepare(`INSERT INTO products(product_key,marketplace,external_id,title,product_url,image_url,seller_name,active,last_seen_at) VALUES(?,?,?,?,?,?,?,1,datetime('now')) ON CONFLICT(product_key) DO UPDATE SET title=excluded.title,product_url=excluded.product_url,image_url=COALESCE(excluded.image_url,products.image_url),seller_name=excluded.seller_name,last_seen_at=datetime('now'),active=1`).bind(key,m,eid,title,purl,imageUrl||null,seller||null).run();
  let existing=await env.DB.prepare("SELECT id,affiliate_url FROM affiliate_links WHERE product_key=?").bind(key).first();
  if(existing&&existing.affiliate_url!==aurl)return json({error:"affiliate_link_already_registered",existing_link_id:existing.id},409);
  if(existing) {
    await env.DB.prepare("UPDATE affiliate_links SET external_id=?,affiliate_owner_confirmed=1, updated_at=datetime('now') WHERE id=?").bind(affiliateId,existing.id).run();
  } else {
    await env.DB.prepare("INSERT INTO affiliate_links(product_key,marketplace,external_id,affiliate_url,source,verification_status,affiliate_owner_confirmed) VALUES(?,?,?,?,'manual','pending',1)").bind(key,m,affiliateId,aurl).run();
  }
  const observedAt = new Date().toISOString();
  const finalPrice = Number((price + ship).toFixed(2));
  await env.DB.prepare("INSERT INTO price_observations(product_key,observed_at,price,original_price,shipping_price,final_price,availability,source) VALUES(?,?,?,?,?,?,?,'manual_marketplace_check')").bind(key,observedAt,price,originalPrice,ship,finalPrice,"in_stock").run();
  const evaluation = evaluateObservedOffer({
    currentPrice: price, referencePrice: originalPrice, shippingPrice: ship,
    availability: "in_stock", affiliateVerified: false, observedAt, now: Date.now(),
  });
  const validation = JSON.stringify({
    reasons: evaluation.reasons, policy: evaluation.policy,
    evaluated_at: new Date().toISOString(), publishable: false,
    source: "manual_marketplace_registration",
  });
  const offerId = "auto:" + key;
  await env.DB.prepare("INSERT INTO offers (offer_id,product_key,status,score,current_price,reference_price,discount_percent,validation_json,validated_at,updated_at) VALUES(?,?,?,?,?,?,?,?,datetime('now'),datetime('now')) ON CONFLICT(offer_id) DO UPDATE SET status=excluded.status,score=excluded.score,current_price=excluded.current_price,reference_price=excluded.reference_price,discount_percent=excluded.discount_percent,validation_json=excluded.validation_json,validated_at=excluded.validated_at,updated_at=excluded.updated_at WHERE offers.status IN ('candidate','pending_affiliate','approved')").bind(offerId,key,evaluation.status,evaluation.score,evaluation.currentPrice,evaluation.referencePrice,evaluation.discountPercent,validation).run();
  await env.DB.prepare("UPDATE marketplace_match_tasks SET status='candidate_registered',candidate_product_key=?,updated_at=datetime('now') WHERE lead_id=? AND marketplace=?").bind(key,leadId,m).run();
  const link = existing || await env.DB.prepare("SELECT id FROM affiliate_links WHERE product_key=?").bind(key).first();
  return json({registered:true,product_key:key,affiliate_link_id:link?.id||null,offer_id:offerId,offer_status:evaluation.status,affiliate_status:"pending",next_step:"verify-affiliate",price_observation_saved:true,offer_created:true,product_page_saved:true},201);
 }catch(e){return json({error:"marketplace_match_registration_failed",detail:String(e?.message||"database_error").slice(0,160)},500)}
}