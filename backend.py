import requests
from bs4 import BeautifulSoup
import json
import re
import time
import csv
import os
from datetime import datetime
from urllib.parse import urljoin
from typing import Optional, List, Dict
from collections import defaultdict

# ------------------- CONFIGURAÇÕES -------------------
BASE_URL = "https://crcdf.cfc.org.br/spwDF/scc/"
LOGIN_URL = urljoin(BASE_URL, "login.aspx")
MENU_URL = urljoin(BASE_URL, "MenuChamador.aspx")
SFIV2_BASE = "https://crcdf.cfc.org.br/spwDF/Sfiv2/"

CAMPO_USUARIO = "ctl00$ContentPlaceHolder1$txtUsuario"
CAMPO_SENHA = "ctl00$ContentPlaceHolder1$txtSenha"
CAMPO_CONFIRMAR = "ctl00$ContentPlaceHolder1$btnConfirmar"

USUARIO = "ELIETE"
SENHA = "ANETE"

# O ano atual será detectado automaticamente
ANO_ATUAL = datetime.now().year

print(f"\n📅 Ano atual detectado: {ANO_ATUAL}")


# ------------------- CLASSE CRCDFClient -------------------
class CRCDFClient:
    def __init__(self, usuario: str, senha: str, verbose: bool = True):
        self.usuario = usuario
        self.senha = senha
        self.verbose = verbose
        self.logado = False
        self.logado_sfiv2 = False
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
            "X-Requested-With": "XMLHttpRequest",
        })

    def _log(self, msg: str):
        if self.verbose:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")

    def _campos_aspnet(self, html: str) -> dict:
        soup = BeautifulSoup(html, "lxml")
        return {
            inp["name"]: inp.get("value", "")
            for inp in soup.find_all("input", {"type": "hidden"})
            if inp.get("name")
        }

    def login(self) -> bool:
        self._log("Acessando página de login...")
        r = self.session.get(LOGIN_URL, timeout=30)
        r.raise_for_status()

        hidden = self._campos_aspnet(r.text)

        payload = {
            **hidden,
            CAMPO_USUARIO: self.usuario,
            CAMPO_SENHA: self.senha,
            CAMPO_CONFIRMAR: "Entrar",
            "__EVENTTARGET": CAMPO_CONFIRMAR,
            "__EVENTARGUMENT": "",
            "DXScript": "1_293,1_210,1_184,1_187,1_208,1_216,1_287,1_181,1_197",
            "DXCss": "",
        }

        self._log("Enviando credenciais...")
        self.session.headers.update({
            "Referer": LOGIN_URL,
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": "https://crcdf.cfc.org.br",
        })

        r2 = self.session.post(LOGIN_URL, data=payload, timeout=30, allow_redirects=True)
        r2.raise_for_status()

        if "MenuChamador" in r2.url or 'id="ctl00_lblUsuario"' in r2.text:
            self._log("✅ Login realizado com sucesso!")
            self.logado = True
            return True

        self._log("❌ Login falhou.")
        return False


# ------------------- CLASSE NavegadorFiscalizacao -------------------
class NavegadorFiscalizacao:
    def __init__(self, client: CRCDFClient):
        self.client = client

    def _log(self, msg: str):
        self.client._log(msg)

    def obter_token_sfiv2(self) -> Optional[str]:
        r = self.client.session.get(MENU_URL, timeout=30)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "lxml")

        for div in soup.find_all("div", id="6"):
            onclick = div.get("onclick", "")
            match = re.search(r"redirectToken\(['\"]([^'\"]+)['\"]", onclick, re.I)
            if match:
                return match.group(1)

        return None

    def _solicitar_token(self, url_base: str) -> Optional[str]:
        TOKEN_URL = "https://www3.cfc.org.br/spw/token/api/token/GerarToken"
        OBTER_VALOR_URL = urljoin(BASE_URL, "MenuChamador.aspx/ObterValor")

        try:
            r1 = self.client.session.post(
                OBTER_VALOR_URL,
                data='{"codigo": "6"}',
                headers={
                    "Content-Type": "application/json; charset=utf-8",
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": MENU_URL,
                },
                timeout=15,
            )
            dados1 = r1.json()
            parametro = dados1.get("d", "")
            if not parametro:
                return None
        except Exception:
            return None

        try:
            r2 = self.client.session.get(
                TOKEN_URL,
                params={"usuario": self.client.usuario, "parametro": parametro},
                headers={"Referer": MENU_URL},
                timeout=15,
            )
            dados2 = r2.json()
            return dados2.get("Token", "")
        except Exception:
            return None

    def entrar_sfiv2(self) -> bool:
        url_base = self.obter_token_sfiv2()
        if not url_base:
            return False

        token_real = self._solicitar_token(url_base)
        if not token_real:
            return False

        url_sfiv2 = f"{url_base}{token_real}"
        self.client.session.get(url_sfiv2, timeout=30, allow_redirects=True)
        time.sleep(2)
        self.client.logado_sfiv2 = True
        return True


