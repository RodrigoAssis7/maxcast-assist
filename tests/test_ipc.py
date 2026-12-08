import json
import unittest

from app.client.ipc import interpretar_evento, EventoIPC


class TestIPC(unittest.TestCase):

    def test_evento_valido(self):
        mensagem = json.dumps({
            "event": "connected",
            "connection_id": 123
        })

        resultado = interpretar_evento(mensagem)

        self.assertEqual(
            resultado,
            EventoIPC("connected", 123)
        )

    def test_evento_nao_permitido(self):
        mensagem = json.dumps({
            "event": "evento_invalido",
            "connection_id": 123
        })

        with self.assertRaises(ValueError):
            interpretar_evento(mensagem)

    def test_identificador_invalido(self):
        mensagem = json.dumps({
            "event": "connected",
            "connection_id": -1
        })

        with self.assertRaises(ValueError):
            interpretar_evento(mensagem)

    def test_json_malformado(self):
        with self.assertRaises(ValueError):
            interpretar_evento("{json invalido")

    def test_mensagem_excedendo_limite(self):
        mensagem = " " * 4097

        with self.assertRaises(ValueError):
            interpretar_evento(mensagem)


if __name__ == "__main__":
    unittest.main()
