# estoque/firebird_ops.py
from core.firebird_db import fb_connect, CHARSET
from datetime import datetime
import logging
import hashlib
import time
from decimal import Decimal, InvalidOperation, getcontext
import re
import base64
import itertools

logger = logging.getLogger(__name__)
if not logger.handlers:
    file_handler = logging.FileHandler("inventario_efetivacao.log")
    file_handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s %(message)s"))
    logger.addHandler(file_handler)
    logger.setLevel(logging.INFO)

getcontext().prec = 28  # boa precisão p/ NUMERIC(18,4)

# --------- Utilitário de descriptografia ---------
FATOR1 = 173421578
FATOR2 = 730120192


def _is_unique_violation(exc: Exception, constraint_hint: str | None = None) -> bool:
    """
    Detecta erros de chave única/PK independentemente da mensagem textual.
    Firebird costuma devolver SQLCODE -803 e gds_code 335544665 para
    violação de unique/primary key, mas deixamos um fallback textual
    para bases/clients que retornem apenas a mensagem.
    """
    try:
        sqlcode = getattr(exc, "sqlcode", None)
    except Exception:
        sqlcode = None
    if isinstance(sqlcode, int) and sqlcode == -803:
        return True

    try:
        gds_code = getattr(exc, "gds_code", None)
    except Exception:
        gds_code = None
    if isinstance(gds_code, int) and gds_code == 335544665:
        return True

    msg = str(exc).upper()
    if constraint_hint and constraint_hint.upper() in msg:
        return True
    return ("CONSTRAINT" in msg and ("PRIMARY" in msg or "UNIQUE" in msg or "PK" in msg))


def _delphi_decript(message: bytes, key: int) -> bytes:
    result = bytearray()
    for b in message:
        c = (b ^ (key >> 8)) & 0xFF
        result.append(c)
        key = (b + key) * FATOR1 + FATOR2
    return bytes(result)


def _hex_decode(text: str) -> bytes:
    return bytes.fromhex(text)


def decrypt_password(password: bytes) -> str:
    """Decodifica senha criptografada na base de dados Ello."""
    if password.startswith(b'X'):
        decoded = _hex_decode(password[1:].decode('ascii'))
    else:
        decoded = password
    result = _delphi_decript(decoded, FATOR1)
    return result.decode('latin1').upper()


#------------Login e Senha -------------

def verificar_credenciais_TGERUSUARIO(login, password):
    """
    Verifica credenciais com descriptografia do formato X########
    Algoritmo Ello descoberto: XOR com chave que varia por posição
    """
    import hashlib
    import base64
    import logging
    
    logger = logging.getLogger(__name__)
    
    if login is None or password is None:
        return {'ok': False, 'reason': 'missing'}

    login_str = str(login).strip()
    user_password = str(password).strip()
    user_password_upper = user_password.upper()

    with fb_connect() as con:
        cur = con.cursor()
        try:
            sql = """
                SELECT *
                FROM TGERUSUARIO
                WHERE (USUARIO = ? OR CAST(IDUSUARIO AS VARCHAR(50)) = ?)
                  AND COALESCE(UPPER(ATIVO),'N') = 'S'
                """
            cur.execute(sql, (login_str, login_str))
            row = cur.fetchone()
            if not row:
                cur.close()
                return {'ok': False, 'reason': 'not_found'}
            cols = [c[0].strip().upper() for c in cur.description]
            rec = dict(zip(cols, row))
        finally:
            try:
                cur.close()
            except Exception:
                pass

    idusuario = rec.get('IDUSUARIO') or rec.get('ID') or rec.get('IdUsuario')
    username = (rec.get('USUARIO') or rec.get('USERNAME') or '')
    nome = (rec.get('NOME') or rec.get('NOMEUSUARIO') or rec.get('NOME_COMPLETO') or '')

    # Procurar campo de senha
    pwd_candidates = [c for c in cols if c.lower() in (
        'senha','password','pwd','passwd','pass','senha_hash','hash','senha_md5','password_hash'
    )]
    stored_val = None
    if pwd_candidates:
        for f in pwd_candidates:
            stored_val = rec.get(f)
            if stored_val not in (None, ''):
                break
    if stored_val is None:
        for c in cols:
            low = c.lower()
            if 'senh' in low or 'pass' in low:
                stored_val = rec.get(c)
                if stored_val not in (None, ''):
                    break

    if stored_val is None:
        return {'ok': False, 'reason': 'no_password_field'}

    # Converter para bytes/string utilizáveis
    if isinstance(stored_val, memoryview):
        stored_val = stored_val.tobytes()

    stored_bytes = b""
    if isinstance(stored_val, bytes):
        stored_bytes = stored_val.strip()
        try:
            stored_str = stored_bytes.decode(CHARSET)
        except Exception:
            stored_str = stored_bytes.decode('latin1', errors='ignore')
    else:
        stored_str = str(stored_val or "").strip()
        stored_bytes = stored_str.encode('latin1', errors='ignore')

    # ========== DESCRIPTOGRAFIA ==========

    def _decrypt_delphi_password() -> str | None:
        """Tenta descriptografar usando algoritmo oficial do Ello (Delphi)."""
        if not stored_bytes:
            return None
        try:
            plain = decrypt_password(stored_bytes)
            return plain or None
        except Exception as err:
            logger.debug(f"decrypt_password falhou: {err}")
            return None
    
    def decrypt_ello_xor(encrypted_hex):
        """
        Descriptografa usando XOR com chaves por posição.
        Algoritmo descoberto:
        - Pos 0: XOR 0x34
        - Pos 1: XOR 0xD4  
        - Pos 2: XOR 0x0E
        - Pos 3+: XOR 0x34
        
        Padrão geral: chave base 0x34, mas posições específicas têm modificadores
        """
        try:
            encrypted_bytes = bytes.fromhex(encrypted_hex)
            decrypted_chars = []
            
            # Padrão de chaves por posição (baseado na análise da senha "1425")
            # Vamos tentar descobrir se há um padrão matemático
            for i, byte_val in enumerate(encrypted_bytes):
                # Tentar o padrão descoberto
                if i == 0:
                    key = 0x34
                elif i == 1:
                    key = 0xD4
                elif i == 2:
                    key = 0x0E
                else:
                    key = 0x34  # padrão default para pos >= 3
                
                decrypted = byte_val ^ key
                
                if 32 <= decrypted <= 126:  # ASCII imprimível
                    decrypted_chars.append(chr(decrypted))
                else:
                    # Se não for ASCII válido, tentar calcular chave dinamicamente
                    # Padrão alternativo: key = (base_key + posição) % 256
                    for base in [0x34, 0x00, 0xFF]:
                        alt_key = (base + i) % 256
                        alt_decrypted = byte_val ^ alt_key
                        if 32 <= alt_decrypted <= 126:
                            decrypted_chars.append(chr(alt_decrypted))
                            break
                    else:
                        return None  # falhou
            
            return ''.join(decrypted_chars)
            
        except Exception as e:
            logger.error(f"Erro decrypt_ello_xor: {e}")
            return None
    
    def encrypt_ello_xor(plain_password):
        """
        Criptografa usando o mesmo algoritmo XOR
        Útil para criar/atualizar senhas no futuro
        """
        try:
            encrypted_bytes = []
            for i, char in enumerate(plain_password):
                char_val = ord(char)
                
                if i == 0:
                    key = 0x34
                elif i == 1:
                    key = 0xD4
                elif i == 2:
                    key = 0x0E
                else:
                    key = 0x34
                
                encrypted_bytes.append(f'{char_val ^ key:02X}')
            
            return 'X' + ''.join(encrypted_bytes)
        except Exception:
            return None

    # ========== VALIDAÇÕES ==========
    
    # 0. Descriptografia oficial
    decrypted_plain = _decrypt_delphi_password()
    if decrypted_plain and decrypted_plain == user_password_upper:
        logger.info(f"[AUTH] ✅ Login Delphi decrypt: {username}")
        return {'ok': True, 'user': {'id': idusuario, 'username': username, 'nome': nome}}

    # 1. Plaintext
    if user_password == stored_str:
        logger.info(f"[AUTH] ✅ Login plaintext: {username}")
        return {'ok': True, 'user': {'id': idusuario, 'username': username, 'nome': nome}}

    # 2. Formato X########
    if stored_str.startswith('X') and len(stored_str) > 1:
        hex_part = stored_str[1:]
        
        # Método 1: Usar função de descriptografia com padrão fixo
        decrypted = decrypt_ello_xor(hex_part)
        if decrypted and decrypted == user_password:
            logger.info(f"[AUTH] ✅ Login XOR pattern: {username}")
            return {'ok': True, 'user': {'id': idusuario, 'username': username, 'nome': nome}}
        
        # Método 2: Criptografar a senha digitada e comparar
        encrypted = encrypt_ello_xor(user_password)
        if encrypted and encrypted == stored_str:
            logger.info(f"[AUTH] ✅ Login XOR encrypt: {username}")
            return {'ok': True, 'user': {'id': idusuario, 'username': username, 'nome': nome}}

    # 3. Hashes
    if not stored_str.startswith('X'):
        pwb = user_password.encode('utf-8')
        for algo in ('md5', 'sha1', 'sha256'):
            try:
                h = getattr(hashlib, algo)(pwb).hexdigest()
                if h == stored_str or h.upper() == stored_str.upper():
                    logger.info(f"[AUTH] ✅ Login {algo}: {username}")
                    return {'ok': True, 'user': {'id': idusuario, 'username': username, 'nome': nome}}
            except:
                pass

    # ❌ SENHA INCORRETA
    logger.warning(f"[AUTH] ❌ Login failed: {username}")
    return {'ok': False, 'reason': 'invalid_password'}


