"""Live Palace status line: port and frequency progress parsed from Palace 0.18 and 0.19 logs.

The log lines are copied from real runs of the pcb_lowpass model (adaptive sweep, 119 frequencies)
with palace_0181_x86_64_v3.sif and palace_0190_x86_64_v3.sif.
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def tab():
    QApplication.instance() or QApplication([])
    from setupEM.setupEM import CreateModelTab

    class Label:
        text_ = ""

        def setText(self, text):
            self.text_ = text

        def text(self):
            return self.text_

    class Log:
        def appendPlainText(self, text):
            pass

    class Window:
        APP_NAME = "setupEM"
        PalaceMode = True

    # only the parser and the status line, without building the tab's widgets
    tab = CreateModelTab.__new__(CreateModelTab)
    tab.status_line, tab.log_area, tab.MainWindow = Label(), Log(), Window()
    return tab


def feed(tab, lines):
    tab._init_status_state()
    for line in lines:
        tab._parse_palace_status_line(line)
    return tab.status_line.text()


SETUP_TWO = ["Running with 16 MPI processes",
             "Excitation 1/2 with index 1 has contributions from:",
             "Excitation 2/2 with index 2 has contributions from:",
             "Adding excitation index 1 (1/2):",
             "Greedy iteration 1 (n = 4): ω* = 5.902e+00 GHz (7.064e+00), error = 3.901e-01, memory = 0/2",
             "Adding excitation index 2 (2/2):"]


def test_palace_018_prom_online_phase(tab):
    text = feed(tab, SETUP_TWO + ["Sweeping excitation index 2 (2/2):",
                                  "It 3/119: ω/2π = 2.000e-01 GHz (total elapsed time = 8.19e+00 s)"])
    assert "Port: 2/2" in text and "Freq: 3/119 (PROM eval)" in text


def test_palace_019_prom_online_phase_names_the_excitation(tab):
    text = feed(tab, SETUP_TWO + ["It 60/119, excitation 1: ω/2π = 3.050e+00 GHz (total elapsed time = 7.62e+00 s)"])
    assert "Port: 1/2" in text and "Freq: 60/119 (PROM eval)" in text
    tab._parse_palace_status_line("It 60/119, excitation 2: ω/2π = 3.050e+00 GHz (total elapsed time = 7.62e+00 s)")
    assert "Port: 2/2" in tab.status_line.text()


def test_palace_019_sweeping_line_without_position(tab):
    """0.19 with field output: "Sweeping excitation index k:" in the online phase, no (k/N)"""
    text = feed(tab, SETUP_TWO + ["Sweeping excitation index 2:"])
    assert "Port: 2/2" in text


@pytest.mark.parametrize("it_line", [
    "It 7/119: ω/2π = 4.000e-01 GHz (total elapsed time = 5.93e+00 s)",              # 0.18
    "It 7/119, excitation 1: ω/2π = 4.000e-01 GHz (total elapsed time = 5.90e+00 s)",  # 0.19
])
def test_one_excitation_shows_port_1_of_1(tab, it_line):
    """Palace prints no "excitation index" line for a single excitation"""
    text = feed(tab, ["Excitation with index 1 has contributions from:", it_line])
    assert "Port: 1/1" in text and "Freq: 7/119 (PROM eval)" in text


def test_uniform_sweep_is_unchanged(tab):
    text = feed(tab, ["Sweeping excitation index 2 (2/8):",
                      "It 1/1: ω/2π = 9.300e+01 GHz (total elapsed time = 1.52e+01 s, solve 9/64)"])
    assert "Port: 2/8" in text and "Freq: 1/1 (solve 9/64)" in text


def test_amr_counts_refinements_up_to_the_end(tab):
    """AMR lines of a MaxIts=2 run, the same in Palace 0.18.1 and 0.19.0: the final summary keeps 2/2"""
    tab._init_status_state()
    tab._status_amr_max, tab._status_amr_cur = 2, 0       # as _reset_status_for_run() sets them
    seen = []
    for line in ["It 3/3: ω/2π = 5.000e+00 GHz (total elapsed time = 2.06e+00 s, solve 3/6)",
                 "Adaptive mesh refinement (AMR) iteration 1:",
                 "Proceeding with solve/estimate iteration 2...",
                 "Adaptive mesh refinement (AMR) iteration 2:",
                 "Proceeding with solve/estimate iteration 3...",
                 "Completed 2 iterations of adaptive mesh refinement (AMR):"]:
        tab._parse_palace_status_line(line)
        seen.append(tab.status_line.text().split("AMR iteration: ")[1])
    assert seen == ["0/2", "0/2", "1/2", "1/2", "2/2", "2/2"]


def test_amr_stopped_by_tolerance(tab):
    """AMR ends before MaxIts when the error indicator is below the tolerance"""
    tab._init_status_state()
    tab._status_amr_max, tab._status_amr_cur = 5, 0
    for line in ["Adaptive mesh refinement (AMR) iteration 1:",
                 "Proceeding with solve/estimate iteration 2...",
                 "Completed 1 iteration of adaptive mesh refinement (AMR):"]:
        tab._parse_palace_status_line(line)
    assert "AMR iteration: 1/5" in tab.status_line.text()


PS_ARGS = """\
 4000000 /opt/palace/bin/palace-x86_64.bin config.json
 3000000 /home/u/venv/palace/lib/python3.12/site-packages/palace_solver/bin/palace-real config.json
 2000000 /usr/lib/palace/bin/palace-aarch64.bin config.json
    9000 bash ./run_sim
    5000 /home/u/venv/palace/bin/python /home/u/venv/palace/bin/palace --np 2 config.json
"""


def test_memory_counts_every_palace_build(tab, monkeypatch):
    """The Apptainer image runs palace-x86_64.bin, the pip package palace-solver palace-real: both count,
    the run_sim shell and the palace launcher script don't."""
    from setupEM import setupEM as module

    class Result:
        stdout = PS_ARGS

    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: Result())
    assert tab._measure_palace_memory_gb() == pytest.approx(9000000 / 1024 / 1024)


def test_pkill_runs_without_a_shell_and_names_every_palace_build():
    """No 'bash -c': a shell with the names in its own command line was killed by its own pkill."""
    from setupEM.setupEM import palace_pkill_commands
    kill_palace, kill_run_palace = palace_pkill_commands(wsl=True)
    assert kill_palace == ["wsl.exe", "-e", "pkill", "-f",
                           "palace-x86_64|palace-aarch64|palace-arm64|palace-real"]
    assert kill_run_palace == ["wsl.exe", "-e", "pkill", "-f", "run_palace"]
    assert palace_pkill_commands(wsl=False)[0][0] == "pkill"
