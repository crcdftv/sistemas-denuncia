"""
Módulo de banco de dados SQLite para o extrator CRCDF.
"""

import hashlib
import os
import sqlite3
from datetime import datetime, timedelta, date
from typing import Optional


DB_PATH = r"\\192.168.0.120\automacoes\denuncia\denuncias.db"


def get_conn() -> sqlite3.Connection:
    # timeout=30 (busy timeout): evita "database is locked" quando duas
    # estações gravam no mesmo banco pela rede.
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def _hash_senha(senha: str, salt: str = None) -> str:
    """Gera hash SHA-256 da senha com salt."""
    if salt is None:
        salt = os.urandom(16).hex()
    hash_obj = hashlib.sha256(f"{salt}{senha}".encode("utf-8")).hexdigest()
    return f"{salt}:{hash_obj}"


def _verificar_senha(senha: str, hash_armazenado: str) -> bool:
    """Verifica se a senha confere com o hash armazenado."""
    if not hash_armazenado or ":" not in hash_armazenado:
        return False
    salt, _ = hash_armazenado.split(":", 1)
    return _hash_senha(senha, salt) == hash_armazenado


def init_db():
    """Cria as tabelas caso não existam."""
    conn = get_conn()
    cur = conn.cursor()
    cur.executescript("""
        CREATE TABLE IF NOT EXISTS denuncias (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            controle        TEXT UNIQUE NOT NULL,
            data_denuncia   TEXT,
            denunciante     TEXT,
            cpf_cnpj        TEXT,
            email           TEXT,
            telefone        TEXT,
            endereco        TEXT,
            denunciado      TEXT,
            registro        TEXT,
            cpf_cnpj_denunciado TEXT,
            extraido_em     TEXT DEFAULT (datetime('now','localtime')),
            sessao_id       TEXT
        );

        CREATE TABLE IF NOT EXISTS sessoes (
            id              TEXT PRIMARY KEY,
            iniciada_em     TEXT DEFAULT (datetime('now','localtime')),
            encerrada_em    TEXT,
            total_encontrado INTEGER DEFAULT 0,
            total_extraido  INTEGER DEFAULT 0,
            total_erros     INTEGER DEFAULT 0,
            usuario         TEXT,
            quantidade_cfg  INTEGER DEFAULT 0
        );

        -- TABELAS PARA AS OPÇÕES DINÂMICAS
        CREATE TABLE IF NOT EXISTS fiscais (
            nome TEXT PRIMARY KEY
        );

        CREATE TABLE IF NOT EXISTS situacoes (
            nome TEXT PRIMARY KEY
        );

        -- TABELA DE USUÁRIOS (NOVO)
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT UNIQUE NOT NULL,
            senha TEXT NOT NULL,
            tipo TEXT DEFAULT 'comum',
            ativo INTEGER DEFAULT 1,
            criado_em TEXT DEFAULT (datetime('now','localtime')),
            criado_por TEXT
        );

        -- TABELA DE LOGS DE AUDITORIA (NOVO)
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario TEXT NOT NULL,
            acao TEXT NOT NULL,
            detalhes TEXT,
            data_hora TEXT DEFAULT (datetime('now','localtime'))
        );

        CREATE INDEX IF NOT EXISTS idx_controle ON denuncias(controle);
        CREATE INDEX IF NOT EXISTS idx_sessao   ON denuncias(sessao_id);
        CREATE INDEX IF NOT EXISTS idx_logs_usuario ON logs(usuario);
        CREATE INDEX IF NOT EXISTS idx_logs_data ON logs(data_hora);
    """)
    conn.commit()

    _garantir_colunas_denuncias(conn)
    _remover_unique_controle(conn)
    _preencher_prazos_90_dias(conn)
    _criar_admins_padrao(conn)
    conn.close()


def _criar_admins_padrao(conn: sqlite3.Connection):
    """Cria o administrador padrão se não existir."""
    nome = "JEFFERSON"
    senha = "190823"
    existe = conn.execute(
        "SELECT 1 FROM usuarios WHERE nome = ?", (nome,)
    ).fetchone()
    if not existe:
        hash_senha = _hash_senha(senha)
        conn.execute(
            "INSERT INTO usuarios (nome, senha, tipo, criado_por) VALUES (?, ?, 'admin', 'SISTEMA')",
            (nome, hash_senha),
        )
    conn.commit()


