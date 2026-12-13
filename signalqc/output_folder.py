"""Publish user-facing files together while keeping stage checkpoints private."""
from pathlib import Path
import json
import os
import re
import shutil
import uuid

from .project import atomic_json, filesystem_path, hide_work_file


def _key(path):
    return os.path.normcase(os.path.normpath(str(path)))


def _stamp(path):
    stat = filesystem_path(path).stat()
    return [stat.st_size, stat.st_mtime_ns]


class ResultsLayout:
    def __init__(self, project):
        self.project = Path(project).resolve()
        self.root = self.project / 'Results'
        self.work = self.project / '.signalqc'
        for folder in (self.work, self.root):
            folder.mkdir(exist_ok=True, parents=True)
            if folder.resolve().parent != self.project:
                raise ValueError('Results and work folders must be inside this project.')
        hide_work_file(self.work)
        self.index = self.work / 'saved_files.json'
        try:
            self.files = json.loads(self.index.read_text(encoding='utf-8'))
        except (FileNotFoundError, json.JSONDecodeError):
            # Without a reliable index, all existing files are treated as user files.
            self.files = {}
        self.links = {}
        self.groups = {}
        self.by_visible = {_key(self.root / name): row['owner'] for name, row in self.files.items()
                           if row.get('label') == 'Prepared waveforms'}

    def _owner(self, source):
        path = Path(source).absolute()
        if _key(path) in self.by_visible:
            return self.by_visible[_key(path)]
        return _key(path.relative_to(self.project) if path.is_relative_to(self.project) else path)

    def _available(self, path, owner):
        saved = self.files.get(path.relative_to(self.root).as_posix())
        if saved and saved['owner'] != owner:
            return False
        if path.is_symlink():
            return False
        if not filesystem_path(path).exists():
            return True
        return bool(saved and path.is_file() and saved['stamp'] == _stamp(path))

    def destination(self, source, label, extension, figure=None):
        owner = self._owner(source)
        if figure is not None:
            folder = self.root / 'Figures'
            folder.mkdir(exist_ok=True)
            if folder.resolve().parent != self.root:
                raise ValueError('Figures must be inside Results.')
            for i in range(1, 1000000):
                suffix = '' if i == 1 else f' ({i})'
                path = folder / f'{figure.stem[:110]} - {label}{suffix}{extension}'
                if self._available(path, owner):
                    return path
            raise ValueError('No free figure name.')
        if owner not in self.groups:
            stem = re.sub(r' - (?:Prepared|Filtered) waveforms(?: \(\d+\))?$|_processed(?:_2)?$', '',
                          Path(source).stem, flags=re.I).strip()[:100] or 'Record'
            # Keep matching waveforms and spreadsheets on the same numbered set.
            for i in range(1, 1000000):
                suffix = '' if i == 1 else f' ({i})'
                related = [('Prepared waveforms', '.h5'), ('Filtered waveforms', '.h5'),
                           ('QC results', '.xlsx')]
                if all(self._available(self.root / f'{stem} - {kind}{suffix}{ext}', owner)
                       for kind, ext in related):
                    self.groups[owner] = (stem, suffix)
                    break
        stem, suffix = self.groups[owner]
        path = self.root / f'{stem} - {label}{suffix}{extension}'
        if not self._available(path, owner):
            raise FileExistsError('A file was edited during this run. Resume to save a new set: ' + str(path))
        return path

    def remember(self, source, label, path, original=None):
        name = path.relative_to(self.root).as_posix()
        row = dict(owner=self._owner(source), label=label, stamp=_stamp(path))
        if original is not None:
            row['origin'] = _key(original)
            row['original_stamp'] = _stamp(original)
            self.links[_key(original)] = str(path)
        if label == 'Prepared waveforms':
            self.by_visible[_key(path)] = row['owner']
        self.files[name] = row

    def save(self):
        atomic_json(self.index, self.files)

    def _export(self, original, path, owner):
        old = self.files.get(path.relative_to(self.root).as_posix(), {})
        if (path.is_file() and old.get('origin') == _key(original)
                and old.get('original_stamp') == _stamp(original) and old.get('stamp') == _stamp(path)):
            return
        temp = filesystem_path(path.with_name('.signalqc_' + uuid.uuid4().hex + '.tmp'))
        try:
            # Large generated waveforms and plots can share storage on local filesystems.
            # Never link an input file or a user-editable spreadsheet.
            if original.suffix.lower() != '.xlsx' and original.resolve().is_relative_to(self.work):
                try:
                    os.link(filesystem_path(original), temp)
                except OSError:
                    shutil.copy2(filesystem_path(original), temp)
            else:
                shutil.copy2(filesystem_path(original), temp)
            if not self._available(path, owner):
                raise FileExistsError('Another file was saved during processing: ' + str(path))
            os.replace(temp, filesystem_path(path))
        finally:
            temp.unlink(missing_ok=True)

    def publish(self, stage, source, report):
        if report.get('status') not in ('completed', 'completed_with_issues', 'cached', 'no_accepted_traces'):
            return
        visible = []
        for value in report.get('output_files', []):
            original = Path(value)
            ext = original.suffix.lower()
            figure = None
            group = source
            if ext in ('.h5', '.hdf5') and stage in ('ingestion', 'hdf5_import'):
                label, group, ext = 'Prepared waveforms', original, '.h5'
            elif ext in ('.h5', '.hdf5') and stage == 'filtering':
                label, ext = 'Filtered waveforms', '.h5'
            elif ext == '.png':
                figure = original
                label = {'acceptreject': 'Screening', 'sanity': 'Stability'}.get(stage)
                if not label:
                    label = 'Spectrum' if original.parent.name.upper() == 'FAS' else 'Time histories'
            else:
                continue
            path = self.destination(group, label, ext, figure)
            self._export(original, path, self._owner(group))
            self.remember(group, label, path, original)
            visible.append(str(path))
        if visible:
            self.save()
            report['result_files'] = visible

    def remap(self, rows):
        for row in rows:
            for key in ('source_file', 'processed_hdf5', 'figure_path', 'figure_avd', 'figure_fas'):
                value = row.get(key)
                if value:
                    row[key] = self.links.get(_key(value), value)
