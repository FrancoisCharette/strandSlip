"""tools/captureScreenshots.py: it finds every shot, names each one apart, and a
failed run cannot stop it with a dialog.

The capture itself draws on the real platform and runs every program, so it is
not run here. What can go wrong quietly as the app grows is covered: a page or a
program the walk misses, two shots saved over one file, and an error dialog
that would wait for a click nobody makes.
"""

from __future__ import annotations

import importlib.util
import sys

from strandSlip import appConfig
from strandSlip.ui import mainWindow as mainWindowModule
from strandSlip.ui.mainWindow import MainWindow


def loadTool():
    spec = importlib.util.spec_from_file_location(
        "captureScreenshots", appConfig.projectRoot / "tools" / "captureScreenshots.py"
    )
    tool = importlib.util.module_from_spec(spec)
    # Registered before it runs: @dataclass resolves the tool's annotations through
    # sys.modules, and a module built from a spec is not in it until put there.
    sys.modules[spec.name] = tool
    spec.loader.exec_module(tool)
    return tool


def testItFindsEveryStrandPageAndEveryProgram(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    tool = loadTool()
    shots = tool.findShots(mainWindow)

    assert tool.Shot("Strand", page="Numerical Entries") in shots
    assert tool.Shot("Strand", page="Schematics") in shots
    for view in (*mainWindow.analysisViews, *mainWindow.thesisViews):
        tab = mainWindow.tabs.tabText(mainWindow.tabs.indexOf(view))
        for program in view.programs:
            assert tool.Shot(tab, program=program.key) in shots
    assert tool.Shot("Strand") not in shots  # its pages are shot, not the tab bare


def testEveryShotGetsAFileOfItsOwn(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    tool = loadTool()
    names = [tool.fileName(shot) for shot in tool.findShots(mainWindow)]

    assert len(names) == len(set(names))


def testFileNamesAreWhereTheShotIsInCamelCase() -> None:
    tool = loadTool()
    sinus = tool.Shot("Bending Stiffness (1990 Report)", program="SINUS")

    assert tool.fileName(sinus) == "bendingStiffness1990ReportSinus"
    withSlipMap = tool.fileName(sinus, "Slip Map", "Summary")
    assert withSlipMap == "bendingStiffness1990ReportSinusSlipMapSummary"
    assert tool.fileName(tool.Shot("Strand", page="Numerical Entries")) == "strandNumericalEntries"


def testAFailedRunIsRecordedWithoutOpeningADialog(qtbot, monkeypatch) -> None:
    # Restored after the test: silenceErrorDialogs replaces the module's showError for good.
    monkeypatch.setattr(mainWindowModule, "showError", mainWindowModule.showError)
    errors: list[str] = []
    loadTool().silenceErrorDialogs(errors)
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    mainWindow.noSlipView.errorMessage.emit("DEPLACE failed", "the strand cannot be built")

    assert errors == ["DEPLACE failed: the strand cannot be built"]
