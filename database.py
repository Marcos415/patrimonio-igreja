import os
import re
import sqlite3
from datetime import datetime
from io import BytesIO
from typing import List, Dict, Any, Optional, Tuple

DB_PATH = "patrimonio_igreja.db"


def _get_database_url() -> Optional[str]:
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        return url
    try:
        import streamlit as st
        if hasattr(st, "secrets") and "DATABASE_URL" in st.secrets:
            val = str(st.secrets["DATABASE_URL"]).strip()
            if val:
                return val
    except Exception:
        pass
    return None


def _is_postgres() -> bool:
    return bool(_get_database_url())


class _CursorWrapper:
    def __init__(self, cursor, is_pg: bool):
        self._cursor = cursor
        self._is_pg = is_pg

    def _adapt_sql(self, sql: str) -> str:
        if not self._is_pg:
            return sql
        return sql.replace("?", "%s")

    def execute(self, sql: str, params: tuple = ()):
        return self._cursor.execute(self._adapt_sql(sql), params)

    def executemany(self, sql: str, seq_of_params):
        return self._cursor.executemany(self._adapt_sql(sql), seq_of_params)

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    @property
    def lastrowid(self):
        return getattr(self._cursor, "lastrowid", None)


class _ConnWrapper:
    def __init__(self, conn, is_pg: bool):
        self._conn = conn
        self._is_pg = is_pg

    def cursor(self):
        if self._is_pg:
            import psycopg2.extras
            return _CursorWrapper(self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor), True)
        return _CursorWrapper(self._conn.cursor(), False)

    def commit(self):
        return self._conn.commit()

    def rollback(self):
        return self._conn.rollback()

    def close(self):
        return self._conn.close()


def get_connection():
    db_url = _get_database_url()
    if db_url:
        import psycopg2
        conn = psycopg2.connect(db_url)
        return _ConnWrapper(conn, True)

    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return _ConnWrapper(conn, False)