# ------------ Busca Usuarios ----------
def buscar_usuarios_TGERUSUARIO():
    sql = """
      SELECT IDUSUARIO, USUARIO, NOME, COALESCE(UPPER(ATIVO),'N') AS ATIVO
      FROM TGERUSUARIO
      WHERE COALESCE(UPPER(ATIVO),'N') = 'S'
      ORDER BY NOME
    """
    out = []
    with fb_connect() as con:
        cur = con.cursor()
        cur.execute(sql)
        rows = cur.fetchall()
        cols = [c[0].strip().upper() for c in cur.description]
        cur.close()

    for r in rows:
        d = dict(zip(cols, r))
        out.append({
            "id": d.get("IDUSUARIO"),
            "username": (d.get("USUARIO") or "").strip(),
            "nome": (d.get("NOME") or "").strip(),
            "ativo": d.get("ATIVO")
        })
    return out

# ---------- Buscar Almoxarifados ----------
def buscar_almoxarifados_TESTINVENTARIO():
    """
    Retorna lista de almoxarifados existentes em TESTINVENTARIO (ou outra tabela).
    Exemplo de retorno: [{"idalmox": 1}, {"idalmox": 2}, ...]
    """
    sql = "SELECT DISTINCT IDALMOX FROM TESTPRODUTOESTOQUE ORDER BY IDALMOX"
    out = []
    with fb_connect() as con:
        cur = con.cursor()
        cur.execute(sql)
        for (idalmox,) in cur.fetchall():
            out.append({"idalmox": idalmox})
        cur.close()
    return out

# ---------- Buscar Empresas ----------
def buscar_empresas_TGEREMPRESA():
    """
    Retorna lista de empresas ativas da tabela TGEREMPRESA.
    Retorna: [{"codigo": int, "nome": str, "razaosocial": str}, ...]
    """
    sql = """
      SELECT CODIGO, NOMEFANTASIA, RAZAOSOCIAL
      FROM TGEREMPRESA
      ORDER BY CODIGO
    """
    out = []
    with fb_connect() as con:
        cur = con.cursor()
        try:
            cur.execute(sql)
            rows = cur.fetchall()
            cols = [c[0].strip().upper() for c in cur.description]
            
            for r in rows:
                d = dict(zip(cols, r))
                out.append({
                    "codigo": d.get("CODIGO"),
                    "nome": (d.get("NOMEFANTASIA") or "").strip(),
                    "razaosocial": (d.get("RAZAOSOCIAL") or "").strip(),
                })
        finally:
            cur.close()
    return out

