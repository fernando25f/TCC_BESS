"""
Script paralelo para estudo de sensibilidade do Fator de Demanda (FD: 8%, 9%, 10%, 11% e 12%)
no cenário padrão (sem GD e sem BESS) da Subestação Goiânia Leste.
"""
from __future__ import annotations
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from typing import Dict, Sequence, Tuple
import pandas as pd

from src.simulation.analysis.metrics import MetricsAnalyzer
from src.simulation.config import SimulationConfig
from src.simulation.core.circuit import CircuitManager
from src.simulation.core.engine import ScenarioResult, SimulationEngine
from src.simulation.scenarios.base import Scenario
from src.simulation.scenarios.standard import DisableDistributedGenerationComponent
from src.simulation.visualization.plots import Plotter

FATORES_FD_PADRAO: Tuple[float, ...] = (0.08, 0.09, 0.10, 0.11, 0.12)


def _simular_fd_isolado(parametros: Tuple[float, str, str, bool]) -> Tuple[str, ScenarioResult]:
    """Executa 1 fator de demanda em processo isolado para garantir Singleton Safety no OpenDSS."""
    fd, escopo, alvo, controle_tap_ativo = parametros
    rotulo = f"FD = {fd * 100:.0f}%"

    config = SimulationConfig(
        escopo=escopo,
        alvo=alvo,
        controle_tap_ativo=controle_tap_ativo,
        gd_ativa=False,
        sobrecarga_solar_ativa=False,
        bess_ativo=False,
        fator_demanda=fd,
    )
    circuit = CircuitManager(config)
    engine = SimulationEngine(circuit, config)

    # Nome distinto de 'padrao' omite a sonda de tensão barra-a-barra (VoltageProbe),
    # acelerando a extração da curva de potência ativa da subestação.
    cenario = Scenario(
        nome=rotulo,
        components=[DisableDistributedGenerationComponent()],
    )
    resultado = engine.run_scenario(cenario)
    return rotulo, resultado


def salvar_curvas_fd_csv(resultados_fd: Dict[str, ScenarioResult], config: SimulationConfig) -> str:
    """Exporta as curvas horárias (kW) de cada FD em CSV para permitir re-plotagem instantânea."""
    dados = {"hora": config.vetor_tempo_horas}
    for rotulo, res in resultados_fd.items():
        dados[rotulo] = res.curva_subestacao_kw[: len(config.vetor_tempo_horas)]
    df_curvas = pd.DataFrame(dados)
    arq_curvas = config.obter_caminho_saida(
        config.pasta_log_relatorios, "curvas_sensibilidade_fd", "csv"
    )
    df_curvas.to_csv(arq_curvas, index=False, sep=";", encoding="utf-8")
    return arq_curvas


def replotar_sensibilidade_fd_do_cache(escopo: str = "SUBESTACAO", alvo: str = "") -> None:
    """Re-gera o gráfico de sensibilidade FD a partir dos dados já salvos, sem re-simular o OpenDSS."""
    config = SimulationConfig(escopo=escopo, alvo=alvo, gd_ativa=False)
    arq_resumo = os.path.join(config.pasta_log_relatorios, "resumo_sensibilidade_fd.csv")
    arq_curvas = os.path.join(config.pasta_log_relatorios, "curvas_sensibilidade_fd.csv")
    arq_svg = os.path.join(config.pasta_graf_subestacao, "sensibilidade_fd_subestacao_24h.svg")

    df_res = pd.read_csv(arq_resumo, sep=";")
    rotulos = [f"FD = {fd * 100:.0f}%" for fd in FATORES_FD_PADRAO]

    if not os.path.exists(arq_curvas) and os.path.exists(arq_svg):
        with open(arq_svg, "r", encoding="utf-8") as f_svg:
            svg = f_svg.read()
        y0, y200 = 373.975299, 76.011228
        escala = (y0 - y200) / 200.0
        line_ids = ["line2d_59", "line2d_60", "line2d_61", "line2d_62", "line2d_63"]
        dados_curvas = {"hora": config.vetor_tempo_horas}
        for rot, lid in zip(rotulos, line_ids):
            bloco = re.search(rf'id="{lid}".*?d="(.*?)"', svg, re.S)
            if bloco:
                pts = re.findall(r"[ML]\s+([0-9.]+)\s+([0-9.]+)", bloco.group(1))
                dados_curvas[rot] = [round((y0 - float(y)) / escala * 1000.0, 3) for _, y in pts]
        pd.DataFrame(dados_curvas).to_csv(arq_curvas, index=False, sep=";", encoding="utf-8")

    df_curvas = pd.read_csv(arq_curvas, sep=";")
    resultados_fd: Dict[str, ScenarioResult] = {}
    for idx, rot in enumerate(rotulos):
        curva_kw = df_curvas[rot].astype(float).tolist()
        resultados_fd[rot] = ScenarioResult(
            nome_cenario=rot,
            curva_subestacao_kw=curva_kw,
            perfil_p_trafos_at={},
            perfil_v_trafos_at={},
            dados_trafos_at={},
            dados_ctmt={},
            p_max_se_kw=float(df_res.loc[idx, "Pico_SE_MW"]) * 1000.0,
            hora_pico_se=str(df_res.loc[idx, "Hora_Pico"]),
            energia_total_se_mwh=float(df_res.loc[idx, "Energia_Total_MWh"]),
            trafos_sobrecarregados=set(),
            registros_sobrecarga=[],
            convergiu_todas=True,
            passos_divergentes=[],
            tempo_segundos=float(df_res.loc[idx, "Tempo_s"]),
        )

    Plotter.plot_sensibilidade_fd(resultados_fd, config)


