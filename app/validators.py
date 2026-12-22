from __future__ import annotations

import calendar
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

VALID_UFS = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA",
    "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN",
    "RS", "RO", "RR", "SC", "SP", "SE", "TO",
}

MONTHS_PT = {
    1: "janeiro",
    2: "fevereiro",
    3: "março",
    4: "abril",
    5: "maio",
    6: "junho",
    7: "julho",
    8: "agosto",
    9: "setembro",
    10: "outubro",
    11: "novembro",
    12: "dezembro",
}


def only_digits(value: str) -> str:
    return re.sub(r"\D+", "", value or "")


def is_valid_cpf(cpf: str) -> bool:
    digits = only_digits(cpf)
    if len(digits) != 11 or len(set(digits)) == 1:
        return False

    total_1 = sum(int(digits[i]) * (10 - i) for i in range(9))
    d1 = (total_1 * 10) % 11
    d1 = 0 if d1 == 10 else d1
    if d1 != int(digits[9]):
        return False

    total_2 = sum(int(digits[i]) * (11 - i) for i in range(10))
    d2 = (total_2 * 10) % 11
    d2 = 0 if d2 == 10 else d2
    return d2 == int(digits[10])


def is_valid_cnpj(cnpj: str) -> bool:
    digits = only_digits(cnpj)
    if len(digits) != 14 or len(set(digits)) == 1:
        return False

    weights_1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    total_1 = sum(int(digits[i]) * weights_1[i] for i in range(12))
    rem_1 = total_1 % 11
    d1 = 0 if rem_1 < 2 else 11 - rem_1
    if d1 != int(digits[12]):
        return False

    weights_2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    total_2 = sum(int(digits[i]) * weights_2[i] for i in range(13))
    rem_2 = total_2 % 11
    d2 = 0 if rem_2 < 2 else 11 - rem_2
    return d2 == int(digits[13])


def format_cpf(cpf: str) -> str:
    d = only_digits(cpf)
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


def format_cnpj(cnpj: str) -> str:
    d = only_digits(cnpj)
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"


def validate_cpf_or_cnpj(value: str) -> str:
    digits = only_digits(value)
    if len(digits) == 11:
        if not is_valid_cpf(digits):
            raise ValueError("CPF inválido. Verifique os dígitos informados.")
        return format_cpf(digits)
    if len(digits) == 14:
        if not is_valid_cnpj(digits):
            raise ValueError("CNPJ inválido. Verifique os dígitos informados.")
        return format_cnpj(digits)
    raise ValueError("Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido.")


def validate_cpf_strict(value: str) -> str:
    digits = only_digits(value)
    if not is_valid_cpf(digits):
        raise ValueError("CPF inválido. Verifique os dígitos informados.")
    return format_cpf(digits)


def validate_cep(value: str) -> str:
    digits = only_digits(value)
    if len(digits) != 8:
        raise ValueError("CEP inválido. Informe 8 dígitos.")
    return f"{digits[:5]}-{digits[5:]}"


def validate_uf(value: str) -> str:
    uf = (value or "").strip().upper()
    if uf not in VALID_UFS:
        raise ValueError("UF inválida. Informe uma sigla de estado brasileiro.")
    return uf


def format_percent_br(value: Decimal | float | int) -> str:
    """Formata percentual no padrão brasileiro: 10.0 -> '10%', 1.5 -> '1,5%'."""
    dec = Decimal(str(value)).normalize()
    if dec == dec.to_integral_value():
        return f"{int(dec)}%"
    text = format(dec, "f").rstrip("0").rstrip(".")
    return text.replace(".", ",") + "%"