def init_db():
    is_pg = _is_postgres()
    conn = get_connection()
    cur = conn.cursor()

    if is_pg:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS bens (
                id SERIAL PRIMARY KEY,
                codigo_pat TEXT UNIQUE NOT NULL,
                categoria TEXT NOT NULL,
                descricao TEXT NOT NULL,
                marca_modelo TEXT,
                numero_serie TEXT,
                localizacao TEXT,
                estado TEXT DEFAULT 'Bom',
                status_disponibilidade TEXT DEFAULT 'Disponível',
                origem TEXT DEFAULT 'Compra',
                data_entrada TEXT,
                valor_estimado DOUBLE PRECISION DEFAULT 0.0,
                responsavel TEXT,
                observacoes TEXT,
                doc_nuvem_ref TEXT,
                data_baixa TEXT,
                motivo_baixa TEXT,
                criado_em TEXT DEFAULT CURRENT_TIMESTAMP::text
            )
        """)
    else:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS bens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                codigo_pat TEXT UNIQUE NOT NULL,
                categoria TEXT NOT NULL,
                descricao TEXT NOT NULL,
                marca_modelo TEXT,
                numero_serie TEXT,
                localizacao TEXT,
                estado TEXT DEFAULT 'Bom',
                status_disponibilidade TEXT DEFAULT 'Disponível',
                origem TEXT DEFAULT 'Compra',
                data_entrada TEXT,
                valor_estimado REAL DEFAULT 0.0,
                responsavel TEXT,
                observacoes TEXT,
                doc_nuvem_ref TEXT,
                data_baixa TEXT,
                motivo_baixa TEXT,
                criado_em TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cur.execute("PRAGMA table_info(bens)")
        colunas_existentes = {row["name"] for row in cur.fetchall()}
        if "doc_nuvem_ref" not in colunas_existentes:
            cur.execute("ALTER TABLE bens ADD COLUMN doc_nuvem_ref TEXT")
        if "data_baixa" not in colunas_existentes:
            cur.execute("ALTER TABLE bens ADD COLUMN data_baixa TEXT")
        if "motivo_baixa" not in colunas_existentes:
            cur.execute("ALTER TABLE bens ADD COLUMN motivo_baixa TEXT")

    if is_pg:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS emprestimos (
                id SERIAL PRIMARY KEY,
                protocolo TEXT UNIQUE NOT NULL,
                solicitante_nome TEXT NOT NULL,
                solicitante_cpf TEXT,
                solicitante_telefone TEXT,
                ministerio TEXT,
                finalidade TEXT,
                data_saida TEXT NOT NULL,
                data_prevista_retorno TEXT NOT NULL,
                data_devolucao_real TEXT,
                status TEXT DEFAULT 'Em Aberto',
                observacoes TEXT,
                criado_em TEXT DEFAULT CURRENT_TIMESTAMP::text
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS emprestimo_itens (
                id SERIAL PRIMARY KEY,
                emprestimo_id INTEGER NOT NULL REFERENCES emprestimos (id) ON DELETE CASCADE,
                bem_id INTEGER NOT NULL REFERENCES bens (id),
                codigo_pat TEXT NOT NULL,
                descricao_bem TEXT NOT NULL,
                qtd_detalhe TEXT DEFAULT '1 un.',
                estado_saida TEXT DEFAULT 'Bom',
                devolvido INTEGER DEFAULT 0
            )
        """)
    else:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS emprestimos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                protocolo TEXT UNIQUE NOT NULL,
                solicitante_nome TEXT NOT NULL,
                solicitante_cpf TEXT,
                solicitante_telefone TEXT,
                ministerio TEXT,
                finalidade TEXT,
                data_saida TEXT NOT NULL,
                data_prevista_retorno TEXT NOT NULL,
                data_devolucao_real TEXT,
                status TEXT DEFAULT 'Em Aberto',
                observacoes TEXT,
                criado_em TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS emprestimo_itens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                emprestimo_id INTEGER NOT NULL,
                bem_id INTEGER NOT NULL,
                codigo_pat TEXT NOT NULL,
                descricao_bem TEXT NOT NULL,
                qtd_detalhe TEXT DEFAULT '1 un.',
                estado_saida TEXT DEFAULT 'Bom',
                devolvido INTEGER DEFAULT 0,
                FOREIGN KEY (emprestimo_id) REFERENCES emprestimos (id) ON DELETE CASCADE,
                FOREIGN KEY (bem_id) REFERENCES bens (id)
            )
        """)

    conn.commit()

    cur.execute("SELECT COUNT(*) AS total FROM bens")
    row_cnt = cur.fetchone()
    total_bens = int(row_cnt["total"]) if row_cnt else 0
    if total_bens == 0:
        hoje = datetime.now().strftime("%Y-%m-%d")
        exemplos = [
            ("PAT-0001", "Som e Mídia", "Mesa de som digital 24 canais", "Behringer X32", "SN-X32-001", "Sala de Som", "Ótimo", "Disponível", "Compra", hoje, 14500.0, "Ministério de Mídia", "Case rígido incluso", None, None, None),
            ("PAT-0002", "Som e Mídia", "Caixa acústica ativa 15 pol.", "Staner PS-1501", "SN-ST-002", "Palco", "Ótimo", "Disponível", "Compra", hoje, 3800.0, "Ministério de Mídia", "Par / Unidade principal", None, None, None),
            ("PAT-0003", "Som e Mídia", "Microfone sem fio duplo UHF", "Shure BLX288", "SN-SH-003", "Sala de Som", "Bom", "Disponível", "Doação", hoje, 2600.0, "Ministério de Louvor", "Com pilhas recarregáveis", None, None, None),
            ("PAT-0004", "Mobiliário", "Lote de 200 cadeiras plásticas brancas (PAT-0151 a 0350)", "Plastibrasil", "N/A", "Nave Principal", "Bom", "Disponível", "Compra", hoje, 14000.0, "Diaconato", "Controle por faixa/quantidade no empréstimo", None, None, None),
            ("PAT-0005", "Cozinha", "Freezer horizontal 2 portas 500L", "Consul", "SN-CS-005", "Cozinha", "Bom", "Disponível", "Doação", hoje, 3100.0, "Diaconato / Eventos", "Revisado recentemente", None, None, None),
        ]
        cur.executemany("""
            INSERT INTO bens (
                codigo_pat, categoria, descricao, marca_modelo, numero_serie,
                localizacao, estado, status_disponibilidade, origem, data_entrada,
                valor_estimado, responsavel, observacoes, doc_nuvem_ref, data_baixa, motivo_baixa
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, exemplos)
        conn.commit()

    conn.close()


