import io
import json
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject,
    NameObject, NumberObject,
)

from repdf.images import extract_clicked_image


def image_pdf(path, *, rotation=0, crop=False, form=False, alpha=False, matrix="100 0 0 80 40 60", overlap=False):
    writer = PdfWriter()
    page = writer.add_blank_page(240, 240)
    stream = DecodedStreamObject()
    stream.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Image'),
                   NameObject('/Width'): NumberObject(4), NameObject('/Height'): NumberObject(2),
                   NameObject('/BitsPerComponent'): NumberObject(8), NameObject('/ColorSpace'): NameObject('/DeviceRGB')})
    pixels = bytes([255, 0, 0] * 4 + [0, 0, 255] * 4)
    stream.set_data(pixels)
    if alpha:
        mask = DecodedStreamObject()
        mask.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Image'),
                     NameObject('/Width'): NumberObject(4), NameObject('/Height'): NumberObject(2),
                     NameObject('/BitsPerComponent'): NumberObject(8), NameObject('/ColorSpace'): NameObject('/DeviceGray')})
        mask.set_data(bytes([0, 255, 255, 255] * 2))
        stream[NameObject('/SMask')] = writer._add_object(mask)
    resources = DictionaryObject({NameObject('/XObject'): DictionaryObject({NameObject('/Im'): writer._add_object(stream)})})
    content = f'q {matrix} cm /Im Do Q'.encode()
    if overlap:
        other = DecodedStreamObject()
        other.update(stream)
        other.set_data(bytes([0, 255, 0] * 8))
        resources['/XObject'][NameObject('/Top')] = writer._add_object(other)
        content += b' q 50 0 0 40 60 80 cm /Top Do Q'
    if form:
        container = DecodedStreamObject()
        container.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Form'),
                          NameObject('/BBox'): ArrayObject([NumberObject(0), NumberObject(0), NumberObject(240), NumberObject(240)]),
                          NameObject('/Matrix'): ArrayObject([FloatObject(v) for v in (0.5, 0, 0, 0.5, 80, 40)]),
                          NameObject('/Resources'): resources})
        container.set_data(content)
        resources = DictionaryObject({NameObject('/XObject'): DictionaryObject({NameObject('/Fm'): writer._add_object(container)})})
        content = b'/Fm Do'
    contents = DecodedStreamObject()
    contents.set_data(content)
    page[NameObject('/Resources')] = resources
    page[NameObject('/Contents')] = writer._add_object(contents)
    if rotation:
        page.rotate(rotation)
    if crop:
        page.cropbox.lower_left = (20, 20)
        page.cropbox.upper_right = (220, 220)
    writer.write(path)


@pytest.mark.parametrize('rotation,point', [(0, (90/240, 140/240)), (90, (100/240, 90/240)),
                                           (180, (150/240, 100/240)), (270, (140/240, 150/240))])
def test_extract_native_pixels_with_page_rotation(tmp_path, rotation, point):
    source, output = tmp_path / 'source.pdf', tmp_path / 'image.png'
    image_pdf(source, rotation=rotation)
    before = source.read_bytes()
    result = extract_clicked_image(source, 0, point, output)
    assert (result['width'], result['height']) == (4, 2)
    with Image.open(output) as image:
        assert image.size == (4, 2)
        assert image.getpixel((1, 0))[:3] == (255, 0, 0)
        assert image.getpixel((1, 1))[:3] == (0, 0, 255)
    assert source.read_bytes() == before


@pytest.mark.parametrize('options,point', [({'crop': True}, (70/200, 120/200)),
                                         ({'form': True}, (125/240, 150/240)),
                                         ({'matrix': '80 40 -40 80 100 40'}, (120/240, 140/240))])
def test_hit_test_crop_nested_form_and_image_transform(tmp_path, options, point):
    source, output = tmp_path / 'source.pdf', tmp_path / 'image.png'
    image_pdf(source, **options)
    assert extract_clicked_image(source, 0, point, output) is not None
    # Outside the embedded image (including its rotated bounding rectangle).
    assert extract_clicked_image(source, 0, (0.05, 0.05), tmp_path / 'none.png') is None
    assert not (tmp_path / 'none.png').exists()
    if 'matrix' in options:
        assert extract_clicked_image(source, 0, (70/240, 190/240), tmp_path / 'corner.png') is None


