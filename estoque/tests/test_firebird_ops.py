import unittest
from types import SimpleNamespace

import estoque.firebird_ops as fb_ops


class FakeCursor:
    def __init__(self):
        self._next = None
        self._rows = []
        self.description = [('IDPRODUTO',''),('DESCRICAO',''),('CODBARRAS',''),('PRECOVENDA','')]
    def execute(self, sql, params=None):
        s = sql.upper() if sql else ''
        # produto select
        if 'FROM TESTPRODUTO P' in s and 'WHERE P.IDPRODUTO' in s:
            # simulate product row
            self._next = (1, 'Produto Teste', '12345', 9.5)
            self.description = [('IDPRODUTO',),('DESCRICAO',),('CODBARRAS',),('PRECOVENDA',)]
        elif 'COALESCE(SUM(E.ESTDISPONIVEL)' in s:
            self._next = (5.0,)
            self.description = [('ESTDISPONIVEL',)]
        elif 'SELECT E.IDALMOX' in s:
            # breakdown
            self._rows = [(1, 2.0), (2, 3.0)]
            self.description = [('IDALMOX',),('ESTDISPONIVEL',)]
        elif 'COALESCE(E.ESTDISPONIVEL,0)' in s and 'FROM TESTPRODUTOESTOQUE E' in s:
            # single almox query
            self._next = (2.0,)
            self.description = [('ESTDISPONIVEL',)]
        else:
            self._next = None
            self._rows = []
    def fetchone(self):
        return self._next
    def fetchall(self):
        return self._rows
    def close(self):
        pass


class FakeConnection:
    def __init__(self):
        self._cur = FakeCursor()
    def cursor(self):
        return self._cur
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        return False


class TestFirebirdOps(unittest.TestCase):
    def setUp(self):
        # monkeypatch fb_connect in module
        self.orig_fb_connect = fb_ops.fb_connect
        fb_ops.fb_connect = lambda: FakeConnection()

    def tearDown(self):
        fb_ops.fb_connect = self.orig_fb_connect

    def test_obter_produto_com_estoque_single_almox(self):
        res = fb_ops.obter_produto_com_estoque(1, 1, 2)
        self.assertIsNotNone(res)
        self.assertEqual(res['idproduto'], 1)
        self.assertIn('estdisponivel', res)
        self.assertIn('estdisponivel_por_almox', res)
        # for single almox the breakdown should contain the key
        self.assertIn('2', res['estdisponivel_por_almox'])

    def test_obter_produto_com_estoque_multi_almox(self):
        res = fb_ops.obter_produto_com_estoque(1, 1, [1,2])
        self.assertIsNotNone(res)
        self.assertEqual(res['idproduto'], 1)
        # When requesting multiple almox, we no longer sum automatically;
        # estdisponivel_total should be None and breakdown must exist.
        self.assertIsNone(res.get('estdisponivel_total'))
        self.assertIn('1', res['estdisponivel_por_almox'])
        self.assertIn('2', res['estdisponivel_por_almox'])


if __name__ == '__main__':
    unittest.main()