# ------------------- PESQUISADOR DE DENÚNCIAS -------------------
class PesquisadorDenuncias:
    BASE_SFIV2 = "https://crcdf.cfc.org.br/spwDF/Sfiv2"

    def __init__(self, client: CRCDFClient):
        self.client = client

    def _headers_ajax(self) -> dict:
        return {
            "Referer": f"{self.BASE_SFIV2}/Denuncia/ConsultaInterna",
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json;charset=UTF-8",
        }

    def buscar_todas_denuncias(self, ano: int = None) -> List[dict]:
        """Busca denúncias, filtrando por ano se informado"""
        # Filtra diretamente pela API usando DataInicioDenu/DataFimDenu
        if ano:
            data_inicio = f"01/01/{ano}"
            data_fim = f"31/12/{ano}"
        else:
            data_inicio = ""
            data_fim = ""

        payload = {
            "DadosPesquisa": {
                "Controle": "",
                "FRGerada": "",
                "EstaArquivada": "",
                "Denunciante": "",
                "Denunciado": "",
                "NumFR": "",
                "SituacaoFiscalizacao": "",
                "FaseAdmissibilidade": "",
                "TipoRegistroDenunciadoAdmissiblidade": "",
                "NumeroRegistroDenunciadoAdmissiblidade": "",
                "DenunciadoAdmissiblidade": "",
                "DataInicioDenu": data_inicio,
                "DataFimDenu": data_fim,
                "DataInicioFisc": "",
                "DataFimFisc": "",
            },
            "TotalPorPag": 1000,
            "Pagina": 1,
        }

        url = f"{self.BASE_SFIV2}/Denuncia/ListarPesquisa"

        try:
            r = self.client.session.post(url, json=payload, headers=self._headers_ajax(), timeout=30)
            if r.status_code == 200:
                dados = r.json()
                registros = dados if isinstance(dados, list) else dados.get('Pesquisado', [])
                return registros
        except Exception as e:
            print(f"   Erro na pesquisa: {e}")

        return []


