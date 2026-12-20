"""Endpoints públicos (sem sessão): script de tracking, recolha de visitas e formulários alojados.

Segurança:
- Cada site/formulário é identificado por uma chave pública aleatória; não dá acesso a dados do CRM.
- Rate limiting por IP e por chave; tamanho máximo do pedido; domínios autorizados (Origin / frame-ancestors).
- O RLS é limitado à empresa dona do site/formulário logo após a identificação da chave.
"""
import html
import json
import re
import secrets
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import get_settings
from ..db import set_rls
from ..services.modules import tenant_has
from ..deps import get_db
from ..models import LeadForm, Pipeline, Stage, TrackingSite, TrackingTouch
from ..services.ingest import IngestError, infer_source, ingest_lead, normalize
from ..services.tracking import TOUCH_KEYS, clean_attribution, valid_visitor

router = APIRouter(prefix="/public", tags=["Público: tracking e formulários"])

STATIC = Path(__file__).resolve().parent.parent / "static"
MAX_BODY = 16_000


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def host_allowed(host: str | None, domains: list[str]) -> bool:
    """Lista vazia = qualquer domínio. 'exemplo.pt' autoriza também 'www.exemplo.pt'."""
    if not domains:
        return True
    if not host:
        return False
    host = host.lower().split(":")[0]
    for d in domains:
        d = d.lower().strip().lstrip(".")
        if host == d or host.endswith("." + d):
            return True
    return False


def _origin_host(request: Request) -> str | None:
    for h in ("origin", "referer"):
        v = request.headers.get(h)
        if v:
            return urlparse(v).hostname
    return None


# ---------------------------------------------------------------- Tracking


@router.get("/track.js", include_in_schema=False)
def track_js():
    return Response(
        (STATIC / "track.js").read_text(encoding="utf-8"),
        media_type="application/javascript; charset=utf-8",
        headers={"Cache-Control": "public, max-age=3600", "Access-Control-Allow-Origin": "*"},
    )


def _site(db: Session, key: str) -> TrackingSite:
    set_rls(db, bypass=True)
    site = db.scalar(select(TrackingSite).where(TrackingSite.public_key == key))
    if not site or not site.is_active or not tenant_has(db, site.tenant_id, "captacao"):
        raise HTTPException(404, "Site não encontrado.")
    set_rls(db, tenant_ids=[site.tenant_id])
    return site