# ---------- BUSCA LISTA ----------
def buscar_produtos_TESTPRODUTO(
    query: str | None,
    empresa: str | int | None,
    limit: int = 25,
    idalmox: int | list | tuple = 1):
    """
    Busca produtos:
      - 'id:123'         => busca exata por ID
      - 'codb:7890'      => busca exata por CODBARRAS
      - 'desc:parafuso'  => busca por DESCRICAO (LIKE)
      - modo sem filtro:
         * apenas dígitos curtos (<= ID_DIGIT_THRESHOLD) -> tenta ID exato, CODBARRAS exato, DESCRICAO LIKE
         * dígitos longos -> CODBARRAS exato OR DESCRICAO LIKE
         * texto -> DESCRICAO LIKE OR CODBARRAS exato
    """
    import logging
    logger = logging.getLogger(__name__)

    q_raw = (query or "").strip()
    params: list = []
    ID_DIGIT_THRESHOLD = 6

    # Detecta modo e valor
    mode = "sem filtro"
    q_val = q_raw
    if q_raw:
        low = q_raw.lower()
        if low.startswith("id:"):
            mode, q_val = "id", q_raw.split(":", 1)[1].strip()
        elif low.startswith(("codb:", "codbarra:", "barcode:")):
            mode, q_val = "codb", q_raw.split(":", 1)[1].strip()
        elif low.startswith(("desc:", "descricao:")):
            mode, q_val = "desc", q_raw.split(":", 1)[1].strip()

    has_empresa = empresa is not None

    # Monta SQL base, usando idalmox dinâmico
    if has_empresa:
        # suportar idalmox sendo um único inteiro ou uma lista de ids
        if isinstance(idalmox, (list, tuple)):
            # Business rule: do NOT somar estoques quando múltiplos almoxarifados
            # são selecionados. Em vez disso, preferimos exibir o estoque do
            # almox padrão (IDALMOX = 1) quando presente; caso contrário, usamos
            # o primeiro almox da lista.
            try:
                preferred = 1 if 1 in [int(a) for a in idalmox] else int(idalmox[0])
            except Exception:
                preferred = 1
            sql = """
                SELECT
                    P.IDPRODUTO,
                    TRIM(P.DESCRICAO) AS DESCRICAO,
                    TRIM(P.CODBARRAS) AS CODBARRAS,
                    P.PRECOVENDA,
                    COALESCE(E.ESTDISPONIVEL,0) AS ESTDISPONIVEL
                FROM TESTPRODUTO P
                LEFT JOIN TESTPRODUTOESTOQUE E
                    ON E.IDPRODUTOPRINCIPAL = P.IDPRODUTO
                         AND E.EMPRESA  = CAST(? AS INTEGER)
                         AND E.IDALMOX   = CAST(? AS INTEGER)
                WHERE 1 = 1
            """
            params.extend([int(empresa), int(preferred)])
        else:
            sql = """
                SELECT
                    P.IDPRODUTO,
                    TRIM(P.DESCRICAO) AS DESCRICAO,
                    TRIM(P.CODBARRAS) AS CODBARRAS,
                    P.PRECOVENDA,
                    COALESCE(E.ESTDISPONIVEL,0) AS ESTDISPONIVEL
                FROM TESTPRODUTO P
                LEFT JOIN TESTPRODUTOESTOQUE E
                    ON E.IDPRODUTOPRINCIPAL = P.IDPRODUTO
                         AND E.EMPRESA  = CAST(? AS INTEGER)
                         AND E.IDALMOX   = CAST(? AS INTEGER)
                WHERE 1 = 1
            """
            params.extend([int(empresa), int(idalmox)])
    else:
        sql = """
            SELECT
              P.IDPRODUTO,
              TRIM(P.DESCRICAO) AS DESCRICAO,
              TRIM(P.CODBARRAS) AS CODBARRAS,
              P.PRECOVENDA,
              0 AS ESTDISPONIVEL
            FROM TESTPRODUTO P
            WHERE 1 = 1
        """

    # Constrói cláusulas de filtro
    if mode == "id":
        try:
            vid = int(q_val)
        except ValueError:
            return []
        sql += " AND P.IDPRODUTO = ?"
        params.append(vid)
        sql += f" ORDER BY P.IDPRODUTO ROWS 1 TO {max(1, limit)}"

    elif mode == "codb":
        sql += " AND COALESCE(P.CODBARRAS,'') = ?"
        params.append(q_val)
        sql += f" ORDER BY P.IDPRODUTO ROWS 1 TO {max(1, limit)}"

    elif mode == "desc":
        sql += " AND UPPER(P.DESCRICAO) LIKE ?"
        params.append(f"%{q_val.upper()}%")
        sql += f" ORDER BY P.IDPRODUTO ROWS 1 TO {max(1, limit)}"

    else:
        if not q_val:
            sql += f" ORDER BY P.IDPRODUTO ROWS 1 TO {max(1, limit)}"
        else:
            if q_val.isdigit():
                if len(q_val) <= ID_DIGIT_THRESHOLD:
                    sql += " AND (P.IDPRODUTO = ? OR COALESCE(P.CODBARRAS,'') = ? OR UPPER(P.DESCRICAO) LIKE ?)"
                    params += [int(q_val), q_val, f"%{q_val.upper()}%"]
                else:
                    sql += " AND (COALESCE(P.CODBARRAS,'') = ? OR UPPER(P.DESCRICAO) LIKE ?)"
                    params += [q_val, f"%{q_val.upper()}%"]
            else:
                sql += " AND (UPPER(P.DESCRICAO) LIKE ? OR COALESCE(P.CODBARRAS,'') = ?)"
                params += [f"%{q_val.upper()}%", q_val]
            sql += f" ORDER BY P.IDPRODUTO ROWS 1 TO {max(1, limit)}"

    logger.debug("buscar_produtos sql: %s", sql)
    logger.debug("buscar_produtos params: %r", params)

    # Executa e formata resultados
    with fb_connect() as con:
        cur = con.cursor()
        cur.execute(sql, tuple(params))
        rows = cur.fetchall()
        cols = [c[0].strip().upper() for c in cur.description]
        cur.close()

    out = []
    for row in rows:
        d = dict(zip(cols, row))
        out.append({
            "idproduto":       d.get("IDPRODUTO"),
            "descricao":       (d.get("DESCRICAO")   or "").strip(),
            "codbarras":       (d.get("CODBARRAS")   or "").strip(),
            "precovenda":      float(d.get("PRECOVENDA") or 0),
            "estdisponivel":   float(d.get("ESTDISPONIVEL") or 0),
        })
    return out


# ---------- DETALHE 1 PRODUTO + ESTOQUE ----------
def obter_produto_com_estoque(idproduto: int, empresa: str | int, idalmox: int | list | tuple = 1):
    idproduto = int(idproduto)
    empresa = int(empresa)

    sql_p = """
        SELECT
            P.IDPRODUTO,
            TRIM(P.DESCRICAO) AS DESCRICAO,
            TRIM(P.CODBARRAS) AS CODBARRAS,
            P.PRECOVENDA
        FROM TESTPRODUTO P
        WHERE P.IDPRODUTO = CAST(? AS INTEGER)
    """
    # LEITURA DO ESTOQUE: suportar idalmox simples ou lista
    if isinstance(idalmox, (list, tuple)):
        placeholders = ",".join(["?" for _ in idalmox])
        sql_e = f"""
            SELECT COALESCE(SUM(E.ESTDISPONIVEL), 0)
            FROM TESTPRODUTOESTOQUE E
            WHERE E.EMPRESA = CAST(? AS INTEGER)
              AND E.IDALMOX IN ({placeholders})
              AND E.IDPRODUTOPRINCIPAL = CAST(? AS INTEGER)
        """
    else:
        sql_e = """
            SELECT COALESCE(E.ESTDISPONIVEL, 0)
            FROM TESTPRODUTOESTOQUE E
            WHERE E.EMPRESA = CAST(? AS INTEGER)
              AND E.IDALMOX = CAST(? AS INTEGER)
              AND E.IDPRODUTOPRINCIPAL = CAST(? AS INTEGER)
        """

    with fb_connect() as con:
        cur = con.cursor()
        cur.execute(sql_p, (idproduto,))
        rowp = cur.fetchone()
        if not rowp:
            cur.close()
            return None
        cols = [c[0].strip().upper() for c in cur.description]
        prod = dict(zip(cols, rowp))

        # Obter breakdown por almoxarifado quando idalmox for lista
        breakdown = {}
        if isinstance(idalmox, (list, tuple)):
            params = [empresa] + [int(a) for a in idalmox] + [idproduto]
            # consulta por almox individual
            placeholders = ",".join(["?" for _ in idalmox])
            sql_break = f"""
                SELECT E.IDALMOX, COALESCE(E.ESTDISPONIVEL,0)
                FROM TESTPRODUTOESTOQUE E
                WHERE E.EMPRESA = CAST(? AS INTEGER)
                  AND E.IDALMOX IN ({placeholders})
                  AND E.IDPRODUTOPRINCIPAL = CAST(? AS INTEGER)
            """
            # executar consulta de breakdown
            cur.execute(sql_break, tuple(params))
            rows_b = cur.fetchall()
            for rb in rows_b:
                try:
                    aid = int(rb[0])
                    av = float(rb[1]) if rb[1] is not None else 0.0
                except Exception:
                    continue
                breakdown[str(aid)] = av

            # total já obtido via sql_e (sum) - re-execute sql_e to get total
                # Não somar os almoxarifados automaticamente: retornaremos o breakdown
                # e deixaremos ao frontend decidir como apresentar (por exemplo, mostrar
                # o 'estoque padrão' do almox 1 e o 'estoque contabil' dos demais).
                # Assim, não re-executamos a query de SUM aqui.
                est = None
        else:
            # único almox
            cur.execute(sql_e, (empresa, int(idalmox), idproduto))
            rowe = cur.fetchone()
            est = float(rowe[0]) if rowe and rowe[0] is not None else 0.0
            breakdown[str(int(idalmox))] = est

        cur.close()

    # Retorna breakdown por almox. Para compatibilidade, definimos `estdisponivel`
    # como o valor do almox padrão (IDALMOX = 1) quando presente, caso contrário
    # mantemos o campo com o primeiro valor disponível.
    return {
        "idproduto": prod.get("IDPRODUTO"),
        "descricao": (prod.get("DESCRICAO") or "").strip(),
        "codbarras": (prod.get("CODBARRAS") or "").strip(),
        "precovenda": float(prod.get("PRECOVENDA") or 0),
        "empresa": str(empresa),
        # campo compatível com o frontend atual
        "estdisponivel": (breakdown.get('1') if '1' in breakdown else (est if est is not None else 0)),
        # campos novos
        "estdisponivel_total": None,
        "estdisponivel_por_almox": breakdown,
    }

