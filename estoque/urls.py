# estoque/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('empresas/', views.listar_empresas, name='listar_empresas'),
    path('health/', views.health, name='estoque-health'),
    path('almoxarifados/', views.listar_almoxarifados, name='lista_almoxarifados'),
    path('produtos/', views.produtos_list, name='produtos-list'),
    path('produtos/<int:idproduto>/', views.produto_detail, name='produto-detail'),                      
    path('produtos/<int:idproduto>/estoque/', views.produto_estoque, name='produto-estoque'),
    path('produtos/<int:idproduto>/saldo_provisorio/', views.produto_saldo_provisorio, name='produto-saldo-provisorio'),
    path('ajustar_lote/', views.ajustar_lote, name= 'ajustar_lote'),
    path('lotes/', views.lotes_list, name='lotes-list'),
    path('lotes/<int:idinventario>/movimentos/', views.lote_movimentos, name='lote-movimentos'),
    path('lotes/editar/', views.editar_lote, name='lote-editar'),
    path('lotes/efetivar/', views.efetivar_lote, name='lotes-efetivar'),
    path('lotes/cancelar/', views.cancelar_lote, name='lotes-cancelar'),
    path('inventario/', views.criar_inventario_view  , name= 'criar_inventario_view'),
    
]
