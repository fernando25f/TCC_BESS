import unittest
import tempfile
import shutil
from typing import Dict, Any

from src.simulation.config import SimulationConfig
from src.simulation.core.circuit import CircuitManager
from src.simulation.core.engine import ScenarioResult
from src.simulation.core.stats import ElementStats
from src.simulation.bess.sizing import BESSSizer
from src.simulation.exceptions import ConfigurationError


class TestBESSSizing(unittest.TestCase):
    """Testes unitários para o dimensionamento desacoplado de BESS (TRAFO_AT, ALIMENTADOR e TRAFOS_BT)."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.config = SimulationConfig(
            diretorio_raiz=self.temp_dir,
            escopo="SUBESTACAO",
            passos_simulacao=96,
            passo_minutos=15
        )

        self.circuit = CircuitManager.__new__(CircuitManager)
        self.circuit.config = self.config
        self.circuit.todos_trafos_subestacao_info = {
            "GOL-S-TRF-TR1": {"identificador": "TR1", "barra_secundaria": "SEC_TR1", "pot_nom_mva": 50.0},
            "GOL-S-TRF-TR2": {"identificador": "TR2", "barra_secundaria": "SEC_TR2", "pot_nom_mva": 50.0}
        }
        self.circuit.trafos_subestacao_info = self.circuit.todos_trafos_subestacao_info
        self.circuit.trafo_sec_bus = {
            "GOL-S-TRF-TR1": "SEC_TR1",
            "GOL-S-TRF-TR2": "SEC_TR2"
        }
        self.circuit.dict_ctmt_info = {
            "5001996": {
                "nome": "GOIANIA LESTE-17",
                "pac_ini": "BARRA_PAC_MT",
                "arquivo_dss": "Linhas_5001996.dss",
                "trafo": "GOL-S-TRF-TR1"
            }
        }
        self.circuit.todos_ctmt_info = self.circuit.dict_ctmt_info

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_validacao_config_bess_alocacao(self) -> None:
        """Garante validação estrita da alocação de BESS."""
        with self.assertRaises(ConfigurationError):
            SimulationConfig(diretorio_raiz=self.temp_dir, bess_alocacao="INVALIDO")

        cfg_tr = SimulationConfig(diretorio_raiz=self.temp_dir, bess_alocacao="TRAFO_AT")
        self.assertEqual(cfg_tr.bess_alocacao, "TRAFO_AT")

    def test_dimensionamento_trafo_at_especifico(self) -> None:
        """Valida alocação de BESS em um Trafo AT específico (ex: TR2)."""
        self.config.bess_alocacao = "TRAFO_AT"
        self.config.bess_alvo = "TR2"

        # Curva de 96 passos com reversão de -5000 kW (5 MW) durante 4 passos de 15 min (1h = 5000 kWh = 5 MWh)
        curva_tr2 = [1000.0] * 96
        for i in range(40, 44):
            curva_tr2[i] = -5000.0

        res_gd = ScenarioResult(
            nome_cenario="com_gd",
            curva_subestacao_kw=[2000.0] * 96,
            perfil_p_trafos_at={
                "GOL-S-TRF-TR1": [1000.0] * 96,  # Sem reversão
                "GOL-S-TRF-TR2": curva_tr2       # Com reversão
            },
            perfil_v_trafos_at={},
            dados_trafos_at={},
            dados_ctmt={},
            p_max_se_kw=2000.0,
            hora_pico_se="20:00",
            energia_total_se_mwh=10.0,
            trafos_sobrecarregados=set(),
            registros_sobrecarga=[],
            convergiu_todas=True,
            passos_divergentes=[],
            tempo_segundos=0.1
        )

        comandos, regras = BESSSizer.dimensionar(res_gd, self.config, self.circuit)

        self.assertEqual(len(comandos), 1)
        self.assertIn("New Storage.BESS_TR2", comandos[0])
        self.assertIn("Bus1=SEC_TR2", comandos[0])
        self.assertIn("kV=13.8", comandos[0])
        # Inversor = 5000 * 1.05 = 5250 kW
        self.assertIn("kWrated=5250.0", comandos[0])
        # Energia = 4 passos * 5000 * 0.25 h = 5000.0 kWh
        self.assertIn("kWhrated=5000.0", comandos[0])

        self.assertIn("BESS_TR2", regras)
        self.assertEqual(regras["BESS_TR2"]["monitor"], "Transformer.GOL-S-TRF-TR2")

    def test_dimensionamento_trafo_at_auto(self) -> None:
        """Valida alocação de BESS automática para todos os Trafos AT com fluxo reverso."""
        self.config.bess_alocacao = "TRAFO_AT"
        self.config.bess_alvo = "AUTO"

        curva_rev = [-2000.0 if (40 <= i <= 43) else 500.0 for i in range(96)]

        res_gd = ScenarioResult(
            nome_cenario="com_gd",
            curva_subestacao_kw=[1000.0] * 96,
            perfil_p_trafos_at={
                "GOL-S-TRF-TR1": curva_rev,  # Tem reversão
                "GOL-S-TRF-TR2": [500.0] * 96  # Não tem reversão
            },
            perfil_v_trafos_at={},
            dados_trafos_at={},
            dados_ctmt={},
            p_max_se_kw=1000.0,
            hora_pico_se="20:00",
            energia_total_se_mwh=5.0,
            trafos_sobrecarregados=set(),
            registros_sobrecarga=[],
            convergiu_todas=True,
            passos_divergentes=[],
            tempo_segundos=0.1
        )

        comandos, regras = BESSSizer.dimensionar(res_gd, self.config, self.circuit)

        # Apenas TR1 deve receber BESS
        self.assertEqual(len(comandos), 1)
        self.assertIn("New Storage.BESS_TR1", comandos[0])

    def test_dimensionamento_alimentador(self) -> None:
        """Garante dimensionamento de BESS na cabeceira de Média Tensão do alimentador."""
        self.config.bess_alocacao = "ALIMENTADOR"
        self.config.bess_alvo = "5001996"

        curva_reversa = [500.0] * 96
        for i in range(40, 44):
            curva_reversa[i] = -1000.0

        res_gd = ScenarioResult(
            nome_cenario="com_gd",
            curva_subestacao_kw=curva_reversa,
            perfil_p_trafos_at={},
            perfil_v_trafos_at={},
            dados_trafos_at={},
            dados_ctmt={
                "5001996": ElementStats(curva_p_kw=curva_reversa, p_max_kw=500.0)
            },
            p_max_se_kw=500.0,
            hora_pico_se="20:00",
            energia_total_se_mwh=10.0,
            trafos_sobrecarregados=set(),
            registros_sobrecarga=[],
            convergiu_todas=True,
            passos_divergentes=[],
            tempo_segundos=0.1,
            info_sobrecarga={"cod_alimentador": "5001996", "modo": "MT_FEEDER"}
        )

        comandos, regras = BESSSizer.dimensionar(res_gd, self.config, self.circuit)

        self.assertEqual(len(comandos), 1)
        self.assertIn("New Storage.BESS_CTMT_5001996", comandos[0])
        self.assertIn("Bus1=BARRA_PAC_MT", comandos[0])
        self.assertIn("kWrated=1050.0", comandos[0])
        self.assertIn("kWhrated=1000.0", comandos[0])

    def test_dimensionamento_trafos_bt(self) -> None:
        """Garante dimensionamento nos secundários dos transformadores de distribuição."""
        self.config.bess_alocacao = "TRAFOS_BT"
        self.config.bess_alvo = "AUTO"

        curva_tr = [30.0] * 96
        curva_tr[45] = -120.0
        curva_tr[46] = -120.0

        res_gd = ScenarioResult(
            nome_cenario="com_gd",
            curva_subestacao_kw=[100.0] * 96,
            perfil_p_trafos_at={},
            perfil_v_trafos_at={},
            dados_trafos_at={},
            dados_ctmt={},
            p_max_se_kw=100.0,
            hora_pico_se="20:00",
            energia_total_se_mwh=2.4,
            trafos_sobrecarregados=set(),
            registros_sobrecarga=[],
            convergiu_todas=True,
            passos_divergentes=[],
            tempo_segundos=0.1,
            curvas_trafos_bt={
                "UNTRMT_TESTE": {
                    "curva_p_kw": curva_tr,
                    "kva_nom": 150.0,
                    "barra_bt": "BARRA_SEC_BT"
                }
            }
        )

        comandos, regras = BESSSizer.dimensionar(res_gd, self.config, self.circuit)

        self.assertEqual(len(comandos), 1)
        self.assertIn("New Storage.BESS_UNTRMT_TESTE", comandos[0])
        self.assertIn("Bus1=BARRA_SEC_BT", comandos[0])
        self.assertIn("kWrated=126.0", comandos[0])
        self.assertIn("kWhrated=60.0", comandos[0])


if __name__ == "__main__":
    unittest.main()
