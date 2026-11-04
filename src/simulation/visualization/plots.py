from __future__ import annotations
from typing import Dict, Optional
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import numpy as np
from src.simulation.core.engine import ScenarioResult
from src.simulation.core.circuit import CircuitManager
from src.simulation.config import SimulationConfig

class Plotter:
    """Gera e salva gráficos operacionais em formato vetorial SVG."""

    @staticmethod
    def _escurecer_cor(hex_cor: str, fator: float = 0.55) -> str:
        """Escurece uma cor hexadecimal multiplicando seus componentes RGB pelo fator."""
        rgb = mcolors.to_rgb(hex_cor)
        dark_rgb = tuple(max(0.0, min(1.0, c * fator)) for c in rgb)
        return mcolors.to_hex(dark_rgb)

    CORES = {
        'padrao': '#444444',  # Grafite escuro (#444)
        'com_gd': '#0284c7',  # Azul celeste claro
        'com_bess': '#16a34a' # Verde vibrante
    }

    ESTILOS = {
        'padrao': {'linestyle': '-', 'linewidth': 2.2, 'label': 'Rede Padrão'},
        'com_gd': {'linestyle': '-', 'linewidth': 2.2, 'label': 'Rede com GD'},
        'com_bess': {'linestyle': '-', 'linewidth': 3.0, 'label': 'Rede com GD + BESS'}
    }

    @classmethod
    def plot_subestacao(cls, resultados: Dict[str, ScenarioResult], config: SimulationConfig) -> None:
        if not resultados:
            return

        plt.figure(figsize=(11, 5.5))

        for c_nome, res in resultados.items():
            curva_mw = [p / 1000.0 for p in res.curva_subestacao_kw]
            label = cls.ESTILOS.get(c_nome, {}).get('label', c_nome.capitalize())
            cor = cls.CORES.get(c_nome, '#333333')
            estilo = cls.ESTILOS.get(c_nome, {'linewidth': 2.0, 'linestyle': '-'})
            n_pts = min(len(curva_mw), len(config.vetor_tempo_horas))
            t_eixo = config.vetor_tempo_horas[:n_pts]
            plt.plot(t_eixo, curva_mw[:n_pts], color=cor,
                     linewidth=estilo['linewidth'],
                     linestyle=estilo['linestyle'], label=label)

        escopo = config.escopo.upper()
        if escopo == "ALIMENTADOR":
            titulo = f"Carregamento Diário 24h — Alimentador {config.alvo or config.alimentador_alvo}\n{config.meta_simulacao}"
            ylabel = "Potência Ativa no Disjuntor MT (MW)"
            nome_arq = f"demanda_ctmt_{config.alvo or config.alimentador_alvo}_24h"
        elif escopo == "TRAFO_AT":
            titulo = f"Carregamento Diário 24h — Transformador AT {config.alvo or 'TR'}\n{config.meta_simulacao}"
            ylabel = "Potência Ativa Total no Trafo AT (MW)"
            nome_arq = f"demanda_trafo_{config.alvo or 'tr'}_24h"
        else:
            titulo = f"Carregamento Diário Subestação 24h\n{config.meta_simulacao}"
            ylabel = "Potência Ativa Total da Subestação (MW)"
            nome_arq = "demanda_subestacao_24h"

        plt.title(titulo, fontsize=11, fontweight='bold')
        plt.xlabel("Hora do Dia (h)", fontsize=10)
        plt.ylabel(ylabel, fontsize=10)
        plt.grid(True, linestyle=':', alpha=0.6)
        plt.xticks(range(1, 25))
        plt.axhline(0, color='#333333', linewidth=1.0, linestyle='--', alpha=0.45)
        plt.legend(loc='upper left', fontsize=9, framealpha=0.9)
        plt.tight_layout()

        out_svg = config.obter_caminho_saida(config.pasta_graf_subestacao, nome_arq, "svg")
        plt.savefig(out_svg, format='svg')
        plt.close()
        print(f"  [OK] Gráfico Potência ({escopo}) salvo: {config.relpath(out_svg)}")

    @classmethod
    def plot_trafos_at(cls, resultados: Dict[str, ScenarioResult], circuit: CircuitManager, config: SimulationConfig) -> None:
        """Gera gráficos comparativos 24h de carregamento e tensão dos transformadores AT presentes no escopo."""
        if not circuit.trafos_subestacao:
            return

        res_padrao = resultados.get('padrao')
        res_gd = resultados.get('com_gd')
        res_bess = resultados.get('com_bess')
        if not res_padrao and not res_gd:
            return

        paleta_cores = ['#e74c3c', '#0284c7', '#16a34a', '#9b59b6', '#e67e22', '#1abc9c']
        cores_tr = {tr: paleta_cores[i % len(paleta_cores)] for i, tr in enumerate(circuit.trafos_subestacao)}
        cores_bess_tr = {tr: cls._escurecer_cor(cores_tr[tr], 0.55) for tr in circuit.trafos_subestacao}

        subtitulo = "Comparativo Cenários"

        is_trafo_unico = len(circuit.trafos_subestacao) == 1
        tr_unico_short = circuit.trafos_subestacao[0].split('-')[-1] if is_trafo_unico else ""
        out_mw: Optional[str] = None

        # ----------------------------------------------------
        # 1. Carregamento Ativo (MW) — Comparativo 24h
        # ----------------------------------------------------
        # Omitido quando houver apenas 1 trafo, pois Plotter.plot_subestacao já gera 'demanda_trafo_{TRX}_24h'
        if not is_trafo_unico:
            plt.figure(figsize=(11.5, 6.0))
            for tr in circuit.trafos_subestacao:
                tr_short = tr.split('-')[-1] if '-' in tr else tr
                cor = cores_tr.get(tr, '#333333')
                cor_bess = cores_bess_tr.get(tr, '#0c5a29')

                if res_padrao and tr in res_padrao.perfil_p_trafos_at:
                    curva_p_padrao = [p / 1000.0 for p in res_padrao.perfil_p_trafos_at[tr]]
                    n_pts = min(len(curva_p_padrao), len(config.vetor_tempo_horas))
                    t_eixo = config.vetor_tempo_horas[:n_pts]
                    lbl_padrao = f"{tr_short} (Padrão)" if res_gd else tr_short
                    plt.plot(t_eixo, curva_p_padrao[:n_pts], label=lbl_padrao,
                             color=cor, linestyle='--', alpha=0.75, linewidth=1.7)

                if res_gd and tr in res_gd.perfil_p_trafos_at:
                    curva_p_gd = [p / 1000.0 for p in res_gd.perfil_p_trafos_at[tr]]
                    n_pts = min(len(curva_p_gd), len(config.vetor_tempo_horas))
                    t_eixo = config.vetor_tempo_horas[:n_pts]
                    lbl_gd = f"{tr_short} (Com GD)"
                    plt.plot(t_eixo, curva_p_gd[:n_pts], label=lbl_gd,
                             color=cor, linestyle='-', linewidth=2.2)

                if res_bess and tr in res_bess.perfil_p_trafos_at:
                    curva_p_bess = [p / 1000.0 for p in res_bess.perfil_p_trafos_at[tr]]
                    n_pts = min(len(curva_p_bess), len(config.vetor_tempo_horas))
                    t_eixo = config.vetor_tempo_horas[:n_pts]
                    lbl_bess = f"{tr_short} (Com BESS)"
                    plt.plot(t_eixo, curva_p_bess[:n_pts], label=lbl_bess,
                             color=cor_bess, linestyle='-', linewidth=2.5)

            capacidades_mva = set()
            for tr in circuit.trafos_subestacao:
                info_meta = circuit.trafos_subestacao_info.get(tr, {})
                pot_nom = info_meta.get("pot_nom_mva")
                if pot_nom is not None and pot_nom > 0:
                    capacidades_mva.add(float(pot_nom))

            if not capacidades_mva:
                capacidades_mva = {50.0}

            for cap in sorted(capacidades_mva):
                cap_fmt = f"{cap:.0f}" if cap.is_integer() else f"{cap:.1f}"
                plt.axhline(y=cap, color='#e67e22', linestyle=':', linewidth=1.4,
                            label=f'Capacidade Nominal ({cap_fmt} MVA)')

            plt.axhline(y=0.0, color='#111827', linestyle='-', linewidth=0.8, alpha=0.5)

            plt.title(f"Carregamento Diário Trafos AT (24h) — {subtitulo}\n{config.meta_simulacao}", fontsize=11, fontweight='bold')
            plt.xlabel("Hora do Dia (h)", fontsize=10)
            plt.ylabel("Potência Ativa (MW)", fontsize=10)
            plt.xticks(range(1, 25))
            plt.grid(True, linestyle=':', alpha=0.6)
            plt.legend(loc='lower left', fontsize=8.5, ncol=2, framealpha=0.92)
            plt.tight_layout()

            out_mw = config.obter_caminho_saida(config.pasta_graf_subestacao, "carregamento_trafos_24h", "svg")
            plt.savefig(out_mw, format='svg')
            plt.close()

        # ----------------------------------------------------
        # 2. Tensão Secundária (pu) — Comparativo 24h
        # ----------------------------------------------------
        plt.figure(figsize=(11.5, 6.0))
        for tr in circuit.trafos_subestacao:
            tr_short = tr.split('-')[-1] if '-' in tr else tr
            cor = cores_tr.get(tr, '#333333')
            cor_bess = cores_bess_tr.get(tr, '#0c5a29')

            if res_padrao and tr in res_padrao.perfil_v_trafos_at:
                curva_v_padrao = res_padrao.perfil_v_trafos_at[tr]
                n_pts_v = min(len(curva_v_padrao), len(config.vetor_tempo_horas))
                t_eixo_v = config.vetor_tempo_horas[:n_pts_v]
                lbl_padrao = f"{tr_short} (Padrão)" if res_gd else tr_short
                plt.plot(t_eixo_v, curva_v_padrao[:n_pts_v], label=lbl_padrao,
                         color=cor, linestyle='--', alpha=0.75, linewidth=1.7)

            if res_gd and tr in res_gd.perfil_v_trafos_at:
                curva_v_gd = res_gd.perfil_v_trafos_at[tr]
                n_pts_v = min(len(curva_v_gd), len(config.vetor_tempo_horas))
                t_eixo_v = config.vetor_tempo_horas[:n_pts_v]
                lbl_gd = f"{tr_short} (Com GD)"
                plt.plot(t_eixo_v, curva_v_gd[:n_pts_v], label=lbl_gd,
                         color=cor, linestyle='-', linewidth=2.2)

            if res_bess and tr in res_bess.perfil_v_trafos_at:
                curva_v_bess = res_bess.perfil_v_trafos_at[tr]
                n_pts_v = min(len(curva_v_bess), len(config.vetor_tempo_horas))
                t_eixo_v = config.vetor_tempo_horas[:n_pts_v]
                lbl_bess = f"{tr_short} (Com BESS)"
                plt.plot(t_eixo_v, curva_v_bess[:n_pts_v], label=lbl_bess,
                         color=cor_bess, linestyle='-', linewidth=2.5)

        plt.axhline(y=config.limite_sobretensao_pu, color='#e74c3c', linestyle='--', linewidth=1.2, label=f'Limite Superior Adequado ({config.limite_sobretensao_pu} pu)')
        plt.axhline(y=1.00, color='#7f8c8d', linestyle=':', linewidth=0.8, label='Tensão Nominal Base (1.00 pu)')
        plt.axhline(y=config.limite_subtensao_pu, color='#e74c3c', linestyle='--', linewidth=1.2, label=f'Limite Inferior Adequado ({config.limite_subtensao_pu} pu)')

        if is_trafo_unico:
            titulo_v = f"Tensão Secundária Trafo AT {tr_unico_short} (24h) — {subtitulo}\n{config.meta_simulacao}"
            nome_arq_v = f"tensao_trafo_{tr_unico_short}_24h"
        else:
            titulo_v = f"Tensão Secundária Trafos AT (24h) — {subtitulo}\n{config.meta_simulacao}"
            nome_arq_v = "tensao_trafos_24h"

        plt.title(titulo_v, fontsize=11, fontweight='bold')
        plt.xlabel("Hora do Dia (h)", fontsize=10)
        plt.ylabel("Tensão Secundária (pu)", fontsize=10)
        plt.xticks(range(1, 25))
        plt.ylim(0.91, 1.07)
        plt.grid(True, linestyle=':', alpha=0.6)
        plt.legend(loc='lower left', fontsize=8.5, ncol=2, framealpha=0.92)
        plt.tight_layout()

        out_v = config.obter_caminho_saida(config.pasta_graf_subestacao, nome_arq_v, "svg")
        plt.savefig(out_v, format='svg')
        plt.close()

        if is_trafo_unico:
            print(f"  [OK] Gráfico Tensão Trafo AT ({tr_unico_short}) salvo: {config.relpath(out_v)}")
        elif out_mw:
            print(f"  [OK] Gráficos Trafos AT salvos: {config.relpath(out_mw)} | {config.relpath(out_v)}")

    @classmethod
    def plot_tensao_ctmt(cls, resultados: Dict[str, ScenarioResult], circuit: CircuitManager, config: SimulationConfig) -> None:
        """Gera gráfico 24h de tensão no disjuntor do alimentador para o escopo ALIMENTADOR."""
        if config.escopo.upper() != "ALIMENTADOR":
            return

        res_padrao = resultados.get('padrao')
        res_gd = resultados.get('com_gd')
        res_bess = resultados.get('com_bess')
        if not res_padrao and not res_gd:
            return

        alvo = config.alvo or config.alimentador_alvo
        cod_alvo, nome_alvo = circuit.resolver_alimentador(alvo)

        curva_v_padrao = res_padrao.dados_ctmt.get(cod_alvo).curva_v_pu if (res_padrao and res_padrao.dados_ctmt.get(cod_alvo)) else []
        curva_v_gd = res_gd.dados_ctmt.get(cod_alvo).curva_v_pu if (res_gd and res_gd.dados_ctmt.get(cod_alvo)) else []
        curva_v_bess = res_bess.dados_ctmt.get(cod_alvo).curva_v_pu if (res_bess and res_bess.dados_ctmt.get(cod_alvo)) else []

        if not curva_v_padrao and not curva_v_gd:
            return

        plt.figure(figsize=(11.5, 6.0))

        if curva_v_padrao:
            n_pts = min(len(curva_v_padrao), len(config.vetor_tempo_horas))
            plt.plot(config.vetor_tempo_horas[:n_pts], curva_v_padrao[:n_pts],
                     label='Padrão (Sem GD Extra)' if res_gd else 'Tensão Disjuntor MT',
                     color='#4b5563', linestyle='--', linewidth=1.8)

        if curva_v_gd:
            n_pts = min(len(curva_v_gd), len(config.vetor_tempo_horas))
            plt.plot(config.vetor_tempo_horas[:n_pts], curva_v_gd[:n_pts],
                     label='Com GD Solar', color='#0284c7', linestyle='-', linewidth=2.2)

        if curva_v_bess:
            n_pts = min(len(curva_v_bess), len(config.vetor_tempo_horas))
            plt.plot(config.vetor_tempo_horas[:n_pts], curva_v_bess[:n_pts],
                     label='Com BESS Atuando', color='#16a34a', linestyle='-', linewidth=2.5)

        plt.axhline(y=config.limite_sobretensao_pu, color='#e74c3c', linestyle='--', linewidth=1.2,
                    label=f'Limite Superior Adequado ({config.limite_sobretensao_pu} pu)')
        plt.axhline(y=1.00, color='#7f8c8d', linestyle=':', linewidth=0.8, label='Tensão Nominal Base (1.00 pu)')
        plt.axhline(y=config.limite_subtensao_pu, color='#e74c3c', linestyle='--', linewidth=1.2,
                    label=f'Limite Inferior Adequado ({config.limite_subtensao_pu} pu)')

        plt.title(f"Tensão Diária 24h — Alimentador {nome_alvo} ({cod_alvo})\n{config.meta_simulacao}",
                  fontsize=11, fontweight='bold')
        plt.xlabel("Hora do Dia (h)", fontsize=10)
        plt.ylabel("Tensão no Disjuntor MT (pu)", fontsize=10)
        plt.xticks(range(1, 25))
        plt.ylim(0.91, 1.07)
        plt.grid(True, linestyle=':', alpha=0.6)
        plt.legend(loc='lower left', fontsize=8.5, ncol=2, framealpha=0.92)
        plt.tight_layout()

        nome_arq = f"tensao_ctmt_{cod_alvo}_24h"
        out_v = config.obter_caminho_saida(config.pasta_graf_subestacao, nome_arq, "svg")
        plt.savefig(out_v, format='svg')
        plt.close()
        print(f"  [OK] Gráfico Tensão CTMT ({cod_alvo}) salvo: {config.relpath(out_v)}")

    @classmethod
    def plot_trafos_distribuicao_sobrecarga(cls, resultados: Dict[str, ScenarioResult], circuit: CircuitManager, config: SimulationConfig) -> None:
        """Gera gráficos 24h de potência e tensão para os transformadores com injeção de sobrecarga na BT."""
        if 'com_gd' not in resultados or 'padrao' not in resultados:
            return

        res_gd = resultados['com_gd']
        res_padrao = resultados['padrao']

        if not res_gd.curvas_trafos_bt:
            return

        for t_nome, dados_gd in res_gd.curvas_trafos_bt.items():
            dados_padrao = res_padrao.curvas_trafos_bt.get(t_nome, {})
            p_gd_kw = np.array(dados_gd.get('curva_p_kw', []))
            v_gd_pu = np.array(dados_gd.get('curva_v_pu', []))

            p_padrao_kw = np.array(dados_padrao.get('curva_p_kw', []))
            v_padrao_pu = np.array(dados_padrao.get('curva_v_pu', []))

            min_len_p = min(len(p_gd_kw), len(p_padrao_kw), len(config.vetor_tempo_horas))
            min_len_v = min(len(v_gd_pu), len(v_padrao_pu), len(config.vetor_tempo_horas))

            if min_len_p == 0 or min_len_v == 0:
                continue

            p_gd_kw = p_gd_kw[:min_len_p]
            p_padrao_kw = p_padrao_kw[:min_len_p]
            t_eixo_p = np.array(config.vetor_tempo_horas[:min_len_p])

            v_gd_pu = v_gd_pu[:min_len_v]
            v_padrao_pu = v_padrao_pu[:min_len_v]
            t_eixo_v = np.array(config.vetor_tempo_horas[:min_len_v])

            kva_nom = dados_gd.get('kva_nom', 112.0)
            barra_bt = dados_gd.get('barra_bt', '')

            # Cálculo do excedente reverso
            p_rev_max_kw = max(0.0, -float(np.min(p_gd_kw)))
            e_rev_kwh = sum(-p * 0.25 for p in p_gd_kw if p < 0)

            fig, (ax_p, ax_v) = plt.subplots(2, 1, figsize=(10.5, 7.5), sharex=True)

            # Painel 1: Potência Ativa e Fluxo Reverso (kW)
            ax_p.plot(t_eixo_p, p_padrao_kw, color='#4b5563', linestyle='--', linewidth=1.8, label='Demanda Padrão')
            ax_p.plot(t_eixo_p, p_gd_kw, color='#0284c7', linestyle='-', linewidth=2.2, label='Demanda com GD')
            ax_p.axhline(0, color='#111827', linewidth=1.0, linestyle='-', alpha=0.7)
            ax_p.axhline(kva_nom, color='#ef4444', linestyle=':', linewidth=1.4, label=f'Capacidade (±{kva_nom:.0f} kVA)')
            ax_p.axhline(-kva_nom, color='#ef4444', linestyle=':', linewidth=1.4)

            where_rev = p_gd_kw < 0
            if np.any(where_rev):
                ax_p.fill_between(t_eixo_p, p_gd_kw, 0, where=where_rev, color='#16a34a', alpha=0.25,
                                  label='Fluxo Reverso')

            ax_p.set_title(
                f"Transformador de Distribuição ({t_nome} | {kva_nom:.0f} kVA)\n"
                f"Demanda BT 24h | {config.meta_simulacao}",
                fontsize=11, fontweight='bold', pad=8
            )
            ax_p.set_ylabel("Potência Ativa (kW)", fontsize=9.5)
            ax_p.grid(True, linestyle=':', alpha=0.6)
            ax_p.legend(loc='lower left', fontsize=8.5, framealpha=0.92)

            # Painel 2: Tensão no Barramento Secundário BT (pu)
            ax_v.plot(t_eixo_v, v_padrao_pu, color='#4b5563', linestyle='--', linewidth=1.8, label='Tensão Padrão')
            ax_v.plot(t_eixo_v, v_gd_pu, color='#8b5cf6', linestyle='-', linewidth=2.2, label='Tensão com GD')
            ax_v.axhline(config.limite_sobretensao_pu, color='#dc2626', linestyle='--', linewidth=1.2,
                         label=f'Sobretensão ({config.limite_sobretensao_pu:.2f} pu)')
            ax_v.axhline(config.limite_subtensao_pu, color='#d97706', linestyle='--', linewidth=1.2,
                         label=f'Subtensão ({config.limite_subtensao_pu:.2f} pu)')

            ax_v.set_title("Perfil de Tensão BT 24h", fontsize=10.5, fontweight='bold', pad=6)
            ax_v.set_xlabel("Hora do Dia (h)", fontsize=9.5)
            ax_v.set_ylabel("Tensão (pu)", fontsize=9.5)
            ax_v.set_xticks(range(1, 25))
            ax_v.grid(True, linestyle=':', alpha=0.6)
            ax_v.legend(loc='lower left', fontsize=8.5, framealpha=0.92)

            plt.tight_layout()
            out_svg = config.obter_caminho_saida(config.pasta_graf_trafo_dist, f"estresse_{t_nome.lower()}_24h", "svg")
            plt.savefig(out_svg, format='svg')
            plt.close()
            print(f"  [OK] Gráfico Estresse Trafo BT {t_nome} salvo: {config.relpath(out_svg)}")


    @classmethod
    def plot_sensibilidade_fd(
        cls,
        resultados_fd: Dict[str, ScenarioResult],
        config: SimulationConfig,
    ) -> Optional[str]:
        """Gera gráfico comparativo 24h de potência ativa (MW) para múltiplos fatores de demanda."""
        if not resultados_fd:
            return None

        paleta_fd = ['#0284c7', '#16a34a', '#eab308', '#f97316', '#dc2626', '#7c3aed']
        plt.figure(figsize=(11.5, 6.0))

        for idx, (rotulo_fd, res) in enumerate(resultados_fd.items()):
            curva_mw = [p / 1000.0 for p in res.curva_subestacao_kw]
            n_pts = min(len(curva_mw), len(config.vetor_tempo_horas))
            if n_pts == 0:
                continue
            t_eixo = config.vetor_tempo_horas[:n_pts]
            pico_mw = res.p_max_se_kw / 1000.0
            cor = paleta_fd[idx % len(paleta_fd)]
            legenda = f"{rotulo_fd} - Pico: {pico_mw:.2f} MWh"
            plt.plot(
                t_eixo,
                curva_mw[:n_pts],
                color=cor,
                linewidth=2.2,
                linestyle='-',
                label=legenda,
            )

        escopo = config.escopo.upper()
        if escopo == "ALIMENTADOR":
            alvo_id = config.alvo or config.alimentador_alvo
            titulo = f"Sensibilidade de Fator de Demanda (24h) — Alimentador {alvo_id}\nCenário Padrão (Sem GD)"
            ylabel = "Potência Ativa no Disjuntor MT (MW)"
            nome_arq = f"sensibilidade_fd_ctmt_{alvo_id}_24h"
        elif escopo == "TRAFO_AT":
            alvo_tr = config.alvo or "TR"
            titulo = f"Sensibilidade de Fator de Demanda (24h) — Transformador AT {alvo_tr}\nCenário Padrão (Sem GD)"
            ylabel = "Potência Ativa Total no Trafo AT (MW)"
            nome_arq = f"sensibilidade_fd_trafo_{alvo_tr.lower()}_24h"
        else:
            titulo = f"Sensibilidade de Fator de Demanda (24h) — Subestação {config.nome_subestacao}\nCenário Padrão (Sem GD)"
            ylabel = "Potência Ativa Total da Subestação (MW)"
            nome_arq = "sensibilidade_fd_subestacao_24h"

        plt.title(titulo, fontsize=11, fontweight='bold')
        plt.xlabel("Hora do Dia (h)", fontsize=10)
        plt.ylabel(ylabel, fontsize=10)
        plt.grid(True, linestyle=':', alpha=0.6)
        plt.xticks(range(1, 25))
        plt.axhline(0, color='#333333', linewidth=1.0, linestyle='--', alpha=0.45)
        plt.legend(loc='upper left', fontsize=11, framealpha=0.92)
        plt.tight_layout()

        out_svg = config.obter_caminho_saida(config.pasta_graf_subestacao, nome_arq, "svg")
        plt.savefig(out_svg, format='svg')
        plt.close()
        print(f"  [OK] Gráfico Sensibilidade FD ({escopo}) salvo: {config.relpath(out_svg)}")
        return out_svg