def test_extract_applies_soft_mask_and_chooses_last_painted_image(tmp_path):
    source, output = tmp_path / 'source.pdf', tmp_path / 'image.png'
    image_pdf(source, alpha=True)
    extract_clicked_image(source, 0, (90/240, 140/240), output)
    with Image.open(output) as image:
        assert image.mode == 'RGBA'
        assert image.getpixel((0, 0))[3] == 0
        assert image.getpixel((1, 0)) == (255, 0, 0, 255)
    image_pdf(source, overlap=True)
    extract_clicked_image(source, 0, (90/240, 140/240), output)
    with Image.open(output) as image:
        assert image.getpixel((1, 0))[:3] == (0, 255, 0)


def test_image_worker_protocol_and_no_hit(tmp_path):
    from repdf.render_worker import serve

    source = tmp_path / 'source.pdf'
    image_pdf(source)
    requests = [{'type': 'extract_image', 'source': str(source), 'page': 0,
                 'point': point, 'output_dir': str(tmp_path), 'generation': generation}
                for generation, point in ((1, (90/240, 140/240)), (2, (0.05, 0.05)))]
    output = io.StringIO()
    serve(io.StringIO('\n'.join(json.dumps(request) for request in requests)), output)
    messages = [json.loads(line) for line in output.getvalue().splitlines()]
    assert [message['type'] for message in messages] == ['ready', 'image', 'done', 'image', 'done']
    assert Path(messages[1]['image']['path']).is_file()
    assert messages[3]['image'] is None


