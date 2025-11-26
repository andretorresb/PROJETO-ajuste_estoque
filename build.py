"""
Script para compilar o projeto Django em um executável único
com suporte completo a arquivos estáticos.

Uso: python build.py
"""

import os
import sys
import subprocess
import shutil
from pathlib import Path

# Cores para terminal
class Color:
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    BLUE = '\033[94m'
    END = '\033[0m'

def print_step(message):
    print(f"\n{Color.BLUE}[*] {message}{Color.END}")

def print_success(message):
    print(f"{Color.GREEN}[✓] {message}{Color.END}")

def print_warning(message):
    print(f"{Color.YELLOW}[!] {message}{Color.END}")

def print_error(message):
    print(f"{Color.RED}[✗] {message}{Color.END}")

def run_command(cmd, description):
    """Executa um comando e retorna True se bem-sucedido"""
    print_step(description)
    try:
        result = subprocess.run(cmd, shell=True, check=True, capture_output=True, text=True)
        # Mostra um pouquinho do stdout quando der certo (útil para diagnosticar)
        if result.stdout:
            stdout_preview = result.stdout.strip()
            if stdout_preview:
                print(stdout_preview.splitlines()[-1][:200])
        print_success(f"{description} - Concluído")
        return True
    except subprocess.CalledProcessError as e:
        print_error(f"{description} - Falhou")
        print(f"Erro: {e.stderr}")
        return False

def check_requirements():
    """Verifica se todas as dependências estão instaladas"""
    print_step("Verificando dependências...")
    
    required = ['django', 'whitenoise', 'pyinstaller', 'fdb']
    missing = []
    
    for package in required:
        try:
            __import__(package)
            print_success(f"{package} está instalado")
        except ImportError:
            missing.append(package)
            print_warning(f"{package} não está instalado")
    
    if missing:
        print_warning(f"\nInstalando pacotes faltantes: {', '.join(missing)}")
        for package in missing:
            run_command(f"pip install {package}", f"Instalando {package}")
    
    return True

def collect_static():
    """Coleta arquivos estáticos"""
    print_step("Coletando arquivos estáticos...")
    
    # Remove staticfiles antigos
    if Path('staticfiles').exists():
        shutil.rmtree('staticfiles')
        print_success("Pasta staticfiles antiga removida")
    
    # Executa collectstatic
    result = run_command(
        f"{sys.executable} manage.py collectstatic --noinput",
        "Executando collectstatic"
    )
    
    if result:
        print_success("Arquivos estáticos coletados com sucesso")
    
    return result

def build_executable():
    """Compila o executável com PyInstaller (SEM CONSOLE)"""
    print_step("Compilando executável...")
    
    # Nome do executável
    app_name = "AjusteEstoque"
    
    # Verifica se run_server.py existe
    if not Path('run_server.py').exists():
        print_error("Arquivo run_server.py não encontrado!")
        print_error("Crie o arquivo run_server.py antes de compilar")
        return False
    
    # Comando PyInstaller
    # IMPORTANTE: --noconsole para não abrir janela/console
    cmd = f"""pyinstaller --clean --noconfirm \
        --name={app_name} \
        --onefile \
        --noconsole \
        --icon=web/static/logo.ico \
        --add-data="web/templates;web/templates" \
        --add-data="web/static;web/static" \
        --add-data="staticfiles;staticfiles" \
        --hidden-import=whitenoise \
        --hidden-import=whitenoise.middleware \
        --hidden-import=whitenoise.storage \
        --hidden-import=django \
        --hidden-import=django.core.management \
        --hidden-import=django.core.management.commands \
        --hidden-import=django.core.management.commands.runserver \
        --hidden-import=rest_framework \
        --hidden-import=fdb \
        --hidden-import=corsheaders \
        --hidden-import=core \
        --hidden-import=estoque \
        --hidden-import=web \
        run_server.py"""
    
    # No Windows, usa ponto e vírgula nas datas do --add-data
    if sys.platform == 'win32':
        # (já está com ponto e vírgula na string acima)
        # Remove a linha do ícone se não existir
        if not Path('web/static/logo.ico').exists():
            cmd = cmd.replace('--icon=web/static/logo.ico ', '')
    else:
        # No Linux/Mac, usa dois pontos
        cmd = cmd.replace(';', ':')
        # Remove a linha do ícone (não é usado no Linux/Mac)
        cmd = cmd.replace('--icon=web/static/logo.ico ', '')
    
    result = run_command(cmd, "Compilando com PyInstaller (sem console)")
    
    if result:
        print_success(f"Executável criado: dist/{app_name}")
        print_success("Compilação concluída com sucesso!")
        print(f"\n{Color.GREEN}{'='*60}{Color.END}")
        print(f"{Color.GREEN}Executável disponível em: dist/{app_name}{Color.END}")
        print(f"{Color.GREEN}{'='*60}{Color.END}\n")
    
    return result

def create_spec_file():
    """Cria arquivo .spec personalizado (alternativa) SEM CONSOLE"""
    spec_content = """# -*- mode: python ; coding: utf-8 -*-

block_cipher = None

a = Analysis(
    ['run_server.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('web/templates', 'web/templates'),
        ('web/static', 'web/static'),
        ('staticfiles', 'staticfiles'),
    ],
    hiddenimports=[
        'whitenoise',
        'whitenoise.middleware',
        'whitenoise.storage',
        'django',
        'rest_framework',
        'fdb',
        'corsheaders',
        'django.core.management',
        'django.core.management.commands',
        'django.core.management.commands.runserver',
        'core',
        'estoque',
        'web',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='AjusteEstoque',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # SEM CONSOLE / JANELA
    disable_windowed_traceback=True,  # evita message box se der excecao
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
"""
    
    with open('AjusteEstoque.spec', 'w', encoding='utf-8') as f:
        f.write(spec_content)
    
    print_success("Arquivo .spec criado (console=False)")

def main():
    """Função principal"""
    print(f"\n{Color.BLUE}{'='*60}{Color.END}")
    print(f"{Color.BLUE}Build Script - Ajuste de Estoque{Color.END}")
    print(f"{Color.BLUE}{'='*60}{Color.END}\n")
    
    # Verifica se está no diretório correto
    if not Path('manage.py').exists():
        print_error("Erro: manage.py não encontrado!")
        print_error("Execute este script da raiz do projeto Django")
        sys.exit(1)
    
    # Passo 1: Verificar dependências
    if not check_requirements():
        print_error("Falha ao verificar/instalar dependências")
        sys.exit(1)
    
    # Passo 2: Coletar arquivos estáticos
    if not collect_static():
        print_error("Falha ao coletar arquivos estáticos")
        sys.exit(1)
    
    # Passo 3: Criar arquivo .spec (opcional)
    create_spec_file()
    
    # Passo 4: Compilar executável
    if not build_executable():
        print_error("Falha ao compilar executável")
        sys.exit(1)
    
    print_success("\n✓ Build concluído com sucesso!")
    print_warning("\nLembre-se de:")
    print("  1. Testar o executável antes de distribuir")
    print("  2. Verificar se todos os arquivos estáticos estão funcionando")
    print("  3. Testar em um ambiente limpo (sem Python instalado)")
    print("  4. Como não há console, garanta que o app faça LOG em arquivo.")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print_error("\n\nBuild cancelado pelo usuário")
        sys.exit(1)
    except Exception as e:
        print_error(f"\n\nErro inesperado: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
