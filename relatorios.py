"""
Módulo de Relatórios para o Sistema de Denúncias CRCDF.
Gera relatórios em PDF, Excel (XLSX) e PowerPoint (PPTX).
"""

import os
import sys
import subprocess
from collections import defaultdict
from datetime import datetime

# ─── instalação automática de dependências ──────────────────────────────────

def _garantir_dependencias():
    """Instala openpyxl, reportlab e python-pptx se não estiverem presentes."""
    pacotes = {
        "openpyxl":    "openpyxl",
        "reportlab":   "reportlab",
        "pptx":        "python-pptx",
    }
    faltando = []
    for modulo, pacote in pacotes.items():
        try:
            __import__(modulo)
        except ImportError:
            faltando.append(pacote)

    if not faltando:
        return True

    try:
        for pacote in faltando:
            subprocess.check_call(
                [sys.executable, "-m", "pip", "install", pacote, "--quiet"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return True
    except Exception as e:
        raise RuntimeError(
            f"Não foi possível instalar as dependências automaticamente.\n"
            f"Execute manualmente:\n  pip install {' '.join(faltando)}\n\nErro: {e}"
        )

# Garante dependências ao importar o módulo
_garantir_dependencias()

# ─── helpers de parse de data ───────────────────────────────────────────────

_FORMATOS_DATA = (
    "%d/%m/%Y",
    "%d/%m/%Y %H:%M:%S",
    "%Y-%m-%d",
    "%Y-%m-%d %H:%M:%S",
)

MESES_PT = [
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
]

SITUACOES_ARQUIVAMENTO = {
    "arquivada",
    "arquivada - convertida em processo",
    "arquivada - convertido em processo",
}


def _parse_data(valor: str):
    valor = (valor or "").strip()
    for fmt in _FORMATOS_DATA:
        try:
            return datetime.strptime(valor, fmt)
        except Exception:
            pass
    return None


def _mes_ano(valor: str):
    """Retorna (ano, mes) ou None."""
    dt = _parse_data(valor)
    if dt:
        return dt.year, dt.month
    return None


def _is_ci(d: dict) -> bool:
    den = (d.get("denunciante") or d.get("Denunciante") or "").strip().upper()
    cpf = (d.get("cpf_cnpj") or d.get("CPF_CNPJ") or "").strip().upper()
    return den in ("NAO INFORMADO", "NÃO INFORMADO", "CPF/CNPJ") or cpf == "CPF/CNPJ"


def _is_rep(d: dict) -> bool:
    """Identifica representações.
    Primeiro verifica a coluna 'tipo' (valor 'REP'),
    e como fallback mantém a verificação do prefixo 'REP' no controle.
    """
    # coluna tipo pode estar ausente em registros antigos, então use get
    tipo = (d.get("tipo") or d.get("Tipo") or "").strip().upper()
    if tipo == "REP":
        return True
    # fallback: controle começa com REP
    ctl = (d.get("controle") or d.get("Controle") or "").strip().upper()
    return ctl.startswith("REP")



def _situacao_normalizada(d: dict) -> str:
    import unicodedata
    s = (d.get("situacao") or d.get("Situacao") or "").strip().lower()
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch)
    )


def _is_arquivada(d: dict) -> bool:
    return _situacao_normalizada(d) in {
        "arquivada",
        "arquivada - convertida em processo",
        "arquivada - convertido em processo",
    }


# ─── agregação dos dados ──────────────────────────────────────────────────

def agrupar_por_mes(registros, campo_data: str):
    """
    Retorna dict {(ano, mes): [registros]}.
    """
    grupos = defaultdict(list)
    for d in registros:
        val = d.get(campo_data) or d.get(campo_data.lower()) or ""
        chave = _mes_ano(val)
        if chave:
            grupos[chave].append(d)
    return dict(grupos)


def dados_admissibilidade_den_rep(registros):
    """
    Relatório: Denúncias e Comunicações admitidas por mês.
    Base: data_admissibilidade, apenas registros com admitida = 'Sim'.
    """
    den_admitidas = [
        d for d in registros
        if not _is_ci(d) and
        (d.get("admitida") or d.get("Admitida") or "").strip().lower() == "sim"
    ]
    return agrupar_por_mes(den_admitidas, "data_admissibilidade")