# --- NOVAS FUNÇÕES PARA FISCAIS E SITUAÇÕES ---

def listar_fiscais() -> list[str]:
    conn = get_conn()
    rows = conn.execute("SELECT nome FROM fiscais ORDER BY nome").fetchall()
    conn.close()
    return [r["nome"] for r in rows]


def adicionar_fiscal(nome: str) -> bool:
    if not nome: return False
    conn = get_conn()
    try:
        conn.execute("INSERT OR IGNORE INTO fiscais (nome) VALUES (?)", (nome,))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def remover_fiscal(nome: str) -> bool:
    conn = get_conn()
    try:
        conn.execute("DELETE FROM fiscais WHERE nome = ?", (nome,))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def listar_situacoes() -> list[str]:
    conn = get_conn()
    rows = conn.execute("SELECT nome FROM situacoes ORDER BY nome").fetchall()
    conn.close()
    return [r["nome"] for r in rows]


def adicionar_situacao(nome: str) -> bool:
    if not nome: return False
    conn = get_conn()
    try:
        conn.execute("INSERT OR IGNORE INTO situacoes (nome) VALUES (?)", (nome,))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def remover_situacao(nome: str) -> bool:
    conn = get_conn()
    try:
        conn.execute("DELETE FROM situacoes WHERE nome = ?", (nome,))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def _norm_valor(v: str) -> str:
    """Normaliza texto para comparação: minúsculas, sem espaços duplicados."""
    return " ".join((v or "").strip().lower().split())


def _mesma_representacao(dados: dict, linha: sqlite3.Row) -> bool:
    """True se o registro da linha tem os mesmos dados principais da representação
    (data, denunciado e denunciante). Só assim é considerado duplicado."""
    return (
        _norm_valor(linha["data_denuncia"]) == _norm_valor(dados.get("Data", ""))
        and _norm_valor(linha["denunciado"]) == _norm_valor(dados.get("Denunciado", ""))
        and _norm_valor(linha["denunciante"]) == _norm_valor(dados.get("Denunciante", ""))
    )


def buscar_duplicatas(dados: dict, id_excluir: int = None) -> list[dict]:
    """Procura registros já existentes com os mesmos dados e retorna a lista
    de correspondências (dicts completos) com o campo "_motivo":
      - "controle_dados": mesmo Controle E mesmos dados principais
        (data, denunciado, denunciante) -> duplicidade exata.
      - "proc_sei": mesmo Nº PROC.SEI -> pode ser o mesmo processo com outra
        denúncia; tratado como aviso (não bloqueia).
    id_excluir: id a ignorar (usado na edição do próprio registro)."""
    controle = _normalizar_controle(dados.get("Controle", ""))
    sei = (dados.get("PROC_SEI", "") or "").strip().upper()
    if not controle and not sei:
        return []

    conn = get_conn()
    try:
        encontrados: list[dict] = []
        vistos: set = set()

        if controle:
            rows = conn.execute(
                "SELECT * FROM denuncias "
                "WHERE replace(upper(trim(controle)),'-','') = ?",
                (controle,),
            ).fetchall()
            for r in rows:
                if id_excluir and r["id"] == id_excluir:
                    continue
                if _mesma_representacao(dados, r):
                    encontrados.append({**dict(r), "_motivo": "controle_dados"})
                    vistos.add(r["id"])

        if sei:
            rows = conn.execute(
                "SELECT * FROM denuncias WHERE upper(trim(proc_sei)) = ?",
                (sei,),
            ).fetchall()
            for r in rows:
                if id_excluir and r["id"] == id_excluir:
                    continue
                if r["id"] in vistos:
                    continue
                encontrados.append({**dict(r), "_motivo": "proc_sei"})
                vistos.add(r["id"])

        return encontrados
    finally:
        conn.close()


