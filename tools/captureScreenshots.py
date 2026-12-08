"""Screenshot every page and every program of Strand Slip, as the app itself draws them.

For the app's section of charette-ai-group.github.io/web/academicApps.html, and
anywhere else a picture of the real window is wanted.

    python tools/captureScreenshots.py                 everything, in the dark theme
    python tools/captureScreenshots.py --list          the shots, and the file each becomes
    python tools/captureScreenshots.py NAME ...        only these shots
    python tools/captureScreenshots.py --plot "Slip Map" --detail Summary
    python tools/captureScreenshots.py --theme light

The README's Screenshots section has the commands that make the website's set.

One PNG per shot lands in ``dist/screenshots/<theme>/``, which git ignores: one
for each page of the Strand tab, and one for each program on the program tabs,
taken after that program has run. A shot is named after where it is, then the
program, then any plot and detail asked for: SINUS on Bending Stiffness (1990
Report) is ``bendingStiffness1990ReportSinus.png``, and with ``--plot "Slip Map"
--detail Summary`` it is ``bendingStiffness1990ReportSinusSlipMapSummary.png``.
``--plot`` and ``--detail`` apply to every shot that offers that plot or that
tab, and the others are skipped and said so. Everything takes about a minute.

How, and why:

- **Never your settings.** The window is built against a throwaway settings
  file, as ``--selftest`` does. A screenshot should show the 1991 strand and
  the thesis's own answers rather than whatever was last typed in, and taking
  one must not change what the app reopens with.
- **The real look, with nothing on screen.** It draws on the Windows platform,
  not offscreen: offscreen falls back to Qt's generic Fusion style, which is
  not what the app looks like. The window is flagged ``WA_DontShowOnScreen``,
  so it never appears on the desktop.
- **Everything, from the window itself.** The tabs, the Strand pages and each
  tab's programs are read from the window rather than from a list, so a
  program or a page added later is photographed without touching this file.
- **Runs that finished, and finished well.** A program tab shows nothing until
  it has run, so each program is run on the app's defaults - the manual's own
  examples - and the grab waits until no run is going and the plot has had a
  moment to draw. A run that reports an error is listed, not photographed: the
  dialog it would have opened is swapped for a note, so it cannot stop the
  capture either.
- **Logical pixels.** Saved at the window's own size, 1440 x 900 px, rather
  than in the screen's device pixels (2160 x 1350 at 150 % scaling): plenty for
  a web page, and less than half the weight. ``--device-pixels`` keeps them all.

The website's copies were taken this way and keep these names; they were then
reduced to a 256-colour palette, so a fresh set replaces them file for file.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

projectRoot = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(projectRoot / "src"))
outputRoot = projectRoot / "dist" / "screenshots"

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QMainWindow, QScrollArea, QTabWidget  # noqa: E402

from strandSlip import appConfig  # noqa: E402

windowWidth = 1440
windowHeight = 900  # where every shot starts; a page that scrolls grows it
maxHeight = 2400
quietSeconds = 1.5  # nothing running for this long before a grab, so the plot has drawn
timeoutSeconds = 300.0


@dataclass(frozen=True)
class Shot:
    """One picture: a top-level tab, and the Strand page or the program to show in it."""

    tab: str
    page: str | None = None
    program: str | None = None

    def describe(self) -> str:
        return " > ".join(part for part in (self.tab, self.page, self.program) if part)


def findShots(window: QMainWindow) -> list[Shot]:
    """A shot for each page of a paged tab and each program of a program tab."""
    shots: list[Shot] = []
    for index in range(window.tabs.count()):
        tab = window.tabs.tabText(index)
        view = window.tabs.widget(index)
        programs = getattr(view, "programs", None)
        pages: QTabWidget | None = getattr(view, "pages", None)
        if programs:
            shots += [Shot(tab, program=program.key) for program in programs]
        elif pages is not None and pages.count():
            shots += [Shot(tab, page=pages.tabText(page)) for page in range(pages.count())]
        else:
            shots.append(Shot(tab))
    return shots


def camelCase(*parts: str | None) -> str:
    words = re.findall(r"[A-Za-z0-9]+", " ".join(part for part in parts if part))
    return words[0].lower() + "".join(word[0].upper() + word[1:].lower() for word in words[1:])


def fileName(shot: Shot, plot: str | None = None, detail: str | None = None) -> str:
    """Bending Stiffness (1990 Report) > SINUS is bendingStiffness1990ReportSinus."""
    return camelCase(shot.tab, shot.page, shot.program, plot, detail)


def programViews(window: QMainWindow) -> tuple:
    return (*window.analysisViews, *window.thesisViews)


def running(window: QMainWindow) -> bool:
    return any(view.isRunning() for view in programViews(window))


def settle(app: QApplication, window: QMainWindow, quiet: float = quietSeconds) -> bool:
    """Run the event loop until no program has been running for `quiet` seconds."""
    start = time.monotonic()
    idleSince = None
    while time.monotonic() - start < timeoutSeconds:
        app.processEvents()
        time.sleep(0.03)
        if running(window):
            idleSince = None
        elif idleSince is None:
            idleSince = time.monotonic()
        elif time.monotonic() - idleSince >= quiet:
            return True
    return False


def overflow(window: QMainWindow) -> int:
    """How far the open page would still have to scroll, in pixels."""
    areas = (area for area in window.findChildren(QScrollArea) if area.isVisible())
    return max((area.verticalScrollBar().maximum() for area in areas), default=0)


def tabTitles(tabs: QTabWidget) -> list[str]:
    return [tabs.tabText(index) for index in range(tabs.count())]


def openTab(tabs: QTabWidget, title: str) -> bool:
    titles = tabTitles(tabs)
    if title not in titles:
        return False
    tabs.setCurrentIndex(titles.index(title))
    return True


def choosePlot(view, plot: str) -> bool:
    labels = [view.plotCombo.itemText(index) for index in range(view.plotCombo.count())]
    matches = [index for index, label in enumerate(labels) if label.lower() == plot.lower()]
    if not matches:
        return False
    view.plotCombo.setCurrentIndex(matches[0])
    return True


class Skipped(Exception):
    """This shot does not offer what was asked for: not a failure, just not taken."""


def capture(
    app: QApplication,
    window: QMainWindow,
    shot: Shot,
    plot: str | None,
    detail: str | None,
    errors: list[str],
) -> tuple[QImage, bool]:
    """Show the shot, run its program if it has one, and grab the window."""
    openTab(window.tabs, shot.tab)
    view = window.tabs.currentWidget()
    if shot.page:
        openTab(view.pages, shot.page)
    if (plot or detail) and not shot.program:
        raise Skipped("has no plot or detail tabs")
    if shot.program:
        keys = [program.key for program in view.programs]
        view.programCombo.setCurrentIndex(keys.index(shot.program))
        errors.clear()
        view.run()
    finished = settle(app, window)
    if errors:
        raise RuntimeError(errors[0])
    if plot and not choosePlot(view, plot):
        raise Skipped(f"has no {plot!r} plot")
    if detail and not openTab(view.detailTabs, detail):
        raise Skipped(f"has no {detail!r} tab")
    window.resize(windowWidth, windowHeight)
    finished = settle(app, window) and finished
    extra = overflow(window)
    if extra:
        window.resize(windowWidth, min(maxHeight, windowHeight + extra + 8))
        finished = settle(app, window) and finished
    return window.grab().toImage(), finished


def silenceErrorDialogs(errors: list[str]) -> None:
    """Record a failed run in `errors` instead of opening its dialog, which would wait for a click.

    The views are wired to ``MainWindow.showError`` when the window is built, so
    replacing that method on the window afterwards would reach none of them. The
    method calls the window module's ``showError``, though, so replacing that
    catches every one.
    """
    from strandSlip.ui import mainWindow

    mainWindow.showError = lambda parent, title, message: errors.append(f"{title}: {message}")


def finish(window: QMainWindow, code: int) -> int:
    """A run left going into interpreter shutdown crashes the exit, so stop and wait for them."""
    for view in programViews(window):
        view.shutdown()
    window.close()
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="*", help="only these shots, by name (see --list)")
    parser.add_argument("--plot", help="the plot to show after each run, by its label")
    parser.add_argument("--detail", help="the detail tab to show beside it (Summary...)")
    parser.add_argument("--theme", choices=("dark", "light"), default="dark")
    parser.add_argument("--list", action="store_true", help="list the shots and their names")
    parser.add_argument(
        "--device-pixels",
        action="store_true",
        help="keep the screen's full resolution instead of the window's own size",
    )
    parser.add_argument("--out", type=Path, help="folder to write to (dist/screenshots/<theme>)")
    arguments = parser.parse_args()

    # Before any QApplication exists: offscreen would paint Fusion, not the app's own style.
    os.environ.pop("QT_QPA_PLATFORM", None)
    # Before the window exists: it must read and write a throwaway file, never the user's.
    scratch = Path(tempfile.mkdtemp(prefix="strandSlipScreenshots"))
    appConfig.settingsFile = scratch / "settings.ini"

    from strandSlip.main import setAppIdentity
    from strandSlip.services import themeService
    from strandSlip.ui.mainWindow import MainWindow

    app = QApplication.instance() or QApplication(sys.argv[:1])
    setAppIdentity(app)
    themeService.applyTheme(arguments.theme)
    errors: list[str] = []
    silenceErrorDialogs(errors)
    window = MainWindow()
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    window.resize(windowWidth, windowHeight)
    window.show()
    settle(app, window)

    shots = findShots(window)
    if arguments.list:
        for shot in shots:
            print(f"{fileName(shot):42} {shot.describe()}")
        return finish(window, 0)

    unknown = sorted(set(arguments.names) - {fileName(shot) for shot in shots})
    if unknown:
        print(f"No such shot: {', '.join(unknown)}. See --list.")
        return finish(window, 2)
    wanted = set(arguments.names)
    chosen = [shot for shot in shots if not wanted or fileName(shot) in wanted]

    outDir = arguments.out or outputRoot / arguments.theme
    outDir.mkdir(parents=True, exist_ok=True)
    written = 0
    problems: list[str] = []
    for shot in chosen:
        name = fileName(shot, arguments.plot, arguments.detail)
        try:
            image, finished = capture(app, window, shot, arguments.plot, arguments.detail, errors)
        except Skipped as reason:
            print(f"  skipped  {shot.describe()}: {reason}")
            continue
        except RuntimeError as error:
            problems.append(f"{shot.describe()}: {error}")
            print(f"  FAILED   {shot.describe()}: {error}")
            continue
        if not arguments.device_pixels and image.width() != window.width():
            image = image.scaledToWidth(window.width(), Qt.TransformationMode.SmoothTransformation)
            image.setDevicePixelRatio(1.0)
        image.save(str(outDir / f"{name}.png"))
        written += 1
        print(
            f"  {'ok     ' if finished else 'TIMEOUT'}  {name + '.png':52} "
            f"{image.width()}x{image.height()}"
        )
        if not finished:
            problems.append(f"{name}.png: still running after {timeoutSeconds:.0f} s")

    print(f"\n{written} screenshots written to {outDir}")
    for problem in problems:
        print(f"  - {problem}")
    return finish(window, 1 if problems else 0)


if __name__ == "__main__":
    raise SystemExit(main())