def dados_ci_recebidas(registros):
    """
    Relatório: Comunicações de Irregularidade recebidas por mês.
    Base: data (data de recebimento).
    """
    ci_regs = [d for d in registros if _is_ci(d)]
    return agrupar_por_mes(ci_regs, "data_denuncia")


def dados_arquivadas_por_tipo(registros):
    """
    Relatório: Arquivadas por mês separadas por tipo.
    Retorna dict {(ano,mes): {"den": [...], "ci": [...], "rep": [...]}}.
    """
    resultado = defaultdict(lambda: {"den": [], "ci": [], "rep": []})
    for d in registros:
        if not _is_arquivada(d):
            continue
        val = d.get("data_arquivamento") or d.get("DataArquivamento") or ""
        chave = _mes_ano(val)
        if not chave:
            continue
        # Determina o tipo usando a coluna 'tipo' (fallback para _is_rep)
        tipo = (d.get("tipo") or d.get("Tipo") or "").strip().upper()
        if tipo == "REP" or _is_rep(d):
            resultado[chave]["rep"].append(d)
        elif _is_ci(d):
            resultado[chave]["ci"].append(d)
        else:
            resultado[chave]["den"].append(d)
    return dict(resultado)


def dados_arquivadas_por_situacao(registros):
    """
    Relatório: Arquivadas por mês separadas pela situação.
    'arquivada' = situação exatamente "Arquivada";
    'convertida' = "Arquivada - Convertida/Convertido em processo".
    Retorna dict {(ano,mes): {"arquivada": [...], "convertida": [...]}}.
    """
    resultado = defaultdict(lambda: {"arquivada": [], "convertida": []})
    for d in registros:
        if not _is_arquivada(d):
            continue
        val = d.get("data_arquivamento") or d.get("DataArquivamento") or ""
        chave = _mes_ano(val)
        if not chave:
            continue
        if _situacao_normalizada(d) == "arquivada":
            resultado[chave]["arquivada"].append(d)
        else:
            resultado[chave]["convertida"].append(d)
    return dict(resultado)


def dados_grafico_anual(registros):
    """
    Retorna dict {ano: {"recebidas": N, "admitidas": N, "nao_admitidas": N}}.
    """
    anos = defaultdict(lambda: {"recebidas": 0, "admitidas": 0, "nao_admitidas": 0})
    for d in registros:
        if _is_ci(d):
            continue
        # recebidas
        dt = _parse_data(d.get("data_denuncia") or d.get("Data") or "")
        if dt:
            anos[dt.year]["recebidas"] += 1
            admitida = (d.get("admitida") or d.get("Admitida") or "").strip().lower()
            data_adm = d.get("data_admissibilidade") or d.get("DataAdmissibilidade") or ""
            if admitida == "sim" and data_adm.strip():
                anos[dt.year]["admitidas"] += 1
            elif data_adm.strip():
                anos[dt.year]["nao_admitidas"] += 1
    return dict(anos)


# ─── geração EXCEL ────────────────────────────────────────────────────────

def _excel_cabecalho(ws, textos, row=1):
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    font = Font(name="Arial", bold=True, color="FFFFFF", size=10)
    border = Border(
        bottom=Side(style="medium", color="FFFFFF"),
        right=Side(style="thin", color="FFFFFF"),
    )
    for col, texto in enumerate(textos, 1):
        c = ws.cell(row=row, column=col, value=texto)
        c.fill = fill; c.font = font; c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border


def _excel_linha(ws, valores, row, par=False):
    from openpyxl.styles import Font, PatternFill, Alignment
    fill = PatternFill(start_color="D9E1F2" if par else "FFFFFF",
                       end_color="D9E1F2" if par else "FFFFFF", fill_type="solid")
    font = Font(name="Arial", size=10)
    for col, val in enumerate(valores, 1):
        c = ws.cell(row=row, column=col, value=val)
        c.fill = fill; c.font = font
        c.alignment = Alignment(horizontal="center" if col > 1 else "left", vertical="center")