def denuncia_duplicada(dados: dict, id_excluir: int = None) -> bool:
    """True se já existe registro com o mesmo controle E os mesmos dados
    principais (data, denunciado, denunciante). Apenas o controle igual
    NÃO caracteriza duplicidade. Idênticos aos demais campos (ex.: PROC.SEI)
    não bloqueiam."""
    return any(
        d["_motivo"] == "controle_dados"
        for d in buscar_duplicatas(dados, id_excluir=id_excluir)
    )


def _remover_unique_controle(conn: sqlite3.Connection):
    """Recria a tabela denuncias sem a restrição UNIQUE na coluna controle,
    permitindo registros distintos com o mesmo controle (ex.: dois EMAIL 2026/000160
    com dados diferentes). Preserva todos os dados e índices."""
    idxs = conn.execute("PRAGMA index_list('denuncias')").fetchall()
    tem_unique = any(r["unique"] and r["origin"] == "u" for r in idxs)
    if not tem_unique:
        return

    cols_info = conn.execute("PRAGMA table_info(denuncias)").fetchall()
    col_defs = []
    for c in cols_info:
        segment = f'"{c["name"]}" {c["type"]}'
        if c["notnull"]:
            segment += " NOT NULL"
        if c["dflt_value"] is not None:
            segment += f" DEFAULT ({c['dflt_value']})"
        if c["pk"]:
            segment += " PRIMARY KEY AUTOINCREMENT"
        col_defs.append(segment)
    colnames = [c["name"] for c in cols_info]

    conn.execute("CREATE TABLE denuncias_novo (" + ", ".join(col_defs) + ")")
    conn.execute(
        f'INSERT INTO denuncias_novo ({", ".join(colnames)}) '
        f'SELECT {", ".join(colnames)} FROM denuncias')
    conn.execute("DROP TABLE denuncias")
    conn.execute("ALTER TABLE denuncias_novo RENAME TO denuncias")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_controle ON denuncias(controle)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sessao ON denuncias(sessao_id)")
    conn.commit()
    print("[DB] Restrição UNIQUE de controle removida.")


def _garantir_colunas_denuncias(conn: sqlite3.Connection):
        # Garantir colunas extras incluindo tipo (DEN ou REP)
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(denuncias)").fetchall()
        }
        alter_cmds = []
        if "prazo_90_dias" not in cols:
            alter_cmds.append("ALTER TABLE denuncias ADD COLUMN prazo_90_dias TEXT")
        if "fiscal" not in cols:
            alter_cmds.append("ALTER TABLE denuncias ADD COLUMN fiscal TEXT")
        if "situacao" not in cols:
            alter_cmds.append("ALTER TABLE denuncias ADD COLUMN situacao TEXT")
        if "cpf_cnpj_denunciado" not in cols:
            alter_cmds.append("ALTER TABLE denuncias ADD COLUMN cpf_cnpj_denunciado TEXT")
        if "data_admissibilidade" not in cols:
            alter_cmds.append("ALTER TABLE denuncias ADD COLUMN data_admissibilidade TEXT")
        if "proc_sei" not in cols:
            alter_cmds.append("ALTER TABLE denuncias ADD COLUMN proc_sei TEXT")
        if "admitida" not in cols:
            alter_cmds.append("ALTER TABLE denuncias ADD COLUMN admitida TEXT")
        if "data_arquivamento" not in cols:
            alter_cmds.append("ALTER TABLE denuncias ADD COLUMN data_arquivamento TEXT")
        # nova coluna tipo, padrão DENÚNCIA
        if "tipo" not in cols:
            alter_cmds.append("ALTER TABLE denuncias ADD COLUMN tipo TEXT DEFAULT 'DEN'")
        if "num_protocolo" not in cols:
            alter_cmds.append("ALTER TABLE denuncias ADD COLUMN num_protocolo TEXT")

        for cmd in alter_cmds:
            conn.execute(cmd)
        if alter_cmds:
            conn.commit()


