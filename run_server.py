#!/usr/bin/env python
"""
Script otimizado para rodar o servidor Django em modo executável.
Este script substitui o manage.py para evitar problemas com sys.stdout
"""

import os
import sys
import logging
from pathlib import Path

# Configurar logging antes de importar Django
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('ajuste_estoque.log'),
        logging.StreamHandler(sys.stdout if sys.stdout else None)
    ]
)
logger = logging.getLogger(__name__)

def setup_django_settings():
    """Configura as variáveis de ambiente do Django"""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    
def get_local_ip():
    """Obtém o IP local da máquina"""
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "127.0.0.1"

def start_server(host='0.0.0.0', port=8000):
    """Inicia o servidor Django"""
    try:
        import django
        from django.core.management import call_command
        from django.core.wsgi import get_wsgi_application
        
        # Setup Django
        setup_django_settings()
        django.setup()
        
        # Log de inicialização
        local_ip = get_local_ip()
        logger.info("="*60)
        logger.info("Ajuste de Estoque - Servidor iniciando...")
        logger.info("="*60)
        logger.info(f"Servidor rodando em:")
        logger.info(f"  Local:   http://localhost:{port}")
        logger.info(f"  Rede:    http://{local_ip}:{port}")
        logger.info(f"  Externo: http://{host}:{port}")
        logger.info("="*60)
        logger.info("Pressione CTRL+C para parar o servidor")
        logger.info("="*60)
        
        # Inicia o servidor
        call_command('runserver', f'{host}:{port}', '--noreload')
        
    except KeyboardInterrupt:
        logger.info("\n\nServidor encerrado pelo usuário")
        sys.exit(0)
    except Exception as e:
        logger.error(f"Erro ao iniciar servidor: {e}")
        import traceback
        traceback.print_exc()
        input("\n\nPressione ENTER para fechar...")
        sys.exit(1)

def main():
    """Função principal"""
    # Garante que sys.stdout existe (fix para PyInstaller --windowed)
    if sys.stdout is None:
        sys.stdout = open(os.devnull, 'w')
    if sys.stderr is None:
        sys.stderr = open(os.devnull, 'w')
    
    # Configurações do servidor
    HOST = os.getenv('SERVER_HOST', '0.0.0.0')
    PORT = int(os.getenv('SERVER_PORT', '8000'))
    
    # Inicia o servidor
    start_server(HOST, PORT)

if __name__ == '__main__':
    main()