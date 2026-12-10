"""
Interface PyQt5 para o Extrator de Denúncias CRCDF.
Usa backend.py (API REST pura, sem Playwright).
"""

import os
import sys
import time
import unicodedata
from datetime import datetime, timedelta, date
from PyQt5.QtGui import QColor
from PyQt5.QtCore import Qt, QThread, QTimer, QTime, QSettings, pyqtSignal

GREEN = QColor("#c8f7c5")
from PyQt5.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QFileDialog,
    QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
    QSpinBox, QStyledItemDelegate, QTabWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget, QCheckBox, QTimeEdit,
    QScrollArea, QDialog, QDialogButtonBox, QListWidget, QInputDialog,
    QGridLayout, QSplitter, QFrame, QProgressBar
)

from database import (
    atualizar_denuncia_completa, atualizar_denuncia_meta, contar_denuncias,
    buscar_denuncia_por_id, buscar_duplicatas, criar_sessao, deletar_denuncia_por_id,
    denuncia_existe,
    dias_prazo_apuracao, encerrar_sessao, init_db, listar_denuncias,
    listar_sessoes, salvar_denuncia,
    liberar_trava_extracao, tentar_travar_extracao,
    listar_fiscais, adicionar_fiscal, remover_fiscal,
    listar_situacoes, adicionar_situacao, remover_situacao
)
from PyQt5.QtGui import QIcon

from auth import (
    SessaoUsuario, LoginScreen, verificar_permissao,
    usuario_atual, tipo_usuario_atual, registrar_acao_usuario
)
from admin_dialog import AdminDialog

CONFIGURACAO = r"\\192.168.0.120\automacoes\denuncia\config.ini"

# importa classes do backend.py
try:
    import backend  # <-- importação normal, sem caminho fixo
    CRCDFClient           = backend.CRCDFClient
    NavegadorFiscalizacao = backend.NavegadorFiscalizacao
    PesquisadorDenuncias  = backend.PesquisadorDenuncias
    ExtratorDenuncia      = backend.ExtratorDenuncia
    ANO_ATUAL             = backend.ANO_ATUAL
    MODULO_DISPONIVEL     = True
except Exception as _e:
    MODULO_DISPONIVEL = False
    IMPORT_ERRO = str(_e)


COLUMNS = [
    ("Controle",            "Controle"),
    ("Data",                "Data"),
    ("NumProtocolo",        "Nº Protocolo"),
    ("Prazo90Dias",         "Prazo"),
    ("DataAdmissibilidade", "Data Admissibilidade"),
    ("Admitida",            "Admitida"),
    ("PROC_SEI",            "PROC.SEI"),
    ("Denunciante",         "Denunciante"),
    ("CPF_CNPJ",            "CPF/CNPJ Denunciante"),
    ("Denunciado",          "Denunciado"),
    ("Registro",            "Registro"),
    ("CPF_CNPJ_Den",        "CPF/CNPJ Denunciado"),
    ("Email",               "Email"),
    ("Fiscal",              "Fiscal"),
    ("Situacao",            "Situação"),
    ("DataArquivamento",    "Data Arquivamento"),
]

COLUMNS_REP = [
    ("Controle",         "Controle"),
    ("Data",             "Data"),
    ("NumProtocolo",     "Nº Protocolo"),
    ("Prazo90Dias",      "Prazo"),
    ("PROC_SEI",         "PROC.SEI"),
    ("Denunciante",      "Denunciante"),
    ("CPF_CNPJ",         "CPF/CNPJ Denunciante"),
    ("Denunciado",       "Denunciado"),
    ("Registro",         "Registro"),
    ("CPF_CNPJ_Den",     "CPF/CNPJ Denunciado"),
    ("Email",            "Email"),
    ("Fiscal",           "Fiscal"),
    ("Situacao",         "Situação"),
    ("DataArquivamento", "Data Arquivamento"),
]

COLUMNS_CI = [
    ("Controle",            "Controle"),
    ("Data",                "Data"),
    ("NumProtocolo",        "Nº Protocolo"),
    ("Prazo90Dias",         "Prazo"),
    ("DataAdmissibilidade", "Data Admissibilidade"),
    ("Admitida",            "Admitida"),
    ("PROC_SEI",            "PROC.SEI"),
    ("Denunciante",         "Denunciante"),
    ("CPF_CNPJ",            "CPF/CNPJ Denunciante"),
    ("Denunciado",          "Denunciado"),
    ("Registro",            "Registro"),
    ("CPF_CNPJ_Den",        "CPF/CNPJ Denunciado"),
    ("Email",               "Email"),
    ("Fiscal",              "Fiscal"),
    ("Situacao",            "Situação"),
    ("DataArquivamento",    "Data Arquivamento"),
]

SITUACOES_ARQUIVAMENTO = {
    "arquivada",
    "arquivada - convertida em processo",
    "arquivada - convertido em processo",
}
LIMITE_CONSECUTIVOS = 5


def normalizar_texto(valor: str) -> str:
    valor = (valor or "").strip().lower()
    if not valor:
        return ""
    valor = unicodedata.normalize("NFKD", valor)
    valor = "".join(ch for ch in valor if not unicodedata.combining(ch))
    return " ".join(valor.split())


def situacao_e_arquivamento(valor: str) -> bool:
    return normalizar_texto(valor) in SITUACOES_ARQUIVAMENTO


def admitida_e_sim(valor: str) -> bool:
    return normalizar_texto(valor) == "sim"


def normalizar_controle(valor: str) -> str:
    """Normaliza controle: trim, maiúsculas e sem hífens (mesmo padrão do banco)."""
    return (valor or "").strip().upper().replace("-", "")


def _nome_maquina() -> str:
    """Nome da estação, usado na trava compartilhada de extração."""
    try:
        import socket
        return socket.gethostname()
    except Exception:
        return os.environ.get("COMPUTERNAME", "")


def listar_opcoes_admitida():
    return ["Sim", "Não"]


class ComboDelegate(QStyledItemDelegate):
    """Combo que carrega opções dinâmicas do banco sempre que é aberto."""
    def __init__(self, get_options_func, parent=None):
        super().__init__(parent)
        self.get_options_func = get_options_func

    def createEditor(self, parent, option, index):
        combo = QComboBox(parent)
        # Busca do banco em tempo real e insere opção vazia inicial
        combo.addItems([""] + self.get_options_func())
        combo.setEditable(False)
        return combo

    def setEditorData(self, editor, index):
        value = index.data(Qt.EditRole) or ""
        i = editor.findText(value)
        editor.setCurrentIndex(max(i, 0))

    def setModelData(self, editor, model, index):
        model.setData(index, editor.currentText(), Qt.EditRole)

    def updateEditorGeometry(self, editor, option, index):
        editor.setGeometry(option.rect)