def _parse_data_texto(valor: str):
    valor = (valor or "").strip()
    if not valor:
        return None
    formatos = (
        "%d/%m/%Y",
        "%d/%m/%Y %H:%M:%S",
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
    )
    for formato in formatos:
        try:
            return datetime.strptime(valor, formato)
        except Exception:
            pass
    return None


DATA_VIGENCIA_NOVO_PRAZO = date(2026, 4, 20)


def dias_prazo_apuracao(data_denuncia) -> int:
    """Dias de prazo de apuração conforme a data de recebimento:
    90 dias até 19/04/2026; 120 dias a partir de 20/04/2026."""
    if isinstance(data_denuncia, datetime):
        data_base = data_denuncia.date()
    elif isinstance(data_denuncia, date):
        data_base = data_denuncia
    else:
        dt = _parse_data_texto(data_denuncia)
        data_base = dt.date() if dt else None
    if data_base and data_base >= DATA_VIGENCIA_NOVO_PRAZO:
        return 120
    return 90


def _calcular_prazo_apuracao(data_denuncia: str) -> str:
    data_base = _parse_data_texto(data_denuncia)
    if not data_base:
        return ""
    return (data_base + timedelta(days=dias_prazo_apuracao(data_base))).strftime("%d/%m/%Y")


def _preencher_prazos_90_dias(conn: sqlite3.Connection):
    """Preenche prazos vazios e corrige registros recebidos a partir de
    20/04/2026 que ainda estejam com prazo de 90 dias (nova regra: 120 dias)."""
    rows = conn.execute(
        """
        SELECT id, data_denuncia, prazo_90_dias
          FROM denuncias
         WHERE COALESCE(TRIM(data_denuncia), '') <> ''
        """
    ).fetchall()

    atualizacoes = []
    for row in rows:
        prazo = _calcular_prazo_apuracao(row["data_denuncia"])
        if prazo and prazo != (row["prazo_90_dias"] or "").strip():
            atualizacoes.append((prazo, row["id"]))

    if atualizacoes:
        conn.executemany(
            "UPDATE denuncias SET prazo_90_dias = ? WHERE id = ?",
            atualizacoes,
        )
        conn.commit()


def criar_sessao(usuario: str, quantidade_cfg: int) -> str:
    """Cria um registro de sessão e retorna o ID."""
    sessao_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    conn = get_conn()
    conn.execute(
        "INSERT INTO sessoes (id, usuario, quantidade_cfg) VALUES (?, ?, ?)",
        (sessao_id, usuario, quantidade_cfg)
    )
    conn.commit()
    conn.close()
    return sessao_id


def encerrar_sessao(sessao_id: str, encontrado: int, extraido: int, erros: int):
    conn = get_conn()
    conn.execute("""
        UPDATE sessoes SET encerrada_em = datetime('now','localtime'),
            total_encontrado = ?, total_extraido = ?, total_erros = ?
        WHERE id = ?
    """, (encontrado, extraido, erros, sessao_id))
    conn.commit()
    conn.close()


# --- Trava de extração compartilhada ---------------------------------------
# O agendamento (config.ini) é compartilhado na rede: todas as estações
# abertas disparam a extração no mesmo horário. Sem trava, duas extrações
# rodavam em paralelo e gravavam os mesmos registros em duplicidade.
TRAVA_EXTRACAO = "extracao"
TRAVA_EXPIRACAO_HORAS = 6


