"""
Tela de Administração para gerenciar usuários e visualizar logs.
Acessível apenas por administradores.
"""

import csv
from datetime import datetime
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont, QColor
from PyQt5.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog,
    QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QScrollArea, QSpinBox,
    QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
    QInputDialog, QFrame, QCheckBox
)

from database import (
    listar_usuarios, criar_usuario, bloquear_usuario, desbloquear_usuario,
    redefinir_senha, alterar_tipo_usuario, usuario_existe, listar_logs,
    contar_logs, excluir_usuario, autenticar_usuario
)
from auth import SessaoUsuario, registrar_acao_usuario


class AdminDialog(QDialog):
    """Painel de administração: gerenciar usuários e ver logs."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Painel de Administração')
        self.setMinimumSize(900, 600)
        self._build_ui()
        self._carregar_dados()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)

        cabecalho = QHBoxLayout()
        lbl_titulo = QLabel('PAINEL DE ADMINISTRAÇÃO')
        lbl_titulo.setStyleSheet("""
            font-size: 16px;
            font-weight: bold;
            color: #1F4E79;
            padding: 10px;
            background: #d8e4bc;
            border-radius: 5px;
        """)
        lbl_titulo.setAlignment(Qt.AlignCenter)
        cabecalho.addWidget(lbl_titulo)
        layout.addLayout(cabecalho)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        self.tab_usuarios = QWidget()
        self.tabs.addTab(self.tab_usuarios, 'Gerenciar Usuários')
        self._build_tab_usuarios()

        self.tab_logs = QWidget()
        self.tabs.addTab(self.tab_logs, 'Logs de Atividade')
        self._build_tab_logs()

    def _build_tab_usuarios(self):
        lay = QVBoxLayout(self.tab_usuarios)
        acoes_row = QHBoxLayout()

        bt_novo = QPushButton('+ Novo Usuário')
        bt_novo.setStyleSheet('background: #27ae60; color: white; font-weight: bold; padding: 8px 16px; border-radius: 4px;')
        bt_novo.clicked.connect(self._criar_usuario)

        bt_editar_tipo = QPushButton('Alterar Tipo')
        bt_editar_tipo.setStyleSheet('background: #2980b9; color: white; font-weight: bold; padding: 8px 16px; border-radius: 4px;')
        bt_editar_tipo.clicked.connect(self._alterar_tipo)

        bt_senha = QPushButton('Redefinir Senha')
        bt_senha.setStyleSheet('background: #f39c12; color: white; font-weight: bold; padding: 8px 16px; border-radius: 4px;')
        bt_senha.clicked.connect(self._redefinir_senha)

        bt_bloquear = QPushButton('Bloquear/Desbloquear')
        bt_bloquear.setStyleSheet('background: #e74c3c; color: white; font-weight: bold; padding: 8px 16px; border-radius: 4px;')
        bt_bloquear.clicked.connect(self._toggle_bloquear)

        bt_excluir = QPushButton('Excluir Usuário')
        bt_excluir.setStyleSheet('background: #c0392b; color: white; font-weight: bold; padding: 8px 16px; border-radius: 4px;')
        bt_excluir.clicked.connect(self._excluir_usuario)

        bt_refresh = QPushButton('Atualizar')
        bt_refresh.setStyleSheet('padding: 8px 16px; border-radius: 4px;')
        bt_refresh.clicked.connect(self._carregar_usuarios)

        acoes_row.addWidget(bt_novo)
        acoes_row.addWidget(bt_editar_tipo)
        acoes_row.addWidget(bt_senha)
        acoes_row.addWidget(bt_bloquear)
        acoes_row.addWidget(bt_excluir)
        acoes_row.addStretch()
        acoes_row.addWidget(bt_refresh)
        lay.addLayout(acoes_row)

        self.tb_usuarios = QTableWidget(0, 5)
        self.tb_usuarios.setHorizontalHeaderLabels(['Nome', 'Tipo', 'Status', 'Criado em', 'Criado por'])
        hdr = self.tb_usuarios.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.tb_usuarios.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tb_usuarios.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tb_usuarios.verticalHeader().setVisible(False)
        lay.addWidget(self.tb_usuarios)

        self.lbl_info_usuarios = QLabel('')
        self.lbl_info_usuarios.setStyleSheet('color: #7f8c8d; font-size: 11px; padding: 5px;')
        lay.addWidget(self.lbl_info_usuarios)

    def _build_tab_logs(self):
        lay = QVBoxLayout(self.tab_logs)
        filtro_row = QHBoxLayout()
        filtro_row.addWidget(QLabel('Filtrar por Usuário:'))

        self.cb_filtro_usuario = QComboBox()
        self.cb_filtro_usuario.setMinimumWidth(150)
        self.cb_filtro_usuario.addItem('Todos', None)
        self.cb_filtro_usuario.currentIndexChanged.connect(self._carregar_logs)
        filtro_row.addWidget(self.cb_filtro_usuario)
        filtro_row.addSpacing(20)

        bt_refresh_logs = QPushButton('Atualizar')
        bt_refresh_logs.clicked.connect(self._carregar_logs)
        filtro_row.addWidget(bt_refresh_logs)

        bt_export = QPushButton('Exportar Logs')
        bt_export.setStyleSheet('background: #27ae60; color: white; font-weight: bold; padding: 6px 12px; border-radius: 4px;')
        bt_export.clicked.connect(self._exportar_logs)
        filtro_row.addWidget(bt_export)
        filtro_row.addStretch()

        lay.addLayout(filtro_row)

        self.tb_logs = QTableWidget(0, 4)
        self.tb_logs.setHorizontalHeaderLabels(['Data/Hora', 'Usuário', 'Ação', 'Detalhes'])
        hdr = self.tb_logs.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        self.tb_logs.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tb_logs.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tb_logs.verticalHeader().setVisible(False)
        lay.addWidget(self.tb_logs)

        self.lbl_info_logs = QLabel('')
        self.lbl_info_logs.setStyleSheet('color: #7f8c8d; font-size: 11px; padding: 5px;')
        lay.addWidget(self.lbl_info_logs)

    def _carregar_dados(self):
        self._carregar_usuarios()
        self._carregar_combo_usuarios()
        self._carregar_logs()

    def _carregar_usuarios(self):
        usuarios = listar_usuarios()
        self.tb_usuarios.setRowCount(0)
        for u in usuarios:
            r = self.tb_usuarios.rowCount()
            self.tb_usuarios.insertRow(r)
            status = 'Ativo' if u['ativo'] else 'Bloqueado'
            status_cor = QColor('#27ae60') if u['ativo'] else QColor('#e74c3c')
            items = [
                u['nome'],
                'Administrador' if u['tipo'] == 'admin' else 'Comum',
                status,
                u.get('criado_em', ''),
                u.get('criado_por', ''),
            ]
            for c, texto in enumerate(items):
                item = QTableWidgetItem(str(texto))
                if c == 2:
                    item.setForeground(status_cor)
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.tb_usuarios.setItem(r, c, item)
        self.lbl_info_usuarios.setText(f'Total: {len(usuarios)} usuário(s)')

    def _carregar_combo_usuarios(self):
        self.cb_filtro_usuario.blockSignals(True)
        self.cb_filtro_usuario.clear()
        self.cb_filtro_usuario.addItem('Todos', None)
        usuarios = listar_usuarios()
        for u in usuarios:
            self.cb_filtro_usuario.addItem(u['nome'], u['nome'])
        self.cb_filtro_usuario.blockSignals(False)

    def _carregar_logs(self):
        usuario_filtro = self.cb_filtro_usuario.currentData()
        logs = listar_logs(limit=1000, usuario=usuario_filtro)
        self.tb_logs.setRowCount(0)

        cores_acao = {
            'LOGIN': QColor('#27ae60'),
            'LOGOUT': QColor('#7f8c8d'),
            'LOGIN_FALHA': QColor('#e74c3c'),
            'CRIAR_USUARIO': QColor('#2980b9'),
            'BLOQUEAR_USUARIO': QColor('#e74c3c'),
            'DESBLOQUEAR_USUARIO': QColor('#27ae60'),
            'REDEFINIR_SENHA': QColor('#f39c12'),
            'ALTERAR_TIPO': QColor('#8e44ad'),
            'EXCLUIR_DENUNCIA': QColor('#e74c3c'),
            'EDITAR_DENUNCIA': QColor('#2980b9'),
            'EXTRACAO_INICIO': QColor('#27ae60'),
            'EXTRACAO_FIM': QColor('#27ae60'),
        }

        for log in logs:
            r = self.tb_logs.rowCount()
            self.tb_logs.insertRow(r)
            items = [
                log.get('data_hora', ''),
                log.get('usuario', ''),
                log.get('acao', ''),
                log.get('detalhes', ''),
            ]
            for c, texto in enumerate(items):
                item = QTableWidgetItem(str(texto))
                if c == 2:
                    cor = cores_acao.get(log.get('acao', ''), QColor('#333'))
                    item.setForeground(cor)
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.tb_logs.setItem(r, c, item)

        total = contar_logs()
        self.lbl_info_logs.setText(f'Exibindo: {len(logs)} de {total} logs registrados')

    def _get_usuario_selecionado(self):
        """Retorna o nome do usuário selecionado na tabela."""
        row = self.tb_usuarios.currentRow()
        if row < 0:
            return ''
        item = self.tb_usuarios.item(row, 0)
        if item:
            return item.text().strip()
        return ''

    def _criar_usuario(self):
        """Abre diálogo para criar novo usuário."""
        dlg = DialogNovoUsuario(self)
        if dlg.exec_() == QDialog.Accepted:
            nome = dlg.nome
            senha = dlg.senha
            tipo = dlg.tipo
            if usuario_existe(nome):
                QMessageBox.warning(self, 'Aviso', f"O usuário '{nome}' já existe.")
                return
            sessao = SessaoUsuario.get_instance()
            if criar_usuario(nome, senha, tipo, sessao.usuario_logado):
                registrar_acao_usuario('CRIAR_USUARIO', f'Usuário criado: {nome} (Tipo: {tipo})')
                self._carregar_dados()
                QMessageBox.information(self, 'Sucesso', f"Usuário '{nome}' criado com sucesso!")
                return
            QMessageBox.critical(self, 'Erro', 'Não foi possível criar o usuário.')

    def _alterar_tipo(self):
        """Altera o tipo do usuário selecionado."""
        nome = self._get_usuario_selecionado()
        if not nome:
            QMessageBox.information(self, 'Aviso', 'Selecione um usuário na tabela.')
            return
        usuarios = listar_usuarios()
        usuario = next((u for u in usuarios if u['nome'] == nome), None)
        if not usuario:
            return
        if usuario['tipo'] == 'admin':
            QMessageBox.information(self, 'Aviso', 'Não é possível alterar o tipo de administradores.')
            return
        opcoes = ['Comum', 'Administrador']
        tipo_atual = 'Administrador' if usuario['tipo'] == 'admin' else 'Comum'
        novo_tipo_texto, ok = QInputDialog.getItem(
            self, 'Alterar Tipo', f"Tipo atual de '{nome}': {tipo_atual}\n\nNovo tipo:",
            opcoes, opcoes.index(tipo_atual), False
        )
        if ok:
            novo_tipo = 'admin' if novo_tipo_texto == 'Administrador' else 'comum'
            if alterar_tipo_usuario(nome, novo_tipo):
                registrar_acao_usuario('ALTERAR_TIPO', f"Tipo de '{nome}' alterado para {novo_tipo}")
                self._carregar_dados()
                QMessageBox.information(self, 'Sucesso', f"Tipo de '{nome}' alterado para {novo_tipo_texto}.")
                return
            QMessageBox.critical(self, 'Erro', 'Não foi possível alterar o tipo.')

    def _redefinir_senha(self):
        """Redefine a senha do usuário selecionado."""
        nome = self._get_usuario_selecionado()
        if not nome:
            QMessageBox.information(self, 'Aviso', 'Selecione um usuário na tabela.')
            return

        nova_senha, ok = QInputDialog.getText(self, 'Redefinir Senha', f"Nova senha para '{nome}':", QLineEdit.Password)
        if ok:
            if nova_senha:
                confirmar, ok2 = QInputDialog.getText(self, 'Confirmar Senha', 'Digite a senha novamente:', QLineEdit.Password)
                if ok2 and confirmar == nova_senha:
                    if redefinir_senha(nome, nova_senha):
                        registrar_acao_usuario('REDEFINIR_SENHA', f"Senha de '{nome}' redefinida")
                        QMessageBox.information(self, 'Sucesso', f"Senha de '{nome}' redefinida com sucesso!")
                        return
                    QMessageBox.critical(self, 'Erro', 'Não foi possível redefinir a senha.')
                    return
                if ok2:
                    QMessageBox.warning(self, 'Aviso', 'As senhas não conferem.')
                    return
                return
            return
        return

    def _toggle_bloquear(self):
        """Bloqueia ou desbloqueia o usuário selecionado."""
        nome = self._get_usuario_selecionado()
        if not nome:
            QMessageBox.information(self, 'Aviso', 'Selecione um usuário na tabela.')
            return
        usuarios = listar_usuarios()
        usuario = next((u for u in usuarios if u['nome'] == nome), None)
        if not usuario:
            return
        if usuario['tipo'] == 'admin':
            QMessageBox.information(self, 'Aviso', 'Não é possível bloquear administradores.')
            return
        sessao = SessaoUsuario.get_instance()
        if sessao.usuario_logado == nome:
            QMessageBox.warning(self, 'Aviso', 'Você não pode bloquear seu próprio usuário.')
            return
        if usuario['ativo']:
            resp = QMessageBox.question(
                self, 'Bloquear Usuário',
                f"Deseja bloquear o usuário '{nome}'?\n\nEle não conseguirá mais acessar o sistema.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No
            )
            if resp == QMessageBox.Yes:
                if bloquear_usuario(nome):
                    registrar_acao_usuario('BLOQUEAR_USUARIO', f"Usuário '{nome}' bloqueado")
                    self._carregar_dados()
                    QMessageBox.information(self, 'Sucesso', f"Usuário '{nome}' bloqueado.")
                    return
                return
            return
        resp = QMessageBox.question(
            self, 'Desbloquear Usuário',
            f"Deseja desbloquear o usuário '{nome}'?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if resp == QMessageBox.Yes:
            if desbloquear_usuario(nome):
                registrar_acao_usuario('DESBLOQUEAR_USUARIO', f"Usuário '{nome}' desbloqueado")
                self._carregar_dados()
                QMessageBox.information(self, 'Sucesso', f"Usuário '{nome}' desbloqueado.")

    def _excluir_usuario(self):
        """Exclui definitivamente o usuário selecionado, exigindo a senha do admin logado."""
        nome = self._get_usuario_selecionado()
        if not nome:
            QMessageBox.information(self, 'Aviso', 'Selecione um usuário na tabela.')
            return
        usuarios = listar_usuarios()
        usuario = next((u for u in usuarios if u['nome'] == nome), None)
        if not usuario:
            return
        if usuario['tipo'] == 'admin':
            QMessageBox.information(self, 'Aviso', 'Não é possível excluir administradores.')
            return
        sessao = SessaoUsuario.get_instance()
        if sessao.usuario_logado == nome:
            QMessageBox.warning(self, 'Aviso', 'Você não pode excluir seu próprio usuário.')
            return

        senha, ok = QInputDialog.getText(
            self, 'Confirmar Exclusão',
            f"Digite SUA senha (admin {sessao.usuario_logado}) para excluir o usuário '{nome}':\n\n"
            'ESTA AÇÃO NÃO PODE SER DESFEITA.',
            QLineEdit.Password
        )
        if not ok:
            return
        if not senha:
            QMessageBox.warning(self, 'Aviso', 'Informe a senha para confirmar.')
            return

        dados_admin = autenticar_usuario(sessao.usuario_logado, senha)
        if not dados_admin or dados_admin.get('tipo') != 'admin':
            QMessageBox.warning(self, 'Acesso Negado', 'Senha incorreta. A exclusão foi cancelada.')
            registrar_acao_usuario('EXCLUIR_USUARIO_NEGADO', f"Tentativa de excluir '{nome}' com senha incorreta")
            return

        resp = QMessageBox.question(
            self, 'Confirmar Exclusão',
            f"Tem certeza que deseja excluir definitivamente o usuário '{nome}'?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if resp != QMessageBox.Yes:
            return

        if excluir_usuario(nome):
            registrar_acao_usuario('EXCLUIR_USUARIO', f"Usuário '{nome}' excluído permanentemente")
            self._carregar_dados()
            QMessageBox.information(self, 'Sucesso', f"Usuário '{nome}' excluído com sucesso.")
            return
        QMessageBox.critical(self, 'Erro', 'Não foi possível excluir o usuário.')

    def _exportar_logs(self):
        """Exporta os logs filtrados para CSV."""
        logs = listar_logs(limit=99999)
        if not logs:
            QMessageBox.information(self, 'Exportar', 'Sem logs para exportar.')
            return

        nome_arquivo = f'logs_auditoria_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'
        caminho, _ = QFileDialog.getSaveFileName(self, 'Salvar Logs', nome_arquivo, 'CSV (*.csv)')
        if not caminho:
            return

        try:
            with open(caminho, 'w', newline='', encoding='utf-8-sig') as f:
                w = csv.DictWriter(f, fieldnames=['data_hora', 'usuario', 'acao', 'detalhes'], delimiter=';')
                w.writeheader()
                for log in logs:
                    w.writerow({
                        'data_hora': log.get('data_hora', ''),
                        'usuario': log.get('usuario', ''),
                        'acao': log.get('acao', ''),
                        'detalhes': log.get('detalhes', ''),
                    })
            QMessageBox.information(self, 'Sucesso', f'{len(logs)} logs exportados!\n{caminho}')
        except Exception as e:
            QMessageBox.critical(self, 'Erro', f'Erro ao exportar logs:\n{e}')


class DialogNovoUsuario(QDialog):
    """Diálogo para criação de novo usuário."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Novo Usuário')
        self.setFixedSize(380, 280)
        self.nome = ''
        self.senha = ''
        self.tipo = 'comum'
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)

        lbl_titulo = QLabel('CRIAR NOVO USUÁRIO')
        lbl_titulo.setAlignment(Qt.AlignCenter)
        lbl_titulo.setStyleSheet('font-size: 14px; font-weight: bold; color: #1F4E79; padding: 10px;')
        layout.addWidget(lbl_titulo)

        form = QFormLayout()
        form.setSpacing(10)

        self.ed_nome = QLineEdit()
        self.ed_nome.setPlaceholderText('Nome do usuário')
        self.ed_nome.setMinimumHeight(30)
        form.addRow('Nome:', self.ed_nome)

        self.ed_senha = QLineEdit()
        self.ed_senha.setEchoMode(QLineEdit.Password)
        self.ed_senha.setPlaceholderText('Senha')
        self.ed_senha.setMinimumHeight(30)
        form.addRow('Senha:', self.ed_senha)

        self.ed_confirmar = QLineEdit()
        self.ed_confirmar.setEchoMode(QLineEdit.Password)
        self.ed_confirmar.setPlaceholderText('Confirme a senha')
        self.ed_confirmar.setMinimumHeight(30)
        form.addRow('Confirmar:', self.ed_confirmar)

        self.cb_tipo = QComboBox()
        self.cb_tipo.addItems(['Comum', 'Administrador'])
        self.cb_tipo.setMinimumHeight(30)
        form.addRow('Tipo:', self.cb_tipo)

        layout.addLayout(form)

        botoes = QHBoxLayout()
        bt_cancelar = QPushButton('Cancelar')
        bt_cancelar.setStyleSheet('padding: 8px 20px; border-radius: 4px;')
        bt_cancelar.clicked.connect(self.reject)

        bt_salvar = QPushButton('Salvar')
        bt_salvar.setStyleSheet('background: #27ae60; color: white; font-weight: bold; padding: 8px 20px; border-radius: 4px;')
        bt_salvar.clicked.connect(self._validar)

        botoes.addStretch()
        botoes.addWidget(bt_cancelar)
        botoes.addWidget(bt_salvar)
        layout.addLayout(botoes)

    def _validar(self):
        self.nome = self.ed_nome.text().strip()
        self.senha = self.ed_senha.text().strip()
        confirmar = self.ed_confirmar.text().strip()
        tipo_texto = self.cb_tipo.currentText()

        if not self.nome:
            QMessageBox.warning(self, 'Aviso', 'Informe o nome do usuário.')
            return
        if not self.senha:
            QMessageBox.warning(self, 'Aviso', 'Informe a senha.')
            return
        if self.senha != confirmar:
            QMessageBox.warning(self, 'Aviso', 'As senhas não conferem.')
            return
        if len(self.senha) < 4:
            QMessageBox.warning(self, 'Aviso', 'A senha deve ter pelo menos 4 caracteres.')
            return

        self.tipo = 'admin' if tipo_texto == 'Administrador' else 'comum'
        self.accept()