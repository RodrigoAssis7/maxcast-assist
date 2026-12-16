
import tempfile
import unittest
from pathlib import Path

from app.data.atendimentos import BancoAtendimentos


class TestBancoAtendimentos(unittest.TestCase):

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.caminho = Path(self.tempdir.name) / "teste.db"
        self.banco = BancoAtendimentos(self.caminho)

    def tearDown(self):
        self.tempdir.cleanup()

    def test_iniciar_atendimento(self):
        self.banco.iniciar_atendimento(
            100, "123456789", "Computador cliente"
        )

        registros = self.banco.listar_em_andamento()

        self.assertEqual(len(registros), 1)
        self.assertEqual(registros[0]["peer_id"], "123456789")
        self.assertEqual(registros[0]["status"], "em_andamento")

    def test_nao_duplica_sessao_ativa(self):
        primeiro = self.banco.iniciar_atendimento(100, "123456")
        segundo = self.banco.iniciar_atendimento(100, "123456")

        self.assertEqual(primeiro, segundo)
        self.assertEqual(len(self.banco.listar_em_andamento()), 1)

    def test_multiplas_sessoes(self):
        self.banco.iniciar_atendimento(100, "111111")
        self.banco.iniciar_atendimento(200, "222222")

        self.assertEqual(len(self.banco.listar_em_andamento()), 2)

    def test_finalizar_atendimento(self):
        self.banco.iniciar_atendimento(100, "123456")

        resultado = self.banco.finalizar_atendimento(100)

        self.assertTrue(resultado)
        self.assertEqual(len(self.banco.listar_em_andamento()), 0)

        registro = self.banco.listar_atendimentos()[0]
        self.assertEqual(registro["status"], "finalizado")
        self.assertIsNotNone(registro["fim"])
        self.assertIsNotNone(registro["duracao_segundos"])

    def test_finalizar_sessao_inexistente(self):
        resultado = self.banco.finalizar_atendimento(999)

        self.assertFalse(resultado)

    def test_recuperar_atendimento_interrompido(self):
        self.banco.iniciar_atendimento(100, "123456")

        novo_banco = BancoAtendimentos(self.caminho)

        registros = novo_banco.listar_atendimentos()

        self.assertEqual(registros[0]["status"], "interrompido")
        self.assertIsNotNone(registros[0]["fim"])


if __name__ == "__main__":
    unittest.main()