def criar_testinventario(empresa, idalmox: int | None = None, usuario_id: int | None = None, usuario_label: str | None = None, motivo: str | None = None):
    """
    criar_testinventario: é um helper para abrir um registro em TESTINVENTARIO via API,
    calculando o próximo IDINVENTARIO, preenchendo colunas obrigatórias com defaults 
    e fazendo o insert mesmo que o schema tenha campos extras. É chamado direto pela view criar_inventario_view.
    """
    import re
    if idalmox is None:
        idalmox = 1
    try:
        empresa = int(empresa)
    except Exception:
        raise RuntimeError("empresa inválida")

    with fb_connect() as con:
        cur = con.cursor()
        try:
            # calcula novo IDINVENTARIO (MAX+1) por empresa
            cur.execute("SELECT COALESCE(MAX(IDINVENTARIO),0)+1 FROM TESTINVENTARIO WHERE EMPRESA = ?", (empresa,))
            row = cur.fetchone()
            next_invid = int(row[0]) if row and row[0] is not None else 1

            base_map = {
                'EMPRESA': empresa,
                'IDINVENTARIO': next_invid,
                'IDALMOX': int(idalmox),
                'TIPO': 'AJU',
                'SITUACAO': 'ABERTO',
                'USUARIO': usuario_label if usuario_label else (str(usuario_id) if usuario_id else 'API'),
                'OBS': motivo or 'Inventário gerado automaticamente (criado via API)'
            }
            if usuario_id:
                base_map['IDUSUARIO'] = int(usuario_id)

            def _insert_inv(cur, cols_map):
                cols = list(cols_map.keys())
                placeholders = []
                params = []
                for c in cols:
                    cu = c.upper()
                    v = cols_map[c]
                    if cu in ('EMPRESA', 'IDINVENTARIO', 'IDALMOX', 'IDUSUARIO'):
                        placeholders.append("CAST(? AS INTEGER)")
                        params.append(int(v))
                    else:
                        placeholders.append("?")
                        params.append(v)
                sql_ins = f"INSERT INTO TESTINVENTARIO ({', '.join(cols)}) VALUES ({', '.join(placeholders)})"
                cur.execute(sql_ins, tuple(params))

            inserted = False
            extras = {}
            tries = 0
            max_tries = 8
            while not inserted and tries < max_tries:
                tries += 1
                try:
                    cols_map = dict(base_map)
                    cols_map.update(extras)
                    _insert_inv(cur, cols_map)
                    inserted = True
                except Exception as ie:
                    if _is_unique_violation(ie, "TESTINVENTARIO_PK"):
                        # outro processo inseriu o mesmo ID; recalcula MAX(ID)+1 e tenta novamente
                        cur.execute("SELECT COALESCE(MAX(IDINVENTARIO),0)+1 FROM TESTINVENTARIO WHERE EMPRESA = ?", (empresa,))
                        row = cur.fetchone()
                        next_invid = int(row[0]) if row and row[0] is not None else (next_invid + 1)
                        base_map['IDINVENTARIO'] = next_invid
                        extras.pop('IDINVENTARIO', None)
                        continue
                    msgie = str(ie)
                    m = re.search(r'column\s+"[^"]+"\."(?P<col>\w+)"', msgie, re.IGNORECASE)
                    if not m:
                        m = re.search(r'\"(?P<col>[A-Z0-9_]+)\"', msgie)
                    if not m:
                        raise
                    colname = m.group('col').strip()
                    cu = colname.upper()
                    if cu.startswith('ID') or cu.endswith('ID'):
                        extras[colname] = 1
                    elif cu in ('TIPO', 'SITUACAO', 'USUARIO', 'OBS', 'REGISTROHORA', 'REGISTRODATA'):
                        extras[colname] = '' if cu != 'USUARIO' else (usuario_label or (str(usuario_id) if usuario_id else 'API'))
                    else:
                        extras[colname] = 0
            if not inserted:
                con.rollback()
                cur.close()
                raise RuntimeError("Não foi possível criar TESTINVENTARIO")

            con.commit()
            cur.close()
            return next_invid

        except Exception as e:
            try:
                con.rollback()
            except Exception:
                pass
            try:
                cur.close()
            except Exception:
                pass
            raise