def sanitize_matricula(value: str | None) -> str:
    """Remove prefixos redundantes como 'Matrícula nº' para evitar duplicidade no texto."""
    text = (value or "").strip()
    if not text:
        return ""
    cleaned = re.sub(
        r"^(?:matr[ií]cula\s*(?:n[º°o\.]*)?\s*[:\-]?\s*)+",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()
    return cleaned or text


def format_brl(value: Decimal | float | int) -> str:
    dec = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    negative = dec < 0
    dec = abs(dec)
    inteiro = int(dec)
    centavos = int((dec - inteiro) * 100)
    formatted_int = f"{inteiro:,}".replace(",", ".")
    prefix = "-R$ " if negative else "R$ "
    return f"{prefix}{formatted_int},{centavos:02d}"


def format_date_br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def format_date_extenso(d: date) -> str:
    return f"{d.day} de {MONTHS_PT[d.month]} de {d.year}"


def add_months(start_date: date, months: int) -> date:
    total_months = (start_date.year * 12 + (start_date.month - 1)) + months
    year = total_months // 12
    month = (total_months % 12) + 1
    last_day = calendar.monthrange(year, month)[1]
    day = min(start_date.day, last_day)
    return date(year, month, day)


_UNIDADES = [
    "", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove",
    "dez", "onze", "doze", "treze", "quatorze", "quinze", "dezesseis",
    "dezessete", "dezoito", "dezenove",
]
_DEZENAS = [
    "", "", "vinte", "trinta", "quarenta", "cinquenta",
    "sessenta", "setenta", "oitenta", "noventa",
]
_CENTENAS = [
    "", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos",
    "seiscentos", "setecentos", "oitocentos", "novecentos",
]


def _centena_por_extenso(n: int) -> str:
    if n == 0:
        return ""
    if n == 100:
        return "cem"
    c = n // 100
    rest = n % 100
    parts: list[str] = []
    if c > 0:
        parts.append(_CENTENAS[c])
    if 0 < rest < 20:
        parts.append(_UNIDADES[rest])
    elif rest >= 20:
        d = rest // 10
        u = rest % 10
        parts.append(_DEZENAS[d])
        if u > 0:
            parts.append(_UNIDADES[u])
    return " e ".join(parts)


def _inteiro_por_extenso(n: int) -> str:
    if n == 0:
        return "zero"

    escalas = [
        ("", ""),
        ("mil", "mil"),
        ("milhão", "milhões"),
        ("bilhão", "bilhões"),
    ]
    grupos: list[int] = []
    temp = n
    while temp > 0:
        grupos.append(temp % 1000)
        temp //= 1000

    partes: list[str] = []
    for idx in range(len(grupos) - 1, -1, -1):
        val = grupos[idx]
        if val == 0:
            continue
        if idx == 1 and val == 1:
            partes.append("mil")
        else:
            texto = _centena_por_extenso(val)
            singular, plural = escalas[idx]
            if idx == 0:
                partes.append(texto)
            else:
                sufixo = singular if val == 1 else plural
                partes.append(f"{texto} {sufixo}")

    if len(partes) == 1:
        return partes[0]

    # Regra de junção com "e" ou vírgula em português
    ultimo_grupo = grupos[0]
    if len(partes) == 2 and (ultimo_grupo < 100 or ultimo_grupo % 100 == 0):
        return f"{partes[0]} e {partes[1]}"
    if ultimo_grupo > 0 and (ultimo_grupo < 100 or ultimo_grupo % 100 == 0):
        return ", ".join(partes[:-1]) + " e " + partes[-1]
    return ", ".join(partes)


def int_to_words_pt(n: int) -> str:
    """Converte um número inteiro não-negativo para extenso em português brasileiro."""
    val = abs(int(n))
    return _inteiro_por_extenso(val)


def format_multa_rescisao_texto(meses: Decimal) -> str:
    """Formata multa rescisória em meses com concordância singular/plural e extenso."""
    dec = Decimal(str(meses)).normalize()
    if dec == dec.to_integral_value():
        n = int(dec)
        extenso = int_to_words_pt(n)
        substantivo = "aluguel vigente" if n == 1 else "aluguéis vigentes"
        return f"{n} ({extenso}) {substantivo}"

    inteiro = int(dec)
    frac_str = str(dec).split(".")[1]
    frac_int = int(frac_str)
    num_fmt = f"{inteiro},{frac_str}"
    extenso = f"{int_to_words_pt(inteiro)} vírgula {int_to_words_pt(frac_int)}"
    return f"{num_fmt} ({extenso}) aluguéis vigentes"


def valor_por_extenso_brl(value: Decimal | float | int) -> str:
    dec = abs(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    reais = int(dec)
    centavos = int((dec - reais) * 100)

    if reais == 0 and centavos == 0:
        return "zero reais"

    partes: list[str] = []
    if reais > 0:
        texto_reais = _inteiro_por_extenso(reais)
        if reais == 1:
            moeda = "real"
        elif reais >= 1_000_000 and reais % 1_000_000 == 0:
            moeda = "de reais"
        else:
            moeda = "reais"
        partes.append(f"{texto_reais} {moeda}")

    if centavos > 0:
        texto_cent = _inteiro_por_extenso(centavos)
        moeda_cent = "centavo" if centavos == 1 else "centavos"
        partes.append(f"{texto_cent} {moeda_cent}")

    return " e ".join(partes)
