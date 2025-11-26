from django.shortcuts import render
from django.http import HttpResponse

def index(request):
    return render(request, "web/index.html", {})


def lotes(request):
    """Renderiza a página de checklist de lotes enviados."""
    return render(request, "web/lotes.html", {})


def movimentos(request):
    """Placeholder simples para visualizar movimentos de um inventário.
    Recebe query params 'empresa' e 'idinventario' e exibe uma mensagem.
    """
    empresa = request.GET.get('empresa')
    idinv = request.GET.get('idinventario')
    return HttpResponse(f"Movimentos para empresa={empresa} inventario={idinv}")