def gerar_excel_admissibilidade(registros, caminho: str, ano_filtro: int = None):
    """Excel: Denúncias e Comunicações admitidas por mês."""
    import openpyxl
    wb = openpyxl.Workbook()

    # ── ABA QUANTITATIVA ──
    ws_q = wb.active
    ws_q.title = "Quantitativo"
    ws_q.row_dimensions[1].height = 30
    _excel_cabecalho(ws_q, ["Mês/Ano", "Denúncias Admitidas", "Comunicações Admitidas", "Total"])

    grupos = dados_admissibilidade_den_rep(registros)
    chaves = sorted(grupos.keys())
    if ano_filtro:
        chaves = [c for c in chaves if c[0] == ano_filtro]

    totais_den = totais_rep = 0
    for i, chave in enumerate(chaves, 2):
        regs_mes = grupos[chave]
        den_c = sum(1 for d in regs_mes if not _is_rep(d))
        rep_c = sum(1 for d in regs_mes if _is_rep(d))
        totais_den += den_c; totais_rep += rep_c
        _excel_linha(ws_q, [
            f"{MESES_PT[chave[1]-1]}/{chave[0]}",
            den_c, rep_c, den_c + rep_c
        ], i, i % 2 == 0)

    # Linha de total
    from openpyxl.styles import Font, PatternFill, Alignment
    r = len(chaves) + 2
    for col, val in enumerate(["TOTAL", totais_den, totais_rep, totais_den + totais_rep], 1):
        c = ws_q.cell(row=r, column=col, value=val)
        c.font = Font(name="Arial", bold=True, size=10)
        c.fill = PatternFill(start_color="BDD7EE", end_color="BDD7EE", fill_type="solid")
        c.alignment = Alignment(horizontal="center" if col > 1 else "left")

    ws_q.column_dimensions["A"].width = 20
    for col in ["B", "C", "D"]:
        ws_q.column_dimensions[col].width = 22

    # ── ABA DETALHADA ──
    ws_d = wb.create_sheet("Detalhado")
    ws_d.row_dimensions[1].height = 30
    _excel_cabecalho(ws_d, ["Mês/Ano (Qtd)", "Controle", "Denunciado", "Data Admissibilidade", "Tipo"])

    row = 2
    for chave in chaves:
        regs_mes = grupos[chave]
        qtd = len(regs_mes)
        label = f"{MESES_PT[chave[1]-1]}/{chave[0]} ({qtd})"
        for j, d in enumerate(regs_mes):
            tipo = "Representação" if _is_rep(d) else "Denúncia"
            _excel_linha(ws_d, [
                label if j == 0 else "",
                d.get("controle") or d.get("Controle") or "",
                d.get("denunciado") or d.get("Denunciado") or "",
                d.get("data_admissibilidade") or d.get("DataAdmissibilidade") or "",
                tipo,
            ], row, row % 2 == 0)
            row += 1

    ws_d.column_dimensions["A"].width = 24
    ws_d.column_dimensions["B"].width = 18
    ws_d.column_dimensions["C"].width = 30
    ws_d.column_dimensions["D"].width = 20
    ws_d.column_dimensions["E"].width = 16

    wb.save(caminho)


def gerar_excel_ci(registros, caminho: str, ano_filtro: int = None):
    """Excel: Comunicações de Irregularidade recebidas por mês."""
    import openpyxl
    wb = openpyxl.Workbook()

    ws_q = wb.active
    ws_q.title = "Quantitativo"
    ws_q.row_dimensions[1].height = 30
    _excel_cabecalho(ws_q, ["Mês/Ano", "Qtd. Recebidas"])

    grupos = dados_ci_recebidas(registros)
    chaves = sorted(grupos.keys())
    if ano_filtro:
        chaves = [c for c in chaves if c[0] == ano_filtro]

    total = 0
    for i, chave in enumerate(chaves, 2):
        qtd = len(grupos[chave])
        total += qtd
        _excel_linha(ws_q, [f"{MESES_PT[chave[1]-1]}/{chave[0]}", qtd], i, i % 2 == 0)

    from openpyxl.styles import Font, PatternFill, Alignment
    r = len(chaves) + 2
    for col, val in enumerate(["TOTAL", total], 1):
        c = ws_q.cell(row=r, column=col, value=val)
        c.font = Font(name="Arial", bold=True, size=10)
        c.fill = PatternFill(start_color="BDD7EE", end_color="BDD7EE", fill_type="solid")
        c.alignment = Alignment(horizontal="center" if col > 1 else "left")

    ws_q.column_dimensions["A"].width = 20
    ws_q.column_dimensions["B"].width = 20

    # Detalhado
    ws_d = wb.create_sheet("Detalhado")
    _excel_cabecalho(ws_d, ["Mês/Ano (Qtd)", "Controle", "Denunciado", "Data Recebimento"])

    row = 2
    for chave in chaves:
        regs_mes = grupos[chave]
        label = f"{MESES_PT[chave[1]-1]}/{chave[0]} ({len(regs_mes)})"
        for j, d in enumerate(regs_mes):
            _excel_linha(ws_d, [
                label if j == 0 else "",
                d.get("controle") or d.get("Controle") or "",
                d.get("denunciado") or d.get("Denunciado") or "",
                d.get("data_denuncia") or d.get("Data") or "",
            ], row, row % 2 == 0)
            row += 1

    ws_d.column_dimensions["A"].width = 24
    ws_d.column_dimensions["B"].width = 18
    ws_d.column_dimensions["C"].width = 30
    ws_d.column_dimensions["D"].width = 20

    wb.save(caminho)


