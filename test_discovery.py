import unittest
from discovery import discover
from uuid import UUID

def row(n, i):
    return dict(name="ACCESS-CUSTOMERS-"+n, uuid=str(UUID(int=i)))

class Tests(unittest.TestCase):
    def test_numeric(self):
        items=[row("01",1),row("09",9),row("10",10),row("100",100)]
        self.assertEqual(discover(items[::-1]),tuple(i["uuid"] for i in items))
    def test_exclude(self):
        self.assertEqual(discover([{"name":"ACCESS-BRIDGES"},{"name":"ACCESS-MINISHOP"},row("03-test",3)]),())
    def test_duplicate(self):
        with self.assertRaises(ValueError): discover([row("01",1),row("001",2)])
    def test_uuid(self):
        with self.assertRaises(ValueError): discover([row("01",1),row("02",1)])
    def test_unavailable(self):
        with self.assertRaises(ValueError): discover(None)
