"""Display each finished diagnostic image without blocking the processing workers."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel,
                               QSizePolicy, QVBoxLayout)


class LivePlots(QDialog):
    def __init__(self, parent, toggle):
        super().__init__(parent, Qt.Window | Qt.WindowCloseButtonHint |
                         Qt.WindowMinMaxButtonsHint | Qt.WindowTitleHint)
        self.setWindowTitle('SignalQC · Live plots')
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setModal(False)
        self.toggle = toggle
        self.rejected.connect(lambda: self.toggle.setChecked(False))
        self.toggle.toggled.connect(self._toggle_display)
        self.latest = None
        self.original = QPixmap()

        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.title = QLabel()
        self.title.setTextFormat(Qt.PlainText)
        self.title.setWordWrap(True)
        self.title.setStyleSheet('color:#163853;font-size:12pt;font-weight:600;')
        bar.addWidget(self.title, 1)
        self.decision = QLabel()
        self.decision.setTextFormat(Qt.PlainText)
        bar.addWidget(self.decision)
        self.mode = QComboBox()
        self.mode.setAccessibleName('Filtering plot')
        self.mode.addItems(['Time histories', 'Fourier spectrum'])
        self.mode.currentIndexChanged.connect(self._render)
        bar.addWidget(self.mode)
        layout.addLayout(bar)
        self.canvas = QLabel()
        self.canvas.setAlignment(Qt.AlignCenter)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.setStyleSheet('background:white;')
        layout.addWidget(self.canvas, 1)
        footer = QLabel('Close this window to hide live plots. Processing continues.')
        footer.setWordWrap(True)
        layout.addWidget(footer)
        self.setMinimumSize(420, 300)
        available = parent.screen().availableGeometry()
        self.resize(min(1000, int(available.width() * .84)),
                    min(820, int(available.height() * .82)))

    def finish(self):
        self.hide()
        self.latest = None
        self.canvas.clear()
        self.original = QPixmap()

    def _toggle_display(self, on):
        if on and self.latest:
            self.present(self.latest)
        else:
            self.hide()

    def present(self, event):
        self.latest = event
        if not self.toggle.isChecked() or not self.toggle.isEnabled():
            return
        stage = 'Stage 1 · Accept / reject' if event['stage'] == 'acceptreject' else 'Stage 2 · Filtering'
        self.title.setText(stage + '\n' + event['label'])
        rejected = event['decision'] == 'rejected'
        color = '#ae3935' if rejected else '#106f5b'
        self.decision.setStyleSheet('font-weight:700;color:white;border-radius:5px;padding:7px 12px;background:' + color)
        self.decision.setText(event['decision'].capitalize())
        self.mode.setVisible(bool(event.get('spectrum_path')))
        self._render()
        if not self.isVisible():
            self.show()

    def _render(self):
        if not self.latest:
            return
        spectrum = self.latest.get('spectrum_path')
        path = spectrum if self.mode.currentIndex() and spectrum else self.latest['plot_path']
        self.original = QPixmap(path, 'PNG')
        if self.original.isNull():
            self.canvas.setText('Plot unavailable for this record.')
        else:
            self._fit()

    def _fit(self):
        if not self.original.isNull():
            self.canvas.setPixmap(self.original.scaled(self.canvas.size(), Qt.KeepAspectRatio,
                                                       Qt.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()
