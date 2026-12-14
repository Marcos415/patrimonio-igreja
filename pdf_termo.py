from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT


def gerar_pdf_termo(nome_igreja: str, emprestimo: dict, itens: list) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=36,
        leftMargin=36,
        topMargin=36,
        bottomMargin=36
    )

    styles = getSampleStyleSheet()
    story = []

    title_style = ParagraphStyle(
        "CustomTitle",
        parent=styles["Heading1"],
        fontSize=14,
        leading=18,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#1F3864"),
        spaceAfter=4
    )

    subtitle_style = ParagraphStyle(
        "CustomSubtitle",
        parent=styles["Normal"],
        fontSize=10,
        leading=13,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#4A5568"),
        spaceAfter=14
    )

    section_style = ParagraphStyle(
        "SectionTitle",
        parent=styles["Heading2"],
        fontSize=10.5,
        leading=14,
        textColor=colors.HexColor("#1F3864"),
        spaceBefore=8,
        spaceAfter=6
    )

    body_style = ParagraphStyle(
        "BodyTextCustom",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        alignment=TA_LEFT,
        textColor=colors.HexColor("#1A202C")
    )

    story.append(Paragraph("TERMO DE EMPRÉSTIMO E RESPONSABILIDADE PATRIMONIAL", title_style))
    story.append(
        Paragraph(
            f"<b>{nome_igreja.upper()}</b> &nbsp;|&nbsp; Protocolo: <b>{emprestimo.get('protocolo', '')}</b>",
            subtitle_style
        )
    )

    story.append(Paragraph("1. DADOS DO SOLICITANTE E PRAZOS", section_style))
    dados_solicitante = [
        ["Solicitante:", emprestimo.get("solicitante_nome", ""), "CPF:", emprestimo.get("solicitante_cpf", "") or "Não informado"],
        ["Telefone / WhatsApp:", emprestimo.get("solicitante_telefone", "") or "Não informado", "Ministério:", emprestimo.get("ministerio", "") or "Não informado"],
        ["Data de Saída:", emprestimo.get("data_saida", ""), "Prev. Devolução:", emprestimo.get("data_prevista_retorno", "")],
        ["Finalidade / Evento:", Paragraph(emprestimo.get("finalidade", "") or "-", body_style), "Status:", emprestimo.get("status", "Em Aberto")]
    ]

    t_sol = Table(dados_solicitante, colWidths=[105, 165, 95, 158])
    t_sol.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EDF2F7")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#EDF2F7")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(t_sol)

    story.append(Paragraph("2. RELAÇÃO DE BENS E EQUIPAMENTOS RETIRADOS", section_style))
    tabela_itens = [["Código", "Descrição do Bem / Equipamento", "Qtd. / Faixa", "Estado Saída", "Conferido Volta"]]

    for it in itens:
        tabela_itens.append([
            it.get("codigo_pat", ""),
            Paragraph(it.get("descricao_bem", ""), body_style),
            it.get("qtd_detalhe", "1 un."),
            it.get("estado_saida", "Bom"),
            "[   ] OK   [   ] Obs."
        ])

    t_itens = Table(tabela_itens, colWidths=[68, 235, 78, 68, 74])
    t_itens.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3864")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7FAFC")]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(t_itens)

    if emprestimo.get("observacoes"):
        story.append(Spacer(1, 8))
        story.append(Paragraph(f"<b>Observações:</b> {emprestimo['observacoes']}", body_style))

    story.append(Paragraph("3. DECLARAÇÃO DE RESPONSABILIDADE", section_style))
    declaracao = (
        "Declaro ter recebido os bens acima relacionados nas condições informadas, assumindo total responsabilidade "
        "pela guarda, transporte, segurança e conservação até a efetiva devolução à Diretoria de Patrimônio da igreja. "
        "Comprometo-me a devolvê-los na data prevista e a comunicar imediatamente qualquer dano, avaria ou extravio "
        "ocorrido durante o período do empréstimo."
    )
    story.append(Paragraph(declaracao, body_style))
    story.append(Spacer(1, 24))

    assinaturas = [
        ["_________________________________________", "_________________________________________"],
        ["Assinatura do Solicitante", "Diretoria de Patrimônio (Autorização)"]
    ]
    t_ass = Table(assinaturas, colWidths=[260, 263])
    t_ass.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("TOPPADDING", (0, 1), (-1, 1), 4),
    ]))
    story.append(t_ass)

    story.append(Spacer(1, 18))

    story.append(Paragraph("4. CONFERÊNCIA DE DEVOLUÇÃO (PREENCHIMENTO EXCLUSIVO DO PATRIMÔNIO)", section_style))
    devolucao = [
        ["Data da Devolução Efetiva:", "____ / ____ / ________", "Visto do Recebedor:", "___________________________"],
        ["Observações na Devolução:", "", "", ""]
    ]
    t_dev = Table(devolucao, colWidths=[125, 115, 110, 173])
    t_dev.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#EDF2F7")),
        ("BACKGROUND", (2, 0), (2, 0), colors.HexColor("#EDF2F7")),
        ("BACKGROUND", (0, 1), (0, 1), colors.HexColor("#EDF2F7")),
        ("SPAN", (1, 1), (3, 1)),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
        ("PADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(t_dev)

    doc.build(story)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
