import opendssdirect as dss
from typing import Dict, Any, Optional

from src.simulation.core.circuit import CircuitManager
from src.simulation.config import SimulationConfig
from src.simulation.core.hooks.base import SimulationController

class BESSRealTimeController(SimulationController):
    """
    Controlador em Malha Fechada (Real-Time) para Sistemas de Armazenamento por Baterias (BESS).
    
    Convenção de Sinais no OpenDSS:
    - Monitor (Terminal 1 de Transformador ou Linha):
        * P > 0: Fluxo direto (da fonte/subestação em direção à carga).
        * P < 0: Fluxo reverso (da geração distribuída em direção à barra/subestação).
    - Atuação no elemento Storage:
        * state=CHARGING (%Charge): BESS atua como carga ativa (+kW absorvido da rede para anular P < 0).
        * state=DISCHARGING (%Discharge): BESS atua como gerador (-kW injetado na rede para aliviar P > 0).
        * state=IDLING: BESS desconectado/flutuando sem troca líquida de potência ativa.
    """
    
    def __init__(self, regras_bess: Dict[str, Dict[str, Any]]) -> None:
        """
        regras_bess: Dict mapeando nome do Storage para suas regras.
        Ex: {
            "BESS_TR1": {
                "monitor": "Transformer.TR1",
                "limite_reverso_kw": -100.0,
                "limite_pico_kw": 500.0,
                "kw_rated": 250.0
            }
        }
        """
        self.regras_bess = regras_bess
        self.config: Optional[SimulationConfig] = None
        self.circuit: Optional[CircuitManager] = None

    def setup(self, circuit: CircuitManager, config: SimulationConfig) -> None:
        self.circuit = circuit
        self.config = config
        
        # Garante que as baterias iniciem com 10% de carga e estado IDLING
        for nome_bess in self.regras_bess.keys():
            dss.Command(f"edit Storage.{nome_bess} %stored=10 state=IDLING")

    def prepare_measurement(self) -> None:
        """Coloca o BESS em IDLING para ler a rede em seu estado natural."""
        for nome_bess in self.regras_bess.keys():
            dss.Command(f"edit Storage.{nome_bess} state=IDLING")

    def actuate(self, passo: int, hora_str: str) -> None:
        partes = hora_str.split(":")
        h = int(partes[0])
        m = int(partes[1]) if len(partes) > 1 else 0
        
        for nome_bess, regras in self.regras_bess.items():
            elemento_monitor = regras["monitor"]
            lim_reverso = regras["limite_reverso_kw"]
            lim_pico = regras["limite_pico_kw"]
            inversor_kw = regras["kw_rated"]
            
            # 1. Lê a potência fluindo no elemento monitorado
            dss.Circuit.SetActiveElement(elemento_monitor)
            if elemento_monitor.lower() == "vsource.source":
                p_atual = -dss.Circuit.TotalPower()[0]
            else:
                powers = dss.CktElement.Powers()
                num_phases = dss.CktElement.NumPhases()
                p_atual = sum(powers[0:(num_phases*2):2]) if powers else 0.0
            
            float_hour = h + m / 60.0
            
            # 2. Lê o SoC da bateria
            dss.Circuit.SetActiveElement(f"Storage.{nome_bess}")
            soc_atual = float(dss.Properties.Value("%stored"))
            
            # 3. Lógica de Atuação
            if p_atual < lim_reverso and soc_atual < 98.0:
                # Modulação proporcional contínua (Zero-Export / Reverse Flow Clipping):
                # Absorve exatamente o excedente de potência reversa (|p_atual - lim_reverso|)
                # para manter o fluxo no ativo monitorado nulo (~0 kW),
                # evitando transformar o fluxo reverso em pico de consumo direto na subestação.
                pot_reversa_kw = abs(p_atual - lim_reverso)
                charge_kw = min(pot_reversa_kw, inversor_kw)
                
                pct_charge = (charge_kw / inversor_kw) * 100.0
                pct_charge = max(0.0, min(pct_charge, 100.0))
                
                if pct_charge > 0.0:
                    dss.Command(f"edit Storage.{nome_bess} state=CHARGING %Charge={pct_charge:.2f}")
                else:
                    dss.Command(f"edit Storage.{nome_bess} state=IDLING")
                
            elif soc_atual > 10.0 and (p_atual > lim_pico or float_hour >= 18.5):
                # Descarga proativa noturna (Peak Shaving / Despacho na janela de ponta):
                # Alivia o pico noturno sem forçar a rede para fluxo reverso noturno (reserva margem de 500 kW)
                alvo = lim_pico if float_hour < 18.5 else 500.0
                excesso_kw = max(0.0, p_atual - alvo)
                
                if excesso_kw > 0.0:
                    pct_discharge = min((excesso_kw / inversor_kw) * 100.0, 100.0)
                    dss.Command(f"edit Storage.{nome_bess} state=DISCHARGING %Discharge={pct_discharge:.2f}")
                else:
                    dss.Command(f"edit Storage.{nome_bess} state=IDLING")
            else:
                dss.Command(f"edit Storage.{nome_bess} state=IDLING")
