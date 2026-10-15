import os
import unittest
import tempfile
import shutil
from typing import Dict, Any
import pandas as pd

from src.simulation.config import SimulationConfig
from src.simulation.core.circuit import CircuitManager
from src.simulation.core.engine import ScenarioResult
from src.simulation.core.stats import ElementStats
from src.simulation.scenarios.solar_overload import SolarOverloadInjector
from src.simulation.analysis.exporter import ReportExporter
from src.simulation.exceptions import ConfigurationError, TransformerNotFoundError, FeederNotFoundError

class TestHierarchicalSolarOverload(unittest.TestCase):
    """Bateria de testes unitários para a sobrecarga solar hierárquica (Subestação, Trafo AT e CTMT)."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.config = SimulationConfig(
            diretorio_raiz=self.temp_dir,
            escopo="SUBESTACAO",
            passos_simulacao=96,
            passo_minutos=15
        )
        self.config.criar_pastas_saida()

        # Mock de CircuitManager com 2 trafos AT e 4 alimentadores distribuídos
        self.circuit = CircuitManager.__new__(CircuitManager)
        self.circuit.config = self.config
        self.circuit.trafos_subestacao = ["GOL-S-TRF-TR1", "GOL-S-TRF-TR2"]
        self.circuit.trafos_subestacao_info = {
            "GOL-S-TRF-TR1": {"identificador": "TR1", "pasta": "TR1", "pot_nom_mva": 50.0, "barra_secundaria": "SEC_TR1"},
            "GOL-S-TRF-TR2": {"identificador": "TR2", "pasta": "TR2", "pot_nom_mva": 50.0, "barra_secundaria": "SEC_TR2"}
        }
        self.circuit.todos_trafos_subestacao_info = self.circuit.trafos_subestacao_info

        self.circuit.dict_ctmt_info = {
            "5001001": {"nome": "ALIM_TR1_A", "trafo": "GOL-S-TRF-TR1", "pasta_tr": "TR1", "barra": "SEC_TR1"},
            "5001002": {"nome": "ALIM_TR1_B", "trafo": "GOL-S-TRF-TR1", "pasta_tr": "TR1", "barra": "SEC_TR1"},
            "5002001": {"nome": "ALIM_TR2_A", "trafo": "GOL-S-TRF-TR2", "pasta_tr": "TR2", "barra": "SEC_TR2"},
            "5002002": {"nome": "ALIM_TR2_B", "trafo": "GOL-S-TRF-TR2", "pasta_tr": "TR2", "barra": "SEC_TR2"}
        }
        self.circuit.todos_ctmt_info = self.circuit.dict_ctmt_info
        self.circuit.dict_trafos_por_alimentador = {
            "5001001": [("untrmt_01", 112.5, "SEC_B1"), ("untrmt_02", 75.0, "SEC_B2")],
            "5001002": [("untrmt_03", 150.0, "SEC_B3")],
            "5002001": [("untrmt_04", 112.5, "SEC_B4")],
            "5002002": [("untrmt_05", 225.0, "SEC_B5")]
        }

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_validacao_config_escopo_sobrecarga(self) -> None:
        """Garante que apenas escopos válidos de sobrecarga são aceitos."""
        with self.assertRaises(ConfigurationError):
            SimulationConfig(escopo_sobrecarga="INVALIDO")

    def test_validacao_config_modo_sobrecarga(self) -> None:
        """Garante que apenas MT_FEEDER e BT_DISTRIBUTION são aceitos e HYBRID é rejeitado."""
        # Sucesso
        SimulationConfig(diretorio_raiz=self.temp_dir, modo_sobrecarga="MT_FEEDER")
        SimulationConfig(diretorio_raiz=self.temp_dir, modo_sobrecarga="BT_DISTRIBUTION")

        # Falha com HYBRID ou inválido
        with self.assertRaises(ConfigurationError):
            SimulationConfig(diretorio_raiz=self.temp_dir, modo_sobrecarga="HYBRID")
        with self.assertRaises(ConfigurationError):
            SimulationConfig(diretorio_raiz=self.temp_dir, modo_sobrecarga="INVALIDO")

    def test_resolucao_sobrecarga_alimentador_individual(self) -> None:
        """Valida que escopo ALIMENTADOR resolve apenas o alimentador especificado."""
        self.config.escopo_sobrecarga = "ALIMENTADOR"
        self.config.alvo_sobrecarga = "5001001"

        alvos = SolarOverloadInjector.resolver_alimentadores_alvo(self.circuit, self.config)
        self.assertEqual(len(alvos), 1)
        self.assertEqual(alvos[0], ("5001001", "ALIM_TR1_A"))

    def test_resolucao_sobrecarga_trafo_at(self) -> None:
        """Valida que escopo TRAFO_AT resolve todos os CTMTs vinculados àquele trafo."""
        self.config.escopo_sobrecarga = "TRAFO_AT"
        self.config.alvo_sobrecarga = "TR1"

        alvos = SolarOverloadInjector.resolver_alimentadores_alvo(self.circuit, self.config)
        codigos = [c[0] for c in alvos]
        self.assertListEqual(sorted(codigos), ["5001001", "5001002"])

        # Testa para TR2
        self.config.alvo_sobrecarga = "TR2"
        alvos_tr2 = SolarOverloadInjector.resolver_alimentadores_alvo(self.circuit, self.config)
        codigos_tr2 = [c[0] for c in alvos_tr2]
        self.assertListEqual(sorted(codigos_tr2), ["5002001", "5002002"])

    def test_resolucao_sobrecarga_subestacao_completa(self) -> None:
        """Valida que escopo SUBESTACAO resolve todos os CTMTs da rede."""
        self.config.escopo_sobrecarga = "SUBESTACAO"

        alvos = SolarOverloadInjector.resolver_alimentadores_alvo(self.circuit, self.config)
        self.assertEqual(len(alvos), 4)
        codigos = [c[0] for c in alvos]
        self.assertSetEqual(set(codigos), {"5001001", "5001002", "5002001", "5002002"})

    def test_resolucao_sobrecarga_modo_auto(self) -> None:
        """Valida que o modo AUTO herda a configuração principal da simulação."""
        self.config.escopo = "TRAFO_AT"
        self.config.alvo = "TR1"
        self.config.escopo_sobrecarga = "AUTO"

        alvos = SolarOverloadInjector.resolver_alimentadores_alvo(self.circuit, self.config)
        codigos = [c[0] for c in alvos]
        self.assertListEqual(sorted(codigos), ["5001001", "5001002"])

    def test_falha_borda_trafo_inexistente(self) -> None:
        """Garante exceção clara quando o trafo AT especificado não existe."""
        self.config.escopo_sobrecarga = "TRAFO_AT"
        self.config.alvo_sobrecarga = "TR_INEXISTENTE"

        with self.assertRaises(TransformerNotFoundError):
            SolarOverloadInjector.resolver_alimentadores_alvo(self.circuit, self.config)

    def test_obter_trafos_alvo_bt_multiplos_alimentadores(self) -> None:
        """Garante que a seleção de trafos BT distribui adequadamente entre múltiplos CTMTs."""
        self.config.escopo_sobrecarga = "TRAFO_AT"
        self.config.alvo_sobrecarga = "TR1"
        self.config.modo_sobrecarga = "BT_DISTRIBUTION"

        trafos_bt = SolarOverloadInjector.obter_trafos_alvo_bt(self.circuit, self.config)
        nomes_bt = [t[0] for t in trafos_bt]
        self.assertIn("untrmt_01", nomes_bt)
        self.assertIn("untrmt_03", nomes_bt)

    def test_exportar_relatorio_dimensionamento_bess_multi_alimentador(self) -> None:
        """Garante que o relatório BESS gera uma linha para cada alimentador sobrecarregado."""
        curva_padrao = [1000.0] * 96
        curva_reversa = [-1500.0 if (40 <= i <= 60) else 1000.0 for i in range(96)]

        res_padrao = ScenarioResult(
            nome_cenario="padrao",
            curva_subestacao_kw=[2000.0] * 96,
            perfil_p_trafos_at={},
            perfil_v_trafos_at={},
            dados_trafos_at={},
            dados_ctmt={
                "5001001": ElementStats(curva_p_kw=curva_padrao, p_max_kw=1000.0),
                "5001002": ElementStats(curva_p_kw=curva_padrao, p_max_kw=1000.0)
            },
            p_max_se_kw=2000.0,
            hora_pico_se="12:00",
            energia_total_se_mwh=10.0,
            trafos_sobrecarregados=set(),
            registros_sobrecarga=[],
            convergiu_todas=True,
            passos_divergentes=[],
            tempo_segundos=0.1
        )

        res_gd = ScenarioResult(
            nome_cenario="com_gd",
            curva_subestacao_kw=[-1000.0] * 96,
            perfil_p_trafos_at={},
            perfil_v_trafos_at={},
            dados_trafos_at={},
            dados_ctmt={
                "5001001": ElementStats(curva_p_kw=curva_reversa, p_max_kw=1000.0),
                "5001002": ElementStats(curva_p_kw=curva_reversa, p_max_kw=1000.0)
            },
            p_max_se_kw=1000.0,
            hora_pico_se="12:00",
            energia_total_se_mwh=5.0,
            trafos_sobrecarregados=set(),
            registros_sobrecarga=[],
            convergiu_todas=True,
            passos_divergentes=[],
            tempo_segundos=0.1,
            info_sobrecarga={
                "escopo_sobrecarga": "TRAFO_AT",
                "alimentadores": ["5001001", "5001002"],
                "modo": "MT_FEEDER",
                "potencia_total_extra_kw": 5000.0,
                "plantas_injetadas": [
                    {"nome": "UFV_1", "kw": 2500.0, "alimentador": "5001001"},
                    {"nome": "UFV_2", "kw": 2500.0, "alimentador": "5001002"}
                ]
            }
        )

        resultados = {"padrao": res_padrao, "com_gd": res_gd}
        ReportExporter.exportar_relatorio_dimensionamento_bess(resultados, self.circuit, self.config)

        arq_csv = os.path.join(self.config.pasta_log_relatorios, "dimensionamento_bess_estresse.csv")
        self.assertTrue(os.path.exists(arq_csv))

        df_bess = pd.read_csv(arq_csv, sep=';')
        self.assertEqual(len(df_bess), 2)
        self.assertListEqual(list(df_bess['Alimentador_Alvo'].astype(str)), ["5001001", "5001002"])
        for _, row in df_bess.iterrows():
            self.assertGreater(row['Pico_Fluxo_Reverso_Disjuntor_MW'], 1.0)
            self.assertGreater(row['BESS_Capacidade_Armazenamento_MWh'], 0.0)

    def test_calcular_potencia_alvo_trafo_at(self) -> None:
        """Garante dimensionamento top-down baseado na capacidade nominal do Trafo AT (ex: 50 MVA * 1.5 = 75 MW)."""
        self.config.escopo_sobrecarga = "TRAFO_AT"
        self.config.alvo_sobrecarga = "TR1"
        self.config.fator_sobrecarga_alvo = 1.5

        pot_kw = SolarOverloadInjector.calcular_potencia_alvo_kw(self.circuit, self.config)
        self.assertEqual(pot_kw, 75000.0)

    def test_calcular_potencia_alvo_subestacao(self) -> None:
        """Garante dimensionamento top-down baseado na soma de capacidade de todos os Trafos AT (ex: 100 MVA * 1.5 = 150 MW)."""
        self.config.escopo_sobrecarga = "SUBESTACAO"
        self.config.fator_sobrecarga_alvo = 1.5

        pot_kw = SolarOverloadInjector.calcular_potencia_alvo_kw(self.circuit, self.config)
        self.assertEqual(pot_kw, 150000.0)

    def test_calcular_potencia_alvo_alimentador(self) -> None:
        """Garante dimensionamento do alimentador considerando fator de demanda de 0.6 sobre trafos MT/BT."""
        self.config.escopo_sobrecarga = "ALIMENTADOR"
        self.config.alvo_sobrecarga = "5001001"
        self.config.fator_sobrecarga_alvo = 1.5

        # 5001001 possui trafos somando 112.5 + 75.0 = 187.5 kVA
        # 187.5 * 0.6 * 1.5 = 168.75 kW
        pot_kw = SolarOverloadInjector.calcular_potencia_alvo_kw(self.circuit, self.config)
        self.assertAlmostEqual(pot_kw, 168.75, places=2)

if __name__ == "__main__":
    unittest.main()