def gerar_excel_arquivadas(registros, caminho: str, ano_filtro: int = None):
    """Excel: duas tabelas quantitativas — uma para situação 'Arquivada' e
    outra para 'Arquivada Convertida em Processo' — mais aba detalhada."""
    import openpyxl
    wb = openpyxl.Workbook()

    arq_regs = [d for d in registros if _situacao_normalizada(d) == "arquivada"]
    conv_regs = [d for d in registros if _is_arquivada(d) and _situacao_normalizada(d) != "arquivada"]

    grupos_arq = dados_arquivadas_por_tipo(arq_regs)
    grupos_conv = dados_arquivadas_por_tipo(conv_regs)
    chaves = sorted(set(grupos_arq.keys()) | set(grupos_conv.keys()))
    if ano_filtro:
        chaves = [c for c in chaves if c[0] == ano_filtro]

    def montar_tabela(ws, grupos):
        ws.row_dimensions[1].height = 30
        _excel_cabecalho(ws, [
            "Mês/Ano", "Denúncias", "Comunicações de Irregularidade",
            "Representações", "Total",
        ])
        t_den = t_ci = t_rep = 0
        for i, chave in enumerate([c for c in chaves if c in grupos], 2):
            g = grupos[chave]
            n_den, n_ci, n_rep = len(g["den"]), len(g["ci"]), len(g["rep"])
            t_den += n_den; t_ci += n_ci; t_rep += n_rep
            _excel_linha(ws, [
                f"{MESES_PT[chave[1]-1]}/{chave[0]}",
                n_den, n_ci, n_rep, n_den + n_ci + n_rep,
            ], i, i % 2 == 0)
        from openpyxl.styles import Font, PatternFill, Alignment
        r = len([c for c in chaves if c in grupos]) + 2
        for col, val in enumerate(["TOTAL", t_den, t_ci, t_rep, t_den + t_ci + t_rep], 1):
            c = ws.cell(row=r, column=col, value=val)
            c.font = Font(name="Arial", bold=True, size=10)
            c.fill = PatternFill(start_color="BDD7EE", end_color="BDD7EE", fill_type="solid")
            c.alignment = Alignment(horizontal="center" if col > 1 else "left")
        ws.column_dimensions["A"].width = 20
        for col in ["B", "C", "D", "E"]:
            ws.column_dimensions[col].width = 26

    ws_arq = wb.active
    ws_arq.title = "Arquivada"
    montar_tabela(ws_arq, grupos_arq)

    ws_conv = wb.create_sheet("Arquivada Convertida em Processo")
    montar_tabela(ws_conv, grupos_conv)

    # Detalhado (todas as arquivadas, com a situação)
    ws_d = wb.create_sheet("Detalhado")
    _excel_cabecalho(ws_d, ["Mês/Ano (Qtd)", "Tipo", "Controle", "Denunciado", "Data Arquivamento", "Situação"])

    grupos = dados_arquivadas_por_tipo([d for d in registros if _is_arquivada(d)])
    row = 2
    for chave in chaves:
        g = grupos.get(chave, {"den": [], "ci": [], "rep": []})
        todos = (
            [("Denúncia", d) for d in g["den"]] +
            [("Comunicação de Irregularidade", d) for d in g["ci"]] +
            [("Representação", d) for d in g["rep"]]
        )
        qtd = len(todos)
        label = f"{MESES_PT[chave[1]-1]}/{chave[0]} ({qtd})"
        for j, (tipo, d) in enumerate(todos):
            _excel_linha(ws_d, [
                label if j == 0 else "",
                tipo,
                d.get("controle") or d.get("Controle") or "",
                d.get("denunciado") or d.get("Denunciado") or "",
                d.get("data_arquivamento") or d.get("DataArquivamento") or "",
                d.get("situacao") or d.get("Situacao") or "",
            ], row, row % 2 == 0)
            row += 1

    ws_d.column_dimensions["A"].width = 24
    ws_d.column_dimensions["B"].width = 28
    ws_d.column_dimensions["C"].width = 18
    ws_d.column_dimensions["D"].width = 30
    ws_d.column_dimensions["E"].width = 20
    ws_d.column_dimensions["F"].width = 34

    wb.save(caminho)


