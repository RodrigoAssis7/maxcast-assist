"""Gera o download único do Maxcast Assist (um pacote só).

O pacote final, para o técnico e para o cliente, é uma pasta
compactada com tudo dentro — ninguém baixa nem instala RustDesk
separado, ninguém abre terminal nem instala Python:

    MaxcastAssist-<versao>-<sistema>/
      MaxcastAssist-Atendente(.exe)   app do técnico
      MaxcastAssist-Cliente(.exe)     app do cliente
      rustdesk/rustdesk(.exe)         RustDesk modificado embutido
      Instalar-Maxcast-Assist.bat     instalador de dois cliques (Windows)
      instalar-maxcast-assist.sh      instalador de dois cliques (Linux)
      licencas/                       avisos AGPL do RustDesk
      LEIA-ME.txt

Uso (na máquina de build, uma vez por sistema):

    python empacotamento/gerar_pacote.py --rustdesk <caminho-do-binario>

``--rustdesk`` é o binário modificado já compilado do fork
(Linux: ``target/release/rustdesk``; Windows: ``rustdesk.exe``).
Sem ele o script para e diz o que falta compilar — ele nunca
baixa um RustDesk comum da internet nem declara pronto o que
não foi compilado. Os executáveis do Maxcast são gerados com
PyInstaller (``pip install pyinstaller`` na máquina de build;
o usuário final não precisa de Python).
"""

import argparse
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from app.versao import VERSAO  # noqa: E402

EH_WINDOWS = sys.platform.startswith("win")
SUFIXO = ".exe" if EH_WINDOWS else ""
SISTEMA = "windows" if EH_WINDOWS else "linux"
APPS = ("MaxcastAssist-Atendente", "MaxcastAssist-Cliente")


def montar_pacote(destino, rustdesk, executaveis, raiz=RAIZ):
    """Monta a pasta do pacote único e devolve o caminho dela.

    ``executaveis``: dict nome -> caminho do executável já
    gerado (PyInstaller). ``rustdesk``: binário modificado já
    compilado; ele entra em ``rustdesk/`` dentro do pacote e é
    o primeiro caminho que o app procura ao abrir.
    """
    destino = Path(destino)
    rustdesk = Path(rustdesk)
    if not rustdesk.is_file():
        raise FileNotFoundError(
            f"RustDesk modificado não encontrado: {rustdesk}. "
            "Compile o fork primeiro (docs/PACOTE.md) — o pacote "
            "não baixa RustDesk comum da internet."
        )
    if destino.exists():
        shutil.rmtree(destino)
    (destino / "rustdesk").mkdir(parents=True)
    for nome in APPS:
        origem = Path(executaveis[nome])
        if not origem.is_file():
            raise FileNotFoundError(f"Executável não gerado: {origem}")
        alvo = destino / (nome + origem.suffix)
        shutil.copy2(origem, alvo)
        alvo.chmod(0o755)
    alvo_rustdesk = destino / "rustdesk" / rustdesk.name
    shutil.copy2(rustdesk, alvo_rustdesk)
    alvo_rustdesk.chmod(0o755)
    # Bibliotecas/recursos ao lado do binário do fork, se houver.
    for extra in sorted(rustdesk.parent.glob("*.dll")) + sorted(
            rustdesk.parent.glob("*.so*")):
        alvo_extra = destino / "rustdesk" / extra.name
        shutil.copy2(extra, alvo_extra)
        alvo_extra.chmod(0o755)
    for nome in ("Instalar-Maxcast-Assist.bat",
                 "instalar-maxcast-assist.sh"):
        origem = raiz / "empacotamento" / nome
        if origem.is_file():
            shutil.copy2(origem, destino / nome)
            # Dois cliques de verdade: instalador já executável
            # no pacote (02/01 ele precisou de chmod +x na mão).
            (destino / nome).chmod(0o755)
    licencas = raiz / "licencas"
    if licencas.is_dir():
        shutil.copytree(licencas, destino / "licencas")
    icone = raiz / "assets" / "maxcast-assist.svg"
    if icone.is_file():
        shutil.copy2(icone, destino / "maxcast-assist.svg")
    (destino / "LEIA-ME.txt").write_text(
        "Maxcast Assist — download único\n"
        "================================\n\n"
        "Não precisa baixar nem instalar mais nada: o RustDesk já\n"
        "vem dentro desta pasta (rustdesk/) e o Maxcast Assist o\n"
        "encontra sozinho ao abrir.\n\n"
        "Para instalar (dois cliques):\n"
        "  Windows: Instalar-Maxcast-Assist.bat\n"
        "  Linux:   instalar-maxcast-assist.sh\n\n"
        "O instalador cria os atalhos \"Maxcast Assist (Atendente)\"\n"
        "e \"Maxcast Assist (Cliente)\" na Área de Trabalho.\n"
        "Atendente: equipe da Maxcast, digita o código e controla.\n"
        "Cliente: mostra o código para informar ao técnico.\n\n"
        "Licenças: pasta licencas/ (RustDesk é AGPL-3.0).\n",
        encoding="utf-8",
    )
    return destino


def compactar(pasta):
    """Zip do download único, ao lado da pasta do pacote."""
    pasta = Path(pasta)
    zip_caminho = pasta.with_suffix(".zip")
    executaveis = set(APPS) | {
        "rustdesk", "instalar-maxcast-assist.sh"}
    with zipfile.ZipFile(zip_caminho, "w", zipfile.ZIP_DEFLATED) as z:
        for arquivo in sorted(pasta.rglob("*")):
            if arquivo.is_file():
                info = zipfile.ZipInfo.from_file(
                    arquivo, arquivo.relative_to(pasta.parent))
                # Preserva/garante +x no zip: sem isso o
                # instalador e os apps chegam sem permissão.
                modo = arquivo.stat().st_mode
                if arquivo.name in executaveis or \
                        arquivo.suffix.startswith(".so"):
                    modo |= 0o111
                info.external_attr = (modo & 0xFFFF) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, arquivo.read_bytes())
    return zip_caminho


def gerar_executaveis(pasta_build):
    """PyInstaller: atendente e cliente como aplicativos."""
    if shutil.which("pyinstaller") is None:
        raise RuntimeError(
            "PyInstaller não encontrado nesta máquina de build. "
            "Instale com: pip install pyinstaller "
            "(só quem gera o pacote precisa; o usuário final não)."
        )
    spec = RAIZ / "empacotamento" / "maxcast-assist.spec"
    subprocess.run(
        ["pyinstaller", "--noconfirm", "--clean",
         "--distpath", str(pasta_build),
         "--workpath", str(pasta_build / "work"), str(spec)],
        check=True, cwd=RAIZ,
    )
    return {nome: pasta_build / (nome + SUFIXO) for nome in APPS}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rustdesk", required=True,
        help="binário modificado já compilado do fork "
             "(rustdesk no Linux, rustdesk.exe no Windows)")
    parser.add_argument(
        "--saida", default=str(RAIZ / "dist"),
        help="pasta onde o pacote e o .zip são gerados")
    args = parser.parse_args(argv)
    saida = Path(args.saida)
    executaveis = gerar_executaveis(saida / "build")
    pacote = montar_pacote(
        saida / f"MaxcastAssist-{VERSAO}-{SISTEMA}",
        args.rustdesk, executaveis)
    zip_caminho = compactar(pacote)
    print(f"Pacote pronto: {zip_caminho}")
    print("É esse .zip único que técnico e cliente baixam.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