def ajustar_lote_TESTPRODUTOESTOQUE(
    empresa,
    items,                    # lista de { "idproduto": int, "delta": Decimal|float, "motivo": str (opt) }
    idalmox: int | None = None,
    usuario_id: int | None = None,
    usuario_label: str | None = None,
    motivo_geral: str | None = None,
    max_retries=5, retry_delay=0.05):
    """
    reúne vários ajustes de produtos num único inventário. 
    Cria esse inventário, insere os movimentos em TESTPRODUTOMOVIMENTO, 
    aceita lista de almox (faz chamadas recursivas) e devolve os saldos atualizados para o frontend.
     É usado pela view ajustar_lote.
    """
    from decimal import Decimal, InvalidOperation
    import time
    import re

    try:
        empresa = int(empresa)
    except Exception:
        raise RuntimeError("empresa inválida (inteiro esperado)")
    # permitir idalmox ser lista: se for lista, delegamos para chamadas por item (cria inventario por almox)
    if idalmox is None:
        idalmox = 1

    if isinstance(idalmox, (list, tuple)):
        # Se for lista de almox, NÃO somar saldos entre almoxarifados.
        # Em vez disso, chamamos recursivamente por almox e retornamos um
        # resultado plano contendo o id do almox para que o frontend
        # possa escolher como apresentar (por almox, por produto, etc.).
        out = []
        for aid in idalmox:
            subres = ajustar_lote_TESTPRODUTOESTOQUE(
                empresa=empresa,
                items=items,
                idalmox=int(aid),
                usuario_id=usuario_id,
                usuario_label=usuario_label,
                motivo_geral=motivo_geral,
                max_retries=max_retries,
                retry_delay=retry_delay
            )
            # cada subres é uma lista de {'idproduto', 'saldo'} - anexamos idalmox
            for r in subres:
                pid = int(r.get('idproduto'))
                saldo = float(r.get('saldo') or 0)
                out.append({'idalmox': int(aid), 'idproduto': pid, 'saldo': saldo})
        return out
    else:
        idalmox = int(idalmox)

    if not isinstance(items, (list, tuple)) or len(items) == 0:
        raise RuntimeError("items inválido (esperado lista de ajustes)")

    # normalize deltas and idproduto
    normalized = []
    for it in items:
        try:
            pid = int(it.get('idproduto') or it.get('id') or it.get('produto'))
        except Exception:
            raise RuntimeError("idproduto inválido em um dos items")
        try:
            d = Decimal(str(it.get('delta') or it.get('qtd') or 0))
        except Exception:
            raise RuntimeError("delta inválido para produto %s" % pid)
        normalized.append({'idproduto': pid, 'delta': d, 'motivo': it.get('motivo')})

    attempt = 0
    last_exc = None

    while attempt < max_retries:
        attempt += 1
        with fb_connect() as con:
            cur = con.cursor()
            try:
                # resolve usuario_label se necessário
                if usuario_id and not usuario_label:
                    try:
                        cur.execute("SELECT COALESCE(NOME, USUARIO) FROM TGERUSUARIO WHERE IDUSUARIO = CAST(? AS INTEGER)", (int(usuario_id),))
                        rowu = cur.fetchone()
                        if rowu and rowu[0]:
                            usuario_label = str(rowu[0])
                    except Exception:
                        usuario_label = None

                # 1) criar um inventario (UMA vez)
                cur.execute("SELECT COALESCE(MAX(IDINVENTARIO),0)+1 FROM TESTINVENTARIO WHERE EMPRESA = ?", (empresa,))
                row = cur.fetchone()
                next_invid = int(row[0]) if row and row[0] is not None else 1

                base_map = {
                    'EMPRESA': empresa,
                    'IDINVENTARIO': next_invid,
                    'IDALMOX': idalmox,
                    'TIPO': 'AJU',
                    # Criar o inventário como ABERTO (pendente). Movimentos serão marcados como não movimentam estoque.
                    'SITUACAO': 'ABERTO',
                    'USUARIO': usuario_label if usuario_label else (str(usuario_id) if usuario_id else 'API'),
                    'OBS': motivo_geral or 'Inventário gerado automaticamente (lote)'
                }
                if usuario_id:
                    base_map['IDUSUARIO'] = int(usuario_id)

                def _insert_inv(cur, cols_map):
                    cols = list(cols_map.keys())
                    placeholders = []
                    params = []
                    for c in cols:
                        cu = c.upper()
                        v = cols_map[c]
                        if cu in ('EMPRESA', 'IDINVENTARIO', 'IDALMOX', 'IDUSUARIO'):
                            placeholders.append("CAST(? AS INTEGER)")
                            params.append(int(v))
                        else:
                            placeholders.append("?")
                            params.append(v)
                    sql_ins = f"INSERT INTO TESTINVENTARIO ({', '.join(cols)}) VALUES ({', '.join(placeholders)})"
                    cur.execute(sql_ins, tuple(params))

                inserted = False
                extras = {}
                tries = 0
                max_tries = 8
                while not inserted and tries < max_tries:
                    tries += 1
                    try:
                        cols_map = dict(base_map)
                        cols_map.update(extras)
                        _insert_inv(cur, cols_map)
                        inserted = True
                    except Exception as ie:
                        if _is_unique_violation(ie, "TESTINVENTARIO_PK"):
                            cur.execute("SELECT COALESCE(MAX(IDINVENTARIO),0)+1 FROM TESTINVENTARIO WHERE EMPRESA = ?", (empresa,))
                            row = cur.fetchone()
                            next_invid = int(row[0]) if row and row[0] is not None else (next_invid + 1)
                            base_map['IDINVENTARIO'] = next_invid
                            extras.pop('IDINVENTARIO', None)
                            continue
                        msgie = str(ie)
                        m = re.search(r'column\s+"[^"]+"\."(?P<col>\w+)"', msgie, re.IGNORECASE)
                        if not m:
                            m = re.search(r'\"(?P<col>[A-Z0-9_]+)\"', msgie)
                        if not m:
                            raise
                        colname = m.group('col').strip()
                        cu = colname.upper()
                        if cu.startswith('ID') or cu.endswith('ID'):
                            extras[colname] = 1
                        elif cu in ('TIPO', 'SITUACAO', 'USUARIO', 'OBS', 'REGISTROHORA', 'REGISTRODATA'):
                            extras[colname] = '' if cu != 'USUARIO' else (usuario_label or (str(usuario_id) if usuario_id else 'API'))
                        else:
                            extras[colname] = 0
                if not inserted:
                    con.rollback()
                    cur.close()
                    raise RuntimeError("Não foi possível criar TESTINVENTARIO (pai) para o ajuste em lote.")

                idinventario = next_invid

                # 2) preparar base para inserir movimentos e inserir um a um
                # calculamos um next_idmov inicial e incrementamos localmente
                cur.execute("SELECT COALESCE(MAX(IDMOVIMENTO),0)+1 FROM TESTPRODUTOMOVIMENTO WHERE EMPRESA = ?", (empresa,))
                rowm = cur.fetchone()
                next_idmov = int(rowm[0]) if rowm and rowm[0] is not None else 1

                insert_sql = f"""
                    INSERT INTO TESTPRODUTOMOVIMENTO
                      (EMPRESA, IDMOVIMENTO, IDTIPOMOVIMENTO, IDPRODUTO, IDPRODUTOPRINCIPAL,
                       IDALMOX, IDINVENTARIO, QTDE, ESTDISPONIVEL, QTDEEMBALAGEM, MOVIMENTAESTOQUE, DESCRICAO
                      )
                    VALUES
                      (CAST(? AS INTEGER), CAST(? AS INTEGER), CAST(? AS INTEGER), CAST(? AS INTEGER), CAST(? AS INTEGER),
                       CAST(? AS INTEGER), CAST(? AS INTEGER), CAST(? AS NUMERIC(18,4)), CAST(? AS NUMERIC(18,4)), CAST(? AS NUMERIC(18,4)), ?, ?)
                """

                results = []
                idtipomov = 6
                for it in normalized:
                    pid = it['idproduto']
                    delta = float(it['delta'])
                    mot = it.get('motivo') or motivo_geral

                    # pegar descricao do produto
                    cur.execute("SELECT TRIM(DESCRICAO) FROM TESTPRODUTO WHERE IDPRODUTO = CAST(? AS INTEGER)", (pid,))
                    rr = cur.fetchone()
                    prod_name = (rr[0] or '').strip() if rr and rr[0] else ''

                    # FORÇAR: descrição do movimento = nome do produto (obrigatório)
                    if not prod_name:
                        # falha clara para evitar inserir movimento sem descrição do produto
                        raise RuntimeError(f"Descrição do produto não encontrada para idproduto {pid} — descrição é obrigatória.")
                    descricao = prod_name[:250]

                    params = [
                        empresa, next_idmov, idtipomov, pid, pid,
                        idalmox, idinventario, delta, delta, 1.0, '0', descricao
                    ]
                    try:
                        cur.execute(insert_sql, tuple(params))
                    except Exception as ie:
                        # se conflito de PK, recalcular e tentar novamente (fatal aqui)
                        msgie = str(ie).upper()
                        if 'UNIQUE' in msgie or 'CONSTRAINT' in msgie or '-803' in msgie or 'DUPLICAT' in msgie:
                            con.rollback()
                            cur.close()
                            raise RuntimeError("Conflito ao inserir movimento em lote; tente novamente.")
                        else:
                            raise

                    # incrementar idmov para próximo item
                    next_idmov += 1

                    # após inserir, ler saldo para este produto FILTRANDO PELO ALMOX CORRETO
                    cur.execute(
                        "SELECT COALESCE(ESTDISPONIVEL,0) FROM TESTPRODUTOESTOQUE "
                        "WHERE EMPRESA = CAST(? AS INTEGER) AND IDPRODUTOPRINCIPAL = CAST(? AS INTEGER) "
                        "AND COALESCE(IDALMOX,1) = CAST(? AS INTEGER)",
                        (empresa, pid, idalmox)
                    )
                    rb = cur.fetchone()
                    saldo = float(rb[0]) if rb and rb[0] is not None else 0.0
                    results.append({'idproduto': pid, 'saldo': saldo})

                # commit final e retornar saldos
                con.commit()
                cur.close()
                return results

            except Exception as e:
                try:
                    con.rollback()
                except Exception:
                    pass
                try:
                    cur.close()
                except Exception:
                    pass
                last_exc = e
                msg = str(e).upper()
                if any(k in msg for k in ("DEAD", "LOCK", "TIMEOUT", "CONFLICT")):
                    time.sleep(retry_delay * attempt)
                    continue
                raise RuntimeError(f"Erro no ajuste em lote: {e}")

    raise RuntimeError(f"Falha ao ajustar estoque em lote: {last_exc}")