# ─── geração PDF ─────────────────────────────────────────────────────────

def _pdf_titulo(elements, titulo, subtitulo=""):
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import Paragraph, Spacer
    from reportlab.lib.units import cm
    from reportlab.lib import colors

    styles = getSampleStyleSheet()
    st_title = ParagraphStyle(
        "titulo", parent=styles["Title"],
        fontName="Helvetica-Bold", fontSize=14,
        textColor=colors.HexColor("#1F4E79"), spaceAfter=4,
    )
    st_sub = ParagraphStyle(
        "subtitulo", parent=styles["Normal"],
        fontName="Helvetica", fontSize=9,
        textColor=colors.HexColor("#444444"), spaceAfter=10,
    )
    elements.append(Paragraph(titulo, st_title))
    if subtitulo:
        elements.append(Paragraph(subtitulo, st_sub))
    elements.append(Spacer(1, 0.3 * cm))


def _pdf_tabela(elements, cabecalho, dados, col_widths=None):
    from reportlab.platypus import Table, TableStyle
    from reportlab.lib import colors
    from reportlab.lib.units import cm

    data_all = [cabecalho] + dados
    tbl = Table(data_all, colWidths=col_widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F4E79")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 9),
        ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 1), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#D9E1F2")]),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#AAAAAA")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]
    # Linha de total (última linha em destaque)
    if dados:
        last = len(dados)
        style += [
            ("BACKGROUND", (0, last), (-1, last), colors.HexColor("#BDD7EE")),
            ("FONTNAME", (0, last), (-1, last), "Helvetica-Bold"),
        ]
    tbl.setStyle(TableStyle(style))
    elements.append(tbl)


def gerar_pdf_admissibilidade(registros, caminho: str, ano_filtro: int = None):
    from reportlab.platypus import SimpleDocTemplate, Spacer, HRFlowable
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import cm
    from reportlab.lib import colors

    doc = SimpleDocTemplate(caminho, pagesize=A4,
                             leftMargin=2*cm, rightMargin=2*cm,
                             topMargin=2*cm, bottomMargin=2*cm)
    elems = []

    _pdf_titulo(elems,
                "RELATÓRIO: ADMISSIBILIDADE DE DENÚNCIAS E COMUNICAÇÕES",
                "Base: Data de Admissibilidade")

    grupos = dados_admissibilidade_den_rep(registros)
    chaves = sorted(grupos.keys())
    if ano_filtro:
        chaves = [c for c in chaves if c[0] == ano_filtro]

    cab = ["Mês/Ano", "Denúncias Admitidas", "Comunicações Admitidas", "Total"]
    linhas = []
    t_den = t_rep = 0
    for chave in chaves:
        regs = grupos[chave]
        n_den = sum(1 for d in regs if not _is_rep(d))
        n_rep = sum(1 for d in regs if _is_rep(d))
        t_den += n_den; t_rep += n_rep
        linhas.append([f"{MESES_PT[chave[1]-1]}/{chave[0]}", str(n_den), str(n_rep), str(n_den + n_rep)])
    linhas.append(["TOTAL", str(t_den), str(t_rep), str(t_den + t_rep)])

    _pdf_tabela(elems, cab, linhas, col_widths=[5*cm, 4.5*cm, 4.5*cm, 3.5*cm])
    doc.build(elems)


