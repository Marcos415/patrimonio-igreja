import re
from io import BytesIO
from typing import Optional
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT


def _formatar_cnpj(cnpj: str) -> str:
    digitos = re.sub(r"\D", "", cnpj or "")
    if len(digitos) == 14:
        return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"
    return (cnpj or "").strip()


def _fallback_secrets_igreja() -> dict:
    """Tenta ler [igreja] do st.secrets apenas se o app.py não enviou dados_igreja."""
    try:
        import streamlit as st
        raw = st.secrets.get("igreja", {})
        if isinstance(raw, dict):
            return dict(raw)
        return {k: raw[k] for k in raw.keys()}
    except Exception:
        return {}


def _estimar_spacer_inferior(
    altura_util: float,
    qtd_itens: int,
    tem_meta: bool,
    tem_obs: bool,
    tem_pastor: bool,
) -> float:
    """Calcula um Spacer seguro para empurrar assinaturas e devolução para perto da base."""
    usado = 62.0  # Título + subtítulo
    if tem_meta:
        usado += 22.0
    usado += 135.0  # Seção 1
    usado += 36.0 + max(1, qtd_itens) * 28.0  # Seção 2
    if tem_obs:
        usado += 26.0
    usado += 82.0  # Seção 3 (título + declaração)

    bloco_final = 96.0 + (44.0 if tem_pastor else 0.0) + 88.0  # Assinaturas + Seção 4
    sobra = altura_util - (usado + bloco_final)

    # Limita entre 24pt e 115pt para evitar quebra acidental para página 2
    return max(24.0, min(115.0, sobra - 10.0))