def _criar_tabela_trava(conn: sqlite3.Connection):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS trava_execucao (
            chave TEXT PRIMARY KEY,
            usuario TEXT,
            maquina TEXT,
            iniciada_em TEXT
        )
    """)


def tentar_travar_extracao(usuario: str, maquina: str = "") -> tuple[bool, str]:
    """Reserva o direito de executar uma extração (trava compartilhada via banco).
    Retorna (True, "") se reservou; (False, mensagem) se já existe outra
    extração em andamento em outra estação."""
    conn = get_conn()
    conn.isolation_level = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        _criar_tabela_trava(conn)

        # Trava expirada (extração caiu/travou): pode ser assumida.
        limite = (datetime.now() - timedelta(hours=TRAVA_EXPIRACAO_HORAS)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "DELETE FROM trava_execucao WHERE chave = ? AND iniciada_em < ?",
            (TRAVA_EXTRACAO, limite),
        )
        try:
            conn.execute(
                "INSERT INTO trava_execucao (chave, usuario, maquina, iniciada_em) "
                "VALUES (?, ?, ?, ?)",
                (TRAVA_EXTRACAO, usuario, maquina, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
            conn.execute("COMMIT")
            return True, ""
        except sqlite3.IntegrityError:
            row = conn.execute(
                "SELECT usuario, maquina, iniciada_em FROM trava_execucao WHERE chave = ?",
                (TRAVA_EXTRACAO,),
            ).fetchone()
            conn.execute("ROLLBACK")
            if not row:
                return True, ""
            msg = (
                f"Extração já em andamento (usuário {row['usuario'] or '?'}"
                + (f", máquina {row['maquina']}" if row["maquina"] else "")
                + f", desde {row['iniciada_em']})."
            )
            return False, msg
    except Exception as e:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        print(f"[DB] Erro ao tentar travar extração: {e}")
        return True, ""  # em caso de falha, não bloqueia a extração
    finally:
        conn.close()


def liberar_trava_extracao():
    """Libera a trava de extração (ao fim da extração ou ao fechar o app)."""
    conn = get_conn()
    try:
        conn.execute("DELETE FROM trava_execucao WHERE chave = ?", (TRAVA_EXTRACAO,))
        conn.commit()
    except Exception as e:
        print(f"[DB] Erro ao liberar trava de extração: {e}")
    finally:
        conn.close()


def _normalizar_controle(controle: str) -> str:
    """Normaliza o controle (trim, maiúsculas, sem hífens) pois a API
    retorna formatos inconsistentes (ex.: 54JK-255S-RR8C-Z2WJ x 54JK255SRR8CZ2WJ)."""
    return (controle or "").strip().upper().replace("-", "")


def salvar_denuncia(dados: dict, sessao_id: str, forcar_insercao: bool = False):
    """
    Insere ou atualiza uma denúncia no banco.
    Retorna o id do registro (inserido ou atualizado), ou False se houve erro.
    forcar_insercao=True grava sempre um registro novo (não atualiza os existentes).
    """
    prazo_90_dias = (dados.get("Prazo90Dias", "") or "").strip()
    if not prazo_90_dias:
        prazo_90_dias = _calcular_prazo_apuracao(dados.get("Data", ""))

    controle = _normalizar_controle(dados.get("Controle", ""))
    if not controle:
        return False

    conn = get_conn()
    conn.isolation_level = None
    try:
        # BEGIN IMMEDIATE: garante o lock de escrita já na abertura da transação,
        # serializando gravações simultâneas (ex.: duas estações extraindo ao
        # mesmo tempo). Sem isso, as duas consultavam "não existe" e inseriam
        # o mesmo registro em duplicidade.
        conn.execute("BEGIN IMMEDIATE")

        # Busca por controle normalizado: cobre registros antigos salvos com hífens
        existe = None
        if not forcar_insercao:
            existe = conn.execute(
                "SELECT id FROM denuncias WHERE replace(upper(trim(controle)),'-','') = ? LIMIT 1",
                (controle,),
            ).fetchone()
        if existe:
            conn.execute("""
                UPDATE denuncias SET
                    data_denuncia = ?,
                    denunciante   = ?,
                    cpf_cnpj      = ?,
                    email         = ?,
                    telefone      = ?,
                    endereco      = ?,
                    denunciado    = ?,
                    registro      = ?,
                    cpf_cnpj_denunciado = ?,
                    prazo_90_dias = ?,
                    fiscal        = ?,
                    situacao      = ?,
                    data_admissibilidade = ?,
                    proc_sei      = ?,
                    admitida      = ?,
                    data_arquivamento = ?,
                    num_protocolo = ?,
                    extraido_em   = datetime('now','localtime'),
                    sessao_id     = ?
                WHERE id = ?
            """, (
                dados.get("Data", ""),
                dados.get("Denunciante", ""),
                dados.get("CPF_CNPJ", ""),
                dados.get("Email", ""),
                dados.get("Telefone", ""),
                dados.get("Endereco", ""),
                dados.get("Denunciado", ""),
                dados.get("Registro", ""),
                dados.get("CPF_CNPJ_Den", ""),
                prazo_90_dias,
                dados.get("Fiscal", ""),
                dados.get("Situacao", ""),
                dados.get("DataAdmissibilidade", ""),
                dados.get("PROC_SEI", ""),
                dados.get("Admitida", ""),
                dados.get("DataArquivamento", ""),
                dados.get("NumProtocolo", ""),
                sessao_id,
                existe[0],
            ))
            conn.execute("COMMIT")
            return existe[0]
        else:
            cur = conn.execute("""
                INSERT INTO denuncias
                    (controle, data_denuncia, denunciante, cpf_cnpj, email,
                     telefone, endereco, denunciado, registro, cpf_cnpj_denunciado, sessao_id,
                     prazo_90_dias, fiscal, situacao, data_admissibilidade, proc_sei, admitida, data_arquivamento, num_protocolo, tipo)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                controle,
            dados.get("Data", ""),
            dados.get("Denunciante", ""),
            dados.get("CPF_CNPJ", ""),
            dados.get("Email", ""),
            dados.get("Telefone", ""),
            dados.get("Endereco", ""),
            dados.get("Denunciado", ""),
            dados.get("Registro", ""),
            dados.get("CPF_CNPJ_Den", ""),
            sessao_id,
            prazo_90_dias,
            dados.get("Fiscal", ""),
            dados.get("Situacao", ""),
            dados.get("DataAdmissibilidade", ""),
            dados.get("PROC_SEI", ""),
            dados.get("Admitida", ""),
            dados.get("DataArquivamento", ""),
            dados.get("NumProtocolo", ""),
                (dados.get("Tipo") or dados.get("tipo") or "DEN").strip().upper(),
        ))
        novo_id = cur.lastrowid
        conn.execute("COMMIT")
        return novo_id
    except Exception as e:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        print(f"[DB] Erro ao salvar {dados.get('Controle')}: {e}")
        return False
    finally:
        conn.close()