class WorkerExtracao(QThread):
    log      = pyqtSignal(str)
    metricas = pyqtSignal(int, int, int)
    registro = pyqtSignal(dict)
    terminou = pyqtSignal()

    def __init__(self, usuario, senha, qty, pausa_s):
        super().__init__()
        self.usuario = usuario; self.senha = senha
        self.qty = qty;         self.pausa_s = pausa_s
        self._rodando = True;   self._sessao_id = ""
        self._enc = self._ext = self._err = 0

    def parar(self): self._rodando = False
    def _log(self, msg): self.log.emit(msg)

    def _para_banco(self, d: dict) -> dict:
        """Converte snake_case do extrator para PascalCase do banco."""
        data_str = d.get("data_denuncia", "")
        try:
            data_base = datetime.strptime(data_str.strip(), "%d/%m/%Y")
            prazo = (data_base
                     + timedelta(days=dias_prazo_apuracao(data_str))).strftime("%d/%m/%Y")
        except Exception:
            prazo = ""
        return {
            "Controle":    d.get("controle", ""),
            "Data":        data_str,
            "Denunciante": d.get("denunciante_nome", "NÃO INFORMADO"),
            "CPF_CNPJ":    d.get("denunciante_cpf_cnpj", ""),
            "Email":       d.get("denunciante_email", ""),
            "Telefone":    d.get("denunciante_telefone", ""),
            "Endereco":    d.get("denunciante_endereco", ""),
            "Denunciado":  d.get("denunciado_nome", ""),
            "Registro":    d.get("denunciado_registro", ""),
            "CPF_CNPJ_Den": d.get("denunciado_cpf_cnpj", ""),
            "Prazo90Dias": prazo,
            "Situacao":    d.get("situacao", "") or "Aguardando admissibilidade VPFISC",
            "Fiscal":      d.get("fiscal", "") or "",
        }

    def run(self):
        try:
            self._sessao_id = criar_sessao(self.usuario, self.qty)
            self._log(f"Iniciando como: {self.usuario} | Qtd: {'Todos' if not self.qty else self.qty} | Pausa: {self.pausa_s}s")

            client = CRCDFClient(self.usuario, self.senha, verbose=False)
            self._log("Acessando login...")
            if not client.login():
                self._log("Falha no login."); return
            self._log("Login OK!")

            nav = NavegadorFiscalizacao(client)
            self._log("Acessando SFIV2...")
            if not nav.entrar_sfiv2():
                self._log("Falha ao acessar SFIV2."); return
            self._log("SFIV2 OK!")

            self._log(f"Buscando denuncias de {ANO_ATUAL}...")
            pesquisador = PesquisadorDenuncias(client)
            todas = pesquisador.buscar_todas_denuncias(ano=ANO_ATUAL)
            if not todas:
                self._log("Nenhuma denuncia encontrada."); return

            todas_rec = list(reversed(todas))
            self._enc = len(todas_rec)
            total = min(self._enc, self.qty) if self.qty > 0 else self._enc
            self.metricas.emit(self._enc, self._ext, self._err)
            self._log(f"{self._enc} na lista. Processando ate {total}...")

            extrator = ExtratorDenuncia(client)
            consecutivos_fora = 0

            for i, item in enumerate(todas_rec):
                if not self._rodando:
                    self._log("Extracao interrompida."); break
                if self.qty > 0 and self._ext >= self.qty:
                    self._log(f"Limite de {self.qty} atingido."); break

                controle = (item.get("NumeroControle") or item.get("numero_controle") or "").strip().upper().replace("-", "")
                if not controle: continue

                if denuncia_existe(controle):
                    self._log(f"[{i+1}] {controle} ja existe. Pulando.")
                    consecutivos_fora = 0; continue

                self._log(f"[{i+1}/{total}] Extraindo {controle}...")
                try:
                    dados_raw = extrator.processar_denuncia(item)
                    if dados_raw:
                        consecutivos_fora = 0
                        dados_banco = self._para_banco(dados_raw)
                        if salvar_denuncia(dados_banco, self._sessao_id):
                            self._ext += 1
                            self.metricas.emit(self._enc, self._ext, self._err)
                            self.registro.emit(dados_banco)
                            self._log(f"   Salvo: {dados_banco['Controle']}")
                        else:
                            self._log(f"   AVISO: {controle} nao foi salvo no banco.")
                    else:
                        consecutivos_fora += 1
                        if consecutivos_fora >= LIMITE_CONSECUTIVOS:
                            self._log(f"{LIMITE_CONSECUTIVOS} registros fora de {ANO_ATUAL}. Encerrando."); break
                except Exception as e:
                    self._err += 1
                    self.metricas.emit(self._enc, self._ext, self._err)
                    self._log(f"   Erro em {controle}: {e}")
                    consecutivos_fora += 1
                    if consecutivos_fora >= LIMITE_CONSECUTIVOS:
                        self._log("Muitos erros. Encerrando."); break

                if self._rodando: time.sleep(self.pausa_s)

            encerrar_sessao(self._sessao_id, self._enc, self._ext, self._err)
            self._log(f"Concluido! {self._ext} registros salvos.")
        except Exception as e:
            self._log(f"Erro fatal: {e}")
        finally:
            self.terminou.emit()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Sistema de Denúncias")
        self.setWindowIcon(QIcon("denuncia.ico"))
        self.resize(1280, 800)
        init_db()
        self._loading = False
        self.worker = None
        self._novos_controles: set[str] = set()
        self._representacoes:  set[str] = set()
        self._agenda_disparou: set[str] = set()
        self.settings = QSettings(CONFIGURACAO, QSettings.IniFormat)
        self.settings.setIniCodec("UTF-8")
        self._build_ui()
        self._carregar_config()
        self._carregar_novos_controles()
        self.refresh_tables()
        self._update_bd_count()
    
        self._timer_agenda = QTimer(self)
        self._timer_agenda.timeout.connect(self._checar_agenda)
        self._timer_agenda.start(30_000)
    
        self.tabs.currentChanged.connect(self._on_tab_changed)

    def _build_ui(self):
        root = QWidget(); self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        # 1️⃣ Barra de status
        sr = QHBoxLayout()
        self.lb_status  = QLabel("Parado")
        self.lb_metrics = QLabel("Encontrados: 0 | Extraidos: 0 | Erros: 0")
        self.lb_bd      = QLabel("BD: 0 registros")
        self.lb_usuario = QLabel('')
        self.lb_usuario.setStyleSheet('font-weight: bold; color: #1F4E79; padding: 5px;')

        self.bt_admin = QPushButton('⚙ Admin')
        self.bt_admin.setStyleSheet('background: #8e44ad; color: white; font-weight: bold; padding: 5px 12px; border-radius: 4px;')
        self.bt_admin.clicked.connect(self._abrir_admin)

        self.bt_sair = QPushButton('Sair')
        self.bt_sair.setStyleSheet('background: #e74c3c; color: white; font-weight: bold; padding: 5px 12px; border-radius: 4px;')
        self.bt_sair.clicked.connect(self._fazer_logout)

        sr.addWidget(self.lb_status); sr.addStretch()
        sr.addWidget(self.lb_metrics); sr.addSpacing(20); sr.addWidget(self.lb_bd)
        sr.addSpacing(15); sr.addWidget(self.lb_usuario); sr.addSpacing(5)
        sr.addWidget(self.bt_admin); sr.addSpacing(5); sr.addWidget(self.bt_sair)

        layout.addLayout(sr)

        # 2️⃣ QTabWidget — DEVE vir antes de qualquer addTab
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        # 3️⃣ Abas — só depois do QTabWidget criado
        self.tab_den = QWidget()
        self.tabs.addTab(self.tab_den, "Denuncias")
        self._build_tab_dados(self.tab_den, is_ci=False)

        self.tab_ci = QWidget()
        self.tabs.addTab(self.tab_ci, "Comunicacao de Irregularidade")
        self._build_tab_dados(self.tab_ci, is_ci=True)

        self.tab_rep = QWidget()
        self.tabs.addTab(self.tab_rep, "Representação")
        self._build_tab_rep()

        self.tab_sgi = QWidget()
        self.tabs.addTab(self.tab_sgi, "SGI-INDICADOR 19")
        self._build_tab_sgi()

        self.tab_rel = QWidget()
        self.tabs.addTab(self.tab_rel, "📊 Relatórios")
        self._build_tab_relatorios()

        self.tab_cfg = QWidget()
        self.tabs.addTab(self.tab_cfg, "Configuracoes")
        self._build_tab_config()

    def aplicar_permissoes(self):
        """Aplica permissões na interface baseado no tipo de usuário logado."""
        sessao = SessaoUsuario.get_instance()
        is_admin = sessao.is_admin()
        self.lb_usuario.setText(f'👤 {sessao.usuario_logado} ({"Admin" if is_admin else "Comum"})')
        self.bt_admin.setVisible(is_admin)
        if not is_admin:
            for bt_name in ('bt_del_den', 'bt_del_ci', 'bt_del_rep'):
                bt = getattr(self, bt_name, None)
                if bt:
                    bt.setVisible(False)
        if not is_admin:
            for i in range(self.tabs.count()):
                if self.tabs.widget(i) is not self.tab_cfg:
                    continue
                self.tabs.removeTab(i)

    def _abrir_admin(self):
        """Abre a tela de administração."""
        if not verificar_permissao('acesso_administracao'):
            QMessageBox.warning(self, 'Acesso Negado', 'Você não tem permissão para acessar a administração.')
            return
        registrar_acao_usuario('ACESSO_ADMIN', 'Abriu painel de administração')
        dlg = AdminDialog(self)
        dlg.exec_()

    def _fazer_logout(self):
        """Faz logout e volta para a tela de login."""
        resp = QMessageBox.question(
            self, 'Sair', 'Deseja realmente sair do sistema?',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if resp == QMessageBox.Yes:
            sessao = SessaoUsuario.get_instance()
            sessao.fazer_logout()
            self.close()

    def _build_tab_dados(self, tab, is_ci: bool):
        lay = QVBoxLayout(tab)
        row = QHBoxLayout()
        ed_busca = QLineEdit()
        cb_ano = QComboBox()
        cb_ano.setMinimumWidth(90)
        bt_buscar = QPushButton("Buscar")
        bt_limpar = QPushButton("Limpar")
        bt_refresh = QPushButton("Atualizar")
        bt_export = QPushButton("Exportar Excel")
        bt_add = QPushButton("+ Adicionar Manualmente")
        bt_del = QPushButton("🗑 Excluir Selecionada")

        row.addWidget(QLabel("Ano:"))
        row.addWidget(cb_ano)
        row.addSpacing(12)
        row.addWidget(QLabel("Buscar:"));
        row.addWidget(ed_busca, 1)
        row.addWidget(bt_buscar);
        row.addWidget(bt_limpar)
        row.addWidget(bt_refresh);
        row.addWidget(bt_export)
        row.addWidget(bt_add)

        # Botão transferir → Representação só na aba Denuncias
        if not is_ci:
            bt_transf = QPushButton("↗ Mover p/ Representação")
            row.addWidget(bt_transf)

        row.addWidget(bt_del)
        lay.addLayout(row)

        cols = COLUMNS_CI if is_ci else COLUMNS
        table = self._mk_table(cols); lay.addWidget(table, 1)

        if is_ci:
            self.tb_ci       = table
            self.ed_busca_ci = ed_busca
            self.cb_ano_ci   = cb_ano
            self.bt_del_ci   = bt_del
            # Ocultar colunas (dados continuam no banco/backend)
            keys_ci = [k for k, _ in cols]
            for chave_oculta in ("Denunciante", "CPF_CNPJ"):
                if chave_oculta in keys_ci:
                    table.setColumnHidden(keys_ci.index(chave_oculta), True)
        else:
            self.tb_den       = table
            self.ed_busca_den = ed_busca
            self.cb_ano_den   = cb_ano
            self.bt_del_den   = bt_del

        bt_buscar.clicked.connect(self.refresh_tables)
        bt_refresh.clicked.connect(self.refresh_tables)
        cb_ano.currentIndexChanged.connect(self.refresh_tables)
        bt_limpar.clicked.connect(lambda: self._clear_busca(is_ci))
        bt_export.clicked.connect(lambda _, t=table: self.export_xlsx(t))
        bt_add.clicked.connect(lambda _, t=table: self._abrir_dialog_nova_denuncia(t))
        bt_del.clicked.connect(lambda _, t=table: self._excluir_denuncia(t))
        table.cellChanged.connect(self._on_cell_changed)
        table.cellClicked.connect(self._on_cell_clicked)

        if not is_ci:
            bt_transf.clicked.connect(lambda: self._transferir_para_representacao())
            self.bt_del_den = bt_del

    def _build_tab_rep(self):
        lay = QVBoxLayout(self.tab_rep)
        row = QHBoxLayout()
        self.cb_ano_rep = QComboBox()
        self.cb_ano_rep.setMinimumWidth(90)
        self.ed_busca_rep = QLineEdit()
        bt_buscar  = QPushButton("Buscar")
        bt_limpar  = QPushButton("Limpar")
        bt_refresh = QPushButton("Atualizar")
        bt_export  = QPushButton("Exportar Excel")
        bt_add     = QPushButton("+ Adicionar")
        bt_edit    = QPushButton("✏ Editar")
        bt_del     = QPushButton("🗑 Excluir Selecionada")
        bt_edit.setVisible(verificar_permissao('editar_denuncias'))

        row.addWidget(QLabel("Ano:"))
        row.addWidget(self.cb_ano_rep)
        row.addSpacing(12)
        row.addWidget(QLabel("Buscar:"))
        row.addWidget(self.ed_busca_rep, 1)
        row.addWidget(bt_buscar); row.addWidget(bt_limpar)
        row.addWidget(bt_refresh); row.addWidget(bt_export)
        row.addWidget(bt_add); row.addWidget(bt_edit); row.addWidget(bt_del)
        lay.addLayout(row)

        self.tb_rep = self._mk_table(COLUMNS_REP)
        lay.addWidget(self.tb_rep, 1)
        self.bt_del_rep = bt_del
        # Ocultar colunas (dados continuam no banco/backend)
        keys_rep = [k for k, _ in COLUMNS_REP]
        for chave_oculta in ("CPF_CNPJ",):
            if chave_oculta in keys_rep:
                self.tb_rep.setColumnHidden(keys_rep.index(chave_oculta), True)

        bt_buscar.clicked.connect(self.refresh_tables)
        bt_refresh.clicked.connect(self.refresh_tables)
        self.cb_ano_rep.currentIndexChanged.connect(self.refresh_tables)
        bt_limpar.clicked.connect(lambda: self._clear_busca_rep())
        bt_export.clicked.connect(lambda: self.export_xlsx(self.tb_rep))
        bt_add.clicked.connect(lambda: self._abrir_dialog_nova_denuncia(self.tb_rep))
        bt_edit.clicked.connect(self._editar_representacao)
        bt_del.clicked.connect(lambda: self._excluir_denuncia(self.tb_rep))
        self.tb_rep.cellChanged.connect(self._on_cell_changed)
        self.tb_rep.cellClicked.connect(self._on_cell_clicked)

    def _clear_busca_rep(self):
        self.ed_busca_rep.setText("")
        self.refresh_tables()

    def _transferir_para_representacao(self):
        row = self.tb_den.currentRow()
        if row < 0:
            QMessageBox.information(self, "Transferir",
                                    "Selecione uma denúncia na tabela primeiro.")
            return

        item0 = self.tb_den.item(row, 0)
        controle = normalizar_controle(item0.text() if item0 else "")
        if not controle:
            return

        resp = QMessageBox.question(
            self, "Mover para Representação",
            f"Mover a denúncia '{controle}' para a aba Representação?\n\n"
            "O número de controle será mantido.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if resp != QMessageBox.Yes:
            return

        # Lê todos os dados da linha atual
        n_cols = self.tb_den.columnCount()
        headers = [self.tb_den.horizontalHeaderItem(c).text() for c in range(n_cols)]
        label_to_key = {h: k for k, h in COLUMNS}
        dados_linha = {label_to_key.get(h, h): (self.tb_den.item(row, c).text()
                       if self.tb_den.item(row, c) else "")
                       for c, h in enumerate(headers)}

        # Atualiza coluna tipo no banco para 'REP' (apenas esta linha, pelo id)
        id_registro = self._id_da_linha(self.tb_den, row)
        if not id_registro:
            QMessageBox.warning(self, "Transferir",
                                "Não foi possível identificar o registro selecionado. Atualize as tabelas e tente novamente.")
            return

        from database import get_conn
        db_conn = get_conn()
        try:
            db_conn.execute("UPDATE denuncias SET tipo = 'REP' WHERE id = ?", (id_registro,))
            db_conn.commit()
        finally:
            db_conn.close()
        from database import listar_denuncias
        regs = listar_denuncias(limit=99999)
        dados = next((d for d in regs
                      if d.get("id") == id_registro), dados_linha)

        # Remove da aba Denuncias visualmente
        self._novos_controles.discard(controle)
        self._representacoes.add(controle)         # ← marca como representação
        self._salvar_novos_controles()
        self.tb_den.removeRow(row)

        # Adiciona na aba Representação (verde para chamar atenção)
        self._novos_controles.add(controle)
        self._salvar_novos_controles()
        self._loading = True
        self._add_row(self.tb_rep, dados, novo=True)
        self._loading = False

        # Navega para aba Representação
        self.tabs.setCurrentWidget(self.tab_rep)
        registrar_acao_usuario('MOVER_REPRESENTACAO', f'Denúncia {controle} movida para Representação')
        self._log(f"[TRANSFERIR] Denúncia {controle} movida para Representação.")
        QMessageBox.information(self, "Transferido",
                                f"Denúncia '{controle}' movida para a aba Representação.")

    def _editar_representacao(self):
        """Abre o formulário preenchido com os dados da representação selecionada."""
        if not verificar_permissao('editar_denuncias'):
            QMessageBox.warning(self, "Acesso Negado", "Você não tem permissão para editar denúncias.")
            return

        row = self.tb_rep.currentRow()
        if row < 0:
            QMessageBox.information(self, "Editar",
                                    "Selecione uma representação na tabela primeiro.")
            return

        item0 = self.tb_rep.item(row, 0)
        controle = item0.text().strip() if item0 else ""
        if not controle:
            return

        id_rep = self._id_da_linha(self.tb_rep, row)
        reg = buscar_denuncia_por_id(id_rep) if id_rep else {}
        if not reg:
            QMessageBox.warning(self, "Erro", "Registro não encontrado no banco.")
            return

        dados_iniciais = {
            "Controle":            reg.get("controle") or controle,
            "Data":                reg.get("data_denuncia", ""),
            "NumProtocolo":        reg.get("num_protocolo", ""),
            "Denunciante":         reg.get("denunciante", ""),
            "CPF_CNPJ":            reg.get("cpf_cnpj", ""),
            "Email":               reg.get("email", ""),
            "Telefone":            reg.get("telefone", ""),
            "Endereco":            reg.get("endereco", ""),
            "Denunciado":          reg.get("denunciado", ""),
            "Registro":            reg.get("registro", ""),
            "CPF_CNPJ_Den":        reg.get("cpf_cnpj_denunciado", ""),
            "DataAdmissibilidade": reg.get("data_admissibilidade", ""),
            "PROC_SEI":            reg.get("proc_sei", ""),
            "Admitida":            reg.get("admitida", ""),
            "Fiscal":              reg.get("fiscal", ""),
            "Situacao":            reg.get("situacao", ""),
            "DataArquivamento":    reg.get("data_arquivamento", ""),
            "Tipo":                reg.get("tipo", "REP"),
        }

        dlg = DialogNovaDenuncia(self, dados_iniciais=dados_iniciais,
                                 titulo="Editar Representação")
        if dlg.exec_() != QDialog.Accepted:
            return

        novos = dlg.dados
        novos["Tipo"] = "REP"
        controle_antigo = normalizar_controle(controle)
        id_registro = reg.get("id")

        if not self._confirmar_duplicatas(
                buscar_duplicatas(novos, id_excluir=id_registro)):
            return

        if not atualizar_denuncia_completa(id_registro, novos):
            QMessageBox.warning(
                self, "Erro",
                "Não foi possível salvar. Já existe outro registro com o mesmo "
                "Controle E os mesmos dados (data, denunciado e denunciante).\n\n"
                "Se os dados forem diferentes, é outro registro e pode salvar normalmente.")
            return

        novo_controle = normalizar_controle(novos["Controle"])
        if novo_controle != controle_antigo:
            self._representacoes.discard(controle_antigo)
            self._novos_controles.discard(controle_antigo)
        self._representacoes.add(novo_controle)
        self._novos_controles.add(novo_controle)
        self._salvar_novos_controles()

        CAMPOS_DLG = [
            ("Controle", "controle", "Controle"),
            ("Data", "data_denuncia", "Data"),
            ("Protocolo", "num_protocolo", "NumProtocolo"),
            ("Denunciante", "denunciante", "Denunciante"),
            ("CPF/CNPJ", "cpf_cnpj", "CPF_CNPJ"),
            ("Email", "email", "Email"),
            ("Telefone", "telefone", "Telefone"),
            ("Endereço", "endereco", "Endereco"),
            ("Denunciado", "denunciado", "Denunciado"),
            ("Registro", "registro", "Registro"),
            ("CPF/CNPJ Den.", "cpf_cnpj_denunciado", "CPF_CNPJ_Den"),
            ("Data Admiss.", "data_admissibilidade", "DataAdmissibilidade"),
            ("PROC.SEI", "proc_sei", "PROC_SEI"),
            ("Admitida", "admitida", "Admitida"),
            ("Fiscal", "fiscal", "Fiscal"),
            ("Situação", "situacao", "Situacao"),
            ("Data Arquiv.", "data_arquivamento", "DataArquivamento"),
            ("Tipo", "tipo", "Tipo"),
        ]
        alteracoes = []
        for rotulo, chave_reg, chave_dlg in CAMPOS_DLG:
            antes = (reg.get(chave_reg) or "").strip()
            depois = (novos.get(chave_dlg) or "").strip()
            if chave_dlg == "Tipo":
                depois = depois.upper()
            if antes != depois:
                alteracoes.append(f"{rotulo}: '{antes}' -> '{depois}'")
        if not alteracoes:
            alteracoes = ["nenhum campo alterado"]

        registrar_acao_usuario(
            'EDITAR_REPRESENTACAO',
            f'{controle_antigo} (id={id_registro}) | ' + ' | '.join(alteracoes))
        self._log(f"[EDITAR] Representação {controle_antigo} [id={id_registro}]: " + ' | '.join(alteracoes))
        self.refresh_tables()
        QMessageBox.information(self, "Sucesso", "Representação atualizada com sucesso!")

    def _build_tab_sgi(self):
        """Aba SGI – Indicador 19."""
        # Conteúdo dentro de área rolável (a aba tem bastante conteúdo + tabela mensal)
        conteudo = QWidget()
        lay = QVBoxLayout(conteudo)

        scroll_sgi = QScrollArea(self.tab_sgi)
        scroll_sgi.setWidgetResizable(True)
        scroll_sgi.setWidget(conteudo)
        lay_scroll = QVBoxLayout(self.tab_sgi)
        lay_scroll.setContentsMargins(0, 0, 0, 0)
        lay_scroll.addWidget(scroll_sgi)

        row_ano = QHBoxLayout()
        row_ano.addStretch()
        row_ano.addWidget(QLabel("Ano:"))
        self.cb_ano_sgi = QComboBox()
        self.cb_ano_sgi.setMinimumWidth(90)
        self.cb_ano_sgi.currentIndexChanged.connect(self._atualizar_sgi)
        row_ano.addWidget(self.cb_ano_sgi)
        lay.addLayout(row_ano)

        self.lb_sgi_titulo = QLabel()
        self.lb_sgi_titulo.setWordWrap(True)
        self.lb_sgi_titulo.setStyleSheet("border: 1px solid #d8e4bc; padding: 8px; background: #d8e4bc; algin:center")
        lay.addWidget(self.lb_sgi_titulo)

        self.lb_sgi_obj = QLabel()
        self.lb_sgi_obj.setWordWrap(True)
        self.lb_sgi_obj.setStyleSheet("border: 1px solid #7f7f7f; padding: 8px; background: white;")
        lay.addWidget(self.lb_sgi_obj)

        self.lb_sgi_formula = QLabel()
        self.lb_sgi_formula.setAlignment(Qt.AlignCenter)
        self.lb_sgi_formula.setWordWrap(True)
        self.lb_sgi_formula.setStyleSheet("border-left: 1px solid #7f7f7f; border-right: 1px solid #7f7f7f; border-bottom: 1px solid #7f7f7f; padding: 8px; background: white;")
        lay.addWidget(self.lb_sgi_formula)

        self.tb_sgi = QTableWidget(0, 2)
        self.tb_sgi.setHorizontalHeaderLabels(["", "QUANT."])
        hdr = self.tb_sgi.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tb_sgi.verticalHeader().setVisible(False)
        self.tb_sgi.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tb_sgi.setSelectionMode(QAbstractItemView.NoSelection)
        lay.addWidget(self.tb_sgi)

        self.lb_sgi_fonte = QLabel()
        self.lb_sgi_fonte.setWordWrap(True)
        self.lb_sgi_periodicidade = QLabel()
        self.lb_sgi_periodicidade.setWordWrap(True)
        self.lb_sgi_obs = QLabel()
        self.lb_sgi_obs.setWordWrap(True)

        for lb in (self.lb_sgi_fonte, self.lb_sgi_periodicidade, self.lb_sgi_obs):
            lb.setStyleSheet("border: 1px solid #7f7f7f; padding: 6px; background: white;")
            lay.addWidget(lb)

        # ── Tabela mensal (apuradas / admitidas / representações) ──
        self.lb_sgi_mes_titulo = QLabel()
        self.lb_sgi_mes_titulo.setWordWrap(True)
        self.lb_sgi_mes_titulo.setStyleSheet(
            "border: 1px solid #d8e4bc; padding: 6px; background: #d8e4bc; font-weight: bold;"
        )
        lay.addWidget(self.lb_sgi_mes_titulo)

        self.tb_sgi_mes = QTableWidget(0, 5)
        self.tb_sgi_mes.setMinimumHeight(520)
        self.tb_sgi_mes.setHorizontalHeaderLabels([
            "MÊS",
            "APURADAS (TOTAL)",
            "DEN. APURADAS",
            "REP. APURADAS",
            "DENÚNCIAS ADMITIDAS (BASE)",
        ])
        hdr_mes = self.tb_sgi_mes.horizontalHeader()
        hdr_mes.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in range(1, 5):
            hdr_mes.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.tb_sgi_mes.verticalHeader().setVisible(False)
        self.tb_sgi_mes.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tb_sgi_mes.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tb_sgi_mes.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.tb_sgi_mes.cellDoubleClicked.connect(self._abrir_detalhe_sgi_mensal)
        lay.addWidget(self.tb_sgi_mes)

        self.lb_sgi_mes_obs = QLabel()
        self.lb_sgi_mes_obs.setWordWrap(True)
        self.lb_sgi_mes_obs.setStyleSheet("border: 1px solid #7f7f7f; padding: 6px; background: white;")
        lay.addWidget(self.lb_sgi_mes_obs)

        lay.addStretch()
        self._atualizar_sgi()

    def _parse_data(self, valor: str):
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
                return datetime.strptime(valor, formato).date()
            except Exception:
                pass
        return None

    def _prazo_90_do_registro(self, d: dict):
        prazo_90 = self._parse_data(d.get("Prazo90Dias") or d.get("prazo_90_dias") or "")
        if prazo_90:
            return prazo_90
        data_base = self._parse_data(d.get("Data") or d.get("data_denuncia") or "")
        if data_base:
            return data_base + timedelta(days=dias_prazo_apuracao(data_base))
        return None

    def _prazo_90_texto_do_registro(self, d: dict) -> str:
        prazo_90 = self._prazo_90_do_registro(d)
        return prazo_90.strftime("%d/%m/%Y") if prazo_90 else ""

    def _prazo_90_vencido(self, d: dict, data_ref: date) -> bool:
        prazo_90 = self._prazo_90_do_registro(d)
        return bool(prazo_90 and prazo_90 < data_ref)

    def _admitida_sim(self, d: dict) -> bool:
        return admitida_e_sim(d.get("Admitida") or d.get("admitida") or "")

    def _is_arquivada(self, d: dict) -> bool:
        situacao = (d.get("Situacao") or d.get("situacao") or "").strip()
        return situacao_e_arquivamento(situacao)

    def _registro_por_controle(self, controle: str) -> dict:
        """DEPRECADO: busca por controle é ambígua (controles podem se repetir).
        Use buscar_denuncia_por_id(id) com o id da linha."""
        for d in listar_denuncias(limit=99999):
            ctl = (d.get("controle") or d.get("Controle") or "").strip()
            if ctl == controle:
                return d
        return {}

    def _ano_do_valor_data(self, valor: str):
        dt = self._parse_data(valor)
        return dt.year if dt else None

    def _ano_do_registro(self, d: dict):
        return self._ano_do_valor_data(d.get("Data") or d.get("data_denuncia") or "")

    def _ano_arquivamento_registro(self, d: dict):
        return self._ano_do_valor_data(d.get("DataArquivamento") or d.get("data_arquivamento") or "")

    def _anos_disponiveis(self, regs: list[dict]) -> list[int]:
        anos = {datetime.today().year}
        for d in regs:
            ano = self._ano_do_registro(d)
            if ano:
                anos.add(ano)
            ano_arq = self._ano_arquivamento_registro(d)
            if ano_arq:
                anos.add(ano_arq)
        return sorted(anos, reverse=True)

    def _preencher_combo_ano(self, combo: QComboBox, anos: list[int], ano_preferido: int | None = None):
        atual = combo.currentData()
        if atual is None:
            txt = combo.currentText().strip()
            atual = int(txt) if txt.isdigit() else None
        alvo = ano_preferido or atual or datetime.today().year
        combo.blockSignals(True)
        combo.clear()
        for ano in anos:
            combo.addItem(str(ano), ano)
        idx = combo.findData(alvo)
        if idx < 0 and anos:
            idx = 0
        if idx >= 0:
            combo.setCurrentIndex(idx)
        combo.blockSignals(False)

    def _ano_selecionado(self, combo: QComboBox) -> int:
        valor = combo.currentData()
        if isinstance(valor, int):
            return valor
        txt = combo.currentText().strip()
        return int(txt) if txt.isdigit() else datetime.today().year

    def _registro_pertence_ao_ano_operacional(self, d: dict, ano_ref: int) -> bool:
        ano_reg = self._ano_do_registro(d)
        if ano_reg is None:
            return True
        if ano_reg == ano_ref:
            return True
        if ano_reg < ano_ref and not self._is_arquivada(d):
            return True
        return False

    def _data_referencia_sgi(self, ano_ref: int) -> date:
        hoje = datetime.today().date()
        return hoje if ano_ref >= hoje.year else date(ano_ref, 12, 31)

    def _calcular_sgi(self):
        """Calcula o Indicador 19 considerando ano selecionado e saldo aberto de anos anteriores."""
        ano_ref = self._ano_selecionado(self.cb_ano_sgi)
        data_ref = self._data_referencia_sgi(ano_ref)
        regs = listar_denuncias(limit=99999)

        apuradas = 0
        recebidas_ano = 0
        saldo_anterior = 0
        admitidas_sim_no_prazo = 0

        for d in regs:
            if self._is_ci(d):
                continue

            ano_reg = self._ano_do_registro(d)
            if ano_reg is None or ano_reg > ano_ref:
                continue

            ano_arq = self._ano_arquivamento_registro(d)
            compoe_saldo = ano_reg < ano_ref and (ano_arq is None or ano_arq >= ano_ref)
            pertence_base = (ano_reg == ano_ref) or compoe_saldo
            if not pertence_base:
                continue

            if self._is_arquivada(d):
                if ano_arq == ano_ref or (ano_arq is None and ano_reg == ano_ref):
                    apuradas += 1

            prazo_vencido = self._prazo_90_vencido(d, data_ref)
            admitida_sim = self._admitida_sim(d)

            if admitida_sim and not prazo_vencido:
                admitidas_sim_no_prazo += 1
                continue

            if not (admitida_sim and prazo_vencido):
                continue

            if compoe_saldo:
                saldo_anterior += 1
            else:
                recebidas_ano += 1

        admitidas_recebidas = recebidas_ano + saldo_anterior
        indicador = (apuradas / admitidas_recebidas * 100) if admitidas_recebidas > 0 else 0.0
        return {
            "ano_ref": ano_ref,
            "apuradas": apuradas,
            "recebidas_ano": recebidas_ano,
            "saldo_anterior": saldo_anterior,
            "admitidas_recebidas": admitidas_recebidas,
            "admitidas_sim_no_prazo": admitidas_sim_no_prazo,
            "indicador": indicador,
        }

    def _calcular_sgi_mensal(self):
        """Detalha o Indicador 19 mês a mês — mesmas regras do _calcular_sgi.

        Colunas da tabela:
        - APURADAS (TOTAL / DEN. / REP.): numerador do indicador, mês do arquivamento
        - DENÚNCIAS ADMITIDAS / REP. ADMITIDAS (BASE): denominador do indicador
          (Admitida = Sim e prazo vencido), mês do recebimento.
          Saldo de exercícios anteriores vai na linha de saldo.
        """
        from relatorios import MESES_PT

        ano_ref = self._ano_selecionado(self.cb_ano_sgi)
        data_ref = self._data_referencia_sgi(ano_ref)
        regs = listar_denuncias(limit=99999)

        apuradas_total_mes = {m: 0 for m in range(1, 13)}
        den_apuradas_mes = {m: 0 for m in range(1, 13)}
        rep_apuradas_mes = {m: 0 for m in range(1, 13)}
        den_adm_mes = {m: 0 for m in range(1, 13)}
        rep_adm_mes = {m: 0 for m in range(1, 13)}
        den_adm_saldo = 0
        rep_adm_saldo = 0

        for d in regs:
            if self._is_ci(d):
                continue

            dt_reg = self._parse_data(d.get("Data") or d.get("data_denuncia") or "")
            if not dt_reg or dt_reg.year > ano_ref:
                continue

            dt_arq = self._parse_data(
                d.get("DataArquivamento") or d.get("data_arquivamento") or ""
            )
            ano_arq = dt_arq.year if dt_arq else None
            compoe_saldo = dt_reg.year < ano_ref and (ano_arq is None or ano_arq >= ano_ref)
            pertence_base = (dt_reg.year == ano_ref) or compoe_saldo
            if not pertence_base:
                continue

            eh_rep = self._eh_representacao(d)

            # ── Apuradas (numerador do Indicador 19) ──
            if self._is_arquivada(d):
                if ano_arq == ano_ref or (ano_arq is None and dt_reg.year == ano_ref):
                    mes_apuracao = dt_arq.month if (dt_arq and dt_arq.year == ano_ref) else dt_reg.month
                    apuradas_total_mes[mes_apuracao] += 1
                    if eh_rep:
                        rep_apuradas_mes[mes_apuracao] += 1
                    else:
                        den_apuradas_mes[mes_apuracao] += 1

            # ── Base do indicador (denominador) ──
            prazo_vencido = self._prazo_90_vencido(d, data_ref)
            if not (self._admitida_sim(d) and prazo_vencido):
                continue

            if compoe_saldo:
                if eh_rep:
                    rep_adm_saldo += 1
                else:
                    den_adm_saldo += 1
            else:
                if eh_rep:
                    rep_adm_mes[dt_reg.month] += 1
                else:
                    den_adm_mes[dt_reg.month] += 1

        return {
            "ano_ref": ano_ref,
            "meses": MESES_PT,
            "apuradas_total_mes": apuradas_total_mes,
            "den_apuradas_mes": den_apuradas_mes,
            "rep_apuradas_mes": rep_apuradas_mes,
            "den_adm_mes": den_adm_mes,
            "rep_adm_mes": rep_adm_mes,
            "den_adm_saldo": den_adm_saldo,
            "rep_adm_saldo": rep_adm_saldo,
        }

    def _eh_representacao(self, d: dict) -> bool:
        """True se o registro é representação (coluna 'tipo' ou controle na lista)."""
        tipo = (d.get("tipo") or d.get("Tipo") or "").strip().upper()
        if tipo == "REP":
            return True
        controle = (d.get("controle") or d.get("Controle") or "").strip()
        return self._is_rep_controle(controle)

    def _atualizar_sgi(self):
        """Atualiza a visualização da aba SGI."""
        dados = self._calcular_sgi()

        self.lb_sgi_titulo.setText(
            f"19-ÍNDICE DE DENÚNCIAS E REPRESENTAÇÕES APURADAS-SOMENTE CRC-INDICADOR NOVO")

        self.lb_sgi_obj.setText(
            f"OBJETIVO: Este índice permite avaliar, no ano de {dados['ano_ref']}, o percentual de denúncias e representações apuradas em relação à quantidade de denúncias e representações admitidas/recebidas.\n\nPara fins de contagem do prazo de apuração das denúncias, será considerada a norma vigente na data do recebimento da denúncia. Assim, para as denúncias recebidas até 20/04/2026, será aplicado o prazo de 90 (noventa) dias, previsto na Resolução CFC nº 1.589/2020, em sua redação anterior.\n\nPara as denúncias recebidas a partir de 21/04/2026, será aplicado o prazo de 120 (cento e vinte) dias, estabelecido pela Resolução CFC nº 1.795/2026, que alterou a Resolução CFC nº 1.589/2020 e passou a vigorar em 1º/04/2026. Dessa forma, o prazo aplicável será definido de acordo com a data de recebimento da denúncia, observando-se o regramento correspondente ao período."
        )
        self.lb_sgi_formula.setText(
            "(QUANTIDADE DE DENÚNCIAS E REPRESENTAÇÕES COM SITUAÇÃO ARQUIVADA OU ARQUIVADA - CONVERTIDA/CONVERTIDO EM PROCESSO / QUANTIDADE DE DENÚNCIAS E REPRESENTAÇÕES COM ADMITIDA = SIM E PRAZO DE 90 DIAS VENCIDO) X 100"
        )

        self.tb_sgi.setRowCount(0)

        def add_row(label, valor, destaque=False):
            r = self.tb_sgi.rowCount()
            self.tb_sgi.insertRow(r)

            for c, txt in enumerate([label, str(valor)]):
                item = QTableWidgetItem(txt)
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)

                if destaque:
                    item.setBackground(QColor("#c8f7c5"))  # VERDE
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)

                self.tb_sgi.setItem(r, c, item)

        add_row(f"QUANTIDADE DE DENÚNCIAS E REPRESENTAÇÕES APURADAS ({dados['ano_ref']})", dados["apuradas"])
        add_row(f"QUANTIDADE DE DENÚNCIAS E REPRESENTAÇÕES ADMITIDAS/RECEBIDAS ({dados['ano_ref']})", dados["recebidas_ano"])
        add_row("SALDO DE EXERCÍCIOS ANTERIORES", dados["saldo_anterior"])
        add_row("BASE TOTAL DO INDICADOR", dados["admitidas_recebidas"])
        add_row(f'({dados["apuradas"]}/{dados["admitidas_recebidas"]}) X 100', f'{dados["indicador"]:.2f}%')

        self.lb_sgi_fonte.setText("FONTE: Sistema SPW – Extrair os dados do sistema de denúncia ou controles manuais.")
        self.lb_sgi_periodicidade.setText("PERIODICIDADE: Anual acumulado com prévia semestral acumulada.")
        self.lb_sgi_obs.setText(
            f"* OBSERVAÇÃO: Na base do SGI de {dados['ano_ref']} entram somente denúncias e representações com Admitida = Sim e prazo de 90 dias vencido. Deste total, {dados['recebidas_ano']} pertencem ao ano selecionado e {dados['saldo_anterior']} são saldo aberto de exercícios anteriores. Além disso, {dados['admitidas_sim_no_prazo']} registros com Admitida = Sim ainda estavam dentro do prazo de 90 dias e, por isso, ficaram fora da base. Os registros com Situação = Arquivada ou Arquivada - Convertida/Convertido em processo são contabilizados em Apuradas."
        )

        self._preencher_tabela_sgi_mensal(dados)

    def _preencher_tabela_sgi_mensal(self, dados_sgi: dict):
        """Monta a tabela mensal abaixo da observação da aba SGI."""
        dm = self._calcular_sgi_mensal()
        ano = dm["ano_ref"]

        self.lb_sgi_mes_titulo.setText(
            f"APURAÇÃO E RECEBIMENTO MENSAL — {ano}"
        )

        self.tb_sgi_mes.setRowCount(0)

        def add_row(valores, destaque=False):
            r = self.tb_sgi_mes.rowCount()
            self.tb_sgi_mes.insertRow(r)
            for c, txt in enumerate(valores):
                item = QTableWidgetItem(str(txt))
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if c > 0:
                    item.setTextAlignment(Qt.AlignCenter)
                if destaque:
                    item.setBackground(QColor("#c8f7c5"))  # VERDE
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.tb_sgi_mes.setItem(r, c, item)

        tot_ap_tot = tot_den_ap = tot_rep_ap = 0
        tot_den = 0
        for i, mes in enumerate(dm["meses"], start=1):
            ap_tot = dm["apuradas_total_mes"][i]
            da = dm["den_apuradas_mes"][i]
            ra_p = dm["rep_apuradas_mes"][i]
            de = dm["den_adm_mes"][i]
            tot_ap_tot += ap_tot
            tot_den_ap += da
            tot_rep_ap += ra_p
            tot_den += de
            add_row([mes.upper(), ap_tot, da, ra_p, de])

        # Saldo de exercícios anteriores (base do indicador)
        add_row([
            "SALDO EXERCÍCIOS ANTERIORES",
            0,
            0,
            0,
            dm["den_adm_saldo"],
        ])
        tot_den += dm["den_adm_saldo"]

        # Total do ano
        add_row([
            "TOTAL DO ANO",
            tot_ap_tot,
            tot_den_ap,
            tot_rep_ap,
            tot_den,
        ], destaque=True)

        base_tabela = tot_den
        self.lb_sgi_mes_obs.setText(
            f"* OBSERVAÇÃO DA TABELA MENSAL: Apuradas são contadas pelo mês de arquivamento. "
            f"Denúncias Admitidas (Base) usam o mesmo critério do Indicador 19 "
            f"(Admitida = Sim e prazo vencido), pelo mês de recebimento, incluindo o saldo de exercícios "
            f"anteriores — por isso a coluna da base ({base_tabela}) "
            f"é igual à Base Total do Indicador ({dados_sgi['admitidas_recebidas']}). "
            f"Os totais de Apuradas ({tot_ap_tot}) conferem com o numerador do indicador."
        )

    def _abrir_detalhe_sgi_mensal(self, row: int, col: int):
        """Abre diálogo com detalhes dos registros da célula clicada."""
        if row < 0 or col <= 0:  # coluna 0 é o nome do mês
            return

        # Mapeia coluna -> tipo de detalhe
        # 1=Apuradas Total, 2=Den Apuradas, 3=Rep Apuradas, 4=Denúncias Admitidas Base
        mes_item = self.tb_sgi_mes.item(row, 0)
        if not mes_item:
            return
        mes_nome = mes_item.text()

        ano_ref = self._ano_selecionado(self.cb_ano_sgi)
        data_ref = self._data_referencia_sgi(ano_ref)

        # Busca os registros conforme a coluna e linha
        if mes_nome == "TOTAL DO ANO":
            # Total do ano: busca todos os meses (1-12) + saldo
            registros = []
            for m in range(1, 13):
                registros.extend(self._buscar_registros_sgi_mensal(m, col, ano_ref, data_ref))
            # Adiciona saldo
            if col == 4:  # Denúncias Admitidas Base
                saldo = self._buscar_registros_sgi_saldo(ano_ref, data_ref, eh_rep=False)
                registros.extend(saldo)
            elif col in (1, 2, 3):  # Apuradas - saldo já incluído na busca por mês (ano_arq == ano_ref)
                pass
            titulo = f"TOTAL DO ANO {ano_ref}"
        elif mes_nome == "SALDO EXERCÍCIOS ANTERIORES":
            if col == 4:
                registros = self._buscar_registros_sgi_saldo(ano_ref, data_ref, eh_rep=False)
            else:
                return  # colunas de apuradas não têm saldo
            titulo = f"SALDO EXERCÍCIOS ANTERIORES {ano_ref}"
        else:
            # Mês normal (1-12)
            try:
                mes_idx = ["JANEIRO", "FEVEREIRO", "MARÇO", "ABRIL", "MAIO", "JUNHO",
                           "JULHO", "AGOSTO", "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO"].index(mes_nome) + 1
            except ValueError:
                return
            registros = self._buscar_registros_sgi_mensal(mes_idx, col, ano_ref, data_ref)
            titulo = f"{mes_nome}/{ano_ref}"

        if not registros:
            QMessageBox.information(self, "Detalhe", f"Nenhum registro encontrado para {titulo}.")
            return

        # Monta diálogo
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Detalhe — {titulo} — Coluna {col}")
        dlg.resize(1000, 500)
        layout = QVBoxLayout(dlg)

        # Tabela
        tb = QTableWidget(len(registros), 8)
        tb.setHorizontalHeaderLabels([
            "Controle", "Data Recebimento", "Data Arquivamento", "Admitida",
            "Data Admissibilidade", "Prazo 90d", "Situação", "Tipo"
        ])
        tb.verticalHeader().setVisible(False)
        tb.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tb.setSelectionMode(QAbstractItemView.NoSelection)

        hdr = tb.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in range(1, 8):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeToContents)

        for i, d in enumerate(registros):
            vals = [
                d.get("controle", "") or d.get("Controle", ""),
                d.get("data_denuncia", "") or d.get("Data", ""),
                d.get("data_arquivamento", "") or d.get("DataArquivamento", ""),
                d.get("admitida", "") or d.get("Admitida", ""),
                d.get("data_admissibilidade", "") or d.get("DataAdmissibilidade", ""),
                d.get("prazo_90_dias", "") or d.get("Prazo90Dias", ""),
                d.get("situacao", "") or d.get("Situacao", ""),
                d.get("tipo", "") or d.get("Tipo", ""),
            ]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(str(v))
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                tb.setItem(i, c, item)

        layout.addWidget(tb)

        # Botão fechar
        bt_fechar = QPushButton("Fechar")
        bt_fechar.clicked.connect(dlg.accept)
        layout.addWidget(bt_fechar, alignment=Qt.AlignRight)

        dlg.exec_()

    def _buscar_registros_sgi_saldo(self, ano_ref: int, data_ref: date, eh_rep: bool):
        """Retorna registros do saldo de exercícios anteriores."""
        from database import listar_denuncias
        regs = listar_denuncias(limit=99999)
        resultado = []
        for d in regs:
            if self._is_ci(d):
                continue
            dt_reg = self._parse_data(d.get("Data") or d.get("data_denuncia") or "")
            if not dt_reg or dt_reg.year >= ano_ref:
                continue
            dt_arq = self._parse_data(d.get("DataArquivamento") or d.get("data_arquivamento") or "")
            ano_arq = dt_arq.year if dt_arq else None
            compoe_saldo = dt_reg.year < ano_ref and (ano_arq is None or ano_arq >= ano_ref)
            if not compoe_saldo:
                continue
            if self._eh_representacao(d) != eh_rep:
                continue
            adm = self._admitida_sim(d)
            prazo_vencido = self._prazo_90_vencido(d, data_ref)
            if adm and prazo_vencido:
                resultado.append(d)
        return resultado

    def _buscar_registros_sgi_mensal(self, mes: int, coluna: int, ano_ref: int, data_ref: date):
        """Retorna lista de dicts dos registros que compõem a célula (mês, coluna)."""
        from database import listar_denuncias
        regs = listar_denuncias(limit=99999)
        resultado = []

        for d in regs:
            if self._is_ci(d):
                continue

            dt_reg = self._parse_data(d.get("Data") or d.get("data_denuncia") or "")
            if not dt_reg or dt_reg.year > ano_ref:
                continue

            dt_arq = self._parse_data(d.get("DataArquivamento") or d.get("data_arquivamento") or "")
            ano_arq = dt_arq.year if dt_arq else None
            compoe_saldo = dt_reg.year < ano_ref and (ano_arq is None or ano_arq >= ano_ref)
            pertence_base = (dt_reg.year == ano_ref) or compoe_saldo
            if not pertence_base:
                continue

            eh_rep = self._eh_representacao(d)
            adm = self._admitida_sim(d)
            prazo_vencido = self._prazo_90_vencido(d, data_ref)

            if coluna == 1:
                if self._is_arquivada(d):
                    if ano_arq == ano_ref or (ano_arq is None and dt_reg.year == ano_ref):
                        mes_ap = dt_arq.month if (dt_arq and dt_arq.year == ano_ref) else dt_reg.month
                        if mes_ap == mes:
                            resultado.append(d)
            elif coluna == 2:
                if self._is_arquivada(d) and not eh_rep:
                    if ano_arq == ano_ref or (ano_arq is None and dt_reg.year == ano_ref):
                        mes_ap = dt_arq.month if (dt_arq and dt_arq.year == ano_ref) else dt_reg.month
                        if mes_ap == mes:
                            resultado.append(d)
            elif coluna == 3:
                if self._is_arquivada(d) and eh_rep:
                    if ano_arq == ano_ref or (ano_arq is None and dt_reg.year == ano_ref):
                        mes_ap = dt_arq.month if (dt_arq and dt_arq.year == ano_ref) else dt_reg.month
                        if mes_ap == mes:
                            resultado.append(d)
            elif coluna == 4:
                if not eh_rep and adm and prazo_vencido:
                    if not compoe_saldo and dt_reg.month == mes:
                        resultado.append(d)

        return resultado

    def _carregar_listas_ui(self):
        self.lista_fiscais.clear()
        self.lista_fiscais.addItems(listar_fiscais())

        self.lista_situacoes.clear()
        self.lista_situacoes.addItems(listar_situacoes())

    def _adicionar_fiscal_ui(self):
        nome, ok = QInputDialog.getText(self, "Novo Fiscal", "Nome do Fiscal:")
        if ok and nome.strip():
            adicionar_fiscal(nome.strip())
            self._carregar_listas_ui()

    def _remover_fiscal_ui(self):
        item = self.lista_fiscais.currentItem()
        if item:
            remover_fiscal(item.text())
            self._carregar_listas_ui()

    def _adicionar_situacao_ui(self):
        nome, ok = QInputDialog.getText(self, "Nova Situação", "Descrição da Situação:")
        if ok and nome.strip():
            adicionar_situacao(nome.strip())
            self._carregar_listas_ui()

    def _remover_situacao_ui(self):
        item = self.lista_situacoes.currentItem()
        if item:
            remover_situacao(item.text())
            self._carregar_listas_ui()

    # ──────────────────────────────────────────────────────────────
    #  ABA DE RELATÓRIOS
    # ──────────────────────────────────────────────────────────────

    def _build_tab_relatorios(self):
        """Constrói a aba de Relatórios: tabelas lado a lado no topo + gráfico embaixo."""
        lay = QVBoxLayout(self.tab_rel)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(6)

        # ── Cabeçalho com título e botão Atualizar Todos ─────────
        topo = QHBoxLayout()
        lbl_titulo = QLabel("<b style='font-size:13px;'>📊 Relatórios</b>")
        bt_atualizar_tudo = QPushButton("🔄 Atualizar Todos")
        bt_atualizar_tudo.setStyleSheet("font-weight:bold; padding:5px 14px;")
        topo.addWidget(lbl_titulo)
        topo.addStretch()
        topo.addWidget(bt_atualizar_tudo)
        lay.addLayout(topo)

        GRP_STYLE = "QGroupBox { font-weight:bold; font-size:11px; }"

        # ── Splitter vertical: tabelas (topo) | gráfico (base) ───
        splitter_v = QSplitter(Qt.Vertical)
        splitter_v.setChildrenCollapsible(False)
        lay.addWidget(splitter_v, 1)

        # ── Widget superior: 3 tabelas lado a lado ────────────────
        top_widget = QWidget()
        top_widget.setMinimumHeight(220)
        grid = QHBoxLayout(top_widget)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)

        grp_adm = QGroupBox("1.  Admitidas por Mês")
        grp_adm.setStyleSheet(GRP_STYLE)
        self._build_bloco_admissibilidade(grp_adm)
        grid.addWidget(grp_adm, 2)

        sep1 = QFrame()
        sep1.setFrameShape(QFrame.VLine)
        sep1.setFrameShadow(QFrame.Sunken)
        grid.addWidget(sep1)

        # Aba 2 (Comunicações) removida conforme solicitação

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.VLine)
        sep2.setFrameShadow(QFrame.Sunken)
        grid.addWidget(sep2)

        grp_arq = QGroupBox("3.  Arquivamentos por Mês")
        grp_arq.setStyleSheet(GRP_STYLE)
        self._build_bloco_arquivadas(grp_arq)
        grid.addWidget(grp_arq, 2)

        splitter_v.addWidget(top_widget)

        # ── Widget inferior: gráfico ──────────────────────────────
        bot_widget = QWidget()
        bot_widget.setMinimumHeight(250)
        bot_lay = QVBoxLayout(bot_widget)
        bot_lay.setContentsMargins(0, 0, 0, 0)

        grp_graf = QGroupBox("3.  📈  Denúncias Recebidas, Admitidas e Não Admitidas por Ano")
        grp_graf.setStyleSheet(GRP_STYLE)
        self._build_bloco_grafico(grp_graf)
        bot_lay.addWidget(grp_graf)

        splitter_v.addWidget(bot_widget)

        # Proporção inicial: tabelas 45% / gráfico 55%
        splitter_v.setSizes([350, 420])

        bt_atualizar_tudo.clicked.connect(self._rel_atualizar_tudo)

    # ── helpers comuns de UI de relatório ──────────────────────

    def _rel_combo_ano(self) -> QComboBox:
        """Retorna combo de ano preenchido com anos do banco + opção 'Todos'."""
        from database import listar_denuncias
        regs = listar_denuncias(limit=99999)
        anos = self._anos_disponiveis(regs)
        cb = QComboBox()
        cb.addItem("Todos os anos", None)
        for a in anos:
            cb.addItem(str(a), a)
        # seleciona ano atual por padrão
        idx = cb.findData(datetime.today().year)
        if idx >= 0:
            cb.setCurrentIndex(idx)
        return cb

    def _rel_get_registros(self):
        from database import listar_denuncias
        return listar_denuncias(limit=99999)

    def _rel_ano_selecionado(self, combo: QComboBox):
        """Retorna o ano (int) ou None se 'Todos'."""
        return combo.currentData()

    def _rel_preview_table(self, parent_lay, cabecalho, linhas):
        """Exibe tabela de prévia na tela."""
        tbl = QTableWidget(len(linhas), len(cabecalho))
        tbl.setHorizontalHeaderLabels(cabecalho)
        tbl.verticalHeader().setVisible(False)
        tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tbl.setSelectionMode(QAbstractItemView.NoSelection)
        hdr = tbl.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for ri, row in enumerate(linhas):
            for ci, val in enumerate(row):
                item = QTableWidgetItem(str(val))
                item.setTextAlignment(Qt.AlignCenter if ci > 0 else Qt.AlignLeft | Qt.AlignVCenter)
                if ri == len(linhas) - 1:  # linha de total
                    font = item.font(); font.setBold(True); item.setFont(font)
                    item.setBackground(QColor("#BDD7EE"))
                elif ri % 2 == 0:
                    item.setBackground(QColor("#D9E1F2"))
                tbl.setItem(ri, ci, item)
        parent_lay.addWidget(tbl, 1)
        return tbl

    def _rel_exportar(self, tipo: str, formato: str, cb_ano: QComboBox, cb_detalhe: QComboBox = None):
        """
        tipo: 'adm' | 'ci' | 'arq'
        formato: 'pdf' | 'excel' | 'pptx'
        """
        import relatorios as rel
        from PyQt5.QtWidgets import QFileDialog

        ano = self._rel_ano_selecionado(cb_ano)
        registros = self._rel_get_registros()

        # Mapeamento de extensão
        ext_map  = {"pdf": "PDF (*.pdf)", "excel": "Excel (*.xlsx)", "pptx": "PowerPoint (*.pptx)"}
        ext_suf  = {"pdf": ".pdf", "excel": ".xlsx", "pptx": ".pptx"}
        nome_base = {
            "adm": "admissibilidade",
            "ci":  "comunicacoes_recebidas",
            "arq": "arquivamentos",
        }
        nome_arq = f"relatorio_{nome_base[tipo]}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{ext_suf[formato]}"
        caminho, _ = QFileDialog.getSaveFileName(self, "Salvar Relatório", nome_arq, ext_map[formato])
        if not caminho:
            return

        try:
            if tipo == "adm":
                if formato == "pdf":
                    rel.gerar_pdf_admissibilidade(registros, caminho, ano)
                elif formato == "excel":
                    rel.gerar_excel_admissibilidade(registros, caminho, ano)
                else:
                    rel.gerar_pptx_admissibilidade(registros, caminho, ano)
            elif tipo == "ci":
                if formato == "pdf":
                    rel.gerar_pdf_ci(registros, caminho, ano)
                elif formato == "excel":
                    rel.gerar_excel_ci(registros, caminho, ano)
                else:
                    rel.gerar_pptx_ci(registros, caminho, ano)
            elif tipo == "arq":
                if formato == "pdf":
                    rel.gerar_pdf_arquivadas(registros, caminho, ano)
                elif formato == "excel":
                    rel.gerar_excel_arquivadas(registros, caminho, ano)
                else:
                    rel.gerar_pptx_arquivadas(registros, caminho, ano)

            QMessageBox.information(self, "Relatório", f"Relatório salvo com sucesso!\n{caminho}")
        except Exception as e:
            QMessageBox.critical(self, "Erro", f"Erro ao gerar relatório:\n{e}")

    def _rel_atualizar_tudo(self):
        self._rel_atualizar_preview_adm()
        self._rel_atualizar_preview_ci()
        self._rel_atualizar_preview_arq()
        self._rel_atualizar_grafico()

    # ── Bloco 1: Admissibilidade ──────────────────────────────

    def _build_bloco_admissibilidade(self, grp):
        import relatorios as rel
        lay = QVBoxLayout(grp)
        lay.setContentsMargins(6, 12, 6, 6)
        lay.setSpacing(4)

        ctrl_row = QHBoxLayout()
        lbl_base = QLabel("Base: <b>Data Admissibilidade</b> — <b>Admitida = Sim</b>")
        lbl_base.setStyleSheet("font-size:10px; color:#555;")
        ctrl_row.addWidget(lbl_base)
        ctrl_row.addStretch()
        ctrl_row.addWidget(QLabel("Ano:"))
        self.cb_rel_adm_ano = self._rel_combo_ano()
        ctrl_row.addWidget(self.cb_rel_adm_ano)
        bt_atualizar = QPushButton("🔄")
        bt_atualizar.setFixedWidth(32)
        bt_atualizar.setToolTip("Atualizar")
        ctrl_row.addWidget(bt_atualizar)
        lay.addLayout(ctrl_row)

        self._lay_adm_preview = QVBoxLayout()
        lay.addLayout(self._lay_adm_preview, 1)

        exp_row = QHBoxLayout()
        exp_row.addStretch()
        bt_pdf   = QPushButton("📄 PDF")
        bt_excel = QPushButton("📊 Excel")
        bt_pptx  = QPushButton("📑 PPT")
        for bt, cor in [(bt_pdf,"#E74C3C"),(bt_excel,"#27AE60"),(bt_pptx,"#2980B9")]:
            bt.setMinimumWidth(70)
            bt.setStyleSheet(f"background:{cor}; color:white; font-weight:bold; border-radius:4px; padding:3px 6px;")
            exp_row.addWidget(bt)
        lay.addLayout(exp_row)

        bt_atualizar.clicked.connect(self._rel_atualizar_preview_adm)
        self.cb_rel_adm_ano.currentIndexChanged.connect(self._rel_atualizar_preview_adm)
        bt_pdf.clicked.connect(lambda: self._rel_exportar("adm", "pdf", self.cb_rel_adm_ano))
        bt_excel.clicked.connect(lambda: self._rel_exportar("adm", "excel", self.cb_rel_adm_ano))
        bt_pptx.clicked.connect(lambda: self._rel_exportar("adm", "pptx", self.cb_rel_adm_ano))
        self._rel_atualizar_preview_adm()

    def _rel_atualizar_preview_adm(self):
        import relatorios as rel
        # Limpa widgets anteriores
        while self._lay_adm_preview.count():
            item = self._lay_adm_preview.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        registros = self._rel_get_registros()
        ano = self._rel_ano_selecionado(self.cb_rel_adm_ano)
        grupos = rel.dados_admissibilidade_den_rep(registros)
        # Contar representações recebidas usando a coluna 'tipo' ou o conjunto interno
        reps_por_mes = {}
        for d in registros:
            tipo = (d.get("tipo") or "").strip().upper()
            ctl = (d.get("controle") or d.get("Controle") or "").strip()
            if tipo == "REP" or normalizar_controle(ctl) in self._representacoes:
                val = d.get("data_denuncia") or d.get("Data") or d.get("data") or ""
                chave = rel._mes_ano(val)
                if chave:
                    reps_por_mes[chave] = reps_por_mes.get(chave, 0) + 1
        # Unir chaves de admissíveis, representações e comunicações
        todas_chaves = set(grupos.keys()) | set(reps_por_mes.keys()) | set(rel.dados_ci_recebidas(registros).keys())
        chaves = sorted(todas_chaves)
        if ano:
            chaves = [c for c in chaves if c[0] == ano]

        # Preparar dados para a tabela da aba 1
        # 1. Denúncias Admitidas (já filtradas por admissibilidade)
        # 2. Representações Recebidas (contagem de todas as representações por data)
        # 3. Comunicações Admitidas (mesmo que antes era "Comunicações Recebidas")
        # 4. Total
        cab = ["Mês/Ano", "Denúncias Admitidas", "Representações Recebidas", "Comunicações Admitidas", "Total"]
        linhas = []
        t_den = t_rep = t_ci = 0
        # Contar representações recebidas usando a coluna 'tipo' ou o conjunto interno
        reps_por_mes = {}
        for d in registros:
            tipo = (d.get("tipo") or "").strip().upper()
            ctl = (d.get("controle") or d.get("Controle") or "").strip()
            if tipo == "REP" or normalizar_controle(ctl) in self._representacoes:
                val = d.get("data_denuncia") or d.get("Data") or d.get("data") or ""
                chave = rel._mes_ano(val)
                if chave:
                    reps_por_mes[chave] = reps_por_mes.get(chave, 0) + 1
        for chave in chaves:
            regs = grupos.get(chave, [])
            n_den = sum(1 for d in regs if not rel._is_rep(d))
            # Representações recebidas (todas)
            n_rep = reps_por_mes.get(chave, 0)
            # Comunicações Admitidas (ci admitidas = todas ci, pois não há filtro admitida)
            n_ci = len(rel.dados_ci_recebidas(registros).get(chave, []))
            t_den += n_den; t_rep += n_rep; t_ci += n_ci
            linhas.append([f"{rel.MESES_PT[chave[1]-1]}/{chave[0]}", n_den, n_rep, n_ci, n_den + n_rep + n_ci])
        linhas.append(["TOTAL", t_den, t_rep, t_ci, t_den + t_rep + t_ci])
        self._rel_preview_table(self._lay_adm_preview, cab, linhas)

    # ── Bloco 2: CI Recebidas ─────────────────────────────────

    def _build_bloco_ci_recebidas(self, grp):
        import relatorios as rel
        lay = QVBoxLayout(grp)
        lay.setContentsMargins(6, 12, 6, 6)
        lay.setSpacing(4)

        ctrl_row = QHBoxLayout()
        lbl_base = QLabel("Base: coluna <b>Data</b> — tipo Com. Irregularidade")
        lbl_base.setStyleSheet("font-size:10px; color:#555;")
        ctrl_row.addWidget(lbl_base)
        ctrl_row.addStretch()
        ctrl_row.addWidget(QLabel("Ano:"))
        self.cb_rel_ci_ano = self._rel_combo_ano()
        ctrl_row.addWidget(self.cb_rel_ci_ano)
        bt_atualizar = QPushButton("🔄")
        bt_atualizar.setFixedWidth(32)
        bt_atualizar.setToolTip("Atualizar")
        ctrl_row.addWidget(bt_atualizar)
        lay.addLayout(ctrl_row)

        self._lay_ci_preview = QVBoxLayout()
        lay.addLayout(self._lay_ci_preview, 1)

        exp_row = QHBoxLayout()
        exp_row.addStretch()
        bt_pdf   = QPushButton("📄 PDF")
        bt_excel = QPushButton("📊 Excel")
        bt_pptx  = QPushButton("📑 PPT")
        for bt, cor in [(bt_pdf,"#E74C3C"),(bt_excel,"#27AE60"),(bt_pptx,"#2980B9")]:
            bt.setMinimumWidth(70)
            bt.setStyleSheet(f"background:{cor}; color:white; font-weight:bold; border-radius:4px; padding:3px 6px;")
            exp_row.addWidget(bt)
        lay.addLayout(exp_row)

        bt_atualizar.clicked.connect(self._rel_atualizar_preview_ci)
        self.cb_rel_ci_ano.currentIndexChanged.connect(self._rel_atualizar_preview_ci)
        bt_pdf.clicked.connect(lambda: self._rel_exportar("ci", "pdf", self.cb_rel_ci_ano))
        bt_excel.clicked.connect(lambda: self._rel_exportar("ci", "excel", self.cb_rel_ci_ano))
        bt_pptx.clicked.connect(lambda: self._rel_exportar("ci", "pptx", self.cb_rel_ci_ano))
        self._rel_atualizar_preview_ci()

    def _rel_atualizar_preview_ci(self):
        import relatorios as rel
        while self._lay_ci_preview.count():
            item = self._lay_ci_preview.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        registros = self._rel_get_registros()
        ano = self._rel_ano_selecionado(self.cb_rel_ci_ano)
        grupos = rel.dados_ci_recebidas(registros)
        chaves = sorted(grupos.keys())
        if ano:
            chaves = [c for c in chaves if c[0] == ano]

        cab = ["Mês/Ano", "Qtd. Recebidas"]
        linhas = []
        total = 0
        for chave in chaves:
            qtd = len(grupos[chave])
            total += qtd
            linhas.append([f"{rel.MESES_PT[chave[1]-1]}/{chave[0]}", qtd])
        linhas.append(["TOTAL", total])
        self._rel_preview_table(self._lay_ci_preview, cab, linhas)

    # ── Bloco 3: Arquivamentos ────────────────────────────────

    def _build_bloco_arquivadas(self, grp):
        import relatorios as rel
        lay = QVBoxLayout(grp)
        lay.setContentsMargins(6, 12, 6, 6)
        lay.setSpacing(4)

        ctrl_row = QHBoxLayout()
        lbl_base = QLabel("Base: <b>Data Arquivamento</b> — situação de arquivamento")
        lbl_base.setStyleSheet("font-size:10px; color:#555;")
        ctrl_row.addWidget(lbl_base)
        ctrl_row.addStretch()
        ctrl_row.addWidget(QLabel("Ano:"))
        self.cb_rel_arq_ano = self._rel_combo_ano()
        ctrl_row.addWidget(self.cb_rel_arq_ano)
        bt_atualizar = QPushButton("🔄")
        bt_atualizar.setFixedWidth(32)
        bt_atualizar.setToolTip("Atualizar")
        ctrl_row.addWidget(bt_atualizar)
        lay.addLayout(ctrl_row)

        self._lay_arq_preview = QVBoxLayout()
        lay.addLayout(self._lay_arq_preview, 1)

        exp_row = QHBoxLayout()
        exp_row.addStretch()
        bt_pdf   = QPushButton("📄 PDF")
        bt_excel = QPushButton("📊 Excel")
        bt_pptx  = QPushButton("📑 PPT")
        for bt, cor in [(bt_pdf,"#E74C3C"),(bt_excel,"#27AE60"),(bt_pptx,"#2980B9")]:
            bt.setMinimumWidth(70)
            bt.setStyleSheet(f"background:{cor}; color:white; font-weight:bold; border-radius:4px; padding:3px 6px;")
            exp_row.addWidget(bt)
        lay.addLayout(exp_row)

        bt_atualizar.clicked.connect(self._rel_atualizar_preview_arq)
        self.cb_rel_arq_ano.currentIndexChanged.connect(self._rel_atualizar_preview_arq)
        bt_pdf.clicked.connect(lambda: self._rel_exportar("arq", "pdf", self.cb_rel_arq_ano))
        bt_excel.clicked.connect(lambda: self._rel_exportar("arq", "excel", self.cb_rel_arq_ano))
        bt_pptx.clicked.connect(lambda: self._rel_exportar("arq", "pptx", self.cb_rel_arq_ano))
        self._rel_atualizar_preview_arq()

    def _rel_atualizar_preview_arq(self):
        import relatorios as rel
        while self._lay_arq_preview.count():
            item = self._lay_arq_preview.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        registros = self._rel_get_registros()
        ano = self._rel_ano_selecionado(self.cb_rel_arq_ano)
        grupos = rel.dados_arquivadas_por_tipo(registros)
        chaves = sorted(grupos.keys())
        if ano:
            chaves = [c for c in chaves if c[0] == ano]

        cab = ["Mês/Ano", "Denúncias", "Com. Irreg.", "Representações", "Total"]
        linhas = []
        t_den = t_ci = t_rep = 0
        for chave in chaves:
            g = grupos[chave]
            n_den, n_ci, n_rep = len(g["den"]), len(g["ci"]), len(g["rep"])
            t_den += n_den; t_ci += n_ci; t_rep += n_rep
            linhas.append([f"{rel.MESES_PT[chave[1]-1]}/{chave[0]}", n_den, n_ci, n_rep, n_den + n_ci + n_rep])
        linhas.append(["TOTAL", t_den, t_ci, t_rep, t_den + t_ci + t_rep])
        self._rel_preview_table(self._lay_arq_preview, cab, linhas)

    # ── Bloco 4: Gráfico Anual ────────────────────────────────

    def _build_bloco_grafico(self, grp):
        import relatorios as rel
        lay = QVBoxLayout(grp)
        lay.setContentsMargins(8, 14, 8, 8)

        ctrl_row = QHBoxLayout()
        ctrl_row.addWidget(QLabel("Exclui Comunicações de Irregularidade. Apenas registros com Data de Admissibilidade preenchida são contados como admitidos/não admitidos."))
        bt_atualizar = QPushButton("🔄 Atualizar")
        ctrl_row.addWidget(bt_atualizar)
        ctrl_row.addStretch()
        lay.addLayout(ctrl_row)
        try:
            from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
            from matplotlib.figure import Figure
            import matplotlib.pyplot as plt

            self._fig_graf = Figure(figsize=(10, 5), dpi=96, tight_layout=True)
            self._canvas_graf = FigureCanvas(self._fig_graf)
            lay.addWidget(self._canvas_graf, 1)
            self._matplotlib_ok = True
        except ImportError:
            self._matplotlib_ok = False
            aviso = QLabel("⚠️ Matplotlib não encontrado. Instale com: pip install matplotlib\nExibindo tabela de dados como alternativa.")
            aviso.setStyleSheet("color:#E74C3C; font-size:12px; padding:10px;")
            lay.addWidget(aviso)
            self._lay_graf_fallback = QVBoxLayout()
            lay.addLayout(self._lay_graf_fallback, 1)

        bt_atualizar.clicked.connect(self._rel_atualizar_grafico)
        self._rel_atualizar_grafico()

    def _rel_atualizar_grafico(self):
        import relatorios as rel
        registros = self._rel_get_registros()
        dados = rel.dados_grafico_anual(registros)

        if not self._matplotlib_ok:
            # Fallback: tabela
            while self._lay_graf_fallback.count():
                item = self._lay_graf_fallback.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            cab = ["Ano", "Recebidas", "Admitidas", "Não Admitidas"]
            linhas = []
            for ano in sorted(dados.keys()):
                d = dados[ano]
                linhas.append([str(ano), d["recebidas"], d["admitidas"], d["nao_admitidas"]])
            if linhas:
                linhas.append(["TOTAL",
                    sum(r[1] for r in linhas), sum(r[2] for r in linhas), sum(r[3] for r in linhas)])
            self._rel_preview_table(self._lay_graf_fallback, cab, linhas)
            return

        # Gráfico matplotlib
        self._fig_graf.clear()
        ax = self._fig_graf.add_subplot(111)

        if not dados:
            ax.text(0.5, 0.5, "Sem dados disponíveis", ha="center", va="center",
                    transform=ax.transAxes, fontsize=13, color="#888")
            self._canvas_graf.draw()
            return

        anos = sorted(dados.keys())
        recebidas   = [dados[a]["recebidas"]    for a in anos]
        admitidas   = [dados[a]["admitidas"]    for a in anos]
        n_admitidas = [dados[a]["nao_admitidas"] for a in anos]

        x = range(len(anos))
        width = 0.25

        bars_r = ax.bar([i - width     for i in x], recebidas,   width, label="Recebidas",     color="#2980B9", zorder=3)
        bars_a = ax.bar([i             for i in x], admitidas,   width, label="Admitidas",     color="#27AE60", zorder=3)
        bars_n = ax.bar([i + width     for i in x], n_admitidas, width, label="Não Admitidas", color="#E74C3C", zorder=3)

        # Rótulos nas barras
        for bar in list(bars_r) + list(bars_a) + list(bars_n):
            h = bar.get_height()
            if h > 0:
                ax.text(bar.get_x() + bar.get_width() / 2., h + 0.2, str(int(h)),
                        ha="center", va="bottom", fontsize=8, fontweight="bold")

        ax.set_xticks(list(x))
        ax.set_xticklabels([str(a) for a in anos])
        ax.set_xlabel("Ano", fontsize=11)
        ax.set_ylabel("Quantidade", fontsize=11)
        ax.set_title("Denúncias e Representações por Ano", fontsize=13, fontweight="bold", color="#1F4E79")
        ax.legend(fontsize=10)
        ax.yaxis.grid(True, linestyle="--", alpha=0.7, zorder=0)
        ax.set_axisbelow(True)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

        self._canvas_graf.draw()

    # ──────────────────────────────────────────────────────────────

    def _build_tab_config(self):
        # Layout Principal com espaçamento equilibrado
        main_lay = QVBoxLayout(self.tab_cfg)
        main_lay.setContentsMargins(20, 20, 20, 20)
        main_lay.setSpacing(15)

        # --- SEÇÃO 1: GERENCIAMENTO DE LISTAS (BANCO DE DADOS) ---
        # Usando um Frame para agrupar visualmente o topo
        frame_listas = QGroupBox("📋 Gestão de Tabelas Auxiliares")
        lay_listas = QHBoxLayout(frame_listas)

        # Estilo para as listas ficarem limpas e quadradas
        estilo_lista = "QListWidget { border: 1px solid #bdc3c7; background: #ffffff; }"

        # Coluna Fiscais
        col_fiscais = QVBoxLayout()
        header_f = QHBoxLayout()
        header_f.addWidget(QLabel("<b>Fiscais</b>"))
        header_f.addStretch()
        btn_add_f = QPushButton("＋");
        btn_add_f.setFixedSize(30, 25)
        btn_del_f = QPushButton("－");
        btn_del_f.setFixedSize(30, 25)
        header_f.addWidget(btn_add_f);
        header_f.addWidget(btn_del_f)

        self.lista_fiscais = QListWidget()
        self.lista_fiscais.setStyleSheet(estilo_lista)
        col_fiscais.addLayout(header_f)
        col_fiscais.addWidget(self.lista_fiscais)

        # Coluna Situações (mais larga que a de fiscais)
        col_situacoes = QVBoxLayout()
        header_s = QHBoxLayout()
        header_s.addWidget(QLabel("<b>Situações</b>"))
        header_s.addStretch()
        btn_add_s = QPushButton("＋");
        btn_add_s.setFixedSize(30, 25)
        btn_del_s = QPushButton("－");
        btn_del_s.setFixedSize(30, 25)
        header_s.addWidget(btn_add_s);
        header_s.addWidget(btn_del_s)

        self.lista_situacoes = QListWidget()
        self.lista_situacoes.setStyleSheet(estilo_lista)
        col_situacoes.addLayout(header_s)
        col_situacoes.addWidget(self.lista_situacoes)

        lay_listas.addLayout(col_fiscais, 1)
        lay_listas.addLayout(col_situacoes, 2)
        main_lay.addWidget(frame_listas)

        # --- SEÇÃO 2: CONFIGURAÇÕES TÉCNICAS E AGENDAMENTO (LADO A LADO) ---
        lay_meio = QHBoxLayout()

        # Bloco de Parâmetros
        grp_params = QGroupBox("⚙️ Parâmetros de Extração")
        f_params = QFormLayout(grp_params)
        f_params.setSpacing(10)
        self.ed_user = QLineEdit()
        self.ed_pass = QLineEdit();
        self.ed_pass.setEchoMode(QLineEdit.Password)
        self.sp_qty = QSpinBox();
        self.sp_qty.setRange(0, 9999);
        self.sp_qty.setSuffix(" docs")
        self.sp_pause = QSpinBox();
        self.sp_pause.setRange(1, 60);
        self.sp_pause.setSuffix(" seg")
        f_params.addRow("Usuário Sistema:", self.ed_user)
        f_params.addRow("Senha Acesso:", self.ed_pass)
        f_params.addRow("Limite de Busca:", self.sp_qty)
        f_params.addRow("Pausa p/ Página:", self.sp_pause)

        # Bloco de Agendamento
        grp_agenda = QGroupBox("⏰ Agendamento de Tarefas")
        f_agenda = QFormLayout(grp_agenda)
        self.chk_ag1 = QCheckBox("Execução Matutina:");
        self.tp_ag1 = QTimeEdit()
        self.chk_ag2 = QCheckBox("Execução Vespertina:");
        self.tp_ag2 = QTimeEdit()
        self.lb_prox = QLabel("Status: <i>Aguardando Ativação</i>")
        self.lb_prox.setStyleSheet("color: #7f8c8d; font-size: 11px;")

        h_ag1 = QHBoxLayout();
        h_ag1.addWidget(self.chk_ag1);
        h_ag1.addWidget(self.tp_ag1)
        h_ag2 = QHBoxLayout();
        h_ag2.addWidget(self.chk_ag2);
        h_ag2.addWidget(self.tp_ag2)
        f_agenda.addRow(h_ag1)
        f_agenda.addRow(h_ag2)
        f_agenda.addRow(self.lb_prox)

        lay_meio.addWidget(grp_params, 1)
        lay_meio.addWidget(grp_agenda, 1)
        main_lay.addLayout(lay_meio)

        # --- SEÇÃO 3: CONTROLES DE OPERAÇÃO ---
        lay_botoes = QHBoxLayout()

        self.bt_start = QPushButton(" ▶ INICIAR EXTRAÇÃO")
        self.bt_start.setMinimumHeight(45)
        self.bt_start.setStyleSheet("""
            QPushButton { background-color: #27ae60; color: white; font-weight: bold; border-radius: 4px; }
            QPushButton:hover { background-color: #2ecc71; }
        """)

        self.bt_stop = QPushButton(" ⏹ PARAR")
        self.bt_stop.setMinimumHeight(45)
        self.bt_stop.setEnabled(False)

        self.bt_salvar_cfg = QPushButton(" 💾 SALVAR CONFIG")
        self.bt_salvar_cfg.setMinimumHeight(45)
        self.bt_salvar_cfg.setStyleSheet("font-weight: bold; color: #2980b9;")

        lay_botoes.addWidget(self.bt_start, 2)
        lay_botoes.addWidget(self.bt_stop, 1)
        lay_botoes.addWidget(self.bt_salvar_cfg, 1)
        main_lay.addLayout(lay_botoes)

        # --- SEÇÃO 4: LOG DE EVENTOS (CONSOLE) ---
        main_lay.addWidget(QLabel("<b>Monitoramento de Eventos:</b>"))
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setStyleSheet("""
            QPlainTextEdit { 
                background-color: #2c3e50; 
                color: #ecf0f1; 
                font-family: 'Consolas', monospace; 
                font-size: 12px;
                border-radius: 4px;
            }
        """)
        main_lay.addWidget(self.log_view, 1)

        # Conexões de Eventos
        btn_add_f.clicked.connect(self._adicionar_fiscal_ui)
        btn_del_f.clicked.connect(self._remover_fiscal_ui)
        btn_add_s.clicked.connect(self._adicionar_situacao_ui)
        btn_del_s.clicked.connect(self._remover_situacao_ui)
        self.bt_start.clicked.connect(self.start_extracao)
        self.bt_stop.clicked.connect(self.stop_extracao)
        self.bt_salvar_cfg.clicked.connect(self._salvar_config)

        # Inicialização de dados
        self._carregar_listas_ui()
        self._carregar_config()

    def _on_cell_clicked(self, row, col):
        table = self.sender()
        item0 = table.item(row, 0)
        if not item0:
            return
        controle = normalizar_controle(item0.text())
        if controle not in self._novos_controles:
            return
        # Remove o verde de todas as células da linha
        self._novos_controles.discard(controle)
        self._salvar_novos_controles()     # ← persiste remoção
        for c in range(table.columnCount()):
            it = table.item(row, c)
            if it:
                it.setBackground(QColor(0, 0, 0, 0))

    def _mk_table(self, columns=None) -> QTableWidget:
        if columns is None:
            columns = COLUMNS
        t = QTableWidget(0, len(columns))
        t.setHorizontalHeaderLabels([h for _, h in columns])
        hdr = t.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeToContents)

        keys = [k for k, _ in columns]
        fi = keys.index("Fiscal") if "Fiscal" in keys else -1
        si = keys.index("Situacao") if "Situacao" in keys else -1
        ai = keys.index("DataAdmissibilidade") if "DataAdmissibilidade" in keys else -1
        proc_i = keys.index("PROC_SEI") if "PROC_SEI" in keys else -1
        admi = keys.index("Admitida") if "Admitida" in keys else -1
        arqi = keys.index("DataArquivamento") if "DataArquivamento" in keys else -1

        if fi >= 0:
            hdr.setSectionResizeMode(fi, QHeaderView.Interactive)
            t.setColumnWidth(fi, 130)
            t.setItemDelegateForColumn(fi, ComboDelegate(listar_fiscais, t))
        if si >= 0:
            hdr.setSectionResizeMode(si, QHeaderView.Interactive)
            t.setColumnWidth(si, 280)
            t.setItemDelegateForColumn(si, ComboDelegate(listar_situacoes, t))
        if ai >= 0:
            hdr.setSectionResizeMode(ai, QHeaderView.Interactive)
            t.setColumnWidth(ai, 130)
        if proc_i >= 0:
            hdr.setSectionResizeMode(proc_i, QHeaderView.Interactive)
            t.setColumnWidth(proc_i, 140)
        if admi >= 0:
            hdr.setSectionResizeMode(admi, QHeaderView.Interactive)
            t.setColumnWidth(admi, 90)
            t.setItemDelegateForColumn(admi, ComboDelegate(listar_opcoes_admitida, t))
        if arqi >= 0:
            hdr.setSectionResizeMode(arqi, QHeaderView.Interactive)
            t.setColumnWidth(arqi, 130)
        t.verticalHeader().setVisible(False)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.SelectedClicked)
        return t

    def _log(self, msg):
        self.log_view.appendPlainText(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")

    def _update_bd_count(self):
        self.lb_bd.setText(f"BD: {contar_denuncias()} registros")

    def _is_ci(self, d: dict) -> bool:
        den = (d.get("Denunciante") or d.get("denunciante") or "").strip().upper()
        cpf = (d.get("CPF_CNPJ")   or d.get("cpf_cnpj")   or "").strip().upper()
        return den in ("NAO INFORMADO", "NÃO INFORMADO", "CPF/CNPJ") or cpf == "CPF/CNPJ"

    def _add_row(self, table: QTableWidget, d: dict, novo: bool = False):
        def g(p, s=""):
            return d.get(p) or d.get(s) or ""

        r = table.rowCount()
        table.insertRow(r)
        controle = g("Controle", "controle")

        val_map = {
            "Controle":            controle,
            "Data":                g("Data", "data_denuncia"),
            "NumProtocolo":        g("NumProtocolo", "num_protocolo"),
            "Prazo90Dias":         g("Prazo90Dias", "prazo_90_dias") or self._prazo_90_texto_do_registro(d),
            "DataAdmissibilidade": g("DataAdmissibilidade", "data_admissibilidade"),
            "PROC_SEI":            g("PROC_SEI", "proc_sei"),
            "Admitida":            g("Admitida", "admitida"),
            "Denunciante":         g("Denunciante", "denunciante"),
            "CPF_CNPJ":            g("CPF_CNPJ", "cpf_cnpj"),
            "Denunciado":          g("Denunciado", "denunciado"),
            "Registro":            g("Registro", "registro"),
            "CPF_CNPJ_Den":        g("CPF_CNPJ_Den", "cpf_cnpj_denunciado"),
            "Email":               g("Email", "email"),
            "Fiscal":              g("Fiscal", "fiscal"),
            "Situacao":            g("Situacao", "situacao") or "Aguardando admissibilidade VPFISC",
            "DataArquivamento":    g("DataArquivamento", "data_arquivamento"),
        }

        n_cols = table.columnCount()
        headers = [table.horizontalHeaderItem(c).text() for c in range(n_cols)]
        label_to_key = {h: k for k, h in (COLUMNS + COLUMNS_REP + COLUMNS_CI)}
        col_keys = [label_to_key.get(h, "") for h in headers]

        pintar = novo or (controle in self._novos_controles)
        id_registro = d.get("id")
        for c, key in enumerate(col_keys):
            val = val_map.get(key, "")
            item = QTableWidgetItem(str(val))
            if c == 0 and id_registro:
                item.setData(Qt.UserRole, id_registro)
            if key not in ("Fiscal", "Situacao", "DataAdmissibilidade", "PROC_SEI", "Admitida", "DataArquivamento", "NumProtocolo"):
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            if pintar:
                item.setBackground(GREEN)
            table.setItem(r, c, item)

    def _id_da_linha(self, table: QTableWidget, row: int):
        """Retorna o id único do registro da linha (None se indisponível)."""
        if row < 0:
            return None
        item = table.item(row, 0)
        if not item:
            return None
        val = item.data(Qt.UserRole)
        try:
            return int(val) if val is not None else None
        except (TypeError, ValueError):
            return None

    def refresh_tables(self):
        busca_den = self.ed_busca_den.text().strip().lower()
        busca_ci  = self.ed_busca_ci.text().strip().lower()
        busca_rep = self.ed_busca_rep.text().strip().lower()
        regs = listar_denuncias(limit=99999)

        anos = self._anos_disponiveis(regs)
        self._preencher_combo_ano(getattr(self, 'cb_ano_den', QComboBox()), anos)
        self._preencher_combo_ano(getattr(self, 'cb_ano_ci', QComboBox()), anos)
        self._preencher_combo_ano(getattr(self, 'cb_ano_rep', QComboBox()), anos)
        self._preencher_combo_ano(getattr(self, 'cb_ano_sgi', QComboBox()), anos)

        ano_den = self._ano_selecionado(self.cb_ano_den)
        ano_ci = self._ano_selecionado(self.cb_ano_ci)
        ano_rep = self._ano_selecionado(self.cb_ano_rep)

        self._loading = True
        self.tb_den.setRowCount(0)
        self.tb_ci.setRowCount(0)
        self.tb_rep.setRowCount(0)
        den = ci = rep = 0
        for d in regs:
            controle = (d.get("controle") or d.get("Controle") or "").strip()
            tipo_reg = (d.get("tipo") or "").strip().upper()
            if tipo_reg == "REP" or self._is_rep_controle(controle):
                if not self._registro_pertence_ao_ano_operacional(d, ano_rep):
                    continue
                if busca_rep and not any(busca_rep in str(v).lower() for v in d.values()):
                    continue
                self._add_row(self.tb_rep, d)
                rep += 1
            elif self._is_ci(d):
                if not self._registro_pertence_ao_ano_operacional(d, ano_ci):
                    continue
                if busca_ci and not any(busca_ci in str(v).lower() for v in d.values()):
                    continue
                self._add_row(self.tb_ci, d)
                ci += 1
            else:
                if not self._registro_pertence_ao_ano_operacional(d, ano_den):
                    continue
                if busca_den and not any(busca_den in str(v).lower() for v in d.values()):
                    continue
                self._add_row(self.tb_den, d)
                den += 1
        self._loading = False
        self._log(
            f"Tabelas por ano | Denúncias {ano_den}: {den} | Comunicação {ano_ci}: {ci} | Representações {ano_rep}: {rep}"
        )
        self._update_bd_count()
        self._atualizar_sgi()

    def _clear_busca(self, is_ci):
        (self.ed_busca_ci if is_ci else self.ed_busca_den).setText("")
        self.refresh_tables()

    def _salvar_config(self):
        # Agendamento
        self.settings.setValue("agenda/ag1_ativo", self.chk_ag1.isChecked())
        self.settings.setValue("agenda/ag1_horario", self.tp_ag1.time().toString("HH:mm"))
        self.settings.setValue("agenda/ag2_ativo", self.chk_ag2.isChecked())
        self.settings.setValue("agenda/ag2_horario", self.tp_ag2.time().toString("HH:mm"))

        # Campos de extração
        self.settings.setValue("extracao/usuario", self.ed_user.text().strip())
        self.settings.setValue("extracao/senha", self.ed_pass.text().strip())  # Salva a senha
        self.settings.setValue("extracao/quantidade", self.sp_qty.value())
        self.settings.setValue("extracao/pausa", self.sp_pause.value())

        # Garante a gravação física no servidor/rede
        self.settings.sync()

        QMessageBox.information(self, "Configuração", "Configurações salvas com sucesso!")

    def _formatar_duplicatas(self, dups: list[dict]) -> str:
        """Monta o texto apontando quais registros já existem."""
        abas = {"DEN": "Denúncias", "REP": "Representação",
                "CI": "Comunicação de Irregularidade"}
        linhas = []
        for d in dups:
            tipo = (d.get("tipo") or "").strip().upper()
            partes = [f"id {d.get('id')} (aba {abas.get(tipo, tipo or '?')})"]
            for chave, rotulo in (("controle", "Controle"),
                                  ("data_denuncia", "Data"),
                                  ("proc_sei", "PROC.SEI"),
                                  ("denunciante", "Denunciante"),
                                  ("denunciado", "Denunciado"),
                                  ("situacao", "Situação")):
                valor = (d.get(chave) or "").strip()
                if valor:
                    partes.append(f"{rotulo}: {valor}")
            linhas.append("• " + " | ".join(partes))
        return "\n".join(linhas)

    def _confirmar_duplicatas(self, dups: list[dict]) -> bool:
        """Avisa sobre registros já existentes e devolve True se o usuário
        quiser prosseguir mesmo assim.
        Duplicidade exata (mesmo Controle + dados) bloqueia; mesmo PROC.SEI
        apenas avisa, pois pode ser o mesmo processo com outra denúncia."""
        exatas = [d for d in dups if d.get("_motivo") == "controle_dados"]
        mesmo_sei = [d for d in dups if d.get("_motivo") == "proc_sei"]

        if exatas:
            QMessageBox.warning(
                self, "Registro já existente",
                "Já existe um registro IDÊNTICO (mesmo Controle, data, "
                "denunciado e denunciante):\n\n"
                + self._formatar_duplicatas(exatas)
                + "\n\nSe os dados forem diferentes, é outro registro "
                  "e pode salvar normalmente.")
            return False

        if mesmo_sei:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("Registro já existente")
            box.setText("Já existe(m) registro(s) com o mesmo Nº PROC.SEI:")
            box.setInformativeText(
                self._formatar_duplicatas(mesmo_sei)
                + "\n\nO mesmo PROC.SEI pode ser apenas o mesmo processo com "
                  "outra denúncia. Deseja inserir mesmo assim?")
            bt_inserir = box.addButton("Inserir mesmo assim", QMessageBox.AcceptRole)
            bt_cancelar = box.addButton("Cancelar", QMessageBox.RejectRole)
            box.setDefaultButton(bt_cancelar)
            box.exec_()
            return box.clickedButton() is bt_inserir

        return True

    def _abrir_dialog_nova_denuncia(self, table: QTableWidget):
        dlg = DialogNovaDenuncia(self)
        if dlg.exec_() != QDialog.Accepted:
            return

        dados = dlg.dados
        controle = normalizar_controle(dados.get("Controle", ""))
        dados["Controle"] = controle
        dados["Tipo"] = "REP" if table is self.tb_rep else "DEN"

        if not self._confirmar_duplicatas(buscar_duplicatas(dados)):
            return

        sessao_id = criar_sessao(self.ed_user.text().strip() or "MANUAL", 0)
        novo_id = salvar_denuncia(dados, sessao_id, forcar_insercao=True)
        if not novo_id:
            QMessageBox.critical(self, "Erro", "Não foi possível salvar no banco.")
            return
        dados["id"] = novo_id

        if table is self.tb_rep:
            self._representacoes.add(controle)
        elif controle in self._representacoes and table is not self.tb_rep:
            self._representacoes.discard(controle)

        self._novos_controles.add(controle)
        self._salvar_novos_controles()
        self._loading = True
        self._add_row(table, dados, novo=True)
        self._loading = False
        self._update_bd_count()
        self._atualizar_sgi()
        registrar_acao_usuario('ADICIONAR_MANUAL', f'Denúncia {controle} adicionada manualmente')
        self._log(f"[MANUAL] Denúncia {controle} adicionada manualmente.")
        QMessageBox.information(self, "Sucesso", f"Denúncia '{controle}' salva com sucesso!")

    def _excluir_denuncia(self, table: QTableWidget):
        """Método mantido para compatibilidade - delega para o novo método."""
        row = table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Excluir", "Selecione uma denúncia na tabela primeiro.")
            return

        item = table.item(row, 0)
        controle = item.text().strip() if item else ""
        if not controle:
            return

        id_registro = self._id_da_linha(table, row)
        if not id_registro:
            QMessageBox.warning(self, "Excluir",
                                "Não foi possível identificar o registro selecionado. Atualize as tabelas e tente novamente.")
            return

        denunciado = ""
        for c in range(table.columnCount()):
            hdr = table.horizontalHeaderItem(c)
            if hdr and hdr.text() == "Denunciado":
                it = table.item(row, c)
                denunciado = it.text().strip() if it else ""
                break

        if not verificar_permissao('excluir_denuncias'):
            QMessageBox.warning(self, "Acesso Negado", "Você não tem permissão para excluir denúncias.")
            return

        resp = QMessageBox.question(
            self, "Confirmar exclusão",
            f"Tem certeza que deseja excluir a denúncia '{controle}'?"
            + (f"\nDenunciado: {denunciado}" if denunciado else "")
            + "\n\nEssa ação não pode ser desfeita.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if resp != QMessageBox.Yes:
            return

        if deletar_denuncia_por_id(id_registro):
            registrar_acao_usuario('EXCLUIR_DENUNCIA', f'Denúncia excluída: {controle} (id={id_registro})')
            self._novos_controles.discard(normalizar_controle(controle))
            table.removeRow(row)
            self._update_bd_count()
            self._log(f"[EXCLUIR] Denúncia {controle} [id={id_registro}] removida do banco.")
        else:
            QMessageBox.critical(self, "Erro", f"Não foi possível excluir a denúncia '{controle}'.")

    def _carregar_config(self):
        self.settings.sync()  # Força a leitura atualizada da rede

        # Agendamento
        ag1 = self.settings.value("agenda/ag1_ativo", False, type=bool)
        h1 = self.settings.value("agenda/ag1_horario", "08:00")
        ag2 = self.settings.value("agenda/ag2_ativo", False, type=bool)
        h2 = self.settings.value("agenda/ag2_horario", "14:00")

        self.chk_ag1.setChecked(ag1)
        self.tp_ag1.setTime(QTime.fromString(h1, "HH:mm"))
        self.chk_ag2.setChecked(ag2)
        self.tp_ag2.setTime(QTime.fromString(h2, "HH:mm"))

        # Campos de extração
        self.ed_user.setText(self.settings.value("extracao/usuario", "ELIETE"))
        # Carrega a senha (valor padrão vazio se não existir)
        self.ed_pass.setText(self.settings.value("extracao/senha", ""))

        self.sp_qty.setValue(self.settings.value("extracao/quantidade", 0, type=int))
        self.sp_pause.setValue(self.settings.value("extracao/pausa", 2, type=int))

    def _salvar_novos_controles(self):
        """Persiste no config.ini os controles ainda não lidos (verdes)."""
        self.settings.setValue(
            "ui/novos_controles",
            ",".join(sorted(normalizar_controle(c) for c in self._novos_controles)))
        self.settings.setValue(
            "ui/representacoes",
            ",".join(sorted(normalizar_controle(c) for c in self._representacoes)))
        self.settings.sync()

    def _carregar_novos_controles(self):
        """Restaura listas de controles não lidos e de representações ao iniciar."""
        valor = self.settings.value("ui/novos_controles", "")
        if valor:
            self._novos_controles = set(normalizar_controle(v) for v in valor.split(",") if v)
        valor_rep = self.settings.value("ui/representacoes", "")
        if valor_rep:
            self._representacoes = set(normalizar_controle(v) for v in valor_rep.split(",") if v)

    def _is_rep_controle(self, controle: str) -> bool:
        """Controles que começam com REP ou estão na lista de representações
        vão automaticamente para a aba Representação."""
        norm = normalizar_controle(controle)
        return norm.startswith("REP") or norm in self._representacoes

    def _on_cell_changed(self, row, col):
        if self._loading:
            return

        table = self.sender()
        n_cols = table.columnCount()
        headers = [table.horizontalHeaderItem(c).text() for c in range(n_cols)]
        label_to_key = {h: k for k, h in (COLUMNS + COLUMNS_REP + COLUMNS_CI)}
        col_keys = [label_to_key.get(h, "") for h in headers]

        if col >= len(col_keys) or col_keys[col] not in ("Fiscal", "Situacao", "DataAdmissibilidade", "PROC_SEI", "Admitida", "DataArquivamento", "NumProtocolo"):
            return

        controle = (table.item(row, 0).text() if table.item(row, 0) else "").strip()
        if not controle:
            return

        id_registro = self._id_da_linha(table, row)
        if not id_registro:
            # Linha sem id: reconstrói as tabelas para garantir identificação por id.
            self.refresh_tables()
            return

        fiscal = situacao = data_adm = proc_sei = admitida = data_arq = num_protocolo = ""
        for c, key in enumerate(col_keys):
            val = (table.item(row, c).text() if table.item(row, c) else "").strip()
            if key == "Fiscal":
                fiscal = val
            elif key == "Situacao":
                situacao = val
            elif key == "DataAdmissibilidade":
                data_adm = val
            elif key == "PROC_SEI":
                proc_sei = val
            elif key == "Admitida":
                admitida = val
            elif key == "DataArquivamento":
                data_arq = val
            elif key == "NumProtocolo":
                num_protocolo = val

        registro_atual = buscar_denuncia_por_id(id_registro)
        situacao_ant = (registro_atual.get("situacao") or registro_atual.get("Situacao") or "").strip()
        data_arq_ant = (registro_atual.get("data_arquivamento") or registro_atual.get("DataArquivamento") or "").strip()
        if not proc_sei:
            proc_sei = (registro_atual.get("proc_sei") or registro_atual.get("PROC_SEI") or "").strip()
        if not admitida:
            admitida = (registro_atual.get("admitida") or registro_atual.get("Admitida") or "").strip()

        if situacao_e_arquivamento(situacao) and not data_arq:
            valor, ok = QInputDialog.getText(
                self,
                "Data de Arquivamento",
                "Informe a data de arquivamento (dd/mm/aaaa):"
            )
            valor = (valor or "").strip()
            if not ok or not valor:
                self._loading = True
                idx_sit = col_keys.index("Situacao")
                table.item(row, idx_sit).setText(situacao_ant)
                if "DataArquivamento" in col_keys:
                    idx_arq = col_keys.index("DataArquivamento")
                    table.item(row, idx_arq).setText(data_arq_ant)
                self._loading = False
                return
            if not self._parse_data(valor):
                QMessageBox.warning(self, "Data inválida", "Use o formato dd/mm/aaaa para a data de arquivamento.")
                self._loading = True
                idx_sit = col_keys.index("Situacao")
                table.item(row, idx_sit).setText(situacao_ant)
                if "DataArquivamento" in col_keys:
                    idx_arq = col_keys.index("DataArquivamento")
                    table.item(row, idx_arq).setText(data_arq_ant)
                self._loading = False
                return
            data_arq = valor
            if "DataArquivamento" in col_keys:
                self._loading = True
                idx_arq = col_keys.index("DataArquivamento")
                table.item(row, idx_arq).setText(data_arq)
                self._loading = False
        elif not situacao_e_arquivamento(situacao):
            data_arq = ""
            if "DataArquivamento" in col_keys:
                self._loading = True
                idx_arq = col_keys.index("DataArquivamento")
                table.item(row, idx_arq).setText("")
                self._loading = False

        if data_adm and not self._parse_data(data_adm):
            QMessageBox.warning(self, "Data inválida", "Use o formato dd/mm/aaaa para Data Admissibilidade.")
            self.refresh_tables()
            return

        if data_arq and not self._parse_data(data_arq):
            QMessageBox.warning(self, "Data inválida", "Use o formato dd/mm/aaaa para Data Arquivamento.")
            self.refresh_tables()
            return

        CAMPOS_LOG = [
            ("fiscal", "fiscal", "Fiscal"),
            ("situacao", "situacao", "Situação"),
            ("data_admissibilidade", "data_admissibilidade", "Data Admiss."),
            ("proc_sei", "proc_sei", "PROC.SEI"),
            ("admitida", "admitida", "Admitida"),
            ("data_arquivamento", "data_arquivamento", "Data Arquiv."),
            ("num_protocolo", "num_protocolo", "Protocolo"),
        ]
        novos_valores = {
            "fiscal": fiscal, "situacao": situacao, "data_admissibilidade": data_adm,
            "proc_sei": proc_sei, "admitida": admitida, "data_arquivamento": data_arq,
            "num_protocolo": num_protocolo,
        }
        alteracoes = []
        for campo, _, rotulo in CAMPOS_LOG:
            antes = (registro_atual.get(campo) or "").strip()
            depois = (novos_valores[campo] or "").strip()
            if antes != depois:
                alteracoes.append(f"{rotulo}: '{antes}' -> '{depois}'")
        if not alteracoes:
            return

        if atualizar_denuncia_meta(id_registro, fiscal, situacao, data_adm, proc_sei, admitida, data_arq, num_protocolo):
            denunciado = (registro_atual.get("denunciado") or "").strip()
            registrar_acao_usuario(
                'EDITAR_DENUNCIA',
                f'{controle} (id={id_registro}) denunciado={denunciado!r} | ' + ' | '.join(alteracoes)
            )
            self._log(
                f"{controle} [id={id_registro}]: " + ' | '.join(alteracoes)
            )
            self._atualizar_sgi()

    def _on_tab_changed(self, index):
        """Atualiza SGI automaticamente ao entrar na aba."""
        if self.tabs.widget(index) is self.tab_sgi:
            self._atualizar_sgi()
        elif self.tabs.widget(index) is self.tab_rel:
            try:
                for cb in (self.cb_rel_adm_ano, self.cb_rel_arq_ano):
                    ano_atual = self._rel_ano_selecionado(cb)
                    regs = self._rel_get_registros()
                    anos = self._anos_disponiveis(regs)
                    cb.blockSignals(True)
                    cb.clear()
                    cb.addItem("Todos os anos", None)
                    for a in anos:
                        cb.addItem(str(a), a)
                    idx = cb.findData(ano_atual or datetime.today().year)
                    if idx >= 0:
                        cb.setCurrentIndex(idx)
                    cb.blockSignals(False)
            except Exception:
                pass

    def _checar_agenda(self):
        agora = QTime.currentTime()
        chave = agora.toString("HH:mm")  # ex: "08:00"

        agendamentos = []
        if self.chk_ag1.isChecked():
            agendamentos.append(self.tp_ag1.time().toString("HH:mm"))
        if self.chk_ag2.isChecked():
            agendamentos.append(self.tp_ag2.time().toString("HH:mm"))

        # Limpa disparos de minutos anteriores
        self._agenda_disparou = {h for h in self._agenda_disparou if h == chave}

        for horario in agendamentos:
            if horario == chave and horario not in self._agenda_disparou:
                self._agenda_disparou.add(horario)
                self._log(f"[AGENDA] Disparando extração automática às {horario}")
                self._atualizar_prox_execucao()
                if not self.worker or not self.worker.isRunning():
                    self.start_extracao(automatica=True)
                else:
                    self._log("[AGENDA] Extração já em andamento, pulando.")
                return

        self._atualizar_prox_execucao()

    def _atualizar_prox_execucao(self):
        agora = QTime.currentTime()
        candidatos = []
        if self.chk_ag1.isChecked():
            candidatos.append(self.tp_ag1.time())
        if self.chk_ag2.isChecked():
            candidatos.append(self.tp_ag2.time())

        if not candidatos:
            self.lb_prox.setText("Próxima execução: —")
            return

        # Acha o próximo horário a partir de agora (considera o dia seguinte se já passou)
        futuros = [t for t in candidatos if t > agora]
        prox = min(futuros) if futuros else min(candidatos)
        sufixo = "" if futuros else " (amanhã)"
        self.lb_prox.setText(f"Próxima execução: {prox.toString('HH:mm')}{sufixo}")

    def start_extracao(self, automatica: bool = False):
        if not MODULO_DISPONIVEL:
            QMessageBox.critical(self, "Erro", f"Falha ao importar backend.py:\n{IMPORT_ERRO}"); return
        if not automatica and not verificar_permissao('extracao_automatica'):
            QMessageBox.warning(self, "Acesso Negado", "Você não tem permissão para executar extrações.")
            return

        # Trava compartilhada: o agendamento é comum a todas as estações, então
        # apenas uma extração pode rodar por vez (evita registros duplicados).
        usuario_extracao = self.ed_user.text().strip() or "MANUAL"
        travado, msg_trava = tentar_travar_extracao(usuario_extracao, _nome_maquina())
        if not travado:
            self._log(f"[TRAVA] {msg_trava} Extração cancelada.")
            registrar_acao_usuario('EXTRACAO_BLOQUEADA', msg_trava)
            if not automatica:
                QMessageBox.warning(self, "Extração já em andamento", msg_trava)
            return

        registrar_acao_usuario(
            'EXTRACAO_INICIO',
            f'Extração iniciada - Qtd: {self.sp_qty.value()}, Pausa: {self.sp_pause.value()}s'
        )
        self.worker = WorkerExtracao(
            self.ed_user.text().strip(), self.ed_pass.text().strip(),
            self.sp_qty.value(), self.sp_pause.value())
        self.worker.log.connect(self._log)
        self.worker.metricas.connect(
            lambda e, x, r: self.lb_metrics.setText(f"Encontrados: {e} | Extraidos: {x} | Erros: {r}"))
        self.worker.registro.connect(self._on_registro)
        self.worker.terminou.connect(self._on_terminou)
        self.bt_start.setEnabled(False); self.bt_stop.setEnabled(True)
        self.lb_status.setText("Rodando...")
        try:
            self.worker.start()
        except Exception as e:
            liberar_trava_extracao()
            self.bt_start.setEnabled(True); self.bt_stop.setEnabled(False)
            self.lb_status.setText("Parado")
            QMessageBox.critical(self, "Erro", f"Falha ao iniciar a extração:\n{e}")

    def stop_extracao(self):
        if self.worker:
            self.worker.parar(); self._log("Parando extracao...")

    def _on_registro(self, dados: dict):
        controle = dados.get("Controle", "")
        if controle:
            self._novos_controles.add(normalizar_controle(controle))
            self._salvar_novos_controles()
        self.refresh_tables()
        self._update_bd_count()

    def _on_terminou(self):
        liberar_trava_extracao()
        registrar_acao_usuario('EXTRACAO_FIM', 'Extração finalizada')
        self.bt_start.setEnabled(True); self.bt_stop.setEnabled(False)
        self.lb_status.setText("Parado")
        self._update_bd_count()
        self._atualizar_sgi()

    def closeEvent(self, event):
        # Libera a trava de extração para não bloquear as outras estações
        try:
            if self.worker and self.worker.isRunning():
                self.worker.parar()
            liberar_trava_extracao()
        except Exception:
            pass
        super().closeEvent(event)

    def show_hist(self):
        sessoes = listar_sessoes(20)
        msg = "\n".join(
            f"{s['id']} | {s.get('usuario','')} | enc:{s.get('total_encontrado',0)} ext:{s.get('total_extraido',0)} err:{s.get('total_erros',0)}"
            for s in sessoes) or "Sem sessoes registradas."
        QMessageBox.information(self, "Historico de Sessoes", msg)

    def export_xlsx(self, table: QTableWidget = None):
        """Exporta a tabela atual (filtros da interface aplicados) para Excel .xlsx formatado."""
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter

        if table is None:
            table = self.tb_den

        if table is self.tb_ci:
            cols = COLUMNS_CI
        elif table is self.tb_rep:
            cols = COLUMNS_REP
        else:
            cols = COLUMNS
        ocultas = {c for c in range(table.columnCount()) if table.isColumnHidden(c)}
        cols = [c for i, c in enumerate(cols) if i not in ocultas]
        headers = [h for _, h in cols]

        if table.rowCount() == 0:
            QMessageBox.information(self, "Exportar", "Sem dados na tabela atual para exportar.")
            return

        path, _ = QFileDialog.getSaveFileName(
            self, "Salvar Excel",
            f"denuncias_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
            "Excel (*.xlsx)")
        if not path:
            return

        wb = Workbook()
        ws = wb.active
        ws.title = "Denuncias"

        header_font = Font(bold=True, color="FFFFFF", size=11)
        header_fill = PatternFill("solid", fgColor="1F4E79")
        header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell_align = Alignment(vertical="center", wrap_text=False)
        thin = Side(style="thin", color="BFBFBF")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)

        for c, h in enumerate(headers, 1):
            cell = ws.cell(row=1, column=c, value=h)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = border

        for r in range(table.rowCount()):
            for c in range(len(headers)):
                item = table.item(r, c)
                val = item.text() if item else ""
                cell = ws.cell(row=r + 2, column=c + 1, value=val)
                cell.border = border
                cell.alignment = cell_align

        for c in range(1, len(headers) + 1):
            max_len = len(headers[c - 1])
            for r in range(table.rowCount()):
                val = ws.cell(row=r + 2, column=c).value or ""
                max_len = max(max_len, len(str(val)))
            ws.column_dimensions[get_column_letter(c)].width = min(max_len + 2, 60)

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

        try:
            wb.save(path)
        except Exception as e:
            QMessageBox.critical(self, "Erro", f"Não foi possível salvar o arquivo:\n{e}")
            return
        QMessageBox.information(
            self, "Exportar",
            f"{table.rowCount()} registros exportados!\n{path}")

class DialogNovaDenuncia(QDialog):
    def __init__(self, parent=None, dados_iniciais: dict = None,
                 titulo: str = "Adicionar Denúncia Manualmente"):
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(500)
        self.dados = {}
        self._dados_iniciais = dados_iniciais or {}

        inner = QWidget()
        form = QFormLayout(inner)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)

        self.campos = {}
        definicoes = [
            ("Controle",            "Controle *"),
            ("Data",                "Data (dd/mm/aaaa) *"),
            ("NumProtocolo",        "Nº Protocolo"),
            ("Denunciante",         "Denunciante"),
            ("CPF_CNPJ",            "CPF/CNPJ Denunciante"),
            ("Email",               "Email"),
            ("Telefone",            "Telefone"),
            ("Endereco",            "Endereço"),
            ("Denunciado",          "Denunciado"),
            ("Registro",            "Registro"),
            ("CPF_CNPJ_Den",        "CPF/CNPJ Denunciado"),
            ("DataAdmissibilidade", "Data Admissibilidade (dd/mm/aaaa)"),
            ("Admitida",            "Admitida"),
            ("PROC_SEI",            "PROC.SEI"),
            ("Fiscal",              "Fiscal"),
            ("Situacao",            "Situação"),
            ("DataArquivamento",    "Data Arquivamento (dd/mm/aaaa)"),
        ]

        for chave, label in definicoes:
            if chave == "Fiscal":
                widget = QComboBox()
                widget.addItems([""] + listar_fiscais())
            elif chave == "Situacao":
                widget = QComboBox()
                widget.addItems([""] + listar_situacoes())
            elif chave == "Admitida":
                widget = QComboBox()
                widget.addItems([""] + listar_opcoes_admitida())
            else:
                widget = QLineEdit()
            self.campos[chave] = widget
            form.addRow(label + ":", widget)

        # Pré-preenche com dados existentes (modo edição)
        for chave, valor in self._dados_iniciais.items():
            campo = self.campos.get(chave)
            if campo is None or chave == "Tipo":
                continue
            valor = valor or ""
            if isinstance(campo, QComboBox):
                idx = campo.findText(str(valor))
                if idx < 0 and valor:
                    campo.addItem(str(valor))
                    idx = campo.count() - 1
                if idx >= 0:
                    campo.setCurrentIndex(idx)
            else:
                campo.setText(str(valor))

        botoes = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        botoes.button(QDialogButtonBox.Ok).setText("Salvar")
        botoes.button(QDialogButtonBox.Cancel).setText("Cancelar")
        botoes.accepted.connect(self._validar_e_aceitar)
        botoes.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(scroll)
        layout.addWidget(botoes)

    def _validar_e_aceitar(self):
        controle = normalizar_controle(self.campos["Controle"].text())
        data     = self.campos["Data"].text().strip()

        if not controle:
            QMessageBox.warning(self, "Campo obrigatório", "O campo Controle é obrigatório.")
            return
        if not data:
            QMessageBox.warning(self, "Campo obrigatório", "O campo Data é obrigatório.")
            return
        try:
            prazo = (datetime.strptime(data, "%d/%m/%Y")
                     + timedelta(days=dias_prazo_apuracao(data))).strftime("%d/%m/%Y")
        except ValueError:
            QMessageBox.warning(self, "Data inválida", "Use o formato dd/mm/aaaa.")
            return

        data_adm = self.campos["DataAdmissibilidade"].text().strip()
        data_arq = self.campos["DataArquivamento"].text().strip()
        situacao = self.campos["Situacao"].currentText()

        for valor, campo in ((data_adm, "Data Admissibilidade"), (data_arq, "Data Arquivamento")):
            if valor:
                try:
                    datetime.strptime(valor, "%d/%m/%Y")
                except ValueError:
                    QMessageBox.warning(self, "Data inválida", f"Use o formato dd/mm/aaaa para {campo}.")
                    return

        if situacao_e_arquivamento(situacao) and not data_arq:
            QMessageBox.warning(self, "Campo obrigatório", "Informe a Data Arquivamento para situações arquivadas.")
            return

        self.dados = {
            "Controle":            controle,
            "Data":                data,
            "NumProtocolo":        self.campos["NumProtocolo"].text().strip(),
            "Denunciante":         self.campos["Denunciante"].text().strip() or "NÃO INFORMADO",
            "CPF_CNPJ":            self.campos["CPF_CNPJ"].text().strip(),
            "Email":               self.campos["Email"].text().strip(),
            "Telefone":            self.campos["Telefone"].text().strip(),
            "Endereco":            self.campos["Endereco"].text().strip(),
            "Denunciado":          self.campos["Denunciado"].text().strip(),
            "Registro":            self.campos["Registro"].text().strip(),
            "CPF_CNPJ_Den":        self.campos["CPF_CNPJ_Den"].text().strip(),
            "DataAdmissibilidade": data_adm,
            "PROC_SEI":            self.campos["PROC_SEI"].text().strip(),
            "Admitida":            self.campos["Admitida"].currentText(),
            "Fiscal":              self.campos["Fiscal"].currentText(),
            "Situacao":            situacao,
            "DataArquivamento":    data_arq,
            "Prazo90Dias":         prazo,
        }
        self.accept()


class TelaCarregamento(QDialog):
    """Tela de carregamento exibida após o login enquanto o sistema inicia."""

    def __init__(self, mensagem="Carregando sistema...", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Carregando")
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setFixedSize(460, 210)
        self.setStyleSheet("""
            QDialog { background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                stop:0 #1a5276, stop:1 #2e86c1); border-radius: 12px; }
            QLabel { color: white; font-size: 15px; font-weight: bold; }
            QLabel#subtitulo { color: #d6eaf8; font-size: 12px; font-weight: normal; }
            QProgressBar {
                border: 2px solid #154360; border-radius: 8px;
                background: #154360; height: 14px;
            }
            QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 #2ecc71, stop:1 #27ae60); border-radius: 6px; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(35, 28, 35, 28)
        layout.setSpacing(12)

        self.lb_icone = QLabel("◐")
        self.lb_icone.setAlignment(Qt.AlignCenter)
        self.lb_icone.setStyleSheet("font-size: 44px; color: #aed6f1; background: transparent; border: none;")
        layout.addWidget(self.lb_icone)

        self.lb_msg = QLabel(mensagem)
        self.lb_msg.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lb_msg)

        self.lb_sub = QLabel("")
        self.lb_sub.setObjectName("subtitulo")
        self.lb_sub.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lb_sub)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self._inicio = time.time()
        self._min_duracao = 5.0  # segundos mínimos de duração

        self._spinner = ["◐", "◓", "◑", "◒"]
        self._etapas = [
            "Conectando ao banco de dados",
            "Carregando configurações",
            "Carregando lista de fiscais",
            "Carregando lista de situações",
            "Buscando denúncias registradas",
            "Buscando comunicações de irregularidade",
            "Buscando representações",
            "Montando indicador SGI 19",
            "Inicializando módulo de relatórios",
            "Preparando interface",
        ]
        self._idx_etapa = 0
        self._tick = 0
        self._progresso = 0.0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._animar)
        self._timer.start(90)

    def _animar(self):
        self._tick += 1

        # ícone girando
        self.lb_icone.setText(self._spinner[self._tick % 4])

        # barra de progresso indo de 0 a 100 (uma volta por ciclo)
        self._progresso += 1.6
        if self._progresso > 100:
            self._progresso = 0
        self.progress.setValue(int(self._progresso))

        # avanço das etapas (uma a cada ~0,6s)
        if self._tick % 7 == 0 and self._idx_etapa < len(self._etapas) - 1:
            self._idx_etapa += 1
        pontos = "." * ((self._tick // 3) % 4)
        self.lb_sub.setText(self._etapas[self._idx_etapa] + pontos)

    def mostrar_etapa(self, texto: str):
        self.lb_sub.setText(texto)
        QApplication.processEvents()

    def fechar(self):
        """Fecha a tela após garantir a duração mínima (mantém a animação viva)."""
        while time.time() - self._inicio < self._min_duracao:
            QApplication.processEvents()
            time.sleep(0.05)
        self.close()


if __name__ == "__main__":
    app = QApplication(sys.argv)

    login = LoginScreen()
    if login.exec_() != QDialog.Accepted:
        sys.exit(0)  # Usuário fechou ou cancelou

    carregando = TelaCarregamento("Carregando sistema...")
    carregando.show()
    app.processEvents()

    win = MainWindow()
    win.aplicar_permissoes()
    carregando.fechar()
    win.show()
    sys.exit(app.exec_())