# ------------------- EXTRAÇÃO DOS DETALHES VIA API -------------------
class ExtratorDenuncia:
    def __init__(self, client: CRCDFClient):
        self.client = client

    def extrair_detalhes(self, numero_controle: str, fr: int = 0) -> Optional[dict]:
        """Extrai todos os detalhes de uma denúncia via API"""
        param = f"{numero_controle}§{fr}"

        url = "https://crcdf.cfc.org.br/spwDF/Sfiv2/Denuncia/ObterDenuncia"
        params = {"numControle": param}

        headers = {
            "Referer": "https://crcdf.cfc.org.br/spwDF/Sfiv2/Denuncia/ConsultaInterna",
            "Accept": "application/json, text/plain, */*",
            "X-Requested-With": "XMLHttpRequest",
        }

        try:
            response = self.client.session.get(url, params=params, headers=headers, timeout=30)
            if response.status_code == 200:
                return response.json()
        except Exception:
            pass
        return None

    def converter_data(self, data_str: str) -> str:
        """Converte data do formato /Date(timestamp)/ para dd/mm/yyyy"""
        if not data_str:
            return ""
        match = re.search(r'/Date\((\d+)\)/', data_str)
        if match:
            timestamp = int(match.group(1)) / 1000
            return datetime.fromtimestamp(timestamp).strftime('%d/%m/%Y')
        return data_str

    def extrair_ano_data(self, data_str: str) -> int:
        """Extrai o ano de uma data no formato /Date(timestamp)/"""
        if not data_str:
            return 0
        match = re.search(r'/Date\((\d+)\)/', data_str)
        if match:
            timestamp = int(match.group(1)) / 1000
            return datetime.fromtimestamp(timestamp).year
        return 0

    def _safe_get(self, obj, key, default=""):
        if obj is None:
            return default
        value = obj.get(key, default)
        return value if value is not None else default

    def _safe_len(self, obj):
        if obj is None:
            return 0
        return len(obj)

    def processar_denuncia(self, item: dict) -> Optional[dict]:
        """Processa uma denúncia completa, extraindo todos os campos"""

        numero_controle = item.get('NumeroControle') or item.get('numero_controle')
        fr = item.get('FR', 0)

        if not numero_controle:
            return None

        detalhes = self.extrair_detalhes(numero_controle, fr)
        if not detalhes:
            return None

        denuncia = detalhes.get('Denuncia')
        ano_denuncia = self.extrair_ano_data(self._safe_get(denuncia, 'DataInclusao'))

        # Só processar se for do ano atual
        if ano_denuncia != ANO_ATUAL:
            return None

        data_denuncia = self.converter_data(self._safe_get(denuncia, 'DataInclusao'))

        resultado = {}

        # Dados da Denúncia
        resultado['ano'] = ano_denuncia
        resultado['controle'] = self._safe_get(denuncia, 'NumeroControle')
        resultado['data_denuncia'] = data_denuncia
        resultado['origem'] = self._safe_get(denuncia, 'Origem')
        resultado['descricao_fato'] = self._safe_get(denuncia, 'DescricaoFato', '').strip()
        resultado['esta_arquivada'] = self._safe_get(denuncia, 'EstaArquivada', False)

        # Denunciante
        denunciante = detalhes.get('Denunciante')
        if denunciante and denunciante.get('isIdentificar'):
            resultado['denunciante_nome'] = self._safe_get(denunciante, 'Nome')
            resultado['denunciante_cpf_cnpj'] = self._safe_get(denunciante, 'CPFCNPJ')
            resultado['denunciante_email'] = self._safe_get(denunciante, 'Email')
            resultado['denunciante_telefone'] = self._safe_get(denunciante, 'TelefoneCompleto')
            endereco_denunciante = detalhes.get('EnderecoDenunciante')
            resultado['denunciante_endereco'] = self._safe_get(endereco_denunciante, 'Completo')
        else:
            resultado['denunciante_nome'] = 'NÃO INFORMADO'
            resultado['denunciante_cpf_cnpj'] = ''
            resultado['denunciante_email'] = ''
            resultado['denunciante_telefone'] = ''
            resultado['denunciante_endereco'] = ''

        # Denunciado
        denunciado = detalhes.get('Denunciado')
        if denunciado:
            tipo_pessoa = denunciado.get('TipoPessoa', 0)
            if tipo_pessoa == 1:
                resultado['denunciado_tipo'] = 'PESSOA FÍSICA'
                resultado['denunciado_nome'] = self._safe_get(denunciado, 'NomeFiscalizado')
                resultado['denunciado_cpf_cnpj'] = self._safe_get(denunciado, 'CPFCNPJ')
                resultado['denunciado_registro'] = self._safe_get(denunciado, 'Registro')
                resultado['denunciado_nome_fantasia'] = ''
                resultado['denunciado_responsavel'] = ''
            else:
                resultado['denunciado_tipo'] = 'PESSOA JURÍDICA'
                resultado['denunciado_nome'] = self._safe_get(denunciado, 'NomeEstabelecimento')
                resultado['denunciado_nome_fantasia'] = self._safe_get(denunciado, 'NomeFantasia')
                resultado['denunciado_responsavel'] = self._safe_get(denunciado, 'NomeResponsavel')
                resultado['denunciado_cpf_cnpj'] = self._safe_get(denunciado, 'CPFCNPJ')
                resultado['denunciado_registro'] = self._safe_get(denunciado, 'Registro')
            resultado['denunciado_telefone'] = self._safe_get(denunciado, 'TelefoneCompleto')
        else:
            resultado['denunciado_tipo'] = ''
            resultado['denunciado_nome'] = ''
            resultado['denunciado_cpf_cnpj'] = ''
            resultado['denunciado_registro'] = ''
            resultado['denunciado_nome_fantasia'] = ''
            resultado['denunciado_responsavel'] = ''
            resultado['denunciado_telefone'] = ''

        # Endereço da denúncia
        endereco_denuncia = detalhes.get('EnderecoDenuncia')
        resultado['endereco_denuncia'] = self._safe_get(endereco_denuncia, 'Completo')

        # Fatos da denúncia
        fatos = detalhes.get('FatosDenuncia')
        if fatos and isinstance(fatos, list):
            resultado['fatos'] = ', '.join([str(f.get('Codigo', '')) for f in fatos if f])
        else:
            resultado['fatos'] = ''

        # Quantidade de anexos
        anexos = detalhes.get('ArquivosDenuncia')
        resultado['quantidade_anexos'] = self._safe_len(anexos)

        # FR
        tem_fr = detalhes.get('TemFR', False)
        resultado['tem_fr'] = 'SIM' if tem_fr else 'NÃO'

        if tem_fr:
            fr_data = detalhes.get('FR')
            if fr_data:
                resultado['fr_numero'] = self._safe_get(fr_data, 'NumeroFR')
                resultado['fr_data'] = self.converter_data(self._safe_get(fr_data, 'DataInclusao'))
            else:
                resultado['fr_numero'] = ''
                resultado['fr_data'] = ''
        else:
            resultado['fr_numero'] = ''
            resultado['fr_data'] = ''

        return resultado