def deletar_denuncia_por_id(id_registro: int) -> bool:
    """Apaga EXATAMENTE um registro, identificado pelo id único."""
    if not id_registro:
        return False
    conn = get_conn()
    try:
        conn.execute("DELETE FROM denuncias WHERE id = ?", (id_registro,))
        conn.commit()
        return True
    except Exception as e:
        print(f"[DB] Erro ao deletar id={id_registro}: {e}")
        return False
    finally:
        conn.close()


def buscar_denuncia_por_id(id_registro: int) -> dict:
    """Retorna o registro com o id informado (ou dict vazio)."""
    if not id_registro:
        return {}
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM denuncias WHERE id = ?", (id_registro,)
        ).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def denuncia_existe(controle: str) -> bool:
    controle = _normalizar_controle(controle)
    if not controle:
        return False
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT 1 FROM denuncias WHERE replace(upper(trim(controle)),'-','') = ? LIMIT 1",
            (controle,),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def atualizar_denuncia_completa(id_registro: int, dados: dict) -> bool:
    """Atualiza todos os campos de uma denúncia, incluindo o controle.
    Identifica o registro pelo id (único). Retorna False se o novo controle
    já existir em outro registro ou houver erro."""
    novo_controle_raw = (dados.get("Controle", "") or "").strip()
    novo_controle = _normalizar_controle(novo_controle_raw)
    if not id_registro or not novo_controle:
        return False

    prazo_90_dias = (dados.get("Prazo90Dias", "") or "").strip()
    if not prazo_90_dias:
        prazo_90_dias = _calcular_prazo_apuracao(dados.get("Data", ""))

    conn = get_conn()
    try:
        atual = conn.execute(
            "SELECT controle FROM denuncias WHERE id = ?",
            (id_registro,),
        ).fetchone()
        if not atual:
            return False
        possiveis = conn.execute(
            "SELECT data_denuncia, denunciado, denunciante FROM denuncias "
            "WHERE (controle = ? OR replace(upper(trim(controle)),'-','') = ?) "
            "AND id <> ?",
            (novo_controle_raw, novo_controle, id_registro),
        ).fetchall()
        for p in possiveis:
            if _mesma_representacao(dados, p):
                return False

        conn.execute(
            """
            UPDATE denuncias SET
                controle = ?,
                data_denuncia = ?,
                denunciante = ?,
                cpf_cnpj = ?,
                email = ?,
                telefone = ?,
                endereco = ?,
                denunciado = ?,
                registro = ?,
                cpf_cnpj_denunciado = ?,
                prazo_90_dias = ?,
                fiscal = ?,
                situacao = ?,
                data_admissibilidade = ?,
                proc_sei = ?,
                admitida = ?,
                data_arquivamento = ?,
                num_protocolo = ?,
                tipo = ?
             WHERE id = ?
            """,
            (
                novo_controle_raw,
                dados.get("Data", ""),
                dados.get("Denunciante", ""),
                dados.get("CPF_CNPJ", ""),
                dados.get("Email", ""),
                dados.get("Telefone", ""),
                dados.get("Endereco", ""),
                dados.get("Denunciado", ""),
                dados.get("Registro", ""),
                dados.get("CPF_CNPJ_Den", ""),
                prazo_90_dias,
                dados.get("Fiscal", ""),
                dados.get("Situacao", ""),
                dados.get("DataAdmissibilidade", ""),
                dados.get("PROC_SEI", ""),
                dados.get("Admitida", ""),
                dados.get("DataArquivamento", ""),
                dados.get("NumProtocolo", ""),
                (dados.get("Tipo") or dados.get("tipo") or "DEN").strip().upper(),
                id_registro,
            ),
        )
        conn.commit()
        return True
    except Exception as e:
        print(f"[DB] Erro ao atualizar completa id={id_registro}: {e}")
        return False
    finally:
        conn.close()


