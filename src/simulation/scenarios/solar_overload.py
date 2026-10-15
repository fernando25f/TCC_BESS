from __future__ import annotations
from typing import Dict, List, Tuple, Any, Optional
import opendssdirect as dss

from src.simulation.config import SimulationConfig
from src.simulation.core.circuit import CircuitManager
from src.simulation.core.target_resolver import resolver_trafo_at
from src.simulation.exceptions import FeederNotFoundError
from src.simulation.scenarios.base import ScenarioComponent

class SolarOverloadInjector(ScenarioComponent):
    """Injeta usinas solares adicionais para provocar sobrecarga e fluxo reverso em múltiplos níveis hierárquicos."""

    def __init__(self, config: SimulationConfig) -> None:
        self.config: SimulationConfig = config

    @classmethod
    def resolver_alimentadores_alvo(cls, circuit: CircuitManager, config: SimulationConfig) -> List[Tuple[str, str]]:
        """
        Resolve a lista de tuplas (cod_ctmt, nome_ctmt) que receberão a sobrecarga solar
        com base no escopo solicitado (SUBESTACAO, TRAFO_AT, ALIMENTADOR ou AUTO).
        """
        escopo_efetivo = (config.escopo_sobrecarga or "AUTO").upper()
        if escopo_efetivo == "AUTO":
            escopo_efetivo = config.escopo.upper()

        if escopo_efetivo == "SUBESTACAO":
            # Todos os alimentadores presentes no escopo da subestação
            alimentadores = [
                (cod, str(info.get("nome", cod)))
                for cod, info in circuit.dict_ctmt_info.items()
            ]
            if not alimentadores:
                raise FeederNotFoundError("Nenhum alimentador encontrado no circuito para sobrecarga na subestação.")
            return alimentadores

        elif escopo_efetivo == "TRAFO_AT":
            alvo_tr = config.alvo_sobrecarga or config.alvo or "TR1"
            tr_nome, tr_info = resolver_trafo_at(alvo_tr, circuit.todos_trafos_subestacao_info)
            tr_short = str(tr_info.get("identificador", alvo_tr))

            # Filtra os CTMTs associados a esse trafo dentro dos alimentadores disponíveis
            ctmts_do_trafo = [
                (cod, str(info.get("nome", cod)))
                for cod, info in circuit.dict_ctmt_info.items()
                if str(info.get("pasta_tr", "")).upper() == tr_short.upper() or str(info.get("trafo", "")).upper() == tr_nome.upper()
            ]
            if not ctmts_do_trafo:
                raise FeederNotFoundError(
                    f"Nenhum alimentador associado ao trafo {tr_nome} ({tr_short}) no escopo carregado para sobrecarga."
                )
            return ctmts_do_trafo

        else:
            # ALIMENTADOR único
            alvo_ctmt = config.alvo_sobrecarga or config.alimentador_alvo or config.alvo
            cod, nome = circuit.resolver_alimentador(alvo_ctmt)
            return [(cod, nome)]

    def identificar_alimentador_alvo(self, circuit: CircuitManager) -> Tuple[str, str]:
        """Identifica o alimentador alvo principal (mantido para compatibilidade retroativa)."""
        alvos = self.resolver_alimentadores_alvo(circuit, self.config)
        return alvos[0] if alvos else circuit.resolver_alimentador(self.config.alimentador_alvo)

    @classmethod
    def obter_trafos_alvo_bt(cls, circuit: CircuitManager, config: SimulationConfig) -> List[Tuple[str, float, str]]:
        """
        Retorna a lista de tuplas (t_nome, kva_nom, barra_bt) dos trafos que receberão sobrecarga em BT.
        Permite ao engine monitorar suas curvas 24h tanto no caso PADRAO quanto no COM_GD.
        """
        if not config.sobrecarga_solar_ativa or config.modo_sobrecarga.upper() != "BT_DISTRIBUTION":
            return []

        alvos_ctmt = cls.resolver_alimentadores_alvo(circuit, config)
        trafos_selecionados: List[Tuple[str, float, str]] = []

        for cod_alvo, _ in alvos_ctmt:
            trafos_alimentador = list(circuit.obter_trafos_do_alimentador(cod_alvo))
            if not trafos_alimentador:
                continue

            if config.trafo_alvo:
                alvo_tr = config.trafo_alvo.lower()
                candidatos = [t for t in trafos_alimentador if alvo_tr in t[0].lower()]
                trafos_selecionados.extend(candidatos)
            else:
                trafos_alimentador.sort(key=lambda x: x[1], reverse=True)
                limite = 4 if len(alvos_ctmt) == 1 else 2
                trafos_selecionados.extend(trafos_alimentador[:limite])

        return trafos_selecionados

    @classmethod
    def calcular_potencia_alvo_kw(cls, circuit: CircuitManager, config: SimulationConfig) -> float:
        """
        Calcula a potência alvo total (em kW) a ser injetada no escopo com base no
        fator_sobrecarga_alvo e na capacidade nominal do equipamento alvo (Trafo AT ou Subestação).
        """
        escopo_efetivo = (config.escopo_sobrecarga or "AUTO").upper()
        if escopo_efetivo == "AUTO":
            escopo_efetivo = config.escopo.upper()

        if escopo_efetivo == "TRAFO_AT":
            alvo_tr = config.alvo_sobrecarga or config.alvo or "TR1"
            _, tr_info = resolver_trafo_at(alvo_tr, circuit.todos_trafos_subestacao_info)
            pot_nom_mva = float(tr_info.get("pot_nom_mva", 50.0))
            return pot_nom_mva * 1000.0 * config.fator_sobrecarga_alvo

        elif escopo_efetivo == "SUBESTACAO":
            trafos = circuit.todos_trafos_subestacao_info or circuit.trafos_subestacao_info
            pot_nom_total_mva = sum(float(info.get("pot_nom_mva", 50.0)) for info in trafos.values())
            if pot_nom_total_mva <= 0:
                pot_nom_total_mva = 200.0
            return pot_nom_total_mva * 1000.0 * config.fator_sobrecarga_alvo

        else:
            # ALIMENTADOR individual: aplica fator de demanda típico (0.6) sobre os trafos MT/BT
            alvo_ctmt = config.alvo_sobrecarga or config.alimentador_alvo or config.alvo
            cod, _ = circuit.resolver_alimentador(alvo_ctmt)
            trafos_alimentador = circuit.obter_trafos_do_alimentador(cod)
            cap_feeder_kva = sum(t[1] for t in trafos_alimentador) if trafos_alimentador else 14000.0
            return (cap_feeder_kva * 0.6) * config.fator_sobrecarga_alvo

    def aplicar(self, circuit: CircuitManager) -> Dict[str, Any]:
        """Aplica as usinas solares adicionais conforme o escopo e modo de sobrecarga configurados."""
        alvos_ctmt = self.resolver_alimentadores_alvo(circuit, self.config)
        modo = self.config.modo_sobrecarga.upper()
        escopo_efetivo = (self.config.escopo_sobrecarga or "AUTO").upper()
        if escopo_efetivo == "AUTO":
            escopo_efetivo = self.config.escopo.upper()

        sufixo = "_PicoUnitario" if self.config.tipo_curva_gd == "PicoUnitario" else ""
        nome_curva = f"Curva_Solar_{self.config.mes_solar}{sufixo}"

        dss.Command("MakeBusList")
        all_buses = dss.Circuit.AllBusNames()

        plantas_injetadas: List[Dict[str, Any]] = []
        pot_total_kw = 0.0

        print(f"\n  [SOBRECARGA SOLAR] Injetando usinas extras | Escopo: {escopo_efetivo} | {len(alvos_ctmt)} CTMT(s) | Modo: {modo}")

        # Injeção em Média Tensão (MT_FEEDER)
        if modo == "MT_FEEDER":
            pot_alvo_total_kw = self.calcular_potencia_alvo_kw(circuit, self.config)

            # Mapeia capacidade somada dos trafos de distribuição de cada CTMT para rateio ponderado
            cap_por_ctmt: Dict[str, float] = {}
            for cod_alvo, _ in alvos_ctmt:
                trafos_alimentador = circuit.obter_trafos_do_alimentador(cod_alvo)
                cap_por_ctmt[cod_alvo] = sum(t[1] for t in trafos_alimentador) if trafos_alimentador else 0.0

            soma_cap_ctmts = sum(cap_por_ctmt.values())

            for cod_alvo, nome_alvo in alvos_ctmt:
                feeder_buses = [b for b in all_buses if b.endswith(cod_alvo)]
                barra_alvo_mt: Optional[str] = None
                for b in feeder_buses:
                    dss.Circuit.SetActiveBus(b)
                    nodes = dss.Bus.Nodes()
                    # Apenas seleciona barras 100% trifásicas
                    if 1 in nodes and 2 in nodes and 3 in nodes:
                        barra_alvo_mt = b
                        break

                if not barra_alvo_mt:
                    continue

                # Distribui proporcionalmente ao porte de carga do alimentador
                if soma_cap_ctmts > 0:
                    peso_ctmt = cap_por_ctmt[cod_alvo] / soma_cap_ctmts
                else:
                    peso_ctmt = 1.0 / len(alvos_ctmt)

                pot_alvo_feeder_kw = pot_alvo_total_kw * peso_ctmt

                nome_pv = f"UFV_EXTRA_MT_{cod_alvo}"
                cmd = (
                    f"new PVSystem.{nome_pv} phases=3 bus1={barra_alvo_mt}.1.2.3 kv=13.8 "
                    f"conn=wye pmpp={pot_alvo_feeder_kw:.1f} kva={pot_alvo_feeder_kw:.1f} pf=1.0 "
                    f"daily={nome_curva} %cutin=0 %cutout=0"
                )
                dss.Command(cmd)
                plantas_injetadas.append({
                    'nome': nome_pv, 'nivel': 'MT (13.8 kV)', 'barra': barra_alvo_mt, 'kw': pot_alvo_feeder_kw,
                    'alimentador': cod_alvo
                })
                pot_total_kw += pot_alvo_feeder_kw
                print(f"    • CTMT {nome_alvo} ({cod_alvo}): {pot_alvo_feeder_kw/1000:.2f} MW na barra MT {barra_alvo_mt}")

        # Injeção em Baixa Tensão (BT_DISTRIBUTION)
        trafos_selecionados_bt: List[Tuple[str, float, str]] = []
        if modo == "BT_DISTRIBUTION":
            trafos_selecionados_bt = self.obter_trafos_alvo_bt(circuit, self.config)

            for idx, (t_nome, kva_nom, sec_bus) in enumerate(trafos_selecionados_bt):
                pot_bt_kw = kva_nom * self.config.fator_sobrecarga_alvo

                dss.Circuit.SetActiveElement(f"transformer.{t_nome}")
                fases_tr = dss.CktElement.NumPhases()
                dss.Transformers.Wdg(2)
                kv_sec = dss.Transformers.kV()

                sec_clean = sec_bus.split('.')[0]
                nome_pv = f"UFV_EXTRA_BT_{idx+1}"

                cmd = (
                    f"new PVSystem.{nome_pv} phases={fases_tr} bus1={sec_bus} kv={kv_sec} "
                    f"conn=wye pmpp={pot_bt_kw:.1f} kva={pot_bt_kw:.1f} pf=1.0 "
                    f"daily={nome_curva} %cutin=0 %cutout=0"
                )
                dss.Command(cmd)
                plantas_injetadas.append({
                    'nome': nome_pv, 'nivel': f'BT ({kv_sec} kV)', 'barra': sec_clean, 'kw': pot_bt_kw,
                    'trafo_associado': t_nome
                })
                pot_total_kw += pot_bt_kw

            print(f"    • Baixa Tensão: {len(trafos_selecionados_bt)} trafos receberam usinas solares no secundário.")

        print(f"  [SOBRECARGA SOLAR] Total extra instalado: {pot_total_kw/1000:.2f} MW em {len(plantas_injetadas)} usinas.")

        primeiro_cod = alvos_ctmt[0][0] if alvos_ctmt else ""
        primeiro_nome = alvos_ctmt[0][1] if alvos_ctmt else ""

        return {
            'escopo_sobrecarga': escopo_efetivo,
            'alimentadores': [cod for cod, _ in alvos_ctmt],
            'cod_alimentador': primeiro_cod,
            'nome_alimentador': primeiro_nome,
            'modo': modo,
            'potencia_total_extra_kw': pot_total_kw,
            'plantas_injetadas': plantas_injetadas,
            'trafos_monitorados': [t[0] for t in trafos_selecionados_bt]
        }