def gerar_pdf_ci(registros, caminho: str, ano_filtro: int = None):
    from reportlab.platypus import SimpleDocTemplate, Spacer
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm

    doc = SimpleDocTemplate(caminho, pagesize=A4,
                             leftMargin=2*cm, rightMargin=2*cm,
                             topMargin=2*cm, bottomMargin=2*cm)
    elems = []
    _pdf_titulo(elems,
                "RELATÓRIO: COMUNICAÇÕES DE IRREGULARIDADE RECEBIDAS",
                "Base: Data de Recebimento")

    grupos = dados_ci_recebidas(registros)
    chaves = sorted(grupos.keys())
    if ano_filtro:
        chaves = [c for c in chaves if c[0] == ano_filtro]

    cab = ["Mês/Ano", "Qtd. Recebidas"]
    linhas = []
    total = 0
    for chave in chaves:
        qtd = len(grupos[chave])
        total += qtd
        linhas.append([f"{MESES_PT[chave[1]-1]}/{chave[0]}", str(qtd)])
    linhas.append(["TOTAL", str(total)])

    _pdf_tabela(elems, cab, linhas, col_widths=[8*cm, 5*cm])
    doc.build(elems)


def gerar_pdf_arquivadas(registros, caminho: str, ano_filtro: int = None):
    from reportlab.platypus import SimpleDocTemplate, PageBreak
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import cm

    doc = SimpleDocTemplate(caminho, pagesize=landscape(A4),
                             leftMargin=2*cm, rightMargin=2*cm,
                             topMargin=2*cm, bottomMargin=2*cm)
    elems = []
    _pdf_titulo(elems,
                "RELATÓRIO: ARQUIVAMENTOS POR MÊS",
                "Base: Data de Arquivamento")

    arq_regs = [d for d in registros if _situacao_normalizada(d) == "arquivada"]
    conv_regs = [d for d in registros if _is_arquivada(d) and _situacao_normalizada(d) != "arquivada"]
    grupos_arq = dados_arquivadas_por_tipo(arq_regs)
    grupos_conv = dados_arquivadas_por_tipo(conv_regs)
    chaves = sorted(set(grupos_arq.keys()) | set(grupos_conv.keys()))
    if ano_filtro:
        chaves = [c for c in chaves if c[0] == ano_filtro]

    cab_arq = ["Mês/Ano", "Denúncias", "Com. Irreg.", "Representações", "Total"]
    cab_conv = ["Mês/Ano", "Denúncias", "Com. Irreg.", "Representações", "Total"]
    linhas_arq = []
    linhas_conv = []
    t_den_arq = t_ci_arq = t_rep_arq = t_den_conv = t_ci_conv = t_rep_conv = 0

    for chave in chaves:
        g = grupos_arq.get(chave, {"den": [], "ci": [], "rep": []})
        s = grupos_conv.get(chave, {"den": [], "ci": [], "rep": []})
        n_den, n_ci, n_rep = len(g["den"]), len(g["ci"]), len(g["rep"])
        n_den2, n_ci2, n_rep2 = len(s["den"]), len(s["ci"]), len(s["rep"])
        t_den_arq += n_den; t_ci_arq += n_ci; t_rep_arq += n_rep
        t_den_conv += n_den2; t_ci_conv += n_ci2; t_rep_conv += n_rep2
        linhas_arq.append([f"{MESES_PT[chave[1]-1]}/{chave[0]}",
                            str(n_den), str(n_ci), str(n_rep), str(n_den + n_ci + n_rep)])
        linhas_conv.append([f"{MESES_PT[chave[1]-1]}/{chave[0]}",
                             str(n_den2), str(n_ci2), str(n_rep2), str(n_den2 + n_ci2 + n_rep2)])

    linhas_arq.append(["TOTAL", str(t_den_arq), str(t_ci_arq), str(t_rep_arq), str(t_den_arq + t_ci_arq + t_rep_arq)])
    linhas_conv.append(["TOTAL", str(t_den_conv), str(t_ci_conv), str(t_rep_conv), str(t_den_conv + t_ci_conv + t_rep_conv)])

    _pdf_titulo(elems, "1. ARQUIVADAS", "")
    _pdf_tabela(elems, cab_arq, linhas_arq, col_widths=[3.8*cm, 2.6*cm, 2.6*cm, 2.9*cm, 2.4*cm])

    elems.append(PageBreak())

    _pdf_titulo(elems, "2. ARQUIVADAS CONVERTIDAS EM PROCESSO", "")
    _pdf_tabela(elems, cab_conv, linhas_conv, col_widths=[3.8*cm, 2.6*cm, 2.6*cm, 2.9*cm, 2.4*cm])

    doc.build(elems)