def atualizar_denuncia_meta(
    id_registro: int,
    fiscal: str,
    situacao: str,
    data_admissibilidade: str = "",
    proc_sei: str = "",
    admitida: str = "",
    data_arquivamento: str = "",
    num_protocolo: str = "",
) -> bool:
    """Atualiza os metadados de EXATAMENTE UM registro (por id único)."""
    if not id_registro:
        return False
    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE denuncias
               SET fiscal = ?,
                   situacao = ?,
                   data_admissibilidade = ?,
                   proc_sei = ?,
                   admitida = ?,
                   data_arquivamento = ?,
                   num_protocolo = ?
             WHERE id = ?
            """,
            (fiscal, situacao, data_admissibilidade, proc_sei, admitida, data_arquivamento, num_protocolo, id_registro),
        )
        conn.commit()
        return True
    except Exception as e:
        print(f"[DB] Erro ao atualizar meta de id={id_registro}: {e}")
        return False
    finally:
        conn.close()


def listar_denuncias(limit: int = 500, sessao_id: Optional[str] = None) -> list[dict]:
    conn = get_conn()
    if sessao_id:
        rows = conn.execute(
            "SELECT * FROM denuncias WHERE sessao_id = ? ORDER BY id DESC LIMIT ?",
            (sessao_id, limit)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM denuncias ORDER BY id DESC LIMIT ?",
            (limit,)
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def contar_denuncias() -> int:
    conn = get_conn()
    n = conn.execute("SELECT COUNT(*) FROM denuncias").fetchone()[0]
    conn.close()
    return n


def listar_sessoes(limit: int = 10) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM sessoes ORDER BY iniciada_em DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# --- USUÁRIOS E LOGS (AUDITORIA) ---

def criar_usuario(nome: str, senha: str, tipo: str = "comum", criado_por: str = "") -> bool:
    """Cria um novo usuário. Retorna True se criado com sucesso."""
    if not nome or not senha:
        return False
    if tipo not in ("admin", "comum"):
        tipo = "comum"
    conn = get_conn()
    try:
        hash_senha = _hash_senha(senha)
        conn.execute(
            "INSERT INTO usuarios (nome, senha, tipo, criado_por) VALUES (?, ?, ?, ?)",
            (nome.upper().strip(), hash_senha, tipo, criado_por),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    except Exception as e:
        print(f"[DB] Erro ao criar usuário {nome}: {e}")
        return False
    finally:
        conn.close()


def autenticar_usuario(nome: str, senha: str) -> Optional[dict]:
    """Autentica usuário e retorna dados se válido, None caso contrário."""
    if not nome or not senha:
        return None
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM usuarios WHERE nome = ? AND ativo = 1",
            (nome.upper().strip(),),
        ).fetchone()
        if row and _verificar_senha(senha, row["senha"]):
            return dict(row)
        return None
    finally:
        conn.close()


def listar_usuarios() -> list[dict]:
    """Lista todos os usuários (sem expor a senha)."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, nome, tipo, ativo, criado_em, criado_por FROM usuarios ORDER BY nome"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def bloquear_usuario(nome: str) -> bool:
    """Bloqueia um usuário (ativo = 0)."""
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE usuarios SET ativo = 0 WHERE nome = ? AND tipo != 'admin'",
            (nome.upper().strip(),),
        )
        conn.commit()
        return conn.total_changes > 0
    finally:
        conn.close()