@pytest.mark.parametrize('password', [None, 'image-secret'])
def test_click_image_saves_native_png_and_supports_fullscreen(qtbot, monkeypatch, tmp_path, password):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFileDialog
    from repdf.app import DocumentView, MainWindow

    source, output = tmp_path / 'source.pdf', tmp_path / 'saved.png'
    image_pdf(source, alpha=True)
    if password:
        writer = PdfWriter(clone_from=source)
        writer.encrypt(password, algorithm='AES-256')
        source = tmp_path / 'locked-image.pdf'
        writer.write(source)
    original = source.read_bytes()
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    assert not window.extract_image_action.isEnabled()
    doc = window._new_document(source)
    doc.password = password
    doc.loaded(1)
    doc.page_sizes[0] = (240, 240)
    image = QImage(240, 240, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    doc.page_cards[0].set_image(image)
    window._sync_controls()
    window.show()
    qtbot.waitExposed(window)
    assert window.extract_image_action.isEnabled()
    window.copy_text_action.setChecked(True)
    window.extract_image_action.setChecked(True)
    assert not window.copy_text_action.isChecked()
    assert not window.region_ocr_action.isChecked()
    label = doc.page_cards[0].preview
    assert label.image_mode
    parents = []

    def save_dialog(parent, *_args):
        parents.append(parent)
        return str(output), ''

    monkeypatch.setattr(QFileDialog, 'getSaveFileName', save_dialog)
    from PySide6.QtWidgets import QApplication
    QApplication.clipboard().setText('keep clipboard')
    qtbot.mouseClick(label, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
    qtbot.waitUntil(lambda: '此位置沒有' in window.statusBar().currentMessage(), timeout=5000)
    assert parents == []
    assert QApplication.clipboard().text() == 'keep clipboard'
    qtbot.mouseClick(label, Qt.MouseButton.LeftButton, pos=QPoint(90, 140))
    qtbot.waitUntil(output.exists, timeout=5000)
    with Image.open(output) as saved:
        assert saved.size == (4, 2)
        assert saved.getpixel((0, 0))[3] == 0
    assert parents == [window]
    output = tmp_path / 'fullscreen.png'
    window._show_fullscreen_preview()
    viewer = window._fullscreen_preview
    qtbot.waitExposed(viewer)
    label = viewer.label
    assert label.image_mode
    qtbot.mouseClick(label, Qt.MouseButton.LeftButton,
                    pos=QPoint(round(label.width() * 90/240), round(label.height() * 140/240)))
    qtbot.waitUntil(output.exists, timeout=5000)
    assert parents[-1] is viewer
    with Image.open(output) as saved:
        assert saved.size == (4, 2)
    viewer.close()
    window.region_ocr_action.setChecked(True)
    assert not window.extract_image_action.isChecked()
    assert not doc.page_cards[0].preview.image_mode
    assert source.read_bytes() == original


def test_late_image_result_is_discarded_after_mode_change_or_tab_close(qtbot, monkeypatch, tmp_path):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFileDialog
    from repdf.app import DocumentView, MainWindow

    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    doc = window._new_document(tmp_path / 'source.pdf')
    doc.loaded(1)
    image = QImage(240, 240, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    doc.page_cards[0].set_image(image)
    doc.page_sizes[0] = (240, 240)
    window._sync_controls()
    window.show()
    monkeypatch.setattr(window.render_service, 'request_image', lambda *_args, **_kwargs: None)
    dialogs = []
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *_args: (dialogs.append(True), ''))
    for close in (False, True):
        window.extract_image_action.setChecked(True)
        label = doc.page_cards[0].preview
        window._copy_text_selection(doc, 0, label, QPoint(90, 140), QPoint(90, 140))
        generation = window._next_generation
        path = Path(window.preview_temp.name) / f'g{generation}-image.png'
        image.save(str(path))
        path.with_suffix('.pdf').write_bytes(b'stale region')
        path.with_suffix('.svg').write_text('<svg/>')
        if close:
            window.close_tab(0)
        else:
            window.copy_text_action.setChecked(True)
        window._handle_render_message({'type': 'image', 'generation': generation,
                                      'image': {'path': str(path), 'width': 240, 'height': 240}})
        assert not path.exists()
        assert not path.with_suffix('.pdf').exists()
        assert not path.with_suffix('.svg').exists()
    assert dialogs == []


@pytest.mark.parametrize('rotation', [0, 90, 180, 270])
@pytest.mark.parametrize('password', [None, 'region-secret'])
def test_region_preserves_vectors_crop_rotation_and_pixels(tmp_path, rotation, password):
    from contextlib import closing
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    from pypdf import PdfReader
    from repdf.images import extract_region

    source = tmp_path / 'vector.pdf'
    writer = PdfWriter()
    page = writer.add_blank_page(240, 320)
    page.cropbox.lower_left = (20, 30)
    page.cropbox.upper_right = (220, 290)
    stream = DecodedStreamObject()
    stream.set_data(b'1 0 0 rg 20 30 100 130 re f 0 0 1 rg 120 160 100 130 re f')
    page[NameObject('/Contents')] = writer._add_object(stream)
    page.rotate(rotation)
    if password:
        writer.encrypt(password, algorithm='AES-256')
    writer.write(source)
    original = source.read_bytes()
    # Reversed drag must produce the same rectangle.
    result = extract_region(source, 0, (.75, .8), (.15, .2), tmp_path / 'region.png', password=password)
    assert len(PdfReader(result['pdf_path']).pages) == 1
    with closing(pdfium.PdfDocument(str(source), password=password)) as document:
        with closing(document[0]) as original_page:
            with closing(original_page.render(scale=1)) as bitmap:
                reference = bitmap.to_pil().convert('RGB')
    with closing(pdfium.PdfDocument(result['pdf_path'])) as document:
        with closing(document[0]) as page:
            assert any(obj.type == raw.FPDF_PAGEOBJ_PATH for obj in page.get_objects())
            assert not any(obj.type == raw.FPDF_PAGEOBJ_IMAGE for obj in page.get_objects())
            width, height = page.get_size()
            assert width == pytest.approx(reference.width * .6)
            assert height == pytest.approx(reference.height * .6)
    with Image.open(result['path']) as image:
        assert image.width == result['width']
        assert image.height == result['height']
        for u, v in ((.1, .1), (.9, .1), (.1, .9), (.9, .9)):
            expected = reference.getpixel((int(reference.width * (.15 + .6*u)),
                                           int(reference.height * (.2 + .6*v))))
            assert image.convert('RGB').getpixel((int(image.width*u), int(image.height*v))) == expected
    assert source.read_bytes() == original


@pytest.mark.parametrize('start,end', [((0, 0), (0, 1)), ((0, 0), (1, 0)),
                                        ((float('nan'), 0), (1, 1))])
def test_region_rejects_empty_or_invalid_selection(tmp_path, start, end):
    from repdf.images import extract_region
    with pytest.raises(ValueError):
        extract_region(tmp_path / 'unused.pdf', 0, start, end, tmp_path / 'region.png')
    assert not list(tmp_path.glob('region.*'))


@pytest.mark.parametrize('extension,fullscreen', [('pdf', False), ('png', True), ('svg', False), ('svg', True)])
def test_drag_region_exports_in_window_and_fullscreen(qtbot, monkeypatch, tmp_path, extension, fullscreen):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFileDialog
    from pypdf import PdfReader
    from repdf.app import DocumentView, MainWindow

    if extension == 'svg':
        import shutil
        if not shutil.which('pdftocairo'):
            pytest.skip('Poppler is required for SVG integration tests')
    source, output = tmp_path / 'source.pdf', tmp_path / ('selected.' + extension)
    image_pdf(source)
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    doc = window._new_document(source)
    doc.loaded(1)
    doc.page_sizes[0] = (240, 240)
    image = QImage(240, 240, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    doc.page_cards[0].set_image(image)
    window._sync_controls()
    window.show()
    qtbot.waitExposed(window)
    window.extract_image_action.setChecked(True)
    if fullscreen:
        window._show_fullscreen_preview()
        qtbot.waitExposed(window._fullscreen_preview)
    label = window._fullscreen_preview.label if fullscreen else doc.page_cards[0].preview
    request_image = window.render_service.request_image

    def assert_busy_then_request(*args, **kwargs):
        notice = window._image_notices[window._next_generation]
        assert notice.parentWidget() is label.window()
        assert notice.isVisible() and notice.timer.isActive()
        request_image(*args, **kwargs)

    def save_region(_parent, _title, _suggestion, filters):
        assert '*.svg' in filters
        assert not window._image_notices
        return str(output), ''

    monkeypatch.setattr(window.render_service, 'request_image', assert_busy_then_request)
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', save_region)
    start = QPoint(round(label.width()*.2), round(label.height()*.2))
    end = QPoint(round(label.width()*.8), round(label.height()*.8))
    qtbot.mousePress(label, Qt.MouseButton.LeftButton, pos=start)
    qtbot.mouseMove(label, pos=end)
    qtbot.mouseRelease(label, Qt.MouseButton.LeftButton, pos=end)
    qtbot.waitUntil(output.exists, timeout=10000)
    if extension == 'pdf':
        assert float(PdfReader(output).pages[0].cropbox.width) == pytest.approx(144, abs=1)
    elif extension == 'svg':
        import xml.etree.ElementTree as ET
        assert ET.parse(output).getroot().tag == '{http://www.w3.org/2000/svg}svg'
    else:
        with Image.open(output) as saved:
            assert saved.width == pytest.approx(600, abs=3)
    assert not list(Path(window.preview_temp.name).glob('g*-image.*'))
    if fullscreen:
        window._fullscreen_preview.close()



def test_region_worker_applies_annotation_snapshot(tmp_path):
    from pypdf import PdfReader
    from PySide6.QtWidgets import QApplication
    from repdf.annotation_editor import DEFAULT_MARK
    from repdf.annotation_graphics import appearance
    from repdf.render_worker import serve

    app = QApplication.instance() or QApplication([])
    source = tmp_path / 'source.pdf'
    image_pdf(source)
    model = {**DEFAULT_MARK, 'id': 'region-mark', 'page': 0, 'kind': 'underline',
             'geometry': {'box': [0, 0, 240, 240], 'rotation': 0},
             'quads': [[60, 180, 140, 180, 60, 160, 140, 160]], 'text': 'test'}
    model['appearance_pdf'] = appearance(model)
    request = {'type': 'extract_image', 'source': str(source), 'page': 0,
               'region': [[.2, .2], [.8, .8]], 'output_dir': str(tmp_path), 'generation': 1,
               'annotation_changes': [model]}
    output = io.StringIO()
    serve(io.StringIO(json.dumps(request)), output)
    messages = [json.loads(line) for line in output.getvalue().splitlines()]
    assert [m['type'] for m in messages] == ['ready', 'image', 'done']
    result = messages[1]['image']
    assert result['region']
    page = PdfReader(result['pdf_path']).pages[0]
    assert page['/Annots'][0].get_object()['/Subtype'] == '/Underline'
    assert '/AP' in page['/Annots'][0].get_object()
    assert not PdfReader(source).pages[0].get('/Annots')


@pytest.fixture
def svg_text_font(qapp):
    from PySide6.QtGui import QFontDatabase
    candidates = ['C:/Windows/Fonts/msjh.ttc', '/System/Library/Fonts/PingFang.ttc',
                  '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']
    for candidate in candidates:
        if Path(candidate).is_file():
            identifier = QFontDatabase.addApplicationFont(candidate)
            if identifier >= 0:
                yield QFontDatabase.applicationFontFamilies(identifier)[0]
                QFontDatabase.removeApplicationFont(identifier)
                return
    pytest.skip('No test font available')


@pytest.mark.parametrize('rotation', [0, 90, 180, 270])
def test_svg_text_is_paths_and_vectors_are_preserved(qtbot, tmp_path, rotation, svg_text_font):
    import shutil
    import xml.etree.ElementTree as ET
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QFont, QImage, QPainter, QPdfWriter
    from PySide6.QtSvg import QSvgRenderer
    from pypdf import PdfReader
    from repdf.images import extract_region

    if not shutil.which('pdftocairo'):
        pytest.skip('Poppler is required for SVG integration tests')
    source = tmp_path / 'text.pdf'
    pdf = QPdfWriter(str(source))
    pdf.setResolution(72)
    painter = QPainter(pdf)
    painter.setFont(QFont(svg_text_font, 18))
    painter.drawText(70, 120, 'Vector text 文字轉路徑')
    painter.fillRect(QRectF(70, 150, 140, 100), Qt.GlobalColor.blue)
    painter.end()
    del pdf
    assert 'Vector' in PdfReader(source).pages[0].extract_text()
    writer = PdfWriter()
    writer.add_page(PdfReader(source).pages[0]).rotate(rotation)
    rotated = tmp_path / 'rotated.pdf'
    writer.write(rotated)
    result = extract_region(rotated, 0, (0, 0), (1, 1), tmp_path / 'region.png')
    svg = Path(result['svg_path'])
    root = ET.parse(svg).getroot()
    tags = [node.tag.rsplit('}', 1)[-1] for node in root.iter()]
    assert 'path' in tags
    assert 'use' in tags  # Glyph outlines reused through SVG references.
    assert not {'text', 'tspan', 'font', 'font-face', 'image'}.intersection(tags)
    assert 'font-family' not in svg.read_text(encoding='utf-8')
    renderer = QSvgRenderer(str(svg))
    assert renderer.isValid()
    canvas = QImage(600, 600, QImage.Format.Format_ARGB32)
    canvas.fill(Qt.GlobalColor.white)
    painter = QPainter(canvas)
    renderer.render(painter)
    painter.end()
    canvas.save(str(tmp_path / 'rendered-svg.png'))
    assert any(canvas.pixelColor(x, y) != Qt.GlobalColor.white
               for x in range(0, 600, 8) for y in range(0, 600, 8))


def test_missing_or_failed_svg_converter_keeps_pdf_and_png(tmp_path, monkeypatch):
    import shutil
    import subprocess
    from repdf.images import extract_region, export_outlined_svg

    source = tmp_path / 'source.pdf'
    image_pdf(source)
    # Isolate the missing-tool scenario from a Mac's Homebrew fallback paths.
    monkeypatch.setattr('sys.platform', 'linux')
    monkeypatch.setattr(shutil, 'which', lambda _name: None)
    result = extract_region(source, 0, (.1, .1), (.9, .9), tmp_path / 'region.png')
    assert Path(result['path']).is_file()
    assert Path(result['pdf_path']).is_file()
    assert 'svg_path' not in result
    assert 'Poppler' in result['svg_error']
    monkeypatch.setattr(shutil, 'which', lambda _name: 'converter')
    svg = tmp_path / 'bad.svg'

    def font_dependent_svg(*_args, **_kwargs):
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>unoutlined</text></svg>')

    monkeypatch.setattr(subprocess, 'run', font_dependent_svg)
    with pytest.raises(ValueError):
        export_outlined_svg(source, svg)
    assert not svg.exists()


@pytest.mark.parametrize('finish', ['success', 'error', 'mode', 'close', 'replace'])
def test_extraction_notice_animates_and_stops(qtbot, monkeypatch, tmp_path, finish):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QImage
    from repdf.app import DocumentView, MainWindow

    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    doc = window._new_document(tmp_path / 'source.pdf')
    doc.loaded(1)
    image = QImage(300, 300, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    doc.page_cards[0].set_image(image)
    doc.page_sizes[0] = (300, 300)
    window._sync_controls()
    window.show()
    qtbot.waitExposed(window)
    window.extract_image_action.setChecked(True)
    monkeypatch.setattr(window.render_service, 'request_image', lambda *_args, **_kwargs: None)
    label = doc.page_cards[0].preview
    window._request_image(doc, 0, label, QPoint(200, 200), start=QPoint(30, 30))
    generation = window._next_generation
    notice = window._image_notices[generation]
    assert notice.isVisible()
    assert notice.timer.isActive()
    angle = notice.angle
    qtbot.waitUntil(lambda: notice.angle != angle)
    assert label.window().rect().contains(notice.geometry())
    if finish == 'success':
        window._accept_image(generation, {'image': None})
    elif finish == 'error':
        window._handle_render_message({'type': 'error', 'generation': generation, 'message': 'failed'})
    elif finish == 'mode':
        window.copy_text_action.setChecked(True)
    elif finish == 'close':
        window.close_tab(0)
    else:
        window._request_image(doc, 0, label, QPoint(150, 150), start=QPoint(40, 40))
    assert generation not in window._image_notices
    assert not notice.isVisible()
    assert not notice.timer.isActive()