# ------------------- FUNÇÃO PRINCIPAL -------------------
def main():
    print("\n" + "=" * 60)
    print("SISTEMA DE EXTRAÇÃO DE DENÚNCIAS - CRCDF")
    print(f"🎯 EXTRAINDO APENAS DENÚNCIAS DO ANO ATUAL: {ANO_ATUAL}")
    print("=" * 60 + "\n")

    # 1. Login
    client = CRCDFClient(USUARIO, SENHA, verbose=True)
    if not client.login():
        print("❌ Falha no login")
        return

    # 2. Acessar SFIV2
    nav = NavegadorFiscalizacao(client)
    if not nav.entrar_sfiv2():
        print("❌ Falha ao acessar SFIV2")
        return

    # 3. Buscar denúncias já filtradas por ano via API
    print(f"\n🔍 Buscando denúncias de {ANO_ATUAL} diretamente na API...")
    pesquisador = PesquisadorDenuncias(client)
    todas_denuncias = pesquisador.buscar_todas_denuncias(ano=ANO_ATUAL)

    if not todas_denuncias:
        print("⚠️ Nenhuma denúncia encontrada")
        return

    print(f"✅ Total de denúncias de {ANO_ATUAL} encontradas: {len(todas_denuncias)}")

    # 4. Processar apenas as denúncias já filtradas (todas são do ano atual)
    todas_denuncias_recentes = list(reversed(todas_denuncias))

    print(f"\n🎯 Extraindo detalhes das {len(todas_denuncias_recentes)} denúncias de {ANO_ATUAL}...\n")
    extrator = ExtratorDenuncia(client)
    resultados = []

    consecutivos_fora_ano = 0
    LIMITE_CONSECUTIVOS = 5  # Para após 5 seguidos fora do ano atual

    for i, item in enumerate(todas_denuncias_recentes, 1):
        if i % 10 == 0:
            print(f"   Processando... {i}/{len(todas_denuncias_recentes)} - Extraídas: {len(resultados)}")

        try:
            resultado = extrator.processar_denuncia(item)
            if resultado:
                consecutivos_fora_ano = 0
                resultados.append(resultado)
                if len(resultados) <= 10:
                    print(f"   ✅ [{ANO_ATUAL}] {resultado['controle']} - {resultado['data_denuncia']}")
                elif len(resultados) == 11:
                    print(f"   ... (mais denúncias encontradas)")
            else:
                consecutivos_fora_ano += 1
                if consecutivos_fora_ano >= LIMITE_CONSECUTIVOS:
                    print(f"\n   ⏹️ {LIMITE_CONSECUTIVOS} registros consecutivos fora de {ANO_ATUAL}. Encerrando busca.")
                    break
        except Exception as e:
            consecutivos_fora_ano += 1
            if consecutivos_fora_ano >= LIMITE_CONSECUTIVOS:
                print(f"\n   ⏹️ {LIMITE_CONSECUTIVOS} erros consecutivos. Encerrando busca.")
                break
            continue

    # 5. Salvar resultados
    if resultados:
        # Ordenar por data (mais recente primeiro)
        resultados.sort(key=lambda x: x['data_denuncia'], reverse=True)

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        arquivo_csv = f"denuncias_{ANO_ATUAL}_{timestamp}.csv"
        arquivo_json = f"denuncias_{ANO_ATUAL}_{timestamp}.json"

        with open(arquivo_csv, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=resultados[0].keys(), delimiter=';')
            writer.writeheader()
            writer.writerows(resultados)

        with open(arquivo_json, 'w', encoding='utf-8') as f:
            json.dump(resultados, f, indent=2, ensure_ascii=False)

        print("\n" + "=" * 60)
        print(f"✅ EXTRACÃO CONCLUÍDA!")
        print(f"📄 CSV: {arquivo_csv}")
        print(f"📄 JSON: {arquivo_json}")
        print(f"📊 Total de denúncias de {ANO_ATUAL}: {len(resultados)}")
        print("=" * 60)
    else:
        print(f"\n❌ Nenhuma denúncia encontrada para o ano {ANO_ATUAL}")


if __name__ == "__main__":
    main()