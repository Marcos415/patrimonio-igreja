from io import BytesIO
from datetime import datetime, date
import inspect
import pandas as pd
import streamlit as st

from database import (
    init_db,
    proximo_codigo_pat,
    listar_bens,
    buscar_bem_por_codigo,
    cadastrar_bem,
    atualizar_bem_e_baixa,
    criar_emprestimo,
    listar_emprestimos,
    concluir_devolucao,
)
from pdf_termo import gerar_pdf_termo

# ==============================================================================
# 1. CONFIGURAÇÃO INICIAL E BANCO DE DADOS
# ==============================================================================
st.set_page_config(
    page_title="Patrimônio Igreja",
    page_icon="🏛️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Garante que as tabelas existem no Neon/PostgreSQL antes de renderizar a UI
init_db()


def _obter_dados_igreja_secrets() -> dict:
    """Lê os dados institucionais de st.secrets['igreja'] com fallback seguro."""
    try:
        raw = st.secrets.get("igreja", {})
        if isinstance(raw, dict):
            return dict(raw)
        return {k: raw[k] for k in raw.keys()}
    except Exception:
        return {}


def _gerar_pdf_com_setor(
    nome_igreja_val: str,
    setor_val: str,
    cabecalho_val: dict,
    itens_val: list,
    dados_igreja_val: dict | None = None,
) -> bytes:
    """Chama gerar_pdf_termo de forma compatível com assinaturas antigas e novas."""
    sig = inspect.signature(gerar_pdf_termo)
    params = sig.parameters
    dados_inst = dict(dados_igreja_val or {})
    if nome_igreja_val and not dados_inst.get("nome"):
        dados_inst["nome"] = nome_igreja_val

    if "dados_igreja" in params:
        try:
            if "responsavel_setor" in params:
                return gerar_pdf_termo(
                    nome_igreja_val,
                    cabecalho_val,
                    itens_val,
                    responsavel_setor=setor_val,
                    dados_igreja=dados_inst,
                )
            return gerar_pdf_termo(
                nome_igreja_val,
                cabecalho_val,
                itens_val,
                dados_igreja=dados_inst,
            )
        except TypeError:
            pass

    if "responsavel_setor" in params:
        return gerar_pdf_termo(nome_igreja_val, cabecalho_val, itens_val, responsavel_setor=setor_val)
    if "setor_responsavel" in params:
        return gerar_pdf_termo(nome_igreja_val, cabecalho_val, itens_val, setor_responsavel=setor_val)
    if len(params) >= 4:
        try:
            return gerar_pdf_termo(nome_igreja_val, cabecalho_val, itens_val, setor_val)
        except TypeError:
            pass
    return gerar_pdf_termo(nome_igreja_val, cabecalho_val, itens_val)


# Constantes de domínio do inventário
CATEGORIAS = [
    "Som e Mídia",
    "Instrumentos Musicais",
    "Mobiliário",
    "Climatização",
    "Cozinha",
    "Depósito / Serviços",
    "TI e Escritório",
    "Imóvel e Estrutura",
    "Outros",
]

ESTADOS = ["Ótimo", "Bom", "Regular", "Ruim", "Baixado"]
ORIGENS = ["Compra", "Doação", "Comodato / Terceiros"]

# ==============================================================================
# 2. ESTILOS VISUAIS (CSS)
# ==============================================================================
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    }

    .stApp {
        background-color: #F4F6F9;
        color: #1E293B;
    }

    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #1F3864 0%, #152646 100%);
        border-right: 1px solid #162849;
    }

    section[data-testid="stSidebar"] * {
        color: #F8FAFC !important;
    }

    section[data-testid="stSidebar"] [data-baseweb="input"],
    section[data-testid="stSidebar"] [data-baseweb="input"] > div,
    section[data-testid="stSidebar"] [data-baseweb="base-input"] {
        background-color: #FFFFFF !important;
        color: #1E293B !important;
        border: 1px solid #CBD5E1 !important;
        border-radius: 8px !important;
    }

    section[data-testid="stSidebar"] .stTextInput input {
        background-color: #FFFFFF !important;
        color: #1E293B !important;
        -webkit-text-fill-color: #1E293B !important;
        caret-color: #1F3864 !important;
        border: none !important;
        border-radius: 8px !important;
        font-weight: 500 !important;
    }

    section[data-testid="stSidebar"] .stTextInput input::placeholder {
        color: #64748B !important;
        -webkit-text-fill-color: #64748B !important;
        opacity: 1 !important;
    }

    section[data-testid="stSidebar"] div[role="radiogroup"] > label {
        background-color: transparent;
        border-radius: 8px;
        padding: 8px 12px;
        margin-bottom: 4px;
        transition: all 0.18s ease;
    }

    section[data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
        background-color: rgba(255, 255, 255, 0.10);
    }

    .top-header-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-left: 5px solid #C59B27;
        border-radius: 12px;
        padding: 18px 22px;
        margin-bottom: 18px;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
    }

    .top-header-title {
        font-size: 1.55rem;
        font-weight: 700;
        color: #1F3864;
        margin: 0;
        line-height: 1.25;
    }

    .top-header-sub {
        font-size: 0.88rem;
        color: #64748B;
        margin-top: 4px;
    }

    .kpi-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 16px 18px;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
        height: 100%;
    }

    .kpi-label {
        font-size: 0.80rem;
        font-weight: 600;
        color: #64748B;
        text-transform: uppercase;
        letter-spacing: 0.04em;
    }

    .kpi-value {
        font-size: 1.65rem;
        font-weight: 700;
        color: #1F3864;
        margin: 6px 0 4px 0;
        line-height: 1.15;
    }

    .kpi-hint {
        font-size: 0.78rem;
        color: #64748B;
    }

    .section-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 18px 20px;
        margin-bottom: 16px;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
    }

    .section-title {
        font-size: 1.05rem;
        font-weight: 700;
        color: #1F3864;
        margin-bottom: 10px;
    }

    .stButton > button, .stDownloadButton > button {
        border-radius: 8px;
        font-weight: 600;
        border: 1px solid #1F3864;
        transition: all 0.15s ease;
    }

    .stButton > button[kind="primaryFormSubmit"],
    .stFormSubmitButton > button {
        background-color: #1F3864 !important;
        color: #FFFFFF !important;
        border: none !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
    }

    .stFormSubmitButton > button:hover {
        background-color: #162849 !important;
    }

    .sidebar-footer {
        margin-top: 24px;
        padding-top: 14px;
        border-top: 1px solid rgba(255, 255, 255, 0.16);
        font-size: 0.80rem;
        color: #CBD5E1 !important;
    }