# ---------- Buscar Inventarios (lotes) ----------
def buscar_inventarios_TESTINVENTARIO(limit: int = 50, empresa: int | None = None):
    """
    Retorna uma lista dos últimos TESTINVENTARIO criados/efetivados.
    Cada item contém campos úteis para a checklist: empresa, idinventario, idalmox,
    usuario (label), situacao, obs, registrodata, registrohora e qtde_movimentos (tentativa).
    """
    # Tentamos selecionar colunas que algumas bases podem não ter (REGISTRODATA/REGISTROHORA).
    # Se a primeira query falhar por coluna desconhecida, faremos um fallback sem essas colunas.
    params = []
    sql_with_reg = (
        "SELECT EMPRESA, IDINVENTARIO, IDALMOX, COALESCE(USUARIO,'') AS USUARIO, "
        "COALESCE(SITUACAO,'') AS SITUACAO, COALESCE(OBS,'') AS OBS, "
        "COALESCE(REGISTRODATA,''), COALESCE(REGISTROHORA,'') "
        "FROM TESTINVENTARIO"
    )
    sql_without_reg = (
        "SELECT EMPRESA, IDINVENTARIO, IDALMOX, COALESCE(USUARIO,'') AS USUARIO, "
        "COALESCE(SITUACAO,'') AS SITUACAO, COALESCE(OBS,'') AS OBS "
        "FROM TESTINVENTARIO"
    )

    if empresa is not None:
        sql_with_reg += " WHERE EMPRESA = CAST(? AS INTEGER)"
        sql_without_reg += " WHERE EMPRESA = CAST(? AS INTEGER)"
        params.append(int(empresa))

    # Ordenação segura: se não houver registrodata/hora, usamos IDINVENTARIO desc
    sql_with_reg += " ORDER BY COALESCE(REGISTRODATA,'') DESC, COALESCE(REGISTROHORA,'') DESC"
    sql_without_reg += " ORDER BY IDINVENTARIO DESC"

    sql_with_reg += f" ROWS 1 TO {max(1,int(limit))}"
    sql_without_reg += f" ROWS 1 TO {max(1,int(limit))}"

    out = []
    with fb_connect() as con:
        cur = con.cursor()
        try:
            try:
                cur.execute(sql_with_reg, tuple(params))
            except Exception:
                # fallback sem colunas de registro
                cur.execute(sql_without_reg, tuple(params))
            rows = cur.fetchall()
            cols = [c[0].strip().upper() for c in cur.description]
        finally:
            try:
                cur.close()
            except Exception:
                pass

    for r in rows:
        d = dict(zip(cols, r))
        item = {
            "empresa": int(d.get("EMPRESA") or 0),
            "idinventario": int(d.get("IDINVENTARIO") or 0),
            "idalmox": int(d.get("IDALMOX") or 0),
            "usuario": (d.get("USUARIO") or "").strip(),
            "situacao": (d.get("SITUACAO") or "").strip(),
            "obs": (d.get("OBS") or "").strip(),
        }
        # Campos opcionais
        item["registrodata"] = (d.get("REGISTRODATA") or "").strip() if "REGISTRODATA" in d else ""
        item["registrohora"] = (d.get("REGISTROHORA") or "").strip() if "REGISTROHORA" in d else ""
        out.append(item)

    return out


