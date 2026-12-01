"""Extract native raster images and export selected page regions."""

from pathlib import Path
from contextlib import closing

import pypdfium2 as pdfium
import pypdfium2.raw as raw


def _images_at(page, point, form=None, depth=0):
    if depth >= 32:
        return
    for obj in page.get_objects(max_depth=1, form=form):
        if obj.type not in (raw.FPDF_PAGEOBJ_IMAGE, raw.FPDF_PAGEOBJ_FORM):
            continue
        matrix = obj.get_matrix()
        determinant = matrix.a * matrix.d - matrix.b * matrix.c
        if abs(determinant) < 1e-12:
            continue
        x, y = point[0] - matrix.e, point[1] - matrix.f
        local = ((matrix.d * x - matrix.c * y) / determinant,
                 (-matrix.b * x + matrix.a * y) / determinant)
        if obj.type == raw.FPDF_PAGEOBJ_FORM:
            yield from _images_at(page, local, obj, depth + 1)
        elif 0 <= local[0] <= 1 and 0 <= local[1] <= 1:
            yield obj


def extract_clicked_image(source: Path, page_index: int, point, destination: Path, *, password: str | None = None):
    """Save the last painted raster image at normalized displayed-page coordinates.

    Export the entire underlying raster, including its mask, rather than a crop
    of the rendered page. Page and image transforms affect hit-testing only.
    """
    if len(point) != 2 or not all(0 <= float(value) <= 1 for value in point):
        raise ValueError("Invalid image selection position")
    with closing(pdfium.PdfDocument(str(source), password=password)) as document:
        if not 0 <= page_index < len(document):
            raise ValueError("Invalid image selection page index")
        with closing(document[page_index]) as page:
            left, bottom, right, top = page.get_bbox()
            width, height = right - left, top - bottom
            x, y = map(float, point)
            rotation = page.get_rotation()
            if rotation == 90:
                position = left + y * width, bottom + x * height
            elif rotation == 180:
                position = right - x * width, bottom + y * height
            elif rotation == 270:
                position = right - y * width, top - x * height
            else:
                position = left + x * width, top - y * height
            hits = list(_images_at(page, position))
            if not hits:
                return None
            image = hits[-1]
            width, height = image.get_px_size()
            original_matrix = image.get_matrix()
            try:
                image.set_matrix(pdfium.PdfMatrix(width, 0, 0, height, 0, 0))
                with closing(image.get_bitmap(render=True, scale_to_original=False)) as bitmap:
                    bitmap.to_pil().save(destination, "PNG")
            finally:
                image.set_matrix(original_matrix)
            return {"path": str(destination), "width": width, "height": height}


def extract_region(source: Path, page_index: int, start, end, destination: Path,
                   *, password=None, annotation_changes=()):
    """Export a displayed rectangle as PDF, PNG and optional outlined SVG.

    PDF boxes crop the view; content outside the rectangle is retained.
    """
    from math import ceil, isfinite
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import RectangleObject
    from repdf.core import _unlock

    if len(start) != 2 or len(end) != 2:
        raise ValueError("Invalid region selection")
    values = [float(value) for point in (start, end) for value in point]
    if not all(isfinite(v) for v in values):
        raise ValueError("Invalid region selection")
    x0, y0, x1, y1 = [max(0., min(1., v)) for v in values]
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    if x1 - x0 < 1e-6 or y1 - y0 < 1e-6:
        raise ValueError("Empty region selection")
    with closing(pdfium.PdfDocument(str(source), password=password)) as document:
        if not 0 <= page_index < len(document):
            raise ValueError("Invalid image selection page index")
        with closing(document[page_index]) as page:
            left, bottom, right, top = page.get_bbox()
            rotation = page.get_rotation()
    width, height = right - left, top - bottom

    def position(x, y):
        if rotation == 90:
            return left + y * width, bottom + x * height
        if rotation == 180:
            return right - x * width, bottom + y * height
        if rotation == 270:
            return right - y * width, top - x * height
        return left + x * width, top - y * height

    a, b = position(x0, y0), position(x1, y1)
    bounds = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
    pdf_path = destination.with_suffix('.pdf')
    png_path = destination.with_suffix('.png')
    try:
        with source.open('rb') as stream:
            reader = PdfReader(stream)
            _unlock(reader, password)
            pages = reader.pages
            if annotation_changes:
                source_writer = PdfWriter()
                source_writer.clone_document_from_reader(reader)
                from repdf.annotation_data import apply_changes
                apply_changes(source_writer, annotation_changes)
                pages = source_writer.pages
            writer = PdfWriter()
            page = writer.add_page(pages[page_index])
            for box in ('mediabox', 'cropbox', 'trimbox', 'bleedbox', 'artbox'):
                setattr(page, box, RectangleObject(bounds))
            writer.write(pdf_path)
        with closing(pdfium.PdfDocument(str(pdf_path))) as document:
            with closing(document[0]) as page:
                width, height = page.get_size()
                scale = min(300 / 72, (30_000_000 / (width * height)) ** .5)
                while ceil(width * scale) * ceil(height * scale) > 30_000_000:
                    scale *= .999
                with closing(page.render(scale=scale, draw_annots=True)) as bitmap:
                    with bitmap.to_pil() as image:
                        image.save(png_path, 'PNG', dpi=(scale * 72, scale * 72))
                        result = {'path': str(png_path), 'pdf_path': str(pdf_path),
                                  'width': image.width, 'height': image.height, 'region': True}
        # An unavailable SVG converter must not prevent PDF or PNG extraction.
        try:
            svg_path = destination.with_suffix('.svg')
            export_outlined_svg(pdf_path, svg_path)
            result['svg_path'] = str(svg_path)
        except (OSError, ValueError) as exc:
            result['svg_error'] = str(exc)
        return result
    except Exception:
        pdf_path.unlink(missing_ok=True)
        png_path.unlink(missing_ok=True)
        destination.with_suffix('.svg').unlink(missing_ok=True)
        raise


def export_outlined_svg(source: Path, destination: Path):
    """Use Poppler/Cairo glyph outlines; never publish font-dependent SVG text."""
    import shutil
    import subprocess
    import sys
    import xml.etree.ElementTree as ET
    from repdf.strings import tr

    converter = shutil.which('pdftocairo')
    if converter is None and sys.platform == 'darwin':
        converter = next((str(path) for path in
                          (Path('/opt/homebrew/bin/pdftocairo'), Path('/usr/local/bin/pdftocairo'))
                          if path.is_file()), None)
    if converter is None:
        raise OSError(tr('SVG 匯出需要 Poppler。Windows：scoop install poppler；macOS／Linux：brew install poppler。'))
    try:
        subprocess.run([converter, '-svg', '-f', '1', '-l', '1',
                        str(source.resolve()), str(destination.resolve())],
                       check=True, capture_output=True, timeout=45,
                       creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
        root = ET.parse(destination).getroot()
        if root.tag != '{http://www.w3.org/2000/svg}svg':
            raise ValueError(tr('SVG 轉換結果無效。'))
        if any(node.tag.rsplit('}', 1)[-1].lower() in
               {'text', 'tspan', 'textpath', 'font', 'font-face'} for node in root.iter()):
            raise ValueError(tr('SVG 文字未完整轉為路徑。'))
    except Exception as exc:
        destination.unlink(missing_ok=True)
        if isinstance(exc, (subprocess.SubprocessError, ET.ParseError)):
            raise OSError(tr('SVG 轉換失敗：{p0}', p0=exc)) from exc
        raise