</style>
""", unsafe_allow_html=True)

# ==============================================================================
# 3. FUNÇÕES AUXILIARES DE INTERFACE
# ==============================================================================
def formatar_moeda(valor: float) -> str:
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def render_header(titulo: str, subtitulo: str):
    st.markdown(
        f"""
        <div class="top-header-card">
            <div class="top-header-title">{titulo}</div>
            <div class="top-header-sub">{subtitulo}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi(label: str, valor: str, hint: str, accent_color: str = "#1F3864"):
    st.markdown(
        f"""
        <div class="kpi-card" style="border-top: 4px solid {accent_color};">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value" style="color: {accent_color};">{valor}</div>
            <div class="kpi-hint">{hint}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def estilizar_dataframe_situacao(df_view: pd.DataFrame):
    def _cor_situacao(val):
        if val == "Disponível":
            return "background-color: #DCFCE7; color: #166534; font-weight: 600;"
        if val == "Emprestado":
            return "background-color: #FEF3C7; color: #92400E; font-weight: 600;"
        if val == "Baixado":
            return "background-color: #FEE2E2; color: #991B1B; font-weight: 600;"
        return ""

    styled = df_view.style.format({"valor_estimado": lambda x: formatar_moeda(float(x or 0.0))})
    if "status_disponibilidade" in df_view.columns:
        styled = styled.map(_cor_situacao, subset=["status_disponibilidade"])
    return styled


# ==============================================================================
# 4. BARRA LATERAL, IDENTIDADE INSTITUCIONAL E NAVEGAÇÃO
# ==============================================================================
igreja_secrets = _obter_dados_igreja_secrets()

st.sidebar.markdown("### 🏛️ Patrimônio")
nome_igreja = st.sidebar.text_input(
    "Instituição / Igreja",
    value=str(igreja_secrets.get("nome") or "IEQ CRUVIANA"),
)
responsavel_setor = st.sidebar.text_input(
    "Setor / Responsável",
    value=str(igreja_secrets.get("setor_responsavel") or "Diretoria de Patrimônio"),
)

# Consolida os dados institucionais para envio ao gerador de PDF
dados_igreja_ativos = {
    "nome": nome_igreja,
    "cnpj": str(igreja_secrets.get("cnpj") or ""),
    "pastor_titular": str(igreja_secrets.get("pastor_titular") or ""),
    "cidade_uf": str(igreja_secrets.get("cidade_uf") or ""),
}

menu = st.sidebar.radio(
    "Navegação",
    [
        "📊 Painel Geral",
        "📦 Inventário & Cadastro",
        "🤝 Empréstimos (Gerar PDF)",
        "📥 Devoluções & Histórico",
    ],
)

meses_pt = {
    1: "Janeiro", 2: "Fevereiro", 3: "Março", 4: "Abril",
    5: "Maio", 6: "Junho", 7: "Julho", 8: "Agosto",
    9: "Setembro", 10: "Outubro", 11: "Novembro", 12: "Dezembro"
}
agora = datetime.now()
referencia_mes = f"{meses_pt.get(agora.month, '')} de {agora.year}"

linha_pastor = (
    f"<div>Pastor Titular: {dados_igreja_ativos['pastor_titular']}</div>"
    if dados_igreja_ativos["pastor_titular"]
    else ""
)
st.sidebar.markdown(
    f"""
    <div class="sidebar-footer">
        <div><strong>{nome_igreja}</strong></div>
        <div>{responsavel_setor}</div>
        {linha_pastor}
        <div>Referência: {referencia_mes}</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# ==============================================================================
# 5. MÓDULO: PAINEL GERAL (KPIs E RESUMO)
# ==============================================================================
if menu == "📊 Painel Geral":
    render_header(
        "📊 Painel Geral do Patrimônio",
        f"Instituição: {nome_igreja} &nbsp;•&nbsp; {responsavel_setor} &nbsp;•&nbsp; {referencia_mes}",
    )

    bens = listar_bens(apenas_disponiveis=False)
    emprestimos = listar_emprestimos()

    total_itens = len(bens)
    baixados = sum(1 for b in bens if b["estado"] == "Baixado" or b["status_disponibilidade"] == "Baixado")
    disponiveis = sum(1 for b in bens if b["status_disponibilidade"] == "Disponível" and b["estado"] != "Baixado")
    emprestados = sum(1 for b in bens if b["status_disponibilidade"] == "Emprestado")
    valor_ativo = sum(float(b.get("valor_estimado") or 0.0) for b in bens if b["estado"] != "Baixado")
    termos_abertos = sum(1 for e in emprestimos if e["status"] == "Em Aberto")

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        render_kpi("Total Cadastrado", str(total_itens), "Registros no inventário", "#1F3864")
    with c2:
        render_kpi("Disponíveis", str(disponiveis), "Prontos para uso interno", "#15803D")
    with c3:
        render_kpi("Emprestados", str(emprestados), "Com termo de responsabilidade", "#B45309")
    with c4:
        render_kpi("Baixados", str(baixados), "Inservíveis ou descartados", "#B91C1C")
    with c5:
        render_kpi("Valor Ativo", formatar_moeda(valor_ativo), "Excluindo itens baixados", "#C59B27")

    st.markdown("<br>", unsafe_allow_html=True)

    if termos_abertos > 0:
        st.warning(f"Existem **{termos_abertos}** termo(s) de empréstimo em aberto aguardando devolução.")

    st.markdown('<div class="section-card"><div class="section-title">Resumo por Categoria</div>', unsafe_allow_html=True)
    if bens:
        df_bens = pd.DataFrame(bens)
        resumo_cat = df_bens.groupby("categoria", as_index=False).agg(
            Quantidade=("id", "count"),
            Disponiveis=("status_disponibilidade", lambda s: sum(1 for x in s if x == "Disponível")),
            Emprestados=("status_disponibilidade", lambda s: sum(1 for x in s if x == "Emprestado")),
            Baixados=("estado", lambda s: sum(1 for x in s if x == "Baixado")),
            Valor_Estimado=("valor_estimado", "sum"),
        )
        st.dataframe(
            resumo_cat.style.format({"Valor_Estimado": lambda x: formatar_moeda(float(x or 0.0))}),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("Nenhum bem cadastrado ainda.")
    st.markdown("</div>", unsafe_allow_html=True)

# ==============================================================================
# 6. MÓDULO: INVENTÁRIO, CADASTRO, BAIXA E EXPORTAÇÃO EXCEL
# ==============================================================================
elif menu == "📦 Inventário & Cadastro":
    render_header(
        "📦 Inventário & Cadastro de Bens",
        f"Gestão, Tombamento e Controle Patrimonial &nbsp;•&nbsp; {nome_igreja}",
    )

    aba_cadastro, aba_baixa_edicao = st.tabs([
        "➕ Cadastrar Novo Bem / Lote",
        "🛠️ Dar Baixa / Editar Item Já Cadastrado",
    ])

    # 6.1 Formulário de novo cadastro
    with aba_cadastro:
        st.markdown('<div class="section-card"><div class="section-title">Cadastrar Novo Bem / Lote</div>', unsafe_allow_html=True)
        with st.form("form_cadastro_bem", clear_on_submit=True):
            col1, col2, col3 = st.columns(3)
            codigo_sugerido = proximo_codigo_pat()
            codigo_pat = col1.text_input("Código (Etiqueta)*", value=codigo_sugerido)
            categoria = col2.selectbox("Categoria*", CATEGORIAS)
            estado = col3.selectbox("Estado de Conservação", ESTADOS, index=1)

            descricao = st.text_input("Descrição Detalhada do Bem ou Lote*")

            col4, col5, col6 = st.columns(3)
            marca_modelo = col4.text_input("Marca / Modelo")
            numero_serie = col5.text_input("Nº de Série")
            localizacao = col6.text_input("Localização Atual", placeholder="Ex.: Sala de Som, Nave, Cozinha")

            col7, col8, col9 = st.columns(3)
            origem = col7.selectbox("Origem", ORIGENS)
            data_entrada = col8.date_input("Data de Entrada", value=date.today())
            valor_estimado = col9.number_input("Valor Estimado (R$)", min_value=0.0, step=50.0, format="%.2f")

            col10, col11 = st.columns(2)
            responsavel = col10.text_input("Ministério / Responsável pela Guarda")
            doc_nuvem_ref = col11.text_input(
                "Link / Ref. Documento na Nuvem (NF, Doação, Manual)",
                placeholder="Ex.: https://drive.google.com/... ou NF 10482 / 2026",
            )

            observacoes = st.text_input("Observações")
            motivo_baixa_novo = st.text_input(
                "Motivo da baixa (se escolher Estado = Baixado)",
                placeholder="Ex.: Queimado sem conserto, doado, descartado",
            )

            submitted = st.form_submit_button("💾 Salvar no Inventário", use_container_width=True)
            if submitted:
                if not codigo_pat.strip() or not descricao.strip():
                    st.error("Preencha pelo menos o **Código** e a **Descrição do Bem**.")
                else:
                    ok, msg = cadastrar_bem({
                        "codigo_pat": codigo_pat,
                        "categoria": categoria,
                        "descricao": descricao,
                        "marca_modelo": marca_modelo,
                        "numero_serie": numero_serie,
                        "localizacao": localizacao,
                        "estado": estado,
                        "origem": origem,
                        "data_entrada": data_entrada.strftime("%Y-%m-%d"),
                        "valor_estimado": valor_estimado,
                        "responsavel": responsavel,
                        "doc_nuvem_ref": doc_nuvem_ref,
                        "observacoes": observacoes,
                        "motivo_baixa": motivo_baixa_novo,
                    })
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)
        st.markdown("</div>", unsafe_allow_html=True)

    # 6.2 Edição, baixa e reativação de item existente
    with aba_baixa_edicao:
        st.markdown('<div class="section-card"><div class="section-title">Dar Baixa ou Editar Item Já Cadastrado</div>', unsafe_allow_html=True)
        st.caption("Selecione um item já cadastrado pela numeração PAT para dar baixa ou atualizar os dados.")
        todos_bens = listar_bens(apenas_disponiveis=False)
        if not todos_bens:
            st.info("Nenhum bem cadastrado para dar baixa ou editar.")
        else:
            opcoes_itens = {
                f"{b['codigo_pat']} — {b['descricao']} [{b['estado']} | {b['status_disponibilidade']}]": b
                for b in todos_bens
            }
            item_escolhido_label = st.selectbox(
                "Selecione o item pela numeração / descrição",
                options=list(opcoes_itens.keys()),
            )
            bem_sel = opcoes_itens[item_escolhido_label]

            with st.form(f"form_editar_bem_{bem_sel['id']}"):
                c1, c2, c3 = st.columns(3)
                ed_codigo = c1.text_input("Numeração (Código PAT)*", value=bem_sel["codigo_pat"])
                ed_categoria = c2.selectbox(
                    "Categoria*",
                    CATEGORIAS,
                    index=CATEGORIAS.index(bem_sel["categoria"]) if bem_sel["categoria"] in CATEGORIAS else 0,
                )
                ed_estado = c3.selectbox(
                    "Estado de Conservação",
                    ESTADOS,
                    index=ESTADOS.index(bem_sel["estado"]) if bem_sel["estado"] in ESTADOS else 1,
                )

                ed_descricao = st.text_input("Descrição Detalhada*", value=bem_sel["descricao"])

                c4, c5, c6 = st.columns(3)
                ed_marca = c4.text_input("Marca / Modelo", value=bem_sel.get("marca_modelo") or "")
                ed_serie = c5.text_input("Nº de Série", value=bem_sel.get("numero_serie") or "")
                ed_local = c6.text_input("Localização Atual", value=bem_sel.get("localizacao") or "")

                c7, c8, c9 = st.columns(3)
                ed_origem = c7.selectbox(
                    "Origem",
                    ORIGENS,
                    index=ORIGENS.index(bem_sel["origem"]) if bem_sel.get("origem") in ORIGENS else 0,
                )
                ed_valor = c8.number_input(
                    "Valor Estimado (R$)",
                    min_value=0.0,
                    step=50.0,
                    value=float(bem_sel.get("valor_estimado") or 0.0),
                    format="%.2f",
                )
                ed_resp = c9.text_input("Responsável / Ministério", value=bem_sel.get("responsavel") or "")

                ed_doc_nuvem = st.text_input(
                    "Link / Ref. Documento na Nuvem (NF, Doação, Manual)",
                    value=bem_sel.get("doc_nuvem_ref") or "",
                    placeholder="Ex.: https://drive.google.com/... ou NF 10482 / 2026",
                )
                ed_obs = st.text_input("Observações", value=bem_sel.get("observacoes") or "")
                ed_motivo_baixa = st.text_input(
                    "Motivo da Baixa (obrigatório ao dar baixa)",
                    value=bem_sel.get("motivo_baixa") or "",
                    placeholder="Ex.: Danificado sem reparo, cadeira quebrada, doado",
                )

                col_b1, col_b2, col_b3 = st.columns(3)
                btn_salvar_ed = col_b1.form_submit_button("💾 Salvar Alterações", use_container_width=True)
                btn_dar_baixa = col_b2.form_submit_button("🗑️ Dar Baixa Neste Item", use_container_width=True)
                btn_reativar = col_b3.form_submit_button("♻️ Reativar Item", use_container_width=True)

                dados_ed = {
                    "codigo_pat": ed_codigo,
                    "categoria": ed_categoria,
                    "descricao": ed_descricao,
                    "marca_modelo": ed_marca,
                    "numero_serie": ed_serie,
                    "localizacao": ed_local,
                    "estado": ed_estado,
                    "origem": ed_origem,
                    "valor_estimado": ed_valor,
                    "responsavel": ed_resp,
                    "doc_nuvem_ref": ed_doc_nuvem,
                    "observacoes": ed_obs,
                }

                if btn_salvar_ed:
                    if not ed_codigo.strip() or not ed_descricao.strip():
                        st.error("Código e Descrição são obrigatórios.")
                    else:
                        ok, msg = atualizar_bem_e_baixa(
                            bem_sel["id"],
                            dados_ed,
                            dar_baixa=(ed_estado == "Baixado"),
                            motivo_baixa=ed_motivo_baixa,
                        )
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

                if btn_dar_baixa:
                    if not ed_motivo_baixa.strip():
                        st.error("Informe o **Motivo da Baixa** antes de confirmar.")
                    else:
                        ok, msg = atualizar_bem_e_baixa(
                            bem_sel["id"],
                            dados_ed,
                            dar_baixa=True,
                            motivo_baixa=ed_motivo_baixa,
                        )
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

                if btn_reativar:
                    dados_reat = dict(dados_ed)
                    if dados_reat["estado"] == "Baixado":
                        dados_reat["estado"] = "Regular"
                    ok, msg = atualizar_bem_e_baixa(
                        bem_sel["id"],
                        dados_reat,
                        reativar_bem=True,
                    )
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)
        st.markdown("</div>", unsafe_allow_html=True)

    # 6.3 Listagem, filtros e exportação Excel
    st.markdown('<div class="section-card"><div class="section-title">Lista de Bens & Filtros</div>', unsafe_allow_html=True)
    bens = listar_bens(apenas_disponiveis=False)
    if bens:
        df = pd.DataFrame(bens)

        categorias_presentes = sorted(df["categoria"].dropna().unique().tolist())
        opcoes_filtro_cat = (
            ["Todas"]
            + categorias_presentes
            + ["📌 Apenas Emprestados", "🗑️ Apenas Baixados", "✅ Apenas Disponíveis"]
        )

        c_f1, c_f2, c_f3 = st.columns([2, 2, 1.2])
        filtro_categoria = c_f1.selectbox(
            "📂 Filtrar por Categoria ou Situação",
            options=opcoes_filtro_cat,
            index=0,
        )
        filtro_busca = c_f2.text_input(
            "🔍 Busca livre (código, descrição, local)",
            "",
            placeholder="Ex.: PAT-0005, panela, palco...",
        )
        ocultar_baixados = c_f3.checkbox(
            "Ocultar baixados",
            value=False,
            disabled=(filtro_categoria == "🗑️ Apenas Baixados"),
        )

        if filtro_categoria == "📌 Apenas Emprestados":
            df = df[df["status_disponibilidade"] == "Emprestado"]
        elif filtro_categoria == "🗑️ Apenas Baixados":
            df = df[(df["estado"] == "Baixado") | (df["status_disponibilidade"] == "Baixado")]
        elif filtro_categoria == "✅ Apenas Disponíveis":
            df = df[(df["status_disponibilidade"] == "Disponível") & (df["estado"] != "Baixado")]
        elif filtro_categoria != "Todas":
            df = df[df["categoria"] == filtro_categoria]

        if ocultar_baixados and filtro_categoria != "🗑️ Apenas Baixados":
            df = df[(df["estado"] != "Baixado") & (df["status_disponibilidade"] != "Baixado")]

        if filtro_busca.strip():
            termo = filtro_busca.strip().lower()
            mascara = df.apply(lambda r: termo in str(r).lower(), axis=1)
            df = df[mascara]

        colunas_exibir = [
            "codigo_pat", "categoria", "descricao", "localizacao",
            "estado", "status_disponibilidade", "valor_estimado", "doc_nuvem_ref", "motivo_baixa", "data_baixa"
        ]
        for col in colunas_exibir:
            if col not in df.columns:
                df[col] = None

        qtd_filtrada = len(df)
        valor_filtrado = float(df["valor_estimado"].fillna(0.0).sum()) if qtd_filtrada > 0 else 0.0
        st.caption(
            f"Exibindo **{qtd_filtrada}** item(ns) • Valor total do filtro: **{formatar_moeda(valor_filtrado)}**"
        )

        st.dataframe(
            estilizar_dataframe_situacao(df[colunas_exibir]),
            use_container_width=True,
            hide_index=True,
        )

        slug_filtro = (
            filtro_categoria.lower()
            .replace("📌 ", "")
            .replace("🗑️ ", "")
            .replace("✅ ", "")
            .replace(" / ", "_")
            .replace(" ", "_")
        )
        nome_arquivo_xlsx = f"inventario_{slug_filtro}_{datetime.now().strftime('%Y%m%d')}.xlsx"

        output_xlsx = BytesIO()
        with pd.ExcelWriter(output_xlsx, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Inventario_Filtrado")
        st.download_button(
            label=f"📥 Baixar Somente os Filtrados em Excel ({qtd_filtrada} itens)",
            data=output_xlsx.getvalue(),
            file_name=nome_arquivo_xlsx,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            disabled=(qtd_filtrada == 0),
        )
    else:
        st.info("Nenhum item encontrado.")
    st.markdown("</div>", unsafe_allow_html=True)

# ==============================================================================
# 7. MÓDULO: EMPRÉSTIMOS E GERAÇÃO DE TERMO PDF
# ==============================================================================
elif menu == "🤝 Empréstimos (Gerar PDF)":
    render_header(
        "🤝 Novo Empréstimo & Geração de Termo em PDF",
        "Selecione quantos equipamentos precisar, finalize e baixe o PDF pronto para assinatura.",
    )

    disponiveis = listar_bens(apenas_disponiveis=True)

    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    if not disponiveis:
        st.warning("Não há equipamentos disponíveis no momento para empréstimo.")
    else:
        mapa_opcoes = {
            f"{b['codigo_pat']} — {b['descricao']} ({b['localizacao'] or 'Sem local'})": b
            for b in disponiveis
        }

        selecionados_labels = st.multiselect(
            "1. Selecione os equipamentos / itens que estão saindo*",
            options=list(mapa_opcoes.keys()),
            placeholder="Digite para buscar por código PAT ou nome do item...",
        )

        itens_preparados = []
        if selecionados_labels:
            st.markdown("**2. Detalhe a quantidade/faixa e o estado na saída de cada item selecionado:**")
            for idx, label in enumerate(selecionados_labels):
                bem_obj = mapa_opcoes[label]
                c_a, c_b, c_c = st.columns([3, 2, 1.5])
                c_a.markdown(f"**{bem_obj['codigo_pat']}** - {bem_obj['descricao']}")
                qtd_det = c_b.text_input(
                    "Qtd. / Numeração (ex.: 1 un. ou 30 cadeiras 0151-0180)",
                    value="1 un.",
                    key=f"qtd_{bem_obj['id']}_{idx}",
                )
                est_saida = c_c.selectbox(
                    "Estado na saída",
                    ["Ótimo", "Bom", "Regular"],
                    index=["Ótimo", "Bom", "Regular"].index(bem_obj["estado"]) if bem_obj["estado"] in ["Ótimo", "Bom", "Regular"] else 1,
                    key=f"est_{bem_obj['id']}_{idx}",
                )
                itens_preparados.append({
                    "bem_id": bem_obj["id"],
                    "codigo_pat": bem_obj["codigo_pat"],
                    "descricao_bem": bem_obj["descricao"],
                    "qtd_detalhe": qtd_det.strip() or "1 un.",
                    "estado_saida": est_saida,
                })

        st.markdown("**3. Dados do solicitante e prazos:**")
        with st.form("form_emprestimo"):
            col1, col2 = st.columns(2)
            solicitante_nome = col1.text_input("Nome Completo do Solicitante*")
            solicitante_cpf = col2.text_input("CPF", placeholder="000.000.000-00")

            col3, col4 = st.columns(2)
            solicitante_telefone = col3.text_input("Telefone / WhatsApp*")
            ministerio = col4.text_input("Ministério / Departamento", placeholder="Ex.: Jovens, Missões, Diaconato")

            finalidade = st.text_input("Finalidade / Evento / Local de Uso*", placeholder="Ex.: Retiro de Jovens no sítio X")

            col5, col6 = st.columns(2)
            data_saida = col5.date_input("Data de Saída", value=date.today())
            data_prevista = col6.date_input("Data Prevista para Devolução", value=date.today())

            observacoes = st.text_area("Observações adicionais (cabos, fontes, acessórios)", height=70)

            finalizar = st.form_submit_button("✅ Finalizar Empréstimo e Gerar PDF", use_container_width=True)

            if finalizar:
                if not itens_preparados:
                    st.error("Selecione pelo menos 1 equipamento na etapa 1.")
                elif not solicitante_nome.strip() or not finalidade.strip():
                    st.error("Preencha ao menos o **Nome do Solicitante** e a **Finalidade/Evento**.")
                else:
                    cabecalho = {
                        "solicitante_nome": solicitante_nome,
                        "solicitante_cpf": solicitante_cpf,
                        "solicitante_telefone": solicitante_telefone,
                        "ministerio": ministerio,
                        "finalidade": finalidade,
                        "data_saida": data_saida.strftime("%d/%m/%Y"),
                        "data_prevista_retorno": data_prevista.strftime("%d/%m/%Y"),
                        "observacoes": observacoes,
                    }
                    ok, msg, protocolo = criar_emprestimo(cabecalho, itens_preparados)
                    if ok and protocolo:
                        cabecalho["protocolo"] = protocolo
                        cabecalho["status"] = "Em Aberto"
                        pdf_bytes = _gerar_pdf_com_setor(
                            nome_igreja,
                            responsavel_setor,
                            cabecalho,
                            itens_preparados,
                            dados_igreja_ativos,
                        )
                        st.session_state["ultimo_pdf_bytes"] = pdf_bytes
                        st.session_state["ultimo_pdf_nome"] = f"Termo_{protocolo}.pdf"
                        st.success(f"{msg} O PDF já está pronto abaixo para baixar e assinar.")
                    else:
                        st.error(msg)
    st.markdown("</div>", unsafe_allow_html=True)

    if st.session_state.get("ultimo_pdf_bytes"):
        st.download_button(
            label