def set_inventario_situacao(empresa, idinventario, situacao, usuario_label: str | None = None):
    """
    Atualiza a coluna SITUACAO de um registro em TESTINVENTARIO para o valor informado.
    Retorna True se afetou 1 linha, False caso contrário.
    """
    try:
        empresa = int(empresa)
        idinventario = int(idinventario)
    except Exception:
        raise RuntimeError("empresa ou idinventario inválido")

    with fb_connect() as con:
        cur = con.cursor()
        try:
            def _log_efetivacao(cur, empresa, idinventario):
                """Registra log com os movimentos do inventário efetivado."""
                try:
                    cur.execute(
                        """
                        SELECT M.IDPRODUTO,
                               COALESCE(P.DESCRICAO, M.DESCRICAO, '') AS DESCRICAO,
                               COALESCE(M.QTDE, 0) AS QTDE
                        FROM TESTPRODUTOMOVIMENTO M
                        LEFT JOIN TESTPRODUTO P
                               ON P.IDPRODUTO = M.IDPRODUTO
                              AND P.EMPRESA = M.EMPRESA
                        WHERE M.EMPRESA = CAST(? AS INTEGER)
                          AND M.IDINVENTARIO = CAST(? AS INTEGER)
                        ORDER BY M.IDMOVIMENTO
                        """,
                        (empresa, idinventario),
                    )
                    rows = cur.fetchall() or []
                except Exception as err:
                    logger.error("Falha ao buscar movimentos para log do inventario %s: %s", idinventario, err)
                    return

                ts = datetime.now().isoformat()
                for r in rows:
                    try:
                        pid = int(r[0]) if r[0] is not None else None
                    except Exception:
                        pid = None
                    descr = (r[1] or "").strip()
                    try:
                        qtde = float(r[2]) if r[2] is not None else 0.0
                    except Exception:
                        qtde = 0.0
                    logger.info(
                        "Inventario efetivado idinventario=%s idproduto=%s nome=\"%s\" quantidade=%s datahora=%s",
                        idinventario,
                        pid,
                        descr,
                        qtde,
                        ts,
                    )

            situacao_upper = str(situacao).upper()
            # Algumas bases podem ter a coluna SITUACAO. Tentamos atualizar.
            # Também atualizamos o campo USUARIO se existir e usuario_label for fornecido.
            # Preparamos SQL dinâmico para evitar erro quando coluna ausente.
            try:
                if usuario_label:
                    cur.execute("UPDATE TESTINVENTARIO SET SITUACAO = ?, USUARIO = ? WHERE EMPRESA = CAST(? AS INTEGER) AND IDINVENTARIO = CAST(? AS INTEGER)", (situacao, usuario_label, empresa, idinventario))
                else:
                    cur.execute("UPDATE TESTINVENTARIO SET SITUACAO = ? WHERE EMPRESA = CAST(? AS INTEGER) AND IDINVENTARIO = CAST(? AS INTEGER)", (situacao, empresa, idinventario))
            except Exception:
                # fallback: tentar apenas atualizar SITUACAO sem tocar USUARIO
                cur.execute("UPDATE TESTINVENTARIO SET SITUACAO = ? WHERE EMPRESA = CAST(? AS INTEGER) AND IDINVENTARIO = CAST(? AS INTEGER)", (situacao, empresa, idinventario))

            affected = cur.rowcount if hasattr(cur, 'rowcount') else None
            updated = (affected == 1) or (affected is None and True)
            con.commit()

            if updated and situacao_upper == 'EFETIVADO':
                try:
                    _log_efetivacao(cur, empresa, idinventario)
                except Exception as log_err:
                    logger.error("Falha ao registrar log de efetivacao do inventario %s: %s", idinventario, log_err)

            return updated
        finally:
            try:
                cur.close()
            except Exception:
                pass


def set_movimentos_movimenta(empresa, idinventario, mov_flag: str):
    """
    Atualiza a coluna MOVIMENTAESTOQUE em TESTPRODUTOMOVIMENTO para '1' ou '0'
    para todos os movimentos do inventário informado.
    Retorna o número de linhas afetadas (se disponível) ou True/False.
    """
    try:
        empresa = int(empresa)
        idinventario = int(idinventario)
    except Exception:
        raise RuntimeError("empresa ou idinventario inválido")

    if str(mov_flag) not in ('0', '1'):
        raise RuntimeError("mov_flag deve ser '0' ou '1'")

    with fb_connect() as con:
        cur = con.cursor()
        try:
            cur.execute("UPDATE TESTPRODUTOMOVIMENTO SET MOVIMENTAESTOQUE = ? WHERE EMPRESA = CAST(? AS INTEGER) AND IDINVENTARIO = CAST(? AS INTEGER)", (mov_flag, empresa, idinventario))
            affected = cur.rowcount if hasattr(cur, 'rowcount') else None
            con.commit()
            return (affected if affected is not None else True)
        finally:
            try:
                cur.close()
            except Exception:
                pass


def buscar_movimentos_por_inventario(empresa, idinventario):
    """
    Retorna lista de movimentos pertencentes ao inventario informado.
    Cada item: { idmovimento, idproduto, descricao, qtde, estdisponivel, movimentaestoque }
    """
    sql = "SELECT IDMOVIMENTO, IDPRODUTO, DESCRICAO, QTDE, ESTDISPONIVEL, MOVIMENTAESTOQUE FROM TESTPRODUTOMOVIMENTO WHERE EMPRESA = ? AND IDINVENTARIO = ? ORDER BY IDMOVIMENTO"
    out = []
    with fb_connect() as con:
        cur = con.cursor()
        try:
            cur.execute(sql, (empresa, idinventario))
            rows = cur.fetchall()
            cols = [c[0].strip().upper() for c in cur.description]
            for r in rows:
                d = dict(zip(cols, r))
                out.append({
                    'idmovimento': d.get('IDMOVIMENTO'),
                    'idproduto': d.get('IDPRODUTO'),
                    'descricao': (d.get('DESCRICAO') or '').strip(),
                    'qtde': float(d.get('QTDE') or 0),
                    'estdisponivel': float(d.get('ESTDISPONIVEL') or 0),
                    'movimentaestoque': d.get('MOVIMENTAESTOQUE')
                })
        finally:
            try: cur.close()
            except: pass
    return out


def buscar_estoque_por_produto(empresa, idproduto):
    """
    Retorna linhas da tabela TESTPRODUTOESTOQUE para o produto informado.
    Cada item contém: idalmox, estdisponivel, estoqueinicial, estreservado, estpedido, endereco
    """
    try:
        empresa = int(empresa)
        idproduto = int(idproduto)
    except Exception:
        raise RuntimeError("empresa ou idproduto inválido")

    sql = (
        "SELECT IDALMOX, ESTDISPONIVEL, ESTOQUEINICIAL, ESTRESERVADO, ESTPEDIDO, ENDERECO "
        "FROM TESTPRODUTOESTOQUE WHERE EMPRESA = CAST(? AS INTEGER) AND IDPRODUTOPRINCIPAL = CAST(? AS INTEGER)"
    )
    out = []
    with fb_connect() as con:
        cur = con.cursor()
        try:
            cur.execute(sql, (empresa, idproduto))
            rows = cur.fetchall()
            cols = [c[0].strip().upper() for c in cur.description]
            for r in rows:
                d = dict(zip(cols, r))
                out.append({
                    'idalmox': int(d.get('IDALMOX') or 0),
                    'estdisponivel': float(d.get('ESTDISPONIVEL') or 0),
                    'estoqueinicial': float(d.get('ESTOQUEINICIAL') or 0) if 'ESTOQUEINICIAL' in d else None,
                    'estreservado': float(d.get('ESTRESERVADO') or 0) if 'ESTRESERVADO' in d else None,
                    'estpedido': float(d.get('ESTPEDIDO') or 0) if 'ESTPEDIDO' in d else None,
                    'endereco': (d.get('ENDERECO') or '').strip() if 'ENDERECO' in d else ''
                })
        finally:
            try: cur.close()
            except: pass
    return out