def executar_estudo_sensibilidade_fd(
    fatores_fd: Sequence[float] = FATORES_FD_PADRAO,
    escopo: str = "SUBESTACAO",
    alvo: str = "",
    controle_tap_ativo: bool = False,
    paralelo: bool = True,
) -> Dict[str, ScenarioResult]:
    """Orquestra a simulação para múltiplos valores de FD, exporta resumo CSV e plota o comparativo 24h."""
    t_inicio = time.time()
    config_base = SimulationConfig(
        escopo=escopo,
        alvo=alvo,
        controle_tap_ativo=controle_tap_ativo,
        gd_ativa=False,
        sobrecarga_solar_ativa=False,
        bess_ativo=False,
    )
    config_base.criar_pastas_saida()

    tarefas = [(fd, escopo, alvo, controle_tap_ativo) for fd in fatores_fd]
    resultados_fd: Dict[str, ScenarioResult] = {}

    if paralelo and len(tarefas) > 1:
        max_workers = min(len(tarefas), os.cpu_count() or 1)
        print(
            f"[SENSIBILIDADE FD] Iniciando {len(tarefas)} simulações em paralelo "
            f"({max_workers} processos | Escopo: {escopo})..."
        )
        with ProcessPoolExecutor(max_workers=max_workers) as executor:
            for rotulo, res in executor.map(_simular_fd_isolado, tarefas):
                resultados_fd[rotulo] = res
    else:
        print(f"[SENSIBILIDADE FD] Iniciando {len(tarefas)} simulações sequenciais (Escopo: {escopo})...")
        for tarefa in tarefas:
            rotulo, res = _simular_fd_isolado(tarefa)
            resultados_fd[rotulo] = res

    df_resumo = MetricsAnalyzer.gerar_tabela_resumo_cenarios(resultados_fd)
    arq_csv = config_base.obter_caminho_saida(
        config_base.pasta_log_relatorios, "resumo_sensibilidade_fd", "csv"
    )
    df_resumo.to_csv(arq_csv, index=False, sep=";", encoding="utf-8")
    print(f"\n  [OK] Relatório de sensibilidade FD salvo: {config_base.relpath(arq_csv)}")

    arq_curvas = salvar_curvas_fd_csv(resultados_fd, config_base)
    print(f"  [OK] Curvas horárias salvas: {config_base.relpath(arq_curvas)}")

    Plotter.plot_sensibilidade_fd(resultados_fd, config_base)

    tempo_total = time.time() - t_inicio
    print(f"\nTEMPO TOTAL (SENSIBILIDADE FD): {int(tempo_total // 60)}m {tempo_total % 60:.2f}s\n")
    return resultados_fd


if __name__ == "__main__":
    if "--replot" in sys.argv:
        replotar_sensibilidade_fd_do_cache()
    else:
        executar_estudo_sensibilidade_fd()
