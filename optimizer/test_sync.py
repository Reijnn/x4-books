"""Run: docker compose run --rm optimizer python test_sync.py"""
import io
import os
import tempfile
import zipfile
from pathlib import Path

from PIL import Image

import sync

sync.DEVICE = "X4"  # whatever .env says

OPF = ('<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="i"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
       '<dc:identifier id="i">x</dc:identifier><dc:title>T</dc:title><dc:creator>A</dc:creator></metadata><manifest><item id="a" href="a.xhtml" media-type="application/xhtml+xml"/>'
       '<item id="p" href="p.png" media-type="image/png"/></manifest><spine><itemref idref="a"/></spine></package>')


NCX = ('<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" content="It\'s"/></head>'
       '<docTitle><text>T</text></docTitle><navMap/></ncx>')


def book(path, text, image=None, opf=OPF):
    if image is None:
        buf = io.BytesIO()
        Image.new("RGB", (1500, 2000), "red").save(buf, "PNG")
        image = buf.getvalue()
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles>'
                   '<rootfile full-path="c.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("c.opf", opf)
        z.writestr("toc.ncx", NCX)
        z.writestr("a.xhtml", f'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>T</title></head><body><p>{text}</p><img src="p.png"/></body></html>')
        z.writestr("p.png", image)


with tempfile.TemporaryDirectory() as tmp:
    src, out = Path(tmp, "books"), Path(tmp, "out")
    out.mkdir()
    a, b = Path("Author/One/a.epub"), Path("Author/Two/b.epub")
    book(src / a, "first")
    before = (src / a).read_bytes()

    sync.sync(src, out)
    assert not (out / a).exists(), "a file that was just written must wait"

    sync.SETTLE = -1
    book(src / b, "broken image", b"not a png")
    (src / "Author/One/._a.epub").write_bytes(b"macOS junk")
    (src / "Author/bad.epub").write_bytes(b"not a zip")
    sync.sync(src, out)
    with zipfile.ZipFile(out / a) as z:
        assert Image.open(io.BytesIO(z.read("p.jpg"))).size == (480, 640)
        assert b"first" in z.read("a.xhtml")
    assert (out / b).read_bytes() == (src / b).read_bytes(), "a broken image means the original is used"
    assert (out / "Author/bad.epub").read_bytes() == b"not a zip"
    assert not (out / "Author/One/._a.epub").exists()
    assert (src / a).read_bytes() == before, "originals are never changed"

    for title, expected in (("<dc:title>0062407805 (N)</dc:title>", b">File Name<"), ("", b">File Name<"), ("<dc:title>1984</dc:title>", b">1984<")):
        c = Path("Author/File Name.epub")
        book(src / c, "third", opf=OPF.replace("<dc:title>T</dc:title>", title))
        sync.convert(src / c, out / c)
        with zipfile.ZipFile(out / c) as z:
            assert expected in z.read("c.opf")
            assert b'content="x"' in z.read("toc.ncx"), "an apostrophe must not break the contents file"
            assert z.infolist()[0].filename == "mimetype" and z.infolist()[0].compress_type == 0
        (src / c).unlink()

    book(src / "loose.epub", "loose")
    sync.sync(src, out)
    assert (out / "loose/loose.epub").exists(), "a book without a folder gets one"
    (src / "loose.epub").unlink()
    sync.sync(src, out)
    assert not (out / "loose").exists()

    d = Path("Author/Cover/d.epub")
    book(src / d, "cover", opf=OPF.replace("</metadata>", '<meta name="cover" content="p"/></metadata>').replace(
        "<manifest>", '<manifest><item id="next" href="cover3.png" media-type="image/png"/>'))
    sync.convert(src / d, out / d)
    with zipfile.ZipFile(out / d) as z:
        assert b'name="cover" content="p"' in z.read("c.opf"), "the book's own cover is kept"
        cover = Image.open(io.BytesIO(z.read("p.jpg")))
        assert (cover.mode, cover.size) == ("RGB", (480, 640)), "the cover stays in color"
    assert Image.open(io.BytesIO(zipfile.ZipFile(out / a).read("p.jpg"))).mode == "L", "other images are gray"
    (src / d).unlink()

    e = Path("Author/Clash/e.epub")
    book(src / e, 'clash <img src="p.jpg"/><img src="xp.png"/>', opf=OPF.replace("</metadata>", '<meta name="cover" content="j"/></metadata>').replace(
        "<manifest>", '<manifest><item id="j" href="p.jpg" media-type="image/jpeg"/><item id="x" href="xp.png" media-type="image/png"/>'))
    with zipfile.ZipFile(src / e, "a") as z:
        for name, color, kind in (("p.jpg", "blue", "JPEG"), ("xp.png", "red", "PNG")):
            buf = io.BytesIO()
            Image.new("RGB", (1500, 2000), color).save(buf, kind)
            z.writestr(name, buf.getvalue())
    sync.convert(src / e, out / e)
    with zipfile.ZipFile(out / e) as z:
        assert sorted(n for n in z.namelist() if n.endswith(".jpg")) == ["p-png.jpg", "p.jpg", "xp.jpg"], "p.png and p.jpg stay two files"
        for link in (b'"p-png.jpg"', b'"p.jpg"', b'"xp.jpg"'):
            assert link in z.read("a.xhtml") and link in z.read("c.opf")
        r, _, b_ = Image.open(io.BytesIO(z.read("p.jpg"))).getpixel((100, 100))
        assert b_ > 200 > r, "the cover is the picture the book names"
    (src / e).unlink()

    done = (out / a).stat().st_ino
    sync.sync(src, out)
    assert (out / a).stat().st_ino == done, "unchanged books are not done again"

    book(src / a, "second")
    os.utime(src / a, (1e9, 1e9))
    sync.sync(src, out)
    assert b"second" in zipfile.ZipFile(out / a).read("a.xhtml")

    (src / b).unlink()
    sync.sync(src, out)
    assert not (out / "Author/Two").exists() and (out / a).exists()

    # Harmful files: one unpacks to 3 GB, one keeps a search pattern busy for ages.
    sync.TIME_LIMIT = 5
    for name, content in (("bomb", b"\0" * 1024**2), ("slow", b'<svg><image href="a">' * 20_000)):
        bad = Path("Harmful") / f"{name}.epub"
        book(src / bad, "x")
        with zipfile.ZipFile(src / bad, "a", zipfile.ZIP_DEFLATED) as z:
            with z.open("big.xhtml", "w", force_zip64=True) as f:
                for _ in range(3000 if name == "bomb" else 1):
                    f.write(content)
        sync.sync(src, out)
        assert (out / bad).read_bytes() == (src / bad).read_bytes(), f"{name}: the original is used"
        (src / bad).unlink()
    sync.sync(src, out)

    sync.DEVICE = "X3"
    sync.sync(src, out)
    with zipfile.ZipFile(out / a) as z:
        assert Image.open(io.BytesIO(z.read("p.jpg"))).size == (528, 704), "a new screen means new copies"
    done = (out / a).stat().st_ino
    sync.sync(src, out)
    assert (out / a).stat().st_ino == done, "and only once"

    sync.sync(Path(tmp, "missing"), out)
    assert (out / a).exists(), "a missing library must not empty the copies"
print("all checks passed")