def proximo_codigo_pat() -> str:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT codigo_pat FROM bens ORDER BY id DESC")
    rows = cur.fetchall()
    conn.close()

    maior_num = 0
    for r in rows:
        cod = str(r["codigo_pat"]).upper().replace("PAT-", "").strip()
        if cod.isdigit():
            maior_num = max(maior_num, int(cod))
    return f"PAT-{maior_num + 1:04d}"


def listar_bens(apenas_disponiveis: bool = False) -> List[Dict[str, Any]]:
    conn = get_connection()
    cur = conn.cursor()
    if apenas_disponiveis:
        cur.execute("""
            SELECT * FROM bens
            WHERE status_disponibilidade = 'Disponível' AND estado != 'Baixado'
            ORDER BY codigo_pat ASC
        """)
    else:
        cur.execute("SELECT * FROM bens ORDER BY codigo_pat ASC")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def buscar_bem_por_codigo(codigo_pat: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM bens WHERE UPPER(TRIM(codigo_pat)) = UPPER(TRIM(?))", (codigo_pat,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def cadastrar_bem(dados: Dict[str, Any]) -> Tuple[bool, str]:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cod_limpo = dados["codigo_pat"].strip().upper()
        estado = dados.get("estado", "Bom")
        data_hoje = datetime.now().strftime("%Y-%m-%d")

        if estado == "Baixado":
            status_disp = "Baixado"
            data_baixa = dados.get("data_baixa") or data_hoje
            motivo_baixa = (dados.get("motivo_baixa") or "Registrado já como baixado").strip()
        else:
            status_disp = "Disponível"
            data_baixa = None
            motivo_baixa = None

        cur.execute("""
            INSERT INTO bens (
                codigo_pat, categoria, descricao, marca_modelo, numero_serie,
                localizacao, estado, status_disponibilidade, origem, data_entrada,
                valor_estimado, responsavel, observacoes, doc_nuvem_ref, data_baixa, motivo_baixa
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            cod_limpo,
            dados["categoria"],
            dados["descricao"].strip(),
            dados.get("marca_modelo", "").strip(),
            dados.get("numero_serie", "").strip(),
            dados.get("localizacao", "").strip(),
            estado,
            status_disp,
            dados.get("origem", "Compra"),
            dados.get("data_entrada", data_hoje),
            float(dados.get("valor_estimado", 0.0) or 0.0),
            dados.get("responsavel", "").strip(),
            dados.get("observacoes", "").strip(),
            dados.get("doc_nuvem_ref", "").strip() or None,
            data_baixa,
            motivo_baixa,
        ))
        conn.commit()
        return True, f"Bem {cod_limpo} cadastrado com sucesso!"
    except Exception as e:
        conn.rollback()
        msg_err = str(e).lower()
        if "unique" in msg_err or "duplicate" in msg_err:
            return False, f"Já existe um bem cadastrado com a numeração {dados['codigo_pat'].strip().upper()}. Use a edição/baixa de item já cadastrado ou escolha outro código."
        return False, f"Erro ao cadastrar bem: {e}"
    finally:
        conn.close()


def atualizar_bem_e_baixa(
    bem_id: int,
    dados: Dict[str, Any],
    dar_baixa: bool = False,
    motivo_baixa: str = "",
    reativar_bem: bool = False,
) -> Tuple[bool, str]:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT * FROM bens WHERE id = ?", (bem_id,))
        atual = cur.fetchone()
        if not atual:
            return False, "Item não encontrado no inventário."

        novo_codigo = dados["codigo_pat"].strip().upper()
        estado = dados["estado"]
        status_disp = atual["status_disponibilidade"]
        data_baixa = atual["data_baixa"]
        motivo_final = atual["motivo_baixa"]
        data_hoje = datetime.now().strftime("%Y-%m-%d")

        if dar_baixa or estado == "Baixado":
            if status_disp == "Emprestado":
                return False, "Este item consta como Emprestado. Registre a devolução antes de dar baixa."
            estado = "Baixado"
            status_disp = "Baixado"
            data_baixa = data_baixa or data_hoje
            motivo_final = motivo_baixa.strip() or motivo_final or "Baixa registrada no inventário"
        elif reativar_bem:
            if estado == "Baixado":
                estado = "Regular"
            status_disp = "Disponível"
            data_baixa = None
            motivo_final = None
        else:
            if status_disp == "Baixado":
                status_disp = "Disponível"
                data_baixa = None
                motivo_final = None

        cur.execute("""
            UPDATE bens
            SET codigo_pat = ?,
                categoria = ?,
                descricao = ?,
                marca_modelo = ?,
                numero_serie = ?,
                localizacao = ?,
                estado = ?,
                status_disponibilidade = ?,
                origem = ?,
                valor_estimado = ?,
                responsavel = ?,
                observacoes = ?,
                doc_nuvem_ref = ?,
                data_baixa = ?,
                motivo_baixa = ?
            WHERE id = ?
        """, (
            novo_codigo,
            dados["categoria"],
            dados["descricao"].strip(),
            dados.get("marca_modelo", "").strip(),
            dados.get("numero_serie", "").strip(),
            dados.get("localizacao", "").strip(),
            estado,
            status_disp,
            dados.get("origem", "Compra"),
            float(dados.get("valor_estimado", 0.0) or 0.0),
            dados.get("responsavel", "").strip(),
            dados.get("observacoes", "").strip(),
            dados.get("doc_nuvem_ref", "").strip() or None,
            data_baixa,
            motivo_final,
            bem_id,
        ))
        conn.commit()
        if estado == "Baixado":
            return True, f"Baixa registrada para o item {novo_codigo}!"
        return True, f"Item {novo_codigo} atualizado com sucesso!"
    except Exception as e:
        conn.rollback()
        msg_err = str(e).lower()
        if "unique" in msg_err or "duplicate" in msg_err:
            return False, f"O código {dados['codigo_pat'].strip().upper()} já está sendo usado por outro item."
        return False, f"Erro ao atualizar item: {e}"
    finally:
        conn.close()


def importar_bens_lote(
    itens: List[Dict[str, Any]],
    modo_duplicado: str = "atualizar",
) -> Tuple[bool, str, Dict[str, int]]:
    """
    Importa uma lista de bens no inventário em transação única.
    modo_duplicado: 'atualizar' ou 'ignorar'
    """
    resumo = {"inseridos": 0, "atualizados": 0, "ignorados": 0, "erros": 0}
    if not itens:
        return False, "Nenhum item válido encontrado para importar.", resumo

    conn = get_connection()
    cur = conn.cursor()
    hoje = datetime.now().strftime("%Y-%m-%d")

    try:
        for item in itens:
            codigo = str(item.get("codigo_pat", "")).strip().upper()
            descricao = str(item.get("descricao", "")).strip()
            if not codigo or not descricao:
                resumo["erros"] += 1
                continue

            categoria = (str(item.get("categoria") or "Geral")).strip()
            marca_modelo = str(item.get("marca_modelo") or "").strip()
            numero_serie = str(item.get("numero_serie") or "").strip()
            localizacao = str(item.get("localizacao") or "").strip()
            estado = (str(item.get("estado") or "Bom")).strip()
            origem = (str(item.get("origem") or "Compra")).strip()
            data_entrada = str(item.get("data_entrada") or hoje).strip()
            responsavel = str(item.get("responsavel") or "").strip()
            observacoes = str(item.get("observacoes") or "").strip()
            doc_nuvem_ref = (str(item.get("doc_nuvem_ref") or "")).strip() or None

            try:
                valor_estimado = float(str(item.get("valor_estimado", 0.0)).replace(",", "."))
            except Exception:
                valor_estimado = 0.0

            if estado == "Baixado":
                status_disp = "Baixado"
                data_baixa = item.get("data_baixa") or hoje
                motivo_baixa = (str(item.get("motivo_baixa") or "Importado como baixado")).strip()
            else:
                status_disp = "Disponível"
                data_baixa = None
                motivo_baixa = None

            cur.execute(
                "SELECT id, status_disponibilidade, data_baixa, motivo_baixa FROM bens WHERE UPPER(TRIM(codigo_pat)) = ?",
                (codigo,),
            )
            existente = cur.fetchone()

            if existente:
                if modo_duplicado == "ignorar":
                    resumo["ignorados"] += 1
                    continue

                status_final = (
                    "Emprestado"
                    if existente["status_disponibilidade"] == "Emprestado" and estado != "Baixado"
                    else status_disp
                )
                data_baixa_final = data_baixa if estado == "Baixado" else existente["data_baixa"]
                motivo_baixa_final = motivo_baixa if estado == "Baixado" else existente["motivo_baixa"]

                cur.execute("""
                    UPDATE bens
                    SET categoria = ?,
                        descricao = ?,
                        marca_modelo = ?,
                        numero_serie = ?,
                        localizacao = ?,
                        estado = ?,
                        status_disponibilidade = ?,
                        origem = ?,
                        data_entrada = COALESCE(NULLIF(?, ''), data_entrada),
                        valor_estimado = ?,
                        responsavel = ?,
                        observacoes = ?,
                        doc_nuvem_ref = ?,
                        data_baixa = ?,
                        motivo_baixa = ?
                    WHERE id = ?
                """, (
                    categoria,
                    descricao,
                    marca_modelo,
                    numero_serie,
                    localizacao,
                    estado,
                    status_final,
                    origem,
                    data_entrada,
                    valor_estimado,
                    responsavel,
                    observacoes,
                    doc_nuvem_ref,
                    data_baixa_final,
                    motivo_baixa_final,
                    existente["id"],
                ))
                resumo["atualizados"] += 1
            else:
                cur.execute("""
                    INSERT INTO bens (
                        codigo_pat, categoria, descricao, marca_modelo, numero_serie,
                        localizacao, estado, status_disponibilidade, origem, data_entrada,
                        valor_estimado, responsavel, observacoes, doc_nuvem_ref, data_baixa, motivo_baixa
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    codigo,
                    categoria,
                    descricao,
                    marca_modelo,
                    numero_serie,
                    localizacao,
                    estado,
                    status_disp,
                    origem,
                    data_entrada,
                    valor_estimado,
                    responsavel,
                    observacoes,
                    doc_nuvem_ref,
                    data_baixa,
                    motivo_baixa,
                ))
                resumo["inseridos"] += 1

        conn.commit()
        msg = (
            f"Importação concluída: {resumo['inseridos']} inserido(s), "
            f"{resumo['atualizados']} atualizado(s), {resumo['ignorados']} ignorado(s)."
        )
        return True, msg, resumo
    except Exception as e:
        conn.rollback()
        return False, f"Erro na importação em lote: {e}", resumo
    finally:
        conn.close()


def gerar_modelo_inventario_xlsx() -> bytes:
    """Gera planilha modelo (.xlsx) com abas Inventario e Regras compatíveis com importar_bens_lote."""
    import pandas as pd

    colunas = [
        "codigo_pat",
        "categoria",
        "descricao",
        "marca_modelo",
        "numero_serie",
        "localizacao",
        "estado",
        "origem",
        "data_entrada",
        "valor_estimado",
        "responsavel",
        "observacoes",
        "doc_nuvem_ref",
        "data_baixa",
        "motivo_baixa",
    ]
    exemplos = [
        {
            "codigo_pat": "PAT-0010",
            "categoria": "Som e Mídia",
            "descricao": "Microfone sem fio UHF duplo",
            "marca_modelo": "Shure BLX288",
            "numero_serie": "SN-SH-010",
            "localizacao": "Sala de Som",
            "estado": "Ótimo",
            "origem": "Compra",
            "data_entrada": "2026-12-30",
            "valor_estimado": 2600.0,
            "responsavel": "Ministério de Louvor",
            "observacoes": "Testado em bancada",
            "doc_nuvem_ref": "",
            "data_baixa": "",
            "motivo_baixa": "",
        }
    ]
    regras = [
        {"coluna": "codigo_pat", "regra": "Obrigatório e único (ex.: PAT-0010)."},
        {"coluna": "categoria", "regra": "Obrigatório (ex.: Som e Mídia, Mobiliário, Cozinha)."},
        {"coluna": "descricao", "regra": "Obrigatório (descrição clara do bem ou lote)."},
        {"coluna": "estado", "regra": "Ótimo, Bom, Regular ou Baixado."},
        {"coluna": "origem", "regra": "Compra ou Doação."},
        {"coluna": "data_entrada", "regra": "Formato AAAA-MM-DD (ex.: 2026-12-30)."},
        {"coluna": "valor_estimado", "regra": "Número decimal (ex.: 1500.00)."},
    ]

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        pd.DataFrame(exemplos, columns=colunas).to_excel(writer, sheet_name="Inventario", index=False)
        pd.DataFrame(regras).to_excel(writer, sheet_name="Regras", index=False)
    buffer.seek(0)
    return buffer.getvalue()


def criar_emprestimo(dados_cabecalho: Dict[str, Any], itens: List[Dict[str, Any]]) -> Tuple[bool, str, Optional[str]]:
    if not itens:
        return False, "Selecione pelo menos um equipamento para registrar o empréstimo.", None

    is_pg = _is_postgres()
    conn = get_connection()
    cur = conn.cursor()
    try:
        ano = datetime.now().strftime("%Y")
        cur.execute("SELECT protocolo FROM emprestimos WHERE protocolo LIKE ?", (f"EMP-{ano}-%",))
        rows = cur.fetchall()
        maior_seq = 0
        for r in rows:
            m = re.search(rf"EMP-{ano}-(\d+)$", str(r["protocolo"]).strip())
            if m:
                maior_seq = max(maior_seq, int(m.group(1)))
        protocolo = f"EMP-{ano}-{maior_seq + 1:03d}"

        if is_pg:
            cur.execute("""
                INSERT INTO emprestimos (
                    protocolo, solicitante_nome, solicitante_cpf, solicitante_telefone,
                    ministerio, finalidade, data_saida, data_prevista_retorno, status, observacoes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Em Aberto', ?)
                RETURNING id
            """, (
                protocolo,
                dados_cabecalho["solicitante_nome"].strip(),
                dados_cabecalho.get("solicitante_cpf", "").strip(),
                dados_cabecalho.get("solicitante_telefone", "").strip(),
                dados_cabecalho.get("ministerio", "").strip(),
                dados_cabecalho.get("finalidade", "").strip(),
                dados_cabecalho["data_saida"],
                dados_cabecalho["data_prevista_retorno"],
                dados_cabecalho.get("observacoes", "").strip(),
            ))
            emprestimo_id = cur.fetchone()["id"]
        else:
            cur.execute("""
                INSERT INTO emprestimos (
                    protocolo, solicitante_nome, solicitante_cpf, solicitante_telefone,
                    ministerio, finalidade, data_saida, data_prevista_retorno, status, observacoes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Em Aberto', ?)
            """, (
                protocolo,
                dados_cabecalho["solicitante_nome"].strip(),
                dados_cabecalho.get("solicitante_cpf", "").strip(),
                dados_cabecalho.get("solicitante_telefone", "").strip(),
                dados_cabecalho.get("ministerio", "").strip(),
                dados_cabecalho.get("finalidade", "").strip(),
                dados_cabecalho["data_saida"],
                dados_cabecalho["data_prevista_retorno"],
                dados_cabecalho.get("observacoes", "").strip(),
            ))
            emprestimo_id = cur.lastrowid

        for item in itens:
            cur.execute("""
                INSERT INTO emprestimo_itens (
                    emprestimo_id, bem_id, codigo_pat, descricao_bem, qtd_detalhe, estado_saida, devolvido
                ) VALUES (?, ?, ?, ?, ?, ?, 0)
            """, (
                emprestimo_id,
                item["bem_id"],
                item["codigo_pat"],
                item["descricao_bem"],
                item.get("qtd_detalhe", "1 un."),
                item.get("estado_saida", "Bom"),
            ))

            cur.execute("""
                UPDATE bens
                SET status_disponibilidade = 'Emprestado'
                WHERE id = ?
            """, (item["bem_id"],))

        conn.commit()
        return True, f"Empréstimo {protocolo} registrado com sucesso!", protocolo
    except Exception as e:
        conn.rollback()
        return False, f"Erro ao registrar empréstimo: {e}", None
    finally:
        conn.close()


def listar_emprestimos() -> List[Dict[str, Any]]:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM emprestimos ORDER BY id DESC")
    emprestimos = [dict(e) for e in cur.fetchall()]

    for emp in emprestimos:
        cur.execute("SELECT * FROM emprestimo_itens WHERE emprestimo_id = ?", (emp["id"],))
        emp["itens"] = [dict(i) for i in cur.fetchall()]

    conn.close()
    return emprestimos


def concluir_devolucao(emprestimo_id: int, observacao_retorno: str = "") -> Tuple[bool, str]:
    conn = get_connection()
    cur = conn.cursor()
    try:
        data_hoje = datetime.now().strftime("%Y-%m-%d")
        obs_atualizada = observacao_retorno.strip()

        cur.execute("SELECT observacoes FROM emprestimos WHERE id = ?", (emprestimo_id,))
        row = cur.fetchone()
        if not row:
            return False, "Empréstimo não encontrado."

        obs_antiga = row["observacoes"] or ""
        obs_final = obs_antiga
        if obs_atualizada:
            obs_final = f"{obs_antiga} | Devolução: {obs_atualizada}".strip(" |")

        cur.execute("""
            UPDATE emprestimos
            SET status = 'Devolvido', data_devolucao_real = ?, observacoes = ?
            WHERE id = ?
        """, (data_hoje, obs_final, emprestimo_id))

        cur.execute("UPDATE emprestimo_itens SET devolvido = 1 WHERE emprestimo_id = ?", (emprestimo_id,))

        cur.execute("SELECT bem_id FROM emprestimo_itens WHERE emprestimo_id = ?", (emprestimo_id,))
        bem_ids = [r["bem_id"] for r in cur.fetchall()]

        for bem_id in bem_ids:
            cur.execute("""
                UPDATE bens
                SET status_disponibilidade = 'Disponível'
                WHERE id = ? AND estado != 'Baixado'
            """, (bem_id,))

        conn.commit()
        return True, "Devolução concluída e bens liberados no inventário!"
    except Exception as e:
        conn.rollback()
        return False, f"Erro ao registrar devolução: {e}"
    finally:
        conn.close()