# ─── geração PPTX ─────────────────────────────────────────────────────────

def _pptx_hex(hex_str: str):
    from pptx.util import Pt
    from pptx.dml.color import RGBColor
    hex_str = hex_str.lstrip("#")
    return RGBColor(int(hex_str[0:2], 16), int(hex_str[2:4], 16), int(hex_str[4:6], 16))


def _adiciona_tabela_slide(pr, titulo, cabecalho_cols, linhas_dados, ano_filtro: int = None):
    from pptx.util import Inches, Pt
    from pptx.enum.text import PP_ALIGN

    pr.slide_width = Inches(13.33)
    pr.slide_height = Inches(7.5)

    blank_layout = pr.slide_layouts[6]  # blank
    slide = pr.slides.add_slide(blank_layout)
    shapes = slide.shapes

    # Título
    txBox = shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.33), Inches(0.7))
    tf = txBox.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = titulo
    run.font.bold = True
    run.font.size = Pt(18)
    p.alignment = PP_ALIGN.CENTER

    # Subtítulo data
    txSub = shapes.add_textbox(Inches(0.5), Inches(0.95), Inches(12.33), Inches(0.3))
    tf2 = txSub.text_frame
    p2 = tf2.paragraphs[0]
    r2 = p2.add_run()
    r2.text = f"Ano: {ano_filtro}" if ano_filtro else "Todos os anos"
    r2.font.size = Pt(9)
    p2.alignment = PP_ALIGN.CENTER

    # Tabela
    n_cols = len(cabecalho_cols)
    all_rows = [cabecalho_cols] + linhas_dados
    n_rows = len(all_rows)

    left = Inches(0.5)
    top = Inches(1.4)
    width = Inches(12.33)
    height = Inches(min(0.35 * n_rows + 0.1, 5.5))

    tbl = shapes.add_table(n_rows, n_cols, left, top, width, height).table

    col_w = width // n_cols
    for i in range(n_cols):
        tbl.columns[i].width = col_w

    for ri, row_data in enumerate(all_rows):
        is_header = ri == 0
        is_total = ri == len(all_rows) - 1
        for ci, val in enumerate(row_data):
            cell = tbl.cell(ri, ci)
            cell.text = str(val)
            tf = cell.text_frame
            tf.paragraphs[0].alignment = PP_ALIGN.CENTER if ci > 0 else PP_ALIGN.LEFT
            run = tf.paragraphs[0].runs[0] if tf.paragraphs[0].runs else tf.paragraphs[0].add_run()
            run.font.size = Pt(9 if not is_header else 10)
            run.font.bold = is_header or is_total

            fill = cell.fill
            fill.solid()
            if is_header:
                fill.fore_color.rgb = _pptx_hex("#1F4E79")
                run.font.color.rgb = _pptx_hex("#FFFFFF")
            elif is_total:
                fill.fore_color.rgb = _pptx_hex("#BDD7EE")
                run.font.color.rgb = _pptx_hex("#000000")
            else:
                fill.fore_color.rgb = _pptx_hex("#D9E1F2" if ri % 2 == 0 else "#FFFFFF")
                run.font.color.rgb = _pptx_hex("#000000")

    return pr


def gerar_pptx_quantitativo(registros, caminho: str, titulo_relatorio: str,
                              cabecalho_cols: list, linhas_dados: list,
                              ano_filtro: int = None):
    """Gera PPTX com um único slide quantitativo."""
    from pptx import Presentation
    pr = Presentation()
    _adiciona_tabela_slide(pr, titulo_relatorio, cabecalho_cols, linhas_dados, ano_filtro)
    pr.save(caminho)


