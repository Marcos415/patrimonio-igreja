import re
from datetime import datetime
from io import BytesIO
from typing import Optional

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _formatar_cnpj(cnpj: str) -> str:
    digitos = re.sub(r"\D", "", cnpj or "")
    if len(digitos) == 14:
        return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"
    return (cnpj or "").strip()


def _formatar_moeda(valor: float) -> str:
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def gerar_pdf_relatorio(
    nome_igreja: str,
    setor_responsavel: str,
    dados_relatorio: dict,
    dados_igreja: Optional[dict] = None,
) -> bytes:
    """Gera PDF paisagem A4 com resumo e linha do tempo (quem / o quê / quando)."""
    dados_igreja = dados_igreja or {}
    nome_exibicao = (dados_igreja.get("nome") or nome_igreja or "IEQ CRUVIANA").strip()
    cnpj_fmt = _formatar_cnpj(dados_igreja.get("cnpj", ""))
    pastor_titular = (dados_igreja.get("pastor_titular") or "").strip()
    cidade_uf = (dados_igreja.get("cidade_uf") or "").strip()
    setor = (setor_responsavel or "Diretoria de Patrimônio").strip()

    periodo = str(dados_relatorio.get("periodo") or "")
    entradas = dados_relatorio.get("entradas") or []
    saidas = dados_relatorio.get("saidas") or []
    devolucoes = dados_relatorio.get("devolucoes") or []
    movimentacoes = dados_relatorio.get("movimentacoes") or []

    soma_entradas = sum(float(x.get("valor_estimado") or 0.0) for x in entradas)

    buffer = BytesIO()
    page_w, _ = landscape(A4)
    margin_x = 24
    margin_y = 22

    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=margin_x,
        rightMargin=margin_x,
        topMargin=margin_y,
        bottomMargin=margin_y,
    )

    largura_util = page_w - (2 * margin_x)
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "RelTitle",
        parent=styles["Heading1"],
        fontSize=13.5,
        leading=17,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#1F3864"),
        spaceAfter=2,
    )
    meta_style = ParagraphStyle(
        "RelMeta",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11.5,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#334155"),
        spaceAfter=10,
    )
    cell_style = ParagraphStyle(
        "RelCell",
        parent=styles["Normal"],
        fontSize=7.6,
        leading=10,
        alignment=TA_LEFT,
        textColor=colors.HexColor("#0F172A"),
        wordWrap="CJK",
    )
    cell_right = ParagraphStyle(
        "RelCellRight",
        parent=cell_style,
        alignment=TA_RIGHT,
    )
    footer_style = ParagraphStyle(
        "RelFooter",
        parent=styles["Normal"],
        fontSize=7.8,
        leading=10,
        alignment=TA_LEFT,
        textColor=colors.HexColor("#64748B"),
    )

    story = []
    story.append(Paragraph("RELATÓRIO CONSOLIDADO DE MOVIMENTAÇÃO PATRIMONIAL", title_style))

    partes_meta = [f"<b>{nome_exibicao.upper()}</b>", f"Período: <b>{periodo}</b>", f"Setor: {setor}"]
    if cnpj_fmt:
        partes_meta.append(f"CNPJ: {cnpj_fmt}")
    if pastor_titular:
        partes_meta.append(f"Pastor Titular: {pastor_titular}")
    if cidade_uf:
        partes_meta.append(cidade_uf)
    story.append(Paragraph(" &nbsp;|&nbsp; ".join(partes_meta), meta_style))

    resumo_data = [
        ["Entradas de Bens", "Empréstimos (Saídas)", "Devoluções (Retornos)", "Valor Total Entradas"],
        [str(len(entradas)), str(len(saidas)), str(len(devolucoes)), _formatar_moeda(soma_entradas)],
    ]
    t_res = Table(resumo_data, colWidths=[largura_util / 4] * 4)
    t_res.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EDF2F7")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1F3864")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8.5),
        ("FONTSIZE", (0, 1), (-1, 1), 11),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(t_res)
    story.append(Spacer(1, 10))

    tabela_mov = [[
        "Data",
        "Tipo",
        "Cód. / Prot.",
        "Quem",
        "Descrição / Itens",
        "Local / Finalidade / Obs.",
        "Valor",
        "Status",
    ]]

    for m in movimentacoes:
        valor_num = float(m.get("valor_estimado") or 0.0)
        tabela_mov.append([
            Paragraph(str(m.get("data") or "-"), cell_style),
            Paragraph(str(m.get("tipo") or "-"), cell_style),
            Paragraph(str(m.get("protocolo_ou_pat") or "-"), cell_style),
            Paragraph(str(m.get("quem") or "-"), cell_style),
            Paragraph(str(m.get("detalhe") or "-"), cell_style),
            Paragraph(str(m.get("origem_ou_destino") or "-"), cell_style),
            Paragraph(_formatar_moeda(valor_num) if valor_num > 0 else "-", cell_right),
            Paragraph(str(m.get("status") or "-"), cell_style),
        ])

    if len(tabela_mov) == 1:
        tabela_mov.append([
            Paragraph("-", cell_style),
            Paragraph("Sem movimentações", cell_style),
            Paragraph("-", cell_style),
            Paragraph(f"Nenhum registro encontrado para {periodo}.", cell_style),
            Paragraph("-", cell_style),
            Paragraph("-", cell_style),
            Paragraph("-", cell_right),
            Paragraph("-", cell_style),
        ])

    # Soma proporcional exata para largura_util (8 colunas com espaço digno para Status)
    pesos = [68, 96, 86, 165, 175, 118, 68, 64]
    soma_pesos = sum(pesos)
    col_widths = [largura_util * (p / soma_pesos) for p in pesos]

    t_mov = Table(tabela_mov, colWidths=col_widths, repeatRows=1)
    t_mov.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3864")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8.0),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t_mov)

    story.append(Spacer(1, 10))
    emissao = datetime.now().strftime("%d/%m/%Y %H:%M")
    story.append(Paragraph(f"Emitido em {emissao} • {nome_exibicao} — {setor}", footer_style))

    doc.build(story)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes