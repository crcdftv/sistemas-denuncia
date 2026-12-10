"""
Módulo de Autenticação e Controle de Acesso.
Fornece tela de login, gerenciamento de sessão e permissões.
"""

import sys
from datetime import datetime
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QDialog, QLabel, QLineEdit, QPushButton, QVBoxLayout, QHBoxLayout, QMessageBox, QWidget, QFrame, QComboBox

from database import autenticar_usuario, registrar_log, listar_usuarios, criar_usuario, bloquear_usuario, desbloquear_usuario, redefinir_senha, alterar_tipo_usuario, usuario_existe


PERMISSOES = {
    'admin': {
        'visualizar_denuncias': True,
        'editar_denuncias': True,
        'excluir_denuncias': True,
        'mover_representacao': True,
        'adicionar_manual': True,
        'exportar_csv': True,
        'gerar_relatorios': True,
        'extracao_automatica': True,
        'acesso_configuracoes': True,
        'acesso_administracao': True,
        'gerenciar_usuarios': True,
        'ver_logs': True,
    },
    'comum': {
        'visualizar_denuncias': True,
        'editar_denuncias': False,
        'excluir_denuncias': False,
        'mover_representacao': True,
        'adicionar_manual': True,
        'exportar_csv': True,
        'gerar_relatorios': True,
        'extracao_automatica': False,
        'acesso_configuracoes': False,
        'acesso_administracao': False,
        'gerenciar_usuarios': False,
        'ver_logs': False,
    },
}


class SessaoUsuario:
    """Gerencia a sessão do usuário logado."""

    _instancia = None

    def __init__(self):
        self.usuario_logado = None
        self.tipo_usuario = None
        self.nome_completo = None
        self.logado = False

    @classmethod
    def get_instance(cls):
        if cls._instancia is None:
            cls._instancia = cls()
        return cls._instancia

    def fazer_login(self, dados_usuario: dict):
        """Registra o login do usuário."""
        self.usuario_logado = dados_usuario.get('nome', '')
        self.tipo_usuario = dados_usuario.get('tipo', 'comum')
        self.nome_completo = dados_usuario.get('nome', '')
        self.logado = True
        registrar_log(self.usuario_logado, 'LOGIN', 'Login realizado com sucesso')

    def fazer_logout(self):
        """Registra o logout do usuário."""
        if self.usuario_logado:
            registrar_log(self.usuario_logado, 'LOGOUT', 'Logout realizado')
        self.usuario_logado = None
        self.tipo_usuario = None
        self.nome_completo = None
        self.logado = False

    def tem_permissao(self, permissao: str) -> bool:
        """Verifica se o usuário tem uma permissão específica."""
        if not self.logado or not self.tipo_usuario:
            return False
        permissoes_tipo = PERMISSOES.get(self.tipo_usuario, PERMISSOES['comum'])
        return permissoes_tipo.get(permissao, False)

    def is_admin(self) -> bool:
        """Verifica se o usuário é administrador."""
        return self.tipo_usuario == 'admin'

    def registrar_acao(self, acao: str, detalhes: str = ''):
        """Registra uma ação do usuário no log."""
        if self.usuario_logado:
            registrar_log(self.usuario_logado, acao, detalhes)