def gerar_pptx_admissibilidade(registros, caminho: str, ano_filtro: int = None):
    grupos = dados_admissibilidade_den_rep(registros)
    chaves = sorted(grupos.keys())
    if ano_filtro:
        chaves = [c for c in chaves if c[0] == ano_filtro]

    cab = ["Mês/Ano", "Denúncias Admitidas", "Comunicações Admitidas", "Total"]
    linhas = []
    t_den = t_rep = 0
    for chave in chaves:
        regs = grupos[chave]
        n_den = sum(1 for d in regs if not _is_rep(d))
        n_rep = sum(1 for d in regs if _is_rep(d))
        t_den += n_den; t_rep += n_rep
        linhas.append([f"{MESES_PT[chave[1]-1]}/{chave[0]}", n_den, n_rep, n_den + n_rep])
    linhas.append(["TOTAL", t_den, t_rep, t_den + t_rep])

    gerar_pptx_quantitativo(
        registros, caminho,
        "ADMISSIBILIDADE DE DENÚNCIAS E COMUNICAÇÕES POR MÊS",
        cab, linhas, ano_filtro
    )


def gerar_pptx_ci(registros, caminho: str, ano_filtro: int = None):
    grupos = dados_ci_recebidas(registros)
    chaves = sorted(grupos.keys())
    if ano_filtro:
        chaves = [c for c in chaves if c[0] == ano_filtro]

    cab = ["Mês/Ano", "Qtd. Recebidas"]
    linhas = []
    total = 0
    for chave in chaves:
        qtd = len(grupos[chave])
        total += qtd
        linhas.append([f"{MESES_PT[chave[1]-1]}/{chave[0]}", qtd])
    linhas.append(["TOTAL", total])

    gerar_pptx_quantitativo(
        registros, caminho,
        "COMUNICAÇÕES DE IRREGULARIDADE RECEBIDAS POR MÊS",
        cab, linhas, ano_filtro
    )


def gerar_pptx_arquivadas(registros, caminho: str, ano_filtro: int = None):
    from pptx import Presentation

    arq_regs = [d for d in registros if _situacao_normalizada(d) == "arquivada"]
    conv_regs = [d for d in registros if _is_arquivada(d) and _situacao_normalizada(d) != "arquivada"]
    grupos_arq = dados_arquivadas_por_tipo(arq_regs)
    grupos_conv = dados_arquivadas_por_tipo(conv_regs)
    chaves = sorted(set(grupos_arq.keys()) | set(grupos_conv.keys()))
    if ano_filtro:
        chaves = [c for c in chaves if c[0] == ano_filtro]

    cab_arq = ["Mês/Ano", "Denúncias", "Com. Irreg.", "Representações", "Total"]
    cab_conv = ["Mês/Ano", "Denúncias", "Com. Irreg.", "Representações", "Total"]
    linhas_arq = []
    linhas_conv = []
    t_den_arq = t_ci_arq = t_rep_arq = t_den_conv = t_ci_conv = t_rep_conv = 0

    for chave in chaves:
        g = grupos_arq.get(chave, {"den": [], "ci": [], "rep": []})
        s = grupos_conv.get(chave, {"den": [], "ci": [], "rep": []})
        n_den, n_ci, n_rep = len(g["den"]), len(g["ci"]), len(g["rep"])
        n_den2, n_ci2, n_rep2 = len(s["den"]), len(s["ci"]), len(s["rep"])
        t_den_arq += n_den; t_ci_arq += n_ci; t_rep_arq += n_rep
        t_den_conv += n_den2; t_ci_conv += n_ci2; t_rep_conv += n_rep2
        linhas_arq.append([f"{MESES_PT[chave[1]-1]}/{chave[0]}",
                            str(n_den), str(n_ci), str(n_rep), str(n_den + n_ci + n_rep)])
        linhas_conv.append([f"{MESES_PT[chave[1]-1]}/{chave[0]}",
                             str(n_den2), str(n_ci2), str(n_rep2), str(n_den2 + n_ci2 + n_rep2)])

    linhas_arq.append(["TOTAL", str(t_den_arq), str(t_ci_arq), str(t_rep_arq), str(t_den_arq + t_ci_arq + t_rep_arq)])
    linhas_conv.append(["TOTAL", str(t_den_conv), str(t_ci_conv), str(t_rep_conv), str(t_den_conv + t_ci_conv + t_rep_conv)])

    pr = Presentation()
    _adiciona_tabela_slide(pr, "ARQUIVADAS", cab_arq, linhas_arq, ano_filtro)
    _adiciona_tabela_slide(pr, "ARQUIVADAS CONVERTIDAS EM PROCESSO", cab_conv, linhas_conv, ano_filtro)
    pr.save(caminho)