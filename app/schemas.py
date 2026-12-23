from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import UUID4, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.validators import (
    only_digits,
    validate_cep,
    validate_cpf_or_cnpj,
    validate_cpf_strict,
    validate_uf,
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean_str(value: str | None) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", value).strip()


class PartySchema(BaseModel):
    tipo_pessoa: Literal["PF", "PJ"] = "PF"
    nome: str = Field(..., min_length=3, max_length=160)
    documento: str = Field(..., min_length=11, max_length=20)
    rg: str = Field(default="", max_length=30)
    nacionalidade: str = Field(default="brasileiro(a)", max_length=60)
    estado_civil: Literal[
        "solteiro(a)",
        "casado(a)",
        "divorciado(a)",
        "viúvo(a)",
        "união estável",
        "não aplicável",
    ] = "solteiro(a)"
    profissao: str = Field(default="", max_length=80)
    email: str = Field(default="", max_length=120)
    telefone: str = Field(default="", max_length=30)
    endereco: str = Field(..., min_length=5, max_length=240)

    @field_validator("nome", "rg", "nacionalidade", "profissao", "telefone", "endereco", mode="before")
    @classmethod
    def clean_text(cls, v: str | None) -> str:
        return _clean_str(v)

    @field_validator("documento")
    @classmethod
    def check_documento(cls, v: str) -> str:
        return validate_cpf_or_cnpj(v)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        cleaned = _clean_str(v)
        if cleaned and not EMAIL_RE.match(cleaned):
            raise ValueError("E-mail inválido.")
        return cleaned

    @model_validator(mode="after")
    def sync_tipo_pessoa_and_documento(self) -> "PartySchema":
        digits = only_digits(self.documento)
        if len(digits) == 14:
            self.tipo_pessoa = "PJ"
        elif len(digits) == 11:
            self.tipo_pessoa = "PF"
            if not self.nacionalidade:
                self.nacionalidade = "brasileiro(a)"
        return self

    @property
    def is_pj(self) -> bool:
        return len(only_digits(self.documento)) == 14


class PropertySchema(BaseModel):
    tipo_imovel: Literal[
        "Apartamento",
        "Casa",
        "Kitnet/Studio",
        "Kitnet / Studio",
        "Sobrado",
        "Casa em condomínio",
    ] = "Apartamento"
    cep: str = Field(..., min_length=8, max_length=12)
    logradouro: str = Field(..., min_length=3, max_length=160)
    numero: str = Field(..., min_length=1, max_length=20)
    complemento: str = Field(default="", max_length=80)
    bairro: str = Field(..., min_length=2, max_length=100)
    cidade: str = Field(..., min_length=2, max_length=100)
    uf: str = Field(..., min_length=2, max_length=2)
    matricula: str = Field(default="", max_length=80)
    tem_garagem: bool = False
    vagas_garagem: int = Field(default=0, ge=0, le=10)
    vaga_garagem_descricao: str = Field(default="", max_length=160)
    mobilia_tipo: Literal["Não mobiliado", "Semimobiliado", "Mobiliado"] = "Não mobiliado"
    mobiliado: bool = False
    descricao_mobilia: str = Field(default="", max_length=600)
    pets_politica: Literal["Permitido", "Permitido com regras", "Não permitido"] = "Não permitido"
    pets_observacao: str = Field(default="", max_length=240)
    permite_pets: bool = False
    permite_sublocacao: bool = False

    @field_validator(
        "logradouro", "numero", "complemento", "bairro", "cidade",
        "matricula", "vaga_garagem_descricao", "descricao_mobilia", "pets_observacao",
        mode="before",
    )
    @classmethod
    def clean_text(cls, v: str | None) -> str:
        return _clean_str(v)

    @field_validator("cep")
    @classmethod
    def check_cep(cls, v: str) -> str:
        return validate_cep(v)

    @field_validator("uf")
    @classmethod
    def check_uf(cls, v: str) -> str:
        return validate_uf(v)

    @model_validator(mode="after")
    def sync_compat_flags(self) -> "PropertySchema":
        if self.vagas_garagem > 0:
            self.tem_garagem = True
        elif self.tem_garagem and self.vagas_garagem == 0:
            self.vagas_garagem = 1

        if self.mobiliado and self.mobilia_tipo == "Não mobiliado":
            self.mobilia_tipo = "Mobiliado"
        elif self.mobilia_tipo in {"Mobiliado", "Semimobiliado"}:
            self.mobiliado = True

        if self.permite_pets and self.pets_politica == "Não permitido":
            self.pets_politica = "Permitido"
        elif self.pets_politica in {"Permitido", "Permitido com regras"}:
            self.permite_pets = True

        return self


class TermsSchema(BaseModel):
    valor_aluguel: Decimal = Field(..., gt=Decimal("0"), le=Decimal("500000"))
    valor_condominio: Decimal = Field(default=Decimal("0"), ge=Decimal("0"), le=Decimal("100000"))
    valor_iptu: Decimal = Field(default=Decimal("0"), ge=Decimal("0"), le=Decimal("100000"))
    iptu_responsavel: Literal["Locatário", "Locador"] = "Locatário"
    condominio_responsavel: Literal["Não há", "Locatário", "Locador"] = "Locatário"
    dia_vencimento: int = Field(default=10, ge=1, le=31)
    prazo_meses: int = Field(default=30, ge=1, le=120)
    data_inicio: date
    indice_reajuste: Literal["IPCA", "IGP-M", "INPC"] = "IPCA"
    multa_atraso_percent: Decimal = Field(default=Decimal("10.0"), ge=Decimal("0"), le=Decimal("20"))
    juros_mora_mensal_percent: Decimal = Field(default=Decimal("1.0"), ge=Decimal("0"), le=Decimal("2"))
    multa_rescisao_meses: Decimal = Field(default=Decimal("3.0"), ge=Decimal("0"), le=Decimal("6"))
    isencao_multa_apos_meses: int | None = Field(default=12, ge=0, le=120)
    forma_pagamento: Literal[
        "Pix",
        "Transferência bancária",
        "Transferência Bancária (TED/DOC)",
        "Boleto",
        "Boleto Bancário",
        "Depósito",
        "Depósito Bancário",
    ] = "Pix"
    chave_pix: str = Field(default="", max_length=140)
    dados_pagamento: str = Field(default="", max_length=200)
    foro_cidade: str = Field(default="", max_length=120)
    clausulas_extras: str = Field(default="", max_length=1500)

    @field_validator("chave_pix", "dados_pagamento", "foro_cidade", mode="before")
    @classmethod
    def clean_text(cls, v: str | None) -> str:
        return _clean_str(v)

    @field_validator("clausulas_extras", mode="before")
    @classmethod
    def clean_multiline(cls, v: str | None) -> str:
        if not v:
            return ""
        return "\n".join(line.strip() for line in v.splitlines() if line.strip())

    @model_validator(mode="after")
    def sync_pix_field(self) -> "TermsSchema":
        if self.forma_pagamento == "Pix" and self.chave_pix and not self.dados_pagamento:
            self.dados_pagamento = f"Chave Pix: {self.chave_pix}"
        return self


class GuaranteeSchema(BaseModel):
    tipo: Literal[
        "sem_garantia",
        "caucao",
        "fiador",
        "seguro_fianca",
        "titulo_capitalizacao",
    ] = "caucao"
    valor_caucao: Decimal | None = Field(default=None, ge=Decimal("0"))
    fiador_nome: str = Field(default="", max_length=160)
    fiador_nacionalidade: str = Field(default="brasileiro(a)", max_length=60)
    fiador_estado_civil: str = Field(default="solteiro(a)", max_length=40)
    fiador_profissao: str = Field(default="", max_length=80)
    fiador_rg: str = Field(default="", max_length=30)
    fiador_cpf: str = Field(default="", max_length=20)
    fiador_endereco: str = Field(default="", max_length=240)
    fiador_conjuge_nome: str = Field(default="", max_length=160)
    fiador_conjuge_cpf: str = Field(default="", max_length=20)
    fiador_imovel_matricula: str = Field(default="", max_length=100)
    seguradora_nome: str = Field(default="", max_length=120)
    seguro_observacao: str = Field(default="", max_length=200)
    titulo_emissor: str = Field(default="", max_length=120)
    titulo_valor: Decimal | None = Field(default=None, ge=Decimal("0"))

    @field_validator(
        "fiador_nome", "fiador_nacionalidade", "fiador_estado_civil", "fiador_profissao",
        "fiador_rg", "fiador_endereco", "fiador_conjuge_nome", "fiador_imovel_matricula",
        "seguradora_nome", "seguro_observacao", "titulo_emissor",
        mode="before",
    )
    @classmethod
    def clean_text(cls, v: str | None) -> str:
        return _clean_str(v)


class InspectionSchema(BaseModel):
    modo: Literal["em_branco", "com_observacoes"] = "em_branco"
    data_vistoria: date | None = None
    estado_geral: Literal[
        "Novo / Excelente",
        "Bom estado de conservação",
        "Regular (com ressalvas anotadas)",
    ] = "Bom estado de conservação"
    pintura_estado: str = Field(default="", max_length=160)
    leitura_agua: str = Field(default="", max_length=60)
    leitura_luz: str = Field(default="", max_length=60)
    leitura_gas: str = Field(default="", max_length=60)
    chaves_entregues: str = Field(default="", max_length=200)
    observacoes_vistoria: str = Field(default="", max_length=1200)

    @field_validator(
        "pintura_estado", "leitura_agua", "leitura_luz", "leitura_gas",
        "chaves_entregues", "observacoes_vistoria",
        mode="before",
    )
    @classmethod
    def clean_text(cls, v: str | None) -> str:
        return _clean_str(v)


class ContractRequest(BaseModel):
    locador: PartySchema
    locatario: PartySchema
    imovel: PropertySchema
    condicoes: TermsSchema
    garantia: GuaranteeSchema = Field(default_factory=GuaranteeSchema)
    vistoria: InspectionSchema = Field(default_factory=InspectionSchema)
    payer_email: str = Field(..., min_length=5, max_length=120)
    accepted_terms: bool = Field(...)

    @field_validator("payer_email")
    @classmethod
    def check_payer_email(cls, v: str) -> str:
        cleaned = _clean_str(v)
        if not cleaned or not EMAIL_RE.match(cleaned):
            raise ValueError("Informe um e-mail válido para o comprovante Pix.")
        return cleaned

    @field_validator("accepted_terms")
    @classmethod
    def check_accepted_terms(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError("É necessário aceitar os Termos de Uso e a Política de Privacidade.")
        return v

    @model_validator(mode="after")
    def validate_legal_rules(self) -> "ContractRequest":
        if only_digits(self.locador.documento) == only_digits(self.locatario.documento):
            raise ValueError("Locador e locatário não podem possuir o mesmo CPF/CNPJ.")

        max_caucao = self.condicoes.valor_aluguel * Decimal("3")
        if self.garantia.tipo == "caucao":
            if self.garantia.valor_caucao is None:
                self.garantia.valor_caucao = max_caucao
            if self.garantia.valor_caucao <= Decimal("0"):
                raise ValueError("O valor da caução deve ser maior que zero.")
            if self.garantia.valor_caucao > max_caucao:
                raise ValueError(
                    "Pela Lei nº 8.245/1991 (Art. 38, § 2º), a caução em dinheiro não pode "
                    "exceder o equivalente a 3 (três) meses de aluguel."
                )

        if self.garantia.tipo == "fiador":
            if len(self.garantia.fiador_nome) < 3:
                raise ValueError("Informe o nome completo do fiador.")
            if not self.garantia.fiador_cpf:
                raise ValueError("Informe o CPF do fiador.")
            self.garantia.fiador_cpf = validate_cpf_strict(self.garantia.fiador_cpf)
            if len(self.garantia.fiador_endereco) < 5:
                raise ValueError("Informe o endereço completo do fiador.")
            if self.garantia.fiador_conjuge_cpf:
                self.garantia.fiador_conjuge_cpf = validate_cpf_strict(
                    self.garantia.fiador_conjuge_cpf
                )

        if self.vistoria.data_vistoria is None:
            self.vistoria.data_vistoria = self.condicoes.data_inicio

        if not self.condicoes.foro_cidade:
            self.condicoes.foro_cidade = f"{self.imovel.cidade}/{self.imovel.uf}"

        return self


class PreviewRequest(BaseModel):
    """Schema tolerante para a prévia ao vivo enquanto o usuário digita."""

    locador_tipo_pessoa: str = "PF"
    locador_nome: str = ""
    locador_documento: str = ""
    locador_rg: str = ""
    locador_nacionalidade: str = "brasileiro(a)"
    locador_estado_civil: str = "solteiro(a)"
    locador_profissao: str = ""
    locador_endereco: str = ""
    locatario_tipo_pessoa: str = "PF"
    locatario_nome: str = ""
    locatario_documento: str = ""
    locatario_rg: str = ""
    locatario_nacionalidade: str = "brasileiro(a)"
    locatario_estado_civil: str = "solteiro(a)"
    locatario_profissao: str = ""
    locatario_endereco: str = ""
    imovel_tipo: str = "Apartamento"
    imovel_logradouro: str = ""
    imovel_numero: str = ""
    imovel_complemento: str = ""
    imovel_bairro: str = ""
    imovel_cidade: str = ""
    imovel_uf: str = ""
    imovel_cep: str = ""
    valor_aluguel: str = ""
    valor_condominio: str = ""
    valor_iptu: str = ""
    iptu_responsavel: str = "Locatário"
    condominio_responsavel: str = "Locatário"
    dia_vencimento: int = 10
    prazo_meses: int = 30
    data_inicio: str = ""
    indice_reajuste: str = "IPCA"
    forma_pagamento: str = "Pix"
    chave_pix: str = ""
    garantia_tipo: str = "caucao"
    valor_caucao: str = ""


class FunnelEvent(BaseModel):
    """Só aceita eventos de navegação. Nunca recebe dados do contrato."""

    model_config = ConfigDict(extra="forbid")
    funnel_id: UUID4
    event: Literal[
        "form_started",
        "step_1_completed",
        "step_2_completed",
        "step_3_completed",
        "checkout_started",
    ]