def gerar_pdf_termo(
    nome_igreja: str,
    emprestimo: dict,
    itens: list,
    dados_igreja: Optional[dict] = None,
    responsavel_setor: Optional[str] = None,
) -> bytes:
    if isinstance(dados_igreja, str):
        if not responsavel_setor:
            responsavel_setor = dados_igreja
        dados_igreja = {}
    elif not isinstance(dados_igreja, dict):
        dados_igreja = {}

    secrets_igreja = _fallback_secrets_igreja()
    dados_mesclados = {**secrets_igreja, **dados_igreja}

    nome_exibicao = (dados_mesclados.get("nome") or nome_igreja or "").strip()
    cnpj_fmt = _formatar_cnpj(dados_mesclados.get("cnpj", ""))
    pastor_titular = (dados_mesclados.get("pastor_titular") or "").strip()
    cidade_uf = (dados_mesclados.get("cidade_uf") or "").strip()
    setor_texto = (responsavel_setor or "Diretoria de Patrimônio").strip()

    buffer = BytesIO()
    page_w, page_h = A4
    margin_x = 30
    margin_top = 18
    margin_bottom = 14  # Bem próximo da borda inferior sem cortar na impressão

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=margin_x,
        leftMargin=margin_x,
        topMargin=margin_top,
        bottomMargin=margin_bottom,
    )

    largura_util = page_w - (2 * margin_x)
    altura_util = page_h - margin_top - margin_bottom
    styles = getSampleStyleSheet()
    story = []

    title_style = ParagraphStyle(
        "CustomTitle",
        parent=styles["Heading1"],
        fontSize=13,
        leading=16,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#1F3864"),
        spaceAfter=2,
    )
    subtitle_style = ParagraphStyle(
        "CustomSubtitle",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=12,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#4A5568"),
        spaceAfter=3,
    )
    meta_style = ParagraphStyle(
        "MetaInstitucional",
        parent=styles["Normal"],
        fontSize=8.3,
        leading=11,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#2D3748"),
        spaceAfter=8,
    )
    section_style = ParagraphStyle(
        "SectionTitle",
        parent=styles["Heading2"],
        fontSize=9.8,
        leading=12.5,
        textColor=colors.HexColor("#1F3864"),
        spaceBefore=5,
        spaceAfter=3,
    )
    body_style = ParagraphStyle(
        "BodyTextCustom",
        parent=styles["Normal"],
        fontSize=8.8,
        leading=12,
        alignment=TA_LEFT,
        textColor=colors.HexColor("#1A202C"),
    )

    # Cabeçalho institucional
    story.append(Paragraph("TERMO DE EMPRÉSTIMO E RESPONSABILIDADE PATRIMONIAL", title_style))
    story.append(
        Paragraph(
            f"<b>{nome_exibicao.upper()}</b> &nbsp;|&nbsp; Protocolo: <b>{emprestimo.get('protocolo', '')}</b>",
            subtitle_style,
        )
    )

    partes_meta = []
    if cnpj_fmt:
        partes_meta.append(f"<b>CNPJ:</b> {cnpj_fmt}")
    if pastor_titular:
        partes_meta.append(f"<b>Pastor Titular:</b> {pastor_titular}")
    if cidade_uf:
        partes_meta.append(f"<b>Local:</b> {cidade_uf}")
    if partes_meta:
        story.append(Paragraph(" &nbsp;|&nbsp; ".join(partes_meta), meta_style))

    # 1. Dados do solicitante
    story.append(Paragraph("1. DADOS DO SOLICITANTE E PRAZOS", section_style))
    dados_solicitante = [
        ["Solicitante:", emprestimo.get("solicitante_nome", ""), "CPF:", emprestimo.get("solicitante_cpf", "") or "Não informado"],
        ["Telefone / WhatsApp:", emprestimo.get("solicitante_telefone", "") or "Não informado", "Ministério:", emprestimo.get("ministerio", "") or "Não informado"],
        ["Data de Saída:", emprestimo.get("data_saida", ""), "Prev. Devolução:", emprestimo.get("data_prevista_retorno", "")],
        ["Finalidade / Evento:", Paragraph(emprestimo.get("finalidade", "") or "-", body_style), "Status:", emprestimo.get("status", "Em Aberto")],
    ]
    t_sol = Table(dados_solicitante, colWidths=[108, 168, 94, 165])
    t_sol.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EDF2F7")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#EDF2F7")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.6),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("PADDING", (0, 0), (-1, -1), 4.5),
    ]))
    story.append(t_sol)

    # 2. Relação de bens
    story.append(Paragraph("2. RELAÇÃO DE BENS E EQUIPAMENTOS RETIRADOS", section_style))
    tabela_itens = [["Código", "Descrição do Bem / Equipamento", "Qtd. / Faixa", "Estado Saída", "Conferido Volta"]]
    for it in itens:
        tabela_itens.append([
            it.get("codigo_pat", ""),
            Paragraph(it.get("descricao_bem", ""), body_style),
            it.get("qtd_detalhe", "1 un."),
            it.get("estado_saida", "Bom"),
            Paragraph("<nobr>[ ] OK &nbsp;[ ] Obs.</nobr>", body_style),
        ])

    t_itens = Table(tabela_itens, colWidths=[66, 228, 78, 66, 97])
    t_itens.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3864")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.3),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7FAFC")]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("PADDING", (0, 0), (-1, -1), 4.5),
    ]))
    story.append(t_itens)

    tem_obs = bool(emprestimo.get("observacoes"))
    if tem_obs:
        story.append(Spacer(1, 5))
        story.append(Paragraph(f"<b>Observações:</b> {emprestimo['observacoes']}", body_style))

    # 3. Declaração de responsabilidade
    story.append(Paragraph("3. DECLARAÇÃO DE RESPONSABILIDADE", section_style))
    ref_inst = nome_exibicao or "da igreja"
    if cnpj_fmt:
        ref_inst = f"{ref_inst} (CNPJ {cnpj_fmt})"
    declaracao = (
        f"Declaro ter recebido os bens acima relacionados nas condições informadas, assumindo total responsabilidade "
        f"pela guarda, transporte, segurança e conservação até a efetiva devolução à {setor_texto} de {ref_inst}. "
        f"Comprometo-me a devolvê-los na data prevista e a comunicar imediatamente qualquer dano, avaria ou extravio "
        f"ocorrido durante o período do empréstimo."
    )
    story.append(Paragraph(declaracao, body_style))

    # Empurra o bloco de assinaturas mais para perto da borda inferior
    espaco_assinaturas = _estimar_spacer_inferior(
        altura_util=altura_util,
        qtd_itens=len(itens or []),
        tem_meta=bool(partes_meta),
        tem_obs=tem_obs,
        tem_pastor=bool(pastor_titular),
    )
    story.append(Spacer(1, espaco_assinaturas))

    assinaturas = [
        ["_________________________________________", "_________________________________________"],
        ["Assinatura do Solicitante", f"{setor_texto} (Autorização)"],
    ]
    t_ass = Table(assinaturas, colWidths=[largura_util / 2, largura_util / 2])
    t_ass.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.7),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("TOPPADDING", (0, 1), (-1, 1), 3),
    ]))
    story.append(t_ass)

    if pastor_titular:
        story.append(Spacer(1, 16))
        t_pastor = Table(
            [
                ["_________________________________________________"],
                [f"{pastor_titular} — Pastor Titular"],
            ],
            colWidths=[largura_util],
        )
        t_pastor.setStyle(TableStyle([
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.7),
            ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
            ("TOPPADDING", (0, 1), (-1, 1), 3),
        ]))
        story.append(t_pastor)

    # 4. Conferência de devolução rente ao rodapé
    story.append(Spacer(1, 12))
    story.append(Paragraph("4. CONFERÊNCIA DE DEVOLUÇÃO (PREENCHIMENTO EXCLUSIVO DO PATRIMÔNIO)", section_style))
    devolucao = [
        ["Data da Devolução Efetiva:", "____ / ____ / ________", "Visto do Recebedor:", "___________________________"],
        ["Observações na Devolução:", "", "", ""],
    ]
    t_dev = Table(devolucao, colWidths=[128, 116, 112, 179])
    t_dev.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#EDF2F7")),
        ("BACKGROUND", (2, 0), (2, 0), colors.HexColor("#EDF2F7")),
        ("BACKGROUND", (0, 1), (0, 1), colors.HexColor("#EDF2F7")),
        ("SPAN", (1, 1), (3, 1)),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.2),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
        ("PADDING", (0, 0), (-1, -1), 5.5),
    ]))
    story.append(t_dev)

    doc.build(story)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