@router.get("/t/{key}/config")
def track_config(key: str, db: Session = Depends(get_db)):
    site = _site(db, key)
    return JSONResponse({"require_consent": site.require_consent},
                        headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=300"})


@router.post("/t/{key}/collect", status_code=204)
async def track_collect(key: str, request: Request, db: Session = Depends(get_db)):
    ip = _ip(request)
    if not ratelimit.hit(f"trk:{ip}", 60) or not ratelimit.hit(f"trksite:{key}", 3000):
        raise HTTPException(429, "Limite de pedidos excedido.")
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise HTTPException(413, "Pedido demasiado grande.")
    site = _site(db, key)
    if not host_allowed(_origin_host(request), site.allowed_domains or []):
        raise HTTPException(403, "Domínio não autorizado para este site.")
    try:
        body = json.loads(raw or b"{}")
    except json.JSONDecodeError:
        raise HTTPException(400, "JSON inválido.") from None
    if not isinstance(body, dict):
        raise HTTPException(400, "Formato inválido.")
    vid = valid_visitor(body.get("visitor_id"))
    consent = body.get("consent") if isinstance(body.get("consent"), dict) else {}
    consent = {"analytics": consent.get("analytics") is True, "ads": consent.get("ads") is True}
    if not vid:
        raise HTTPException(422, "Identificador de visitante inválido.")
    if site.require_consent and not consent["analytics"]:
        return Response(status_code=204)  # sem consentimento: nada é guardado
    attr = clean_attribution(body.get("attribution") if isinstance(body.get("attribution"), dict) else {})
    if not consent["ads"]:
        # Sem consentimento de publicidade não guardamos identificadores de clique.
        for k in ("gclid", "gbraid", "wbraid", "fbclid"):
            attr.pop(k, None)
    db.add(TrackingTouch(tenant_id=site.tenant_id, site_id=site.id, visitor_id=vid,
                         source=infer_source(attr, None), attribution=attr, consent=consent, is_demo=site.is_demo))
    return Response(status_code=204, headers={"Access-Control-Allow-Origin": "*"})


# ---------------------------------------------------------------- Formulários alojados

FIELD_TYPES = {"text", "email", "tel", "textarea", "select", "number", "checkbox"}
HIDDEN_KEYS = ["dx_visitor_id", *TOUCH_KEYS]
KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def _form(db: Session, key: str) -> LeadForm:
    set_rls(db, bypass=True)
    f = db.scalar(select(LeadForm).where(LeadForm.public_key == key))
    if not f or not f.is_active or not tenant_has(db, f.tenant_id, "captacao"):
        raise HTTPException(404, "Formulário não encontrado ou desativado.")
    set_rls(db, tenant_ids=[f.tenant_id])
    return f


def _frame_headers(form: LeadForm, nonce: str) -> dict:
    domains = form.allowed_domains or []
    ancestors = " ".join(["'self'", *[f"https://{d} https://*.{d} http://{d}" for d in domains]]) if domains else "*"
    csp = (f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; img-src data:; "
           f"form-action 'self'; base-uri 'none'; frame-ancestors {ancestors}")
    return {"Content-Security-Policy": csp, "Cache-Control": "no-store"}


PAGE_CSS = """
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;color:#151515;background:transparent}
.dx{max-width:560px;margin:0 auto;padding:20px}h1{font-size:20px;margin:0 0 6px}p.d{margin:0 0 16px;color:#303030;font-size:14px}
label{display:block;font-size:13px;font-weight:600;margin:12px 0 4px}input,select,textarea{width:100%;padding:10px 12px;border:1px solid #d4d6da;border-radius:10px;font:inherit;font-size:14px;background:#fff}
input:focus,select:focus,textarea:focus{outline:2px solid #FF6600;border-color:#FF6600}textarea{min-height:96px;resize:vertical}
.ck{display:flex;gap:8px;align-items:flex-start;font-weight:400;font-size:13px}.ck input{width:auto;margin-top:2px}
button{margin-top:18px;width:100%;padding:12px;border:0;border-radius:10px;background:#FF6600;color:#fff;font-weight:600;font-size:15px;cursor:pointer}
button:hover{background:#e65c00}.err{background:#fdecea;color:#9b1c1c;padding:10px 12px;border-radius:10px;font-size:13px;margin-bottom:8px}
.ok{text-align:center;padding:30px 10px}.ok b{display:block;font-size:18px;margin-bottom:6px}.hp{position:absolute;left:-9999px}.req{color:#FF6600}
.demo{background:#FF6600;color:#fff;font-size:11px;font-weight:700;letter-spacing:.04em;text-align:center;padding:4px;border-radius:6px;margin-bottom:12px}
"""


def _resize_script(nonce: str) -> str:
    return (f"<script nonce='{nonce}'>(function(){{function s(){{parent.postMessage({{dxFormHeight:"
            "document.documentElement.scrollHeight},'*')};window.addEventListener('load',s);"
            "new ResizeObserver(s).observe(document.body)})();</script>")


def _page(form: LeadForm, inner: str, nonce: str) -> str:
    demo = "<div class='demo'>DEMONSTRAÇÃO · DADOS FICTÍCIOS</div>" if form.is_demo else ""
    return (f"<!doctype html><html lang='pt-PT'><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width,initial-scale=1'><title>{html.escape(form.title or form.name)}</title>"
            f"<style>{PAGE_CSS}</style></head><body><div class='dx'>{demo}{inner}</div>{_resize_script(nonce)}</body></html>")


def render_form(form: LeadForm, values: dict, error: str | None, hidden: dict, nonce: str) -> str:
    e = html.escape
    parts = []
    if form.title:
        parts.append(f"<h1>{e(form.title)}</h1>")
    if form.description:
        parts.append(f"<p class='d'>{e(form.description)}</p>")
    if error:
        parts.append(f"<div class='err' role='alert'>{e(error)}</div>")
    parts.append(f"<form method='post' action='/api/v1/public/forms/{e(form.public_key)}/submit' novalidate>")
    for fd in form.fields or []:
        k, label, t = fd["key"], fd.get("label") or fd["key"], fd.get("type", "text")
        req = " required" if fd.get("required") else ""
        star = " <span class='req'>*</span>" if fd.get("required") else ""
        ph = f" placeholder='{e(fd['placeholder'])}'" if fd.get("placeholder") else ""
        val = values.get(k, "")
        if t == "textarea":
            parts.append(f"<label for='f_{k}'>{e(label)}{star}</label><textarea id='f_{k}' name='{k}'{req}{ph}>{e(val)}</textarea>")
        elif t == "select":
            opts = "".join(f"<option value='{e(o)}'{' selected' if o == val else ''}>{e(o)}</option>" for o in fd.get("options") or [])
            parts.append(f"<label for='f_{k}'>{e(label)}{star}</label><select id='f_{k}' name='{k}'{req}><option value=''>—</option>{opts}</select>")
        elif t == "checkbox":
            parts.append(f"<label class='ck'><input type='checkbox' name='{k}' value='sim'{' checked' if val else ''}{req}> {e(label)}{star}</label>")
        else:
            itype = {"email": "email", "tel": "tel", "number": "number"}.get(t, "text")
            parts.append(f"<label for='f_{k}'>{e(label)}{star}</label><input id='f_{k}' type='{itype}' name='{k}' value='{e(val)}'{req}{ph}>")
    if form.consent_text:
        req = " required" if form.consent_required else ""
        parts.append(f"<label class='ck'><input type='checkbox' name='consent' value='sim'{' checked' if values.get('consent') else ''}{req}> "
                     f"{e(form.consent_text)}{' <span class=req>*</span>' if form.consent_required else ''}</label>")
    for k, v in hidden.items():
        parts.append(f"<input type='hidden' name='{e(k)}' value='{e(v)}'>")
    parts.append("<div class='hp' aria-hidden='true'><label>Não preencher<input name='dx_hp' tabindex='-1' autocomplete='off'></label></div>")
    parts.append(f"<button type='submit'>{e(form.submit_label or 'Enviar')}</button></form>")
    return _page(form, "".join(parts), nonce)


def _hidden_from_query(request: Request) -> dict:
    q = request.query_params
    out = {k: q.get(k)[:500] for k in HIDDEN_KEYS if q.get(k)}
    if out.get("dx_visitor_id") and not valid_visitor(out["dx_visitor_id"]):
        out.pop("dx_visitor_id")
    out["_sid"] = secrets.token_urlsafe(12)
    return out


@router.get("/forms/{key}", response_class=HTMLResponse, include_in_schema=False)
def form_page(key: str, request: Request, db: Session = Depends(get_db)):
    form = _form(db, key)
    nonce = secrets.token_urlsafe(12)
    return HTMLResponse(render_form(form, {}, None, _hidden_from_query(request), nonce),
                        headers=_frame_headers(form, nonce))


@router.get("/forms/{key}/embed.js", include_in_schema=False)
def form_embed(key: str, db: Session = Depends(get_db)):
    form = _form(db, key)
    src = f"{get_settings().public_base_url.rstrip('/')}/api/v1/public/forms/{form.public_key}"
    js = """(function(d,w){var s=d.currentScript;if(!s)return;var p=new URLSearchParams(w.location.search),q=new URLSearchParams();
["utm_source","utm_medium","utm_campaign","utm_content","utm_term","gclid","gbraid","wbraid","fbclid","campaign_id","ad_id","adset_id"].forEach(function(k){if(p.get(k))q.set(k,p.get(k))});
q.set("landing_page",(w.location.origin+w.location.pathname).slice(0,500));if(d.referrer)q.set("referrer",d.referrer.slice(0,500));
try{var t=w.dxTrack&&w.dxTrack("get");if(t){q.set("dx_visitor_id",t.visitor_id);var l=t.last||{};Object.keys(l).forEach(function(k){if(!q.get(k))q.set(k,l[k])})}}catch(e){}
var f=d.createElement("iframe");f.src=%s+"?"+q.toString();f.title=%s;f.style.cssText="width:100%%;border:0;min-height:420px";f.setAttribute("loading","lazy");
s.parentNode.insertBefore(f,s.nextSibling);w.addEventListener("message",function(e){if(e.source===f.contentWindow&&e.data&&e.data.dxFormHeight)f.style.height=e.data.dxFormHeight+"px"})})(document,window);""" % (
        json.dumps(src), json.dumps(form.title or form.name))
    return Response(js, media_type="application/javascript; charset=utf-8",
                    headers={"Cache-Control": "public, max-age=300", "Access-Control-Allow-Origin": "*"})


def validate_submission(form: LeadForm, values: dict) -> str | None:
    for fd in form.fields or []:
        v = (values.get(fd["key"]) or "").strip()
        if fd.get("required") and not v:
            return f"Preencha o campo «{fd.get('label') or fd['key']}»."
        if v and fd.get("type") == "select" and fd.get("options") and v not in fd["options"]:
            return f"Opção inválida em «{fd.get('label') or fd['key']}»."
        if v and fd.get("type") == "email" and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            return "Indique um email válido."
    if form.consent_text and form.consent_required and not values.get("consent"):
        return "Para continuar, aceite o tratamento dos seus dados."
    return None


@router.post("/forms/{key}/submit", response_class=HTMLResponse, include_in_schema=False)
async def form_submit(key: str, request: Request, db: Session = Depends(get_db)):
    ip = _ip(request)
    if not ratelimit.hit(f"form:{ip}", 10) or not ratelimit.hit(f"formkey:{key}", 300):
        raise HTTPException(429, "Demasiados envios. Tente novamente dentro de um minuto.")
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise HTTPException(413, "Pedido demasiado grande.")
    form = _form(db, key)
    parsed = parse_qs(raw.decode(errors="replace"), keep_blank_values=True)
    values = {k: v[0][:2000] for k, v in parsed.items()}
    nonce = secrets.token_urlsafe(12)
    headers = _frame_headers(form, nonce)
    allowed_keys = {fd["key"] for fd in form.fields or []} | {"consent"}
    hidden = {k: values[k] for k in [*HIDDEN_KEYS, "_sid"] if values.get(k)}

    def done() -> HTMLResponse:
        if form.redirect_url:
            return HTMLResponse(_page(form, f"<script nonce='{nonce}'>window.top.location.href={json.dumps(form.redirect_url)};</script>"
                                f"<div class='ok'><b>{html.escape(form.success_message)}</b><a href='{html.escape(form.redirect_url)}' target='_top'>Continuar</a></div>", nonce), headers=headers)
        return HTMLResponse(_page(form, f"<div class='ok' role='status'><b>{html.escape(form.success_message)}</b></div>", nonce),
                            headers=headers)

    if values.get("dx_hp"):
        return done()  # robô (campo armadilha preenchido): resposta igual, nada é guardado
    err = validate_submission(form, values)
    payload = {k: v for k, v in values.items() if k in allowed_keys}
    if not err:
        try:
            data = normalize({**payload, **{k: v for k, v in hidden.items() if k != "_sid"}})
        except IngestError as e:
            err = str(e)
    if err:
        hidden.setdefault("_sid", secrets.token_urlsafe(12))
        return HTMLResponse(render_form(form, values, err, hidden, nonce), status_code=422, headers=headers)
    sid = hidden.get("_sid") or secrets.token_urlsafe(12)
    if not ratelimit.hit(f"formsid:{form.id}:{sid}", 1, 3600):
        return done()  # envio repetido (duplo clique / reenvio do browser)

    # Campos extra (sem correspondência no CRM) ficam na mensagem da lead.
    known = {"first_name", "last_name", "name", "email", "phone", "company", "website", "message", "service",
             "budget", "location", "postal_code", "nif", "sector", "consent"}
    extras = [f"{fd.get('label') or fd['key']}: {values[fd['key']]}" for fd in form.fields or []
              if fd["key"] not in known and values.get(fd["key"])]
    if extras:
        data["message"] = "\n".join([*( [data["message"]] if data.get("message") else []), *extras])[:2000]
    if form.consent_text:
        data["consent"] = bool(values.get("consent"))
    owner_id = None
    if form.assign_owner_ids:
        owner_id = uuid.UUID(form.assign_owner_ids[form.round_robin_index % len(form.assign_owner_ids)])
        form.round_robin_index += 1
    ingest_lead(db, tenant_id=form.tenant_id, data=data, pipeline=db.get(Pipeline, form.pipeline_id),
                stage=db.get(Stage, form.stage_id), channel="website", form_name=form.name, owner_id=owner_id,
                extra_tags=form.default_tags or [], is_demo=form.is_demo)
    form.submissions = (form.submissions or 0) + 1
    form.last_submission_at = datetime.now(UTC)
    return done()


def form_urls(form: LeadForm) -> dict:
    base = get_settings().public_base_url.rstrip("/")
    page = f"{base}/api/v1/public/forms/{form.public_key}"
    return {
        "page_url": page,
        "embed_code": f'<script async src="{page}/embed.js"></script>',
        "iframe_code": f'<iframe src="{page}" title="{html.escape(form.title or form.name)}" '
                       f'style="width:100%;min-height:520px;border:0" loading="lazy"></iframe>',
    }


def tracking_snippet(site: TrackingSite) -> str:
    base = get_settings().public_base_url.rstrip("/")
    return f'<script async src="{base}/api/v1/public/track.js" data-site="{site.public_key}"></script>'


