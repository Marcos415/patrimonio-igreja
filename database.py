import os
import re
import sqlite3
from datetime import datetime, date
from io import BytesIO
from typing import Any, Optional

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except Exception:  # pragma: no cover
    psycopg2 = None
    RealDictCursor = None


DB_SQLITE_PATH = os.getenv("SQLITE_DB_PATH", "patrimonio_igreja.db")

CATEGORIAS_PADRAO = [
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

ESTADOS_PADRAO = ["Ótimo", "Bom", "Regular", "Ruim", "Baixado"]
ORIGENS_PADRAO = ["Compra", "Doação", "Comodato / Terceiros"]


def _obter_database_url() -> str:
    url = (os.getenv("DATABASE_URL") or "").strip()
    if url:
        return url
    try:
        import streamlit as st

        for chave in ("DATABASE_URL", "database_url", "NEON_DATABASE_URL"):
            if chave in st.secrets and str(st.secrets[chave]).strip():
                return str(st.secrets[chave]).strip()
        postgres_sec = st.secrets.get("postgres") or st.secrets.get("neon") or {}
        if isinstance(postgres_sec, dict) and postgres_sec.get("url"):
            return str(postgres_sec["url"]).strip()
    except Exception:
        pass
    return ""


def _eh_postgres() -> bool:
    return bool(_obter_database_url()) and psycopg2 is not None


class _ConexaoWrapper:
    """Wrapper leve para unificar placeholders (%s vs ?) e execução em SQLite/PostgreSQL."""

    def __init__(self, conn: Any, is_postgres: bool):
        self.conn = conn
        self.is_postgres = is_postgres

    def _adaptar_sql(self, sql: str) -> str:
        if self.is_postgres:
            return sql
        return sql.replace("%s", "?")

    def execute(self, sql: str, params: tuple | list = ()):
        sql_ok = self._adaptar_sql(sql)
        if self.is_postgres:
            cur = self.conn.cursor(cursor_factory=RealDictCursor)
            cur.execute(sql_ok, params)
            return cur
        cur = self.conn.cursor()
        cur.execute(sql_ok, params)
        return cur

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def close(self):
        self.conn.close()


def _conectar() -> _ConexaoWrapper:
    if _eh_postgres():
        url = _obter_database_url()
        conn = psycopg2.connect(url, sslmode="require" if "sslmode=" not in url else None)
        return _ConexaoWrapper(conn, True)
    conn = sqlite3.connect(DB_SQLITE_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return _ConexaoWrapper(conn, False)


def _row_to_dict(row: Any) -> dict:
    if row is None:
        return {}
    if isinstance(row, dict):
        return dict(row)
    return {k: row[k] for k in row.keys()}


def _normalizar_codigo_pat(codigo: str) -> str:
    return re.sub(r"\s+", "", (codigo or "").strip().upper())


def _normalizar_estado(estado: str) -> str:
    val = (estado or "").strip()
    mapa = {
        "otimo": "Ótimo",
        "ótimo": "Ótimo",
        "bom": "Bom",
        "regular": "Regular",
        "ruim": "Ruim",
        "baixado": "Baixado",
    }
    return mapa.get(val.lower(), "Bom" if not val else (val if val in ESTADOS_PADRAO else "Bom"))


def _normalizar_origem(origem: str) -> str:
    val = (origem or "").strip()
    mapa = {
        "compra": "Compra",
        "doacao": "Doação",
        "doação": "Doação",
        "comodato": "Comodato / Terceiros",
        "comodato / terceiros": "Comodato / Terceiros",
        "terceiros": "Comodato / Terceiros",
    }
    return mapa.get(val.lower(), "Compra" if not val else (val if val in ORIGENS_PADRAO else "Compra"))


def _parse_valor_estimado(valor: Any) -> float:
    if valor is None:
        return 0.0
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = str(valor).strip().replace("R$", "").replace(" ", "")
    if not texto:
        return 0.0
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        texto = texto.replace(",", ".")
    return float(texto)


def _parse_data_iso(valor: Any, padrao_hoje: bool = True) -> str:
    if not valor:
        return date.today().strftime("%Y-%m-%d") if padrao_hoje else ""
    if isinstance(valor, datetime):
        return valor.strftime("%Y-%m-%d")
    if isinstance(valor, date):
        return valor.strftime("%Y-%m-%d")
    texto = str(valor).strip()
    if not texto:
        return date.today().strftime("%Y-%m-%d") if padrao_hoje else ""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(texto[:10], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return texto[:10]


def _converter_data_para_iso(data_str: str) -> str:
    texto = (data_str or "").strip()
    if not texto:
        return ""
    if len(texto) >= 10 and texto[4] == "-" and texto[7] == "-":
        return texto[:10]
    if len(texto) >= 10 and texto[2] == "/" and texto[5] == "/":
        d, m, a = texto[:10].split("/")
        return f"{a}-{m}-{d}"
    return texto


def _garantir_colunas_migracao(db: _ConexaoWrapper):
    comandos_bens = [
        "ALTER TABLE bens ADD COLUMN doc_nuvem_ref TEXT",
        "ALTER TABLE bens ADD COLUMN data_baixa TEXT",
        "ALTER TABLE bens ADD COLUMN motivo_baixa TEXT",
    ]
    comandos_emprestimos = [
        "ALTER TABLE emprestimos ADD COLUMN data_retorno_efetivo TEXT",
        "ALTER TABLE emprestimos ADD COLUMN recebedor_devolucao TEXT",
    ]
    for sql in comandos_bens + comandos_emprestimos:
        try:
            db.execute(sql)
            db.commit()
        except Exception:
            db.rollback()


def init_db():
    db = _conectar()
    try:
        is_pg = db.is_postgres
        pk_sql = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"

        db.execute(f"""
            CREATE TABLE IF NOT EXISTS bens (
                id {pk_sql},
                codigo_pat TEXT UNIQUE NOT NULL,
                categoria TEXT NOT NULL,
                descricao TEXT NOT NULL,
                marca_modelo TEXT,
                numero_serie TEXT,
                localizacao TEXT,
                estado TEXT DEFAULT 'Bom',
                origem TEXT DEFAULT 'Compra',
                data_entrada TEXT,
                valor_estimado REAL DEFAULT 0.0,
                responsavel TEXT,
                observacoes TEXT,
                doc_nuvem_ref TEXT,
                data_baixa TEXT,
                motivo_baixa TEXT,
                status_disponibilidade TEXT DEFAULT 'Disponível',
                criado_em TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        db.execute(f"""
            CREATE TABLE IF NOT EXISTS emprestimos (
                id {pk_sql},
                protocolo TEXT UNIQUE NOT NULL,
                solicitante_nome TEXT NOT NULL,
                solicitante_cpf TEXT,
                solicitante_telefone TEXT,
                ministerio TEXT,
                finalidade TEXT,
                data_saida TEXT,
                data_prevista_retorno TEXT,
                data_retorno_efetivo TEXT,
                recebedor_devolucao TEXT,
                observacoes TEXT,
                observacoes_devolucao TEXT,
                status TEXT DEFAULT 'Em Aberto',
                criado_em TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        db.execute(f"""
            CREATE TABLE IF NOT EXISTS emprestimo_itens (
                id {pk_sql},
                emprestimo_id INTEGER NOT NULL,
                bem_id INTEGER NOT NULL,
                codigo_pat TEXT NOT NULL,
                descricao_bem TEXT NOT NULL,
                qtd_detalhe TEXT DEFAULT '1 un.',
                estado_saida TEXT DEFAULT 'Bom'
            )
        """)

        db.commit()
        _garantir_colunas_migracao(db)
    finally:
        db.close()


def proximo_codigo_pat() -> str:
    db = _conectar()
    try:
        cur = db.execute("SELECT codigo_pat FROM bens")
        rows = cur.fetchall()
        maior = 0
        for r in rows:
            cod = str(_row_to_dict(r).get("codigo_pat") or "")
            m = re.search(r"(\d+)$", cod)
            if m:
                num = int(m.group(1))
                if num > maior:
                    maior = num
        return f"PAT-{maior + 1:04d}"
    finally:
        db.close()


def listar_bens(apenas_disponiveis: bool = False) -> list[dict]:
    db = _conectar()
    try:
        if apenas_disponiveis:
            cur = db.execute(
                """
                SELECT * FROM bens
                WHERE status_disponibilidade = 'Disponível'
                  AND COALESCE(estado, 'Bom') <> 'Baixado'
                ORDER BY codigo_pat ASC, id ASC
                """
            )
        else:
            cur = db.execute("SELECT * FROM bens ORDER BY codigo_pat ASC, id ASC")
        return [_row_to_dict(r) for r in cur.fetchall()]
    finally:
        db.close()


def buscar_bem_por_codigo(codigo_pat: str) -> Optional[dict]:
    cod = _normalizar_codigo_pat(codigo_pat)
    if not cod:
        return None
    db = _conectar()
    try:
        cur = db.execute("SELECT * FROM bens WHERE UPPER(codigo_pat) = %s", (cod,))
        row = cur.fetchone()
        return _row_to_dict(row) if row else None
    finally:
        db.close()


def cadastrar_bem(dados: dict) -> tuple[bool, str]:
    codigo = _normalizar_codigo_pat(dados.get("codigo_pat", ""))
    descricao = (dados.get("descricao") or "").strip()
    categoria = (dados.get("categoria") or "Outros").strip() or "Outros"
    if not codigo or not descricao:
        return False, "Código patrimonial e descrição são obrigatórios."

    estado = _normalizar_estado(dados.get("estado", "Bom"))
    origem = _normalizar_origem(dados.get("origem", "Compra"))
    valor = _parse_valor_estimado(dados.get("valor_estimado", 0.0))
    data_entrada = _parse_data_iso(dados.get("data_entrada"), padrao_hoje=True)
    motivo_baixa = (dados.get("motivo_baixa") or "").strip()
    data_baixa = _parse_data_iso(dados.get("data_baixa"), padrao_hoje=False)

    if estado == "Baixado":
        status_disp = "Baixado"
        if not data_baixa:
            data_baixa = date.today().strftime("%Y-%m-%d")
    else:
        status_disp = "Disponível"
        data_baixa = ""
        motivo_baixa = ""

    db = _conectar()
    try:
        cur_dup = db.execute("SELECT id FROM bens WHERE UPPER(codigo_pat) = %s", (codigo,))
        if cur_dup.fetchone():
            return False, f"Já existe um bem cadastrado com o código {codigo}."

        db.execute(
            """
            INSERT INTO bens (
                codigo_pat, categoria, descricao, marca_modelo, numero_serie,
                localizacao, estado, origem, data_entrada, valor_estimado,
                responsavel, observacoes, doc_nuvem_ref, data_baixa, motivo_baixa,
                status_disponibilidade
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                codigo,
                categoria,
                descricao,
                (dados.get("marca_modelo") or "").strip(),
                (dados.get("numero_serie") or "").strip(),
                (dados.get("localizacao") or "").strip(),
                estado,
                origem,
                data_entrada,
                valor,
                (dados.get("responsavel") or "").strip(),
                (dados.get("observacoes") or "").strip(),
                (dados.get("doc_nuvem_ref") or "").strip(),
                data_baixa,
                motivo_baixa,
                status_disp,
            ),
        )
        db.commit()
        return True, f"Bem {codigo} cadastrado com sucesso."
    except Exception as exc:
        db.rollback()
        return False, f"Erro ao cadastrar bem: {exc}"
    finally:
        db.close()


def atualizar_bem_e_baixa(
    bem_id: int,
    dados: dict,
    dar_baixa: bool = False,
    motivo_baixa: str = "",
    reativar_bem: bool = False,
) -> tuple[bool, str]:
    codigo = _normalizar_codigo_pat(dados.get("codigo_pat", ""))
    descricao = (dados.get("descricao") or "").strip()
    if not codigo or not descricao:
        return False, "Código patrimonial e descrição são obrigatórios."

    estado = _normalizar_estado(dados.get("estado", "Bom"))
    origem = _normalizar_origem(dados.get("origem", "Compra"))
    valor = _parse_valor_estimado(dados.get("valor_estimado", 0.0))
    motivo = (motivo_baixa or dados.get("motivo_baixa") or "").strip()

    db = _conectar()
    try:
        cur_atual = db.execute("SELECT * FROM bens WHERE id = %s", (bem_id,))
        atual = _row_to_dict(cur_atual.fetchone())
        if not atual:
            return False, "Item não encontrado no banco."

        status_disp = atual.get("status_disponibilidade") or "Disponível"
        data_baixa = atual.get("data_baixa") or ""

        if dar_baixa:
            estado = "Baixado"
            status_disp = "Baixado"
            data_baixa = date.today().strftime("%Y-%m-%d")
        elif reativar_bem:
            if estado == "Baixado":
                estado = "Regular"
            status_disp = "Emprestado" if status_disp == "Emprestado" else "Disponível"
            data_baixa = ""
            motivo = ""
        elif estado == "Baixado":
            status_disp = "Baixado"
            if not data_baixa:
                data_baixa = date.today().strftime("%Y-%m-%d")

        db.execute(
            """
            UPDATE bens SET
                codigo_pat = %s,
                categoria = %s,
                descricao = %s,
                marca_modelo = %s,
                numero_serie = %s,
                localizacao = %s,
                estado = %s,
                origem = %s,
                valor_estimado = %s,
                responsavel = %s,
                doc_nuvem_ref = %s,
                observacoes = %s,
                data_baixa = %s,
                motivo_baixa = %s,
                status_disponibilidade = %s
            WHERE id = %s
            """,
            (
                codigo,
                (dados.get("categoria") or "Outros").strip(),
                descricao,
                (dados.get("marca_modelo") or "").strip(),
                (dados.get("numero_serie") or "").strip(),
                (dados.get("localizacao") or "").strip(),
                estado,
                origem,
                valor,
                (dados.get("responsavel") or "").strip(),
                (dados.get("doc_nuvem_ref") or "").strip(),
                (dados.get("observacoes") or "").strip(),
                data_baixa,
                motivo,
                status_disp,
                bem_id,
            ),
        )
        db.commit()
        return True, f"Registro {codigo} atualizado com sucesso."
    except Exception as exc:
        db.rollback()
        return False, f"Erro ao atualizar bem: {exc}"
    finally:
        db.close()


def importar_bens_lote(
    registros: list[dict],
    modo_duplicado: str = "ignorar",
) -> tuple[bool, str, dict]:
    """Importa bens em lote com suporte a ignorar ou atualizar duplicados por codigo_pat."""
    resumo = {
        "inseridos": 0,
        "atualizados": 0,
        "ignorados": 0,
        "erros": 0,
        "erros_detalhes": [],
    }
    if not registros:
        return False, "Nenhum registro válido para importar.", resumo

    modo = "atualizar" if (modo_duplicado or "").lower().startswith("atual") else "ignorar"
    db = _conectar()
    try:
        for idx, reg in enumerate(registros, start=1):
            codigo = _normalizar_codigo_pat(reg.get("codigo_pat", ""))
            descricao = (reg.get("descricao") or "").strip()
            categoria = (reg.get("categoria") or "Outros").strip() or "Outros"

            if not codigo or not descricao:
                resumo["erros"] += 1
                resumo["erros_detalhes"].append({
                    "linha": idx,
                    "codigo_pat": codigo or "(vazio)",
                    "motivo": "codigo_pat e descricao são obrigatórios.",
                })
                continue

            try:
                estado = _normalizar_estado(reg.get("estado", "Bom"))
                origem = _normalizar_origem(reg.get("origem", "Compra"))
                valor = _parse_valor_estimado(reg.get("valor_estimado", 0.0))
                data_entrada = _parse_data_iso(reg.get("data_entrada"), padrao_hoje=True)
                motivo_baixa = (reg.get("motivo_baixa") or "").strip()
                data_baixa = _parse_data_iso(reg.get("data_baixa"), padrao_hoje=False)

                if estado == "Baixado":
                    status_disp = "Baixado"
                    if not data_baixa:
                        data_baixa = date.today().strftime("%Y-%m-%d")
                else:
                    status_disp = "Disponível"
                    data_baixa = ""
                    motivo_baixa = ""

                cur_dup = db.execute(
                    "SELECT id, status_disponibilidade FROM bens WHERE UPPER(codigo_pat) = %s",
                    (codigo,),
                )
                existente = cur_dup.fetchone()

                if existente:
                    if modo == "ignorar":
                        resumo["ignorados"] += 1
                        continue
                    existente_dict = _row_to_dict(existente)
                    status_atual = existente_dict.get("status_disponibilidade") or "Disponível"
                    status_final = "Emprestado" if status_atual == "Emprestado" else status_disp
                    db.execute(
                        """
                        UPDATE bens SET
                            categoria = %s,
                            descricao = %s,
                            marca_modelo = %s,
                            numero_serie = %s,
                            localizacao = %s,
                            estado = %s,
                            origem = %s,
                            data_entrada = %s,
                            valor_estimado = %s,
                            responsavel = %s,
                            observacoes = %s,
                            doc_nuvem_ref = %s,
                            data_baixa = %s,
                            motivo_baixa = %s,
                            status_disponibilidade = %s
                        WHERE id = %s
                        """,
                        (
                            categoria,
                            descricao,
                            (reg.get("marca_modelo") or "").strip(),
                            (reg.get("numero_serie") or "").strip(),
                            (reg.get("localizacao") or "").strip(),
                            estado,
                            origem,
                            data_entrada,
                            valor,
                            (reg.get("responsavel") or "").strip(),
                            (reg.get("observacoes") or "").strip(),
                            (reg.get("doc_nuvem_ref") or "").strip(),
                            data_baixa,
                            motivo_baixa,
                            status_final,
                            existente_dict["id"],
                        ),
                    )
                    resumo["atualizados"] += 1
                else:
                    db.execute(
                        """
                        INSERT INTO bens (
                            codigo_pat, categoria, descricao, marca_modelo, numero_serie,
                            localizacao, estado, origem, data_entrada, valor_estimado,
                            responsavel, observacoes, doc_nuvem_ref, data_baixa, motivo_baixa,
                            status_disponibilidade
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            codigo,
                            categoria,
                            descricao,
                            (reg.get("marca_modelo") or "").strip(),
                            (reg.get("numero_serie") or "").strip(),
                            (reg.get("localizacao") or "").strip(),
                            estado,
                            origem,
                            data_entrada,
                            valor,
                            (reg.get("responsavel") or "").strip(),
                            (reg.get("observacoes") or "").strip(),
                            (reg.get("doc_nuvem_ref") or "").strip(),
                            data_baixa,
                            motivo_baixa,
                            status_disp,
                        ),
                    )
                    resumo["inseridos"] += 1
            except Exception as exc_linha:
                if db.is_postgres:
                    db.rollback()
                resumo["erros"] += 1
                resumo["erros_detalhes"].append({
                    "linha": idx,
                    "codigo_pat": codigo,
                    "motivo": str(exc_linha),
                })

        db.commit()
        return True, "Importação em lote concluída.", resumo
    except Exception as exc:
        db.rollback()
        return False, f"Falha geral na importação em lote: {exc}", resumo
    finally:
        db.close()


def criar_emprestimo(cabecalho: dict, itens: list[dict]) -> tuple[bool, str, Optional[str]]:
    if not itens:
        return False, "Selecione ao menos um bem para o empréstimo.", None

    protocolo = f"EMP-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    db = _conectar()
    try:
        db.execute(
            """
            INSERT INTO emprestimos (
                protocolo, solicitante_nome, solicitante_cpf, solicitante_telefone,
                ministerio, finalidade, data_saida, data_prevista_retorno,
                observacoes, status
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'Em Aberto')
            """,
            (
                protocolo,
                (cabecalho.get("solicitante_nome") or "").strip(),
                (cabecalho.get("solicitante_cpf") or "").strip(),
                (cabecalho.get("solicitante_telefone") or "").strip(),
                (cabecalho.get("ministerio") or "").strip(),
                (cabecalho.get("finalidade") or "").strip(),
                (cabecalho.get("data_saida") or "").strip(),
                (cabecalho.get("data_prevista_retorno") or "").strip(),
                (cabecalho.get("observacoes") or "").strip(),
            ),
        )

        cur_id = db.execute("SELECT id FROM emprestimos WHERE protocolo = %s", (protocolo,))
        emp_row = _row_to_dict(cur_id.fetchone())
        emprestimo_id = emp_row["id"]

        for it in itens:
            bem_id = it["bem_id"]
            db.execute(
                """
                INSERT INTO emprestimo_itens (
                    emprestimo_id, bem_id, codigo_pat, descricao_bem, qtd_detalhe, estado_saida
                ) VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    emprestimo_id,
                    bem_id,
                    it.get("codigo_pat", ""),
                    it.get("descricao_bem", ""),
                    it.get("qtd_detalhe", "1 un."),
                    it.get("estado_saida", "Bom"),
                ),
            )
            db.execute(
                "UPDATE bens SET status_disponibilidade = 'Emprestado' WHERE id = %s",
                (bem_id,),
            )

        db.commit()
        return True, f"Empréstimo registrado sob protocolo {protocolo}.", protocolo
    except Exception as exc:
        db.rollback()
        return False, f"Erro ao registrar empréstimo: {exc}", None
    finally:
        db.close()


def listar_emprestimos() -> list[dict]:
    db = _conectar()
    try:
        cur = db.execute("SELECT * FROM emprestimos ORDER BY id DESC")
        emprestimos = [_row_to_dict(r) for r in cur.fetchall()]
        if not emprestimos:
            return []

        cur_itens = db.execute("SELECT * FROM emprestimo_itens ORDER BY id ASC")
        itens_por_emp: dict[int, list[dict]] = {}
        for r in cur_itens.fetchall():
            it = _row_to_dict(r)
            itens_por_emp.setdefault(it["emprestimo_id"], []).append(it)

        for emp in emprestimos:
            emp["itens"] = itens_por_emp.get(emp["id"], [])
        return emprestimos
    finally:
        db.close()


def concluir_devolucao(
    emprestimo_id: int,
    observacoes_devolucao: str = "",
    recebedor_devolucao: Optional[str] = None,
) -> tuple[bool, str]:
    db = _conectar()
    try:
        cur = db.execute("SELECT * FROM emprestimos WHERE id = %s", (emprestimo_id,))
        emp = _row_to_dict(cur.fetchone())
        if not emp:
            return False, "Empréstimo não encontrado."

        data_retorno = date.today().strftime("%Y-%m-%d")
        recebedor = (recebedor_devolucao or emp.get("recebedor_devolucao") or "Diretoria de Patrimônio").strip()

        db.execute(
            """
            UPDATE emprestimos SET
                status = 'Devolvido',
                data_retorno_efetivo = %s,
                recebedor_devolucao = %s,
                observacoes_devolucao = %s
            WHERE id = %s
            """,
            (
                data_retorno,
                recebedor,
                (observacoes_devolucao or "").strip(),
                emprestimo_id,
            ),
        )

        cur_itens = db.execute("SELECT bem_id FROM emprestimo_itens WHERE emprestimo_id = %s", (emprestimo_id,))
        for r in cur_itens.fetchall():
            bem_id = _row_to_dict(r)["bem_id"]
            db.execute(
                """
                UPDATE bens
                SET status_disponibilidade = 'Disponível'
                WHERE id = %s AND COALESCE(estado, 'Bom') <> 'Baixado'
                """,
                (bem_id,),
            )

        db.commit()
        return True, f"Devolução do protocolo {emp['protocolo']} concluída."
    except Exception as exc:
        db.rollback()
        return False, f"Erro ao concluir devolução: {exc}"
    finally:
        db.close()


def obter_relatorio_periodo(ano: int, mes: Optional[int] = None) -> dict:
    """Retorna entradas, empréstimos, devoluções e linha do tempo ('quem', 'o quê', 'quando')."""
    prefixo = f"{ano:04d}-{mes:02d}" if mes else f"{ano:04d}-"

    bens = listar_bens(apenas_disponiveis=False)
    emprestimos = listar_emprestimos()

    entradas: list[dict] = []
    for b in bens:
        dt_ent = _converter_data_para_iso(str(b.get("data_entrada") or ""))
        if dt_ent.startswith(prefixo):
            quem_ent = (b.get("responsavel") or "").strip() or "Não informado"
            origem_ent = (b.get("origem") or "").strip()
            if origem_ent:
                quem_ent = f"{quem_ent} ({origem_ent})"
            entradas.append({
                "data": dt_ent,
                "tipo": "Entrada de Bem",
                "protocolo_ou_pat": b.get("codigo_pat", ""),
                "quem": quem_ent,
                "detalhe": f"{b.get('categoria', '')} — {b.get('descricao', '')}",
                "origem_ou_destino": b.get("localizacao") or origem_ent or "-",
                "valor_estimado": float(b.get("valor_estimado") or 0.0),
                "status": b.get("estado", ""),
            })

    saidas: list[dict] = []
    devolucoes: list[dict] = []
    for e in emprestimos:
        dt_saida_iso = _converter_data_para_iso(str(e.get("data_saida") or ""))
        itens_emp = e.get("itens") or []
        resumo_itens = ", ".join(
            f"{it.get('codigo_pat', '')} ({it.get('qtd_detalhe', '1 un.')})" for it in itens_emp
        ) or "Sem itens"

        solicitante = (e.get("solicitante_nome") or "").strip() or "Não informado"
        quem_emp = f"{solicitante} ({e['ministerio']})" if e.get("ministerio") else solicitante

        if dt_saida_iso.startswith(prefixo):
            saidas.append({
                "data": dt_saida_iso,
                "tipo": "Empréstimo (Saída)",
                "protocolo_ou_pat": e.get("protocolo", ""),
                "quem": quem_emp,
                "detalhe": resumo_itens,
                "origem_ou_destino": e.get("finalidade") or "-",
                "valor_estimado": 0.0,
                "status": e.get("status", "Em Aberto"),
            })

        if e.get("status") == "Devolvido":
            dt_ret_raw = e.get("data_retorno_efetivo") or e.get("data_prevista_retorno") or ""
            dt_ret_iso = _converter_data_para_iso(str(dt_ret_raw))
            if dt_ret_iso.startswith(prefixo):
                recebedor = (e.get("recebedor_devolucao") or "Patrimônio").strip()
                devolucoes.append({
                    "data": dt_ret_iso,
                    "tipo": "Devolução (Retorno)",
                    "protocolo_ou_pat": e.get("protocolo", ""),
                    "quem": f"Devolveu: {solicitante} | Recebeu: {recebedor}",
                    "detalhe": resumo_itens,
                    "origem_ou_destino": e.get("observacoes_devolucao") or "Conferido",
                    "valor_estimado": 0.0,
                    "status": "Devolvido",
                })

    movimentacoes = sorted(
        entradas + saidas + devolucoes,
        key=lambda x: x["data"],
        reverse=True,
    )

    return {
        "periodo": f"{mes:02d}/{ano}" if mes else f"Ano {ano}",
        "entradas": entradas,
        "saidas": saidas,
        "devolucoes": devolucoes,
        "movimentacoes": movimentacoes,
    }


def gerar_modelo_inventario_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Inventario_Importacao"
    ws.views.sheetView[0].showGridLines = True

    headers = [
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

    header_fill = PatternFill("solid", fgColor="1F3864")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    border_cell = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border_cell
    ws.row_dimensions[1].height = 26

    exemplo = [
        "PAT-0001",
        "Som e Mídia",
        "Mesa de som digital 24 canais",
        "Behringer X32",
        "SN-001",
        "Sala de Som",
        "Bom",
        "Compra",
        date.today().strftime("%Y-%m-%d"),
        4500.00,
        "Ministério de Louvor",
        "Exemplo de linha (pode substituir)",
        "NF-001/2026",
        "",
        "",
    ]
    for col_idx, val in enumerate(exemplo, start=1):
        cell = ws.cell(row=2, column=col_idx, value=val)
        cell.border = border_cell
        if col_idx == 10:
            cell.number_format = "#,##0.00"

    dv_estado = DataValidation(type="list", formula1='"Ótimo,Bom,Regular,Ruim,Baixado"', allow_blank=True)
    dv_origem = DataValidation(type="list", formula1='"Compra,Doação,Comodato / Terceiros"', allow_blank=True)
    ws.add_data_validation(dv_estado)
    ws.add_data_validation(dv_origem)
    dv_estado.add("G2:G200")
    dv_origem.add("H2:H200")

    for col_idx in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = 20

    ws.freeze_panes = "A2"

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()