def desbloquear_usuario(nome: str) -> bool:
    """Desbloqueia um usuário (ativo = 1)."""
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE usuarios SET ativo = 1 WHERE nome = ?",
            (nome.upper().strip(),),
        )
        conn.commit()
        return conn.total_changes > 0
    finally:
        conn.close()


def redefinir_senha(nome: str, nova_senha: str) -> bool:
    """Redefine a senha de um usuário."""
    if not nova_senha:
        return False
    conn = get_conn()
    try:
        hash_senha = _hash_senha(nova_senha)
        conn.execute(
            "UPDATE usuarios SET senha = ? WHERE nome = ?",
            (hash_senha, nome.upper().strip()),
        )
        conn.commit()
        return conn.total_changes > 0
    finally:
        conn.close()


def alterar_tipo_usuario(nome: str, novo_tipo: str) -> bool:
    """Altera o tipo de um usuário (admin/comum)."""
    if novo_tipo not in ("admin", "comum"):
        return False
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE usuarios SET tipo = ? WHERE nome = ?",
            (novo_tipo, nome.upper().strip()),
        )
        conn.commit()
        return conn.total_changes > 0
    finally:
        conn.close()


def excluir_usuario(nome: str) -> bool:
    """Exclui definitivamente um usuário (não pode ser administrador)."""
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT tipo FROM usuarios WHERE nome = ?",
            (nome.upper().strip(),),
        ).fetchone()
        if not row or row["tipo"] == "admin":
            return False
        conn.execute("DELETE FROM usuarios WHERE nome = ?", (nome.upper().strip(),))
        conn.commit()
        return conn.total_changes > 0
    finally:
        conn.close()


def usuario_existe(nome: str) -> bool:
    """Verifica se um usuário já existe."""
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT 1 FROM usuarios WHERE nome = ?",
            (nome.upper().strip(),),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def registrar_log(usuario: str, acao: str, detalhes: str = "") -> bool:
    """Registra uma ação no log de auditoria."""
    if not usuario or not acao:
        return False
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO logs (usuario, acao, detalhes) VALUES (?, ?, ?)",
            (usuario.upper().strip(), acao, detalhes),
        )
        conn.commit()
        return True
    except Exception as e:
        print(f"[DB] Erro ao registrar log: {e}")
        return False
    finally:
        conn.close()


def listar_logs(limit: int = 500, usuario: Optional[str] = None) -> list[dict]:
    """Lista logs de auditoria, opcionalmente filtrado por usuário."""
    conn = get_conn()
    if usuario:
        rows = conn.execute(
            "SELECT * FROM logs WHERE usuario = ? ORDER BY id DESC LIMIT ?",
            (usuario.upper().strip(), limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM logs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def contar_logs() -> int:
    """Retorna o total de logs registrados."""
    conn = get_conn()
    n = conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0]
    conn.close()
    return n
