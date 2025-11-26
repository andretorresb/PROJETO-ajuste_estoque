# launcher.py — Versão ajustada para usar config.settings_build, servir estáticos e teste Firebird
import os
import sys
import logging
import socket
from pathlib import Path

# --- Paths / frozen support ---
BASE_DIR = Path(__file__).resolve().parent
if getattr(sys, "frozen", False):
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        sys.path.insert(0, meipass)
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

# --- Forçar uso do settings_build no EXE ---
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings_build')

# --- Logging ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("ajuste_estoque.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)

# --- Funções utilitárias ---
def detect_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "localhost"

# --- Ajuste de TEMPLATES DIRS para EXE ---
def ensure_templates_dirs():
    from importlib import import_module
    try:
        settings = import_module(os.environ['DJANGO_SETTINGS_MODULE'])
        tpl = settings.TEMPLATES[0]
    except Exception:
        logger.warning("Erro ajustando TEMPLATES DIRS — pulando")
        return
    dirs = tpl.get('DIRS', []) or []
    if getattr(sys, 'frozen', False) and getattr(sys, '_MEIPASS', None):
        me = sys._MEIPASS
        dirs.extend([Path(me) / 'templates', Path(me) / 'templates' / 'web'])
    dev_paths = [BASE_DIR / 'web' / 'templates', BASE_DIR / 'templates']
    dirs.extend([p for p in dev_paths if p.exists()])
    tpl['DIRS'] = list(dict.fromkeys(str(p) for p in dirs))
    logger.info(f"TEMPLATES DIRS ajustados: {tpl['DIRS']}")

# --- Servidor Django + Waitress + WhiteNoise para estáticos ---
def iniciar_django():
    ensure_templates_dirs()
    from django.conf import settings
    from django.core.wsgi import get_wsgi_application
    application = get_wsgi_application()
    # Envolver com WhiteNoise se disponível
    try:
        from whitenoise import WhiteNoise
        static_root = getattr(settings, 'STATIC_ROOT', None)
        static_url = settings.STATIC_URL.lstrip('/')
        if static_root:
            application = WhiteNoise(application, root=static_root, prefix=f"/{static_url}")
    except ImportError:
        logger.warning("WhiteNoise não encontrado; estáticos podem não ser servidos corretamente.")
    except Exception as e:
        logger.warning(f"Erro iniciando WhiteNoise: {e}")
    local_ip = detect_local_ip()
    print(f"Servidor rodando: http://localhost:8000 | http://{local_ip}:8000")
    logger.info(f"Servidor aguardando em http://0.0.0.0:8000 (IP: {local_ip})")
    from waitress import serve
    serve(application, host="0.0.0.0", port=8000)

# --- Main ---
def main():
    print("\n=== AJUSTE DE ESTOQUE - Sistema Ello ===\n")
    try:
        from core.config_loader import carregar_config_ello
        config = carregar_config_ello()
        logger.info(f"Configuração carregada: {config.get('database')}")
        print(f"DB: {config['database']} | Host: {config['hostname']}")
        from core.firebird_db import fb_connect
        con = fb_connect()
        cur = con.cursor()
        cur.execute("SELECT 1 FROM RDB$DATABASE")
        cur.close()
        con.close()
        print("Conexão Firebird OK")
        logger.info("Conexão Firebird OK")
        iniciar_django()
    except FileNotFoundError as e:
        logger.error(f"Arquivo não encontrado: {e}")
        print(f"❌ ERRO: {e}\nVerifique se o ello.ini existe.")
        input("Pressione ENTER para sair...")
        sys.exit(1)
    except ConnectionError as e:
        logger.error(f"Erro de conexão: {e}")
        print(f"❌ Conexão com o Firebird falhou: {e}")
        input("Pressione ENTER para sair...")
        sys.exit(1)
    except Exception as e:
        logger.exception("Falha na inicialização")
        print(f"❌ Erro inesperado: {e}\nVeja ajuste_estoque.log para detalhes.")
        input("Pressione ENTER para sair...")
        sys.exit(1)

if __name__ == '__main__':
    main()