def obter_saldo_provisorio(empresa, idproduto, idalmox=1):
    """
    Retorna um dicionário com o estoque atual, pendentes (movimentos não efetivados) e
    o saldo provisorio (atual + pendentes) por almoxarifado e total.

    idalmox pode ser int ou lista/tuple.
    """
    try:
        empresa = int(empresa)
        idproduto = int(idproduto)
    except Exception:
        raise RuntimeError("empresa ou idproduto inválido")

    # montar filtro para almox
    almox_list = None
    params = [empresa, idproduto]
    if isinstance(idalmox, (list, tuple)):
        almox_list = [int(a) for a in idalmox]
        placeholders = ",".join(["?" for _ in almox_list])
        sql_curr = f"SELECT IDALMOX, COALESCE(ESTDISPONIVEL,0) FROM TESTPRODUTOESTOQUE WHERE EMPRESA = CAST(? AS INTEGER) AND IDPRODUTOPRINCIPAL = CAST(? AS INTEGER) AND IDALMOX IN ({placeholders})"
        params = [empresa, idproduto] + almox_list
    else:
        sql_curr = "SELECT IDALMOX, COALESCE(ESTDISPONIVEL,0) FROM TESTPRODUTOESTOQUE WHERE EMPRESA = CAST(? AS INTEGER) AND IDPRODUTOPRINCIPAL = CAST(? AS INTEGER) AND IDALMOX = CAST(? AS INTEGER)"
        params = [empresa, idproduto, int(idalmox)]

    curr_by = {}
    with fb_connect() as con:
        cur = con.cursor()
        try:
            cur.execute(sql_curr, tuple(params))
            rows = cur.fetchall()
            for r in rows:
                aid = int(r[0])
                val = float(r[1]) if r[1] is not None else 0.0
                curr_by[str(aid)] = val
        finally:
            try: cur.close()
            except: pass

    # buscar movimentos pendentes (MOVIMENTAESTOQUE = '0') que pertencem a inventarios ABERTOS
    # join com TESTINVENTARIO para checar SITUACAO = 'ABERTO'
    pending_by = {}
    with fb_connect() as con:
        cur = con.cursor()
        try:
            if almox_list is not None:
                placeholders = ",".join(["?" for _ in almox_list])
                sql_pend = f"""
                    SELECT M.IDALMOX, COALESCE(SUM(M.QTDE),0)
                    FROM TESTPRODUTOMOVIMENTO M
                    JOIN TESTINVENTARIO I ON I.IDINVENTARIO = M.IDINVENTARIO AND I.EMPRESA = M.EMPRESA
                    WHERE M.EMPRESA = CAST(? AS INTEGER)
                      AND M.IDPRODUTO = CAST(? AS INTEGER)
                      AND COALESCE(M.MOVIMENTAESTOQUE,'0') = '0'
                      AND COALESCE(I.SITUACAO,'') = 'ABERTO'
                      AND M.IDALMOX IN ({placeholders})
                    GROUP BY M.IDALMOX
                """
                params2 = [empresa, idproduto] + almox_list
                cur.execute(sql_pend, tuple(params2))
            else:
                sql_pend = """
                    SELECT M.IDALMOX, COALESCE(SUM(M.QTDE),0)
                    FROM TESTPRODUTOMOVIMENTO M
                    JOIN TESTINVENTARIO I ON I.IDINVENTARIO = M.IDINVENTARIO AND I.EMPRESA = M.EMPRESA
                    WHERE M.EMPRESA = CAST(? AS INTEGER)
                      AND M.IDPRODUTO = CAST(? AS INTEGER)
                      AND COALESCE(M.MOVIMENTAESTOQUE,'0') = '0'
                      AND COALESCE(I.SITUACAO,'') = 'ABERTO'
                      AND M.IDALMOX = CAST(? AS INTEGER)
                    GROUP BY M.IDALMOX
                """
                cur.execute(sql_pend, (empresa, idproduto, int(idalmox)))
            rows = cur.fetchall()
            for r in rows:
                aid = int(r[0])
                val = float(r[1]) if r[1] is not None else 0.0
                pending_by[str(aid)] = val
        finally:
            try: cur.close()
            except: pass

    # combinar
    keys = set(list(curr_by.keys()) + list(pending_by.keys()))
    prov_by = {}
    total_curr = 0.0
    total_pending = 0.0
    for k in keys:
        c = curr_by.get(k, 0.0)
        p = pending_by.get(k, 0.0)
        prov = c + p
        prov_by[k] = prov
        total_curr += c
        total_pending += p

    return {
        'empresa': int(empresa),
        'idproduto': int(idproduto),
        'current_total': total_curr,
        'pending_total': total_pending,
        'provisional_total': total_curr + total_pending,
        'current_by_almox': curr_by,
        'pending_by_almox': pending_by,
        'provisional_by_almox': prov_by,
    }


def atualizar_movimento_TESTPRODUTOMOVIMENTO(empresa, idinventario, idmovimento, nova_qtde):
    """Atualiza a QTDE (e, quando disponível, ESTDISPONIVEL) de um movimento específico."""
    try:
        valor = float(nova_qtde)
    except (TypeError, ValueError):
        raise RuntimeError("Quantidade inválida para atualização do movimento")

    sql_full = (
        "UPDATE TESTPRODUTOMOVIMENTO SET QTDE = CAST(? AS NUMERIC(18,4)), "
        "ESTDISPONIVEL = CAST(? AS NUMERIC(18,4)) "
        "WHERE EMPRESA = CAST(? AS INTEGER) AND IDINVENTARIO = CAST(? AS INTEGER) "
        "AND IDMOVIMENTO = CAST(? AS INTEGER)"
    )
    sql_fallback = (
        "UPDATE TESTPRODUTOMOVIMENTO SET QTDE = CAST(? AS NUMERIC(18,4)) "
        "WHERE EMPRESA = CAST(? AS INTEGER) AND IDINVENTARIO = CAST(? AS INTEGER) "
        "AND IDMOVIMENTO = CAST(? AS INTEGER)"
    )

    with fb_connect() as con:
        cur = con.cursor()
        try:
            try:
                cur.execute(sql_full, (valor, valor, empresa, idinventario, idmovimento))
            except Exception:
                cur.execute(sql_fallback, (valor, empresa, idinventario, idmovimento))
            con.commit()
            return cur.rowcount > 0
        finally:
            try:
                cur.close()
            except Exception:
                pass


def deletar_movimento_TESTPRODUTOMOVIMENTO(empresa, idinventario, idmovimento):
    """Remove um movimento do inventário. Retorna True se uma linha foi deletada."""
    sql = "DELETE FROM TESTPRODUTOMOVIMENTO WHERE EMPRESA = CAST(? AS INTEGER) AND IDINVENTARIO = CAST(? AS INTEGER) AND IDMOVIMENTO = CAST(? AS INTEGER)"
    with fb_connect() as con:
        cur = con.cursor()
        try:
            cur.execute(sql, (empresa, idinventario, idmovimento))
            con.commit()
            return cur.rowcount > 0
        finally:
            try: cur.close()
            except: pass