class LoginScreen(QDialog):
    """Tela de login do sistema."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Sistema de Denúncias - Login')
        self.setFixedSize(420, 380)
        self.setWindowFlags(Qt.Dialog | Qt.MSWindowsFixedSizeDialogHint)
        self._tentativas = 0
        self._max_tentativas = 3
        self._blocado = False
        self._build_ui()
        self._carregar_usuarios()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(30, 20, 30, 20)

        frame_titulo = QFrame()
        frame_titulo.setFixedHeight(90)
        frame_titulo.setStyleSheet("""
            QFrame {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #1a5276, stop:1 #2e86c1);
                border-radius: 10px;
            }
        """)
        lay_titulo = QVBoxLayout(frame_titulo)
        lay_titulo.setContentsMargins(10, 10, 10, 10)
        lay_titulo.setSpacing(2)

        lbl_icone = QLabel('🔒')
        lbl_icone.setAlignment(Qt.AlignCenter)
        lbl_icone.setStyleSheet('font-size: 24px; background: transparent; border: none;')
        lay_titulo.addWidget(lbl_icone)

        lbl_titulo = QLabel('SISTEMA DE DENÚNCIAS')
        lbl_titulo.setAlignment(Qt.AlignCenter)
        lbl_titulo.setStyleSheet('color: white; font-size: 14px; font-weight: bold; background: transparent; border: none;')

        lbl_sub = QLabel('CRCDF - Controle de Acesso')
        lbl_sub.setAlignment(Qt.AlignCenter)
        lbl_sub.setStyleSheet('color: #aed6f1; font-size: 10px; background: transparent; border: none;')
        lay_titulo.addWidget(lbl_titulo)
        lay_titulo.addWidget(lbl_sub)

        layout.addWidget(frame_titulo)

        form_frame = QFrame()
        form_frame.setStyleSheet('QFrame { background: #f8f9fa; border: 1px solid #dee2e6; border-radius: 8px; }')
        form_layout = QVBoxLayout(form_frame)
        form_layout.setContentsMargins(15, 15, 15, 15)
        form_layout.setSpacing(6)

        lbl_user = QLabel('Usuário:')
        lbl_user.setStyleSheet('font-weight: bold; color: #495057; font-size: 12px; border: none; background: transparent;')

        self.cb_usuario = QComboBox()
        self.cb_usuario.setMinimumHeight(36)
        self.cb_usuario.setStyleSheet("""
            QComboBox {
                border: 2px solid #adb5bd;
                border-radius: 5px;
                padding: 6px 12px;
                font-size: 13px;
                background: white;
            }
            QComboBox:focus {
                border: 2px solid #2e86c1;
            }
            QComboBox::drop-down {
                border: none;
                width: 30px;
            }
            QComboBox::down-arrow {
                image: none;
                border-left: 5px solid transparent;
                border-right: 5px solid transparent;
                border-top: 6px solid #6c757d;
                margin-right: 10px;
            }
        """)
        self.cb_usuario.currentIndexChanged.connect(self._on_usuario_changed)
        form_layout.addWidget(lbl_user)
        form_layout.addWidget(self.cb_usuario)
        form_layout.addSpacing(4)

        lbl_senha = QLabel('Senha:')
        lbl_senha.setStyleSheet('font-weight: bold; color: #495057; font-size: 12px; border: none; background: transparent;')

        self.ed_senha = QLineEdit()
        self.ed_senha.setEchoMode(QLineEdit.Password)
        self.ed_senha.setPlaceholderText('Digite sua senha')
        self.ed_senha.setMinimumHeight(36)
        self.ed_senha.setStyleSheet("""
            QLineEdit {
                border: 2px solid #adb5bd;
                border-radius: 5px;
                padding: 6px 12px;
                font-size: 13px;
                background: white;
            }
            QLineEdit:focus {
                border: 2px solid #2e86c1;
            }
        """)
        self.ed_senha.returnPressed.connect(self._fazer_login)
        form_layout.addWidget(lbl_senha)
        form_layout.addWidget(self.ed_senha)

        layout.addWidget(form_frame)

        self.bt_entrar = QPushButton('ENTRAR')
        self.bt_entrar.setMinimumHeight(40)
        self.bt_entrar.setCursor(Qt.PointingHandCursor)
        self.bt_entrar.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #27ae60, stop:1 #2ecc71);
                color: white;
                font-weight: bold;
                font-size: 14px;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #229954, stop:1 #27ae60);
            }
            QPushButton:pressed {
                background: #1e8449;
            }
        """)
        self.bt_entrar.clicked.connect(self._fazer_login)
        layout.addWidget(self.bt_entrar)

        self.lbl_erro = QLabel('')
        self.lbl_erro.setAlignment(Qt.AlignCenter)
        self.lbl_erro.setStyleSheet('color: #E74C3C; font-size: 11px; padding: 4px;')
        layout.addWidget(self.lbl_erro)

        lbl_rodape = QLabel('© CRCDF - Sistema de Denúncias')
        lbl_rodape.setAlignment(Qt.AlignCenter)
        lbl_rodape.setStyleSheet('color: #adb5bd; font-size: 9px; border: none;')
        layout.addWidget(lbl_rodape)

    def _carregar_usuarios(self):
        """Carrega os nomes dos usuários ativos do banco para a ComboBox."""
        from database import listar_usuarios
        usuarios = listar_usuarios()
        self.cb_usuario.blockSignals(True)
        self.cb_usuario.clear()
        self.cb_usuario.addItem('Selecione o usuário...', None)
        for u in usuarios:
            if u['ativo']:
                self.cb_usuario.addItem(u['nome'], u['nome'])
        self.cb_usuario.blockSignals(False)

    def _on_usuario_changed(self, index):
        """Foco no campo senha ao selecionar usuário."""
        if index > 0:
            self.ed_senha.setFocus()

    def _fazer_login(self):
        """Tenta fazer login."""
        if self._blocado:
            self.lbl_erro.setText('Conta temporariamente bloqueada. Aguarde.')
            return

        idx = self.cb_usuario.currentIndex()
        if idx <= 0:
            self.lbl_erro.setText('Selecione um usuário.')
            return

        usuario = self.cb_usuario.currentData()
        senha = self.ed_senha.text().strip()

        if not senha:
            self.lbl_erro.setText('Digite sua senha.')
            return

        dados = autenticar_usuario(usuario, senha)
        if dados:
            self.lbl_erro.setStyleSheet('color: #27ae60; font-size: 11px; padding: 4px;')
            self.lbl_erro.setText('Login realizado com sucesso!')
            sessao = SessaoUsuario.get_instance()
            sessao.fazer_login(dados)
            self.accept()
            return

        self._tentativas += 1
        restantes = self._max_tentativas - self._tentativas
        if self._tentativas >= self._max_tentativas:
            self._blocado = True
            self.lbl_erro.setText('Número máximo de tentativas excedido.\nContate o administrador.')
            self.bt_entrar.setEnabled(False)
            registrar_log(usuario, 'LOGIN_FALHA', f'Tentativas excedidas ({self._max_tentativas})')
        else:
            self.lbl_erro.setText(f'Senha inválida. Restam {restantes} tentativa(s).')
            self.lbl_erro.setStyleSheet('color: #E74C3C; font-size: 11px; padding: 4px;')
            registrar_log(usuario, 'LOGIN_FALHA', f'Tentativa {self._tentativas}/{self._max_tentativas}')
        self.ed_senha.clear()
        self.ed_senha.setFocus()


def verificar_permissao(permissao: str) -> bool:
    """Verifica se o usuário logado tem uma permissão específica."""
    sessao = SessaoUsuario.get_instance()
    return sessao.tem_permissao(permissao)


def usuario_atual() -> str:
    """Retorna o nome do usuário logado."""
    sessao = SessaoUsuario.get_instance()
    return sessao.usuario_logado or ''


def tipo_usuario_atual() -> str:
    """Retorna o tipo do usuário logado."""
    sessao = SessaoUsuario.get_instance()
    return sessao.tipo_usuario or ''


def registrar_acao_usuario(acao: str, detalhes: str = ''):
    """Registra uma ação do usuário atual no log."""
    sessao = SessaoUsuario.get_instance()
    sessao.registrar_acao(acao, detalhes)


if __name__ == '__main__':
    app = QApplication(sys.argv)
    login = LoginScreen()
    if login.exec_() == QDialog.Accepted:
        sessao = SessaoUsuario.get_instance()
        print(f'Login OK: {sessao.usuario_logado} ({sessao.tipo_usuario})')
    else:
        print('Login cancelado')
