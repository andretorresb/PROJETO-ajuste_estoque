# estoque/views.py

from django.conf import settings
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import status

from .serializers import AjusteSerializer, ProdutoQuerySerializer
from .firebird_ops import (                                
    buscar_produtos_TESTPRODUTO,
    obter_produto_com_estoque,
    buscar_usuarios_TGERUSUARIO,
    verificar_credenciais_TGERUSUARIO,
    criar_testinventario,
    ajustar_lote_TESTPRODUTOESTOQUE,
    set_inventario_situacao,
    set_movimentos_movimenta,
    buscar_movimentos_por_inventario,
    atualizar_movimento_TESTPRODUTOMOVIMENTO,
    deletar_movimento_TESTPRODUTOMOVIMENTO,
    buscar_inventarios_TESTINVENTARIO,
    buscar_empresas_TGEREMPRESA,
    buscar_almoxarifados_TESTINVENTARIO,  
    buscar_estoque_por_produto,
    obter_saldo_provisorio,
)

@api_view(['GET'])
@permission_classes([AllowAny])
def listar_almoxarifados(request):
    """
    GET /api/estoque/almoxarifados/
    Retorna lista de almoxarifados disponíveis (por empresa ou global).
    """
    try:
        almox = buscar_almoxarifados_TESTINVENTARIO()
        return Response({"results": almox}, status=status.HTTP_200_OK)
    except Exception as e:
        if settings.DEBUG:
            return Response({"detail": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"detail": "Erro ao carregar almoxarifados"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
@permission_classes([AllowAny])
def listar_empresas(request):
    """Retorna lista de empresas disponíveis"""
    try:
        empresas = buscar_empresas_TGEREMPRESA()
        return Response({"results": empresas}, status=status.HTTP_200_OK)
    except Exception as e:
        if settings.DEBUG:
            return Response({"detail": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"detail": "Erro ao carregar empresas"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
@permission_classes([AllowAny])
def criar_inventario_view(request):
    """
    POST /api/estoque/inventario/
    body: { "empresa":1, "idalmox":1, "usuario_id":1, "usuario_label":"SUPORTE", "motivo":"..." }
    retorna { "idinventario": 123 }
    """
    data = request.data or {}
    empresa       = data.get('empresa') or 1
    idalmox       = data.get('idalmox') or 1
    usuario_id    = data.get('usuario_id')
    usuario_label = data.get('usuario_label')
    motivo        = data.get('motivo')
    try:
        idinv = criar_testinventario(
            empresa=empresa,
            idalmox=idalmox,
            usuario_id=usuario_id,
            usuario_label=usuario_label,
            motivo=motivo
        )
        return Response({"idinventario": int(idinv)}, status=200)
    except Exception as e:
        if settings.DEBUG:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": "Erro ao criar inventario"}, status=status.HTTP_400_BAD_REQUEST)

@api_view(['POST'])
@permission_classes([AllowAny])
def usuarios_auth(request):
    """
    POST /api/usuarios/auth/
    Body JSON: { "username": "SUPORTE", "password": "senha123" }
    Também aceita {"id": 1, "password": "..."} ou {"usuario": "SUPORTE", "password": "..."}
    Retorna 200 com { ok: true, id, username, nome } em caso de sucesso.
    """
    data     = request.data or {}
    login    = data.get('username') or data.get('usuario') or data.get('id')
    password = data.get('password') or data.get('senha')

    if not login or not password:
        return Response({'detail': 'Usuário e senha são obrigatórios.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        res = verificar_credenciais_TGERUSUARIO(login, password)
    except Exception as e:
        if settings.DEBUG:
            return Response({'detail': f'Erro de validação: {e}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({'detail': 'Erro interno'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    if res.get('ok'):
        u = res['user']
        return Response({
            'ok': True,
            'id': int(u.get('id')) if u.get('id') is not None else None,
            'username': u.get('username'),
            'nome': u.get('nome')
        }, status=status.HTTP_200_OK)
    else:
        return Response({'detail': 'Credenciais inválidas.'}, status=status.HTTP_401_UNAUTHORIZED)

def _resolve_user_label(usuario_id, usuario_label):
    """
    Se veio usuario_label retorna ele; se não veio mas veio usuario_id tenta
    buscar o nome via buscar_usuarios_TGERUSUARIO() (pesquisa em lote).
    """
    if usuario_label:
        return str(usuario_label)
    if not usuario_id:
        return None
    try:
        usuarios = buscar_usuarios_TGERUSUARIO()
        for u in usuarios:
            uid = u.get("id") or u.get("idusuario") or u.get("IDUSUARIO")
            if uid is None:
                continue
            if int(uid) == int(usuario_id):
                return (u.get("nome") or u.get("username") or u.get("user") or str(uid))
    except Exception:
        return None
    return None

@api_view(['POST'])
@permission_classes([AllowAny])
def ajustar_lote(request):
    """
    POST /api/estoque/ajustar_lote/
    body: { empresa, idalmox, usuario_id, usuario_label, motivo, items: [...] }
    Retorna: {'ok': True, 'results': [{idproduto, saldo}, ...]}
    """
    data  = request.data or {}
    items = data.get('items')
    if not items or not isinstance(items, list):
        return Response({'detail': "items é obrigatório (lista)."}, status=status.HTTP_400_BAD_REQUEST)

    empresa       = data.get('empresa') or request.GET.get('empresa') or 1
    try:
        empresa = int(empresa)
    except:
        return Response({'detail': 'empresa inválida'}, status=status.HTTP_400_BAD_REQUEST)

    idalmox       = data.get('idalmox') or 1
    usuario_id    = data.get('usuario_id') or data.get('usuario')
    usuario_label = data.get('usuario_label') or data.get('usuarioName')

    try:
        results = ajustar_lote_TESTPRODUTOESTOQUE(
            empresa=empresa,
            items=items,
            idalmox=idalmox,
            usuario_id=usuario_id,
            usuario_label=usuario_label,
            motivo_geral=data.get('motivo')
        )
        # Compatibilidade: se a função retornou resultados por almox (cada item
        # contendo 'idalmox'), construímos um map com os saldos do almox padrão (1)
        # para que o frontend atualize o campo 'estoque' (padrão) sem precisar
        # fazer parse complexo. Caso não haja entrada para almox 1, o mapa fica vazio.
        primary_map = {}
        try:
            if isinstance(results, list) and len(results) > 0 and isinstance(results[0], dict) and 'idalmox' in results[0]:
                for r in results:
                    if int(r.get('idalmox') or 0) == 1:
                        primary_map[int(r.get('idproduto'))] = float(r.get('saldo') or 0)
        except Exception:
            primary_map = {}

        return Response({'ok': True, 'results': results, 'primary_by_product': primary_map}, status=status.HTTP_200_OK)
    except Exception as e:
        if settings.DEBUG:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'detail': 'Erro ao processar ajuste em lote'}, status=status.HTTP_400_BAD_REQUEST)

@api_view(['GET'])
@permission_classes([AllowAny])
def health(request):
    return Response({'status': 'ok'}, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([AllowAny])
def lotes_list(request):
    """
    GET /api/estoque/lotes/?limit=25&empresa=1
    Retorna lista dos últimos inventários / lotes aplicados.
    """
    try:
        limit = int(request.query_params.get('limit', 50))
    except Exception:
        limit = 50
    empresa = request.query_params.get('empresa')
    try:
        empresa = int(empresa) if empresa is not None and empresa != '' else None
    except Exception:
        empresa = None
    try:
        itens = buscar_inventarios_TESTINVENTARIO(limit=limit, empresa=empresa)
        # Suporte a filtro por situacao (ex: ?situacao=ABERTO)
        situacao = request.query_params.get('situacao')
        if situacao:
            itens = [it for it in itens if str(it.get('situacao') or '').upper() == str(situacao).upper()]
        return Response({"count": len(itens), "results": itens}, status=status.HTTP_200_OK)
    except Exception as e:
        if settings.DEBUG:
            return Response({"detail": f"Erro ao buscar lotes: {e}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"detail": "Erro interno"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
@permission_classes([AllowAny])
def lote_movimentos(request, idinventario):
    """GET /api/estoque/lotes/<idinventario>/movimentos/?empresa=1"""
    empresa = request.query_params.get('empresa') or request.GET.get('empresa')
    try:
        empresa = int(empresa) if empresa is not None and empresa != '' else None
    except Exception:
        empresa = None
    if not empresa:
        return Response({'detail': 'empresa é obrigatória'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        movs = buscar_movimentos_por_inventario(empresa, idinventario)
        return Response({'results': movs}, status=status.HTTP_200_OK)
    except Exception as e:
        if settings.DEBUG:
            return Response({'detail': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({'detail': 'Erro ao buscar movimentos'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
@permission_classes([AllowAny])
def editar_lote(request):
    """POST /api/estoque/lotes/editar/
    body: { empresa, idinventario, actions: [ { action:'update'|'delete', idmovimento, qtde } ] }
    """
    data = request.data or {}
    empresa = data.get('empresa')
    idinventario = data.get('idinventario')
    actions = data.get('actions')
    if not empresa or not idinventario or not isinstance(actions, list):
        return Response({'detail': 'empresa, idinventario e actions são obrigatórios'}, status=status.HTTP_400_BAD_REQUEST)
    results = []
    try:
        for a in actions:
            act = a.get('action')
            idmov = a.get('idmovimento')
            if act == 'update':
                qt = a.get('qtde')
                ok = atualizar_movimento_TESTPRODUTOMOVIMENTO(empresa, idinventario, idmov, qt)
                results.append({'idmovimento': idmov, 'action': 'update', 'ok': bool(ok)})
            elif act == 'delete':
                ok = deletar_movimento_TESTPRODUTOMOVIMENTO(empresa, idinventario, idmov)
                results.append({'idmovimento': idmov, 'action': 'delete', 'ok': bool(ok)})
            else:
                results.append({'idmovimento': idmov, 'action': act, 'ok': False, 'detail': 'action inválida'})
        return Response({'ok': True, 'results': results}, status=status.HTTP_200_OK)
    except Exception as e:
        if settings.DEBUG:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'detail': 'Erro ao editar lote'}, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@permission_classes([AllowAny])
def efetivar_lote(request):
    """POST /api/estoque/lotes/efetivar/  body: { empresa, idinventario, usuario_label (opt) }"""
    data = request.data or {}
    empresa = data.get('empresa')
    idinv = data.get('idinventario')
    usuario_label = data.get('usuario_label')
    if not empresa or not idinv:
        return Response({'detail': 'empresa e idinventario são obrigatórios'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        # primeiro ativa movimentos (MOVIMENTAESTOQUE = '1'), depois marca o inventário como EFETIVADO
        set_movimentos_movimenta(empresa, idinv, '1')
        ok = set_inventario_situacao(empresa, idinv, 'EFETIVADO', usuario_label)
        if ok:
            return Response({'ok': True}, status=status.HTTP_200_OK)
        return Response({'detail': 'Não foi possível atualizar lote'}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        if settings.DEBUG:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'detail': 'Erro ao efetivar lote'}, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@permission_classes([AllowAny])
def cancelar_lote(request):
    """POST /api/estoque/lotes/cancelar/  body: { empresa, idinventario, usuario_label (opt) }"""
    data = request.data or {}
    empresa = data.get('empresa')
    idinv = data.get('idinventario')
    usuario_label = data.get('usuario_label')
    if not empresa or not idinv:
        return Response({'detail': 'empresa e idinventario são obrigatórios'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        # primeiro desativa movimentos (MOVIMENTAESTOQUE = '0'), depois marca o inventário como CANCELADO
        set_movimentos_movimenta(empresa, idinv, '0')
        ok = set_inventario_situacao(empresa, idinv, 'CANCELADO', usuario_label)
        if ok:
            return Response({'ok': True}, status=status.HTTP_200_OK)
        return Response({'detail': 'Não foi possível cancelar lote'}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        if settings.DEBUG:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'detail': 'Erro ao cancelar lote'}, status=status.HTTP_400_BAD_REQUEST)

@api_view(['GET'])
@permission_classes([AllowAny])
def produtos_list(request):
    """
    GET /api/estoque/produtos/?limit=25&query=...&empresa=1&idalmox=1
    """
    s = ProdutoQuerySerializer(data=request.query_params)
    s.is_valid(raise_exception=True)
    query = s.validated_data.get('query')
    limit = s.validated_data.get('limit') or 25

    empresa = int(request.query_params.get('empresa', 1))
    idalmox_raw = request.query_params.get('idalmox', 1)
    # aceitar lista separada por vírgula: idalmox=1,2
    if isinstance(idalmox_raw, str) and ',' in idalmox_raw:
        try:
            idalmox = [int(x) for x in idalmox_raw.split(',') if x.strip()]
        except Exception:
            idalmox = 1
    else:
        try:
            idalmox = int(idalmox_raw)
        except:
            idalmox = 1

    try:
        itens = buscar_produtos_TESTPRODUTO(query, empresa, limit, idalmox)
        return Response({"count": len(itens), "results": itens}, status=status.HTTP_200_OK)
    except Exception as e:
        if settings.DEBUG:
            return Response({"detail": f"Erro na busca: {e}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"detail": "Erro interno"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
@api_view(['GET'])
@permission_classes([AllowAny])
def usuarios_list(request):
    """
    GET /api/usuarios/
    Retorna lista de usuários ATIVOS.
    """
    try:
        usuarios = buscar_usuarios_TGERUSUARIO()
        return Response(usuarios, status=status.HTTP_200_OK)
    except Exception as e:
        if settings.DEBUG:
            return Response({"detail": f"Erro ao buscar usuarios: {e}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"detail": "Erro interno"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
@permission_classes([AllowAny])
def produto_detail(request, idproduto):
    """
    GET /api/estoque/produtos/<idproduto>/?empresa=1
    """
    try:
        empresa = request.GET.get('empresa') or 1
        idalmox_raw = request.GET.get('idalmox', 1)
        if isinstance(idalmox_raw, str) and ',' in idalmox_raw:
            try:
                idalmox = [int(x) for x in idalmox_raw.split(',') if x.strip()]
            except Exception:
                idalmox = 1
        else:
            try:
                idalmox = int(idalmox_raw)
            except:
                idalmox = 1
        p = obter_produto_com_estoque(idproduto, empresa, idalmox)
        if not p:
            return Response({"detail": "Produto não encontrado."}, status=status.HTTP_404_NOT_FOUND)
        return Response(p, status=status.HTTP_200_OK)
    except Exception as e:
        if settings.DEBUG:
            return Response({"detail": f"Erro ao carregar produto: {e}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"detail": "Erro interno"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
@permission_classes([AllowAny])
def produto_estoque(request, idproduto):
    """GET /api/estoque/produtos/<idproduto>/estoque/?empresa=1
    Retorna as linhas de TESTPRODUTOESTOQUE para inspeção (por almox).
    """
    try:
        empresa = request.GET.get('empresa') or 1
        empresa = int(empresa)
    except Exception:
        return Response({'detail': 'empresa inválida'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        rows = buscar_estoque_por_produto(empresa, idproduto)
        return Response({'count': len(rows), 'results': rows}, status=status.HTTP_200_OK)
    except Exception as e:
        if settings.DEBUG:
            return Response({'detail': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({'detail': 'Erro ao buscar estoque do produto'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
@permission_classes([AllowAny])
def produto_saldo_provisorio(request, idproduto):
    """GET /api/estoque/produtos/<idproduto>/saldo_provisorio/?empresa=1&idalmox=1,99
    Retorna o estoque atual, pendentes e provisorio por almox e total.
    """
    try:
        empresa = request.GET.get('empresa') or 1
        empresa = int(empresa)
    except Exception:
        return Response({'detail': 'empresa inválida'}, status=status.HTTP_400_BAD_REQUEST)
    idalmox_raw = request.GET.get('idalmox', 1)
    if isinstance(idalmox_raw, str) and ',' in idalmox_raw:
        try:
            idalmox = [int(x) for x in idalmox_raw.split(',') if x.strip()]
        except Exception:
            idalmox = 1
    else:
        try:
            idalmox = int(idalmox_raw)
        except:
            idalmox = 1
    try:
        data = obter_saldo_provisorio(empresa, idproduto, idalmox)
        return Response(data, status=status.HTTP_200_OK)
    except Exception as e:
        if settings.DEBUG:
            return Response({'detail': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({'detail': 'Erro ao calcular saldo provisorio'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)