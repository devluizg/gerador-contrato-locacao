from __future__ import annotations

import base64
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from weasyprint import HTML

from app.config import get_settings
from app.schemas import ContractRequest
from app.validators import (
    add_months,
    format_brl,
    format_date_br,
    format_date_extenso,
    format_multa_rescisao_texto,
    format_percent_br,
    int_to_words_pt,
    only_digits,
    sanitize_matricula,
    valor_por_extenso_brl,
)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

_pdf_jinja = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)

DOC_TYPE_TEMPLATES: dict[str, tuple[str, str]] = {
    "bundle": ("pdf/bundle.html", "pacote-locacao-residencial.pdf"),
    "contract": ("pdf/contract.html", "contrato-locacao-residencial.pdf"),
    "inspection": ("pdf/inspection.html", "termo-de-vistoria.pdf"),
    "receipt": ("pdf/receipt.html", "recibo-de-aluguel.pdf"),
}


def safe_url_fetcher(url: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
    """
    Fetcher seguro anti-SSRF e anti-LFI para o WeasyPrint.
    Bloqueia qualquer acesso a rede (http/https/ftp) ou arquivos locais (file://).
    Aceita apenas data URIs base64 de imagem (data:image/...;base64,...).
    """
    if url.startswith("data:image/") and ";base64," in url:
        header, b64_data = url.split(";base64,", 1)
        mime_type = header[len("data:"):]
        return {
            "string": base64.b64decode(b64_data),
            "mime_type": mime_type,
        }
    raise ValueError(f"Acesso externo bloqueado na geração de PDF: {url}")


def _format_address_parts(imovel: dict[str, Any]) -> tuple[str, str, str]:
    comp = f", {imovel['complemento']}" if imovel.get("complemento") else ""
    prefix = f"{imovel['logradouro']}, nº {imovel['numero']}{comp}, Bairro {imovel['bairro']}, "
    cidade_uf = f"{imovel['cidade']}/{imovel['uf']}"
    suffix = f", CEP {imovel['cep']}"
    return prefix, cidade_uf, suffix


def build_document_context(payload: dict[str, Any], order_ref: str = "") -> dict[str, Any]:
    req = ContractRequest.model_validate(payload)

    data_inicio = req.condicoes.data_inicio
    data_fim = add_months(data_inicio, req.condicoes.prazo_meses) - timedelta(days=1)
    data_vistoria = req.vistoria.data_vistoria or data_inicio

    aluguel = req.condicoes.valor_aluguel
    condominio = req.condicoes.valor_condominio
    iptu = req.condicoes.valor_iptu
    total_mensal = aluguel + condominio + iptu

    caucao_val = req.garantia.valor_caucao or Decimal("0")
    titulo_val = req.garantia.titulo_valor or Decimal("0")
    multa_rescisao_val = aluguel * req.condicoes.multa_rescisao_meses

    imovel_dict = req.imovel.model_dump()
    imovel_dict["matricula"] = sanitize_matricula(imovel_dict.get("matricula"))
    locador_dict = req.locador.model_dump()
    locatario_dict = req.locatario.model_dump()
    garantia_dict = req.garantia.model_dump()
    garantia_dict["fiador_imovel_matricula"] = sanitize_matricula(
        garantia_dict.get("fiador_imovel_matricula")
    )

    locador_dict["is_pj"] = len(only_digits(req.locador.documento)) == 14
    locatario_dict["is_pj"] = len(only_digits(req.locatario.documento)) == 14

    clausulas_extras_list = [
        line for line in req.condicoes.clausulas_extras.splitlines() if line.strip()
    ]

    addr_prefix, addr_cidade_uf, addr_suffix = _format_address_parts(imovel_dict)
    iptu_resp_upper = (
        "LOCATÁRIO(A)" if req.condicoes.iptu_responsavel == "Locatário" else "LOCADOR(A)"
    )

    return {
        "brand_name": get_settings().app_name,
        "order_ref": order_ref[:8].upper() if order_ref else "MINUTA",
        "locador": locador_dict,
        "locatario": locatario_dict,
        "imovel": imovel_dict,
        "imovel_endereco_completo": f"{addr_prefix}{addr_cidade_uf}{addr_suffix}",
        "imovel_addr_prefix": addr_prefix,
        "imovel_cidade_uf": addr_cidade_uf,
        "imovel_addr_suffix": addr_suffix,
        "condicoes": req.condicoes.model_dump(),
        "iptu_responsavel_upper": iptu_resp_upper,
        "multa_atraso_br": format_percent_br(req.condicoes.multa_atraso_percent),
        "juros_mora_br": format_percent_br(req.condicoes.juros_mora_mensal_percent),
        "garantia": garantia_dict,
        "vistoria": req.vistoria.model_dump(),
        "prazo_meses_extenso": int_to_words_pt(req.condicoes.prazo_meses),
        "multa_rescisao_texto": format_multa_rescisao_texto(req.condicoes.multa_rescisao_meses),
        "aluguel_brl": format_brl(aluguel),
        "aluguel_extenso": valor_por_extenso_brl(aluguel),
        "condominio_brl": format_brl(condominio),
        "iptu_brl": format_brl(iptu),
        "has_extra_charges": condominio > 0 or iptu > 0,
        "total_mensal_brl": format_brl(total_mensal),
        "total_mensal_extenso": valor_por_extenso_brl(total_mensal),
        "caucao_brl": format_brl(caucao_val),
        "caucao_extenso": valor_por_extenso_brl(caucao_val),
        "titulo_brl": format_brl(titulo_val) if titulo_val > 0 else "",
        "titulo_extenso": valor_por_extenso_brl(titulo_val) if titulo_val > 0 else "",
        "multa_rescisao_brl": format_brl(multa_rescisao_val),
        "data_inicio_br": format_date_br(data_inicio),
        "data_inicio_extenso": format_date_extenso(data_inicio),
        "data_fim_br": format_date_br(data_fim),
        "data_fim_extenso": format_date_extenso(data_fim),
        "data_vistoria_br": format_date_br(data_vistoria),
        "data_vistoria_extenso": format_date_extenso(data_vistoria),
        "data_assinatura_extenso": format_date_extenso(date.today()),
        "clausulas_extras_list": clausulas_extras_list,
    }


def render_pdf(doc_type: str, payload: dict[str, Any], order_ref: str = "") -> tuple[bytes, str]:
    if doc_type not in DOC_TYPE_TEMPLATES:
        raise ValueError(f"Tipo de documento inválido: {doc_type}")

    template_name, filename = DOC_TYPE_TEMPLATES[doc_type]
    context = build_document_context(payload, order_ref=order_ref)
    template = _pdf_jinja.get_template(template_name)
    html_str = template.render(**context)

    pdf_bytes = HTML(string=html_str, url_fetcher=safe_url_fetcher).write_pdf()
    return pdf_bytes, filename
