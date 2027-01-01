"""Keep a folder of e-books optimized for an Xteink reader in step with the library.

/books is only read. crosspoint/ holds files from
github.com/crosspoint-reader/calibre-plugins, commit 6eefd7a (MIT), with the
"local fix" lines in optimizer.py.
"""
import multiprocessing
import os
import posixpath
import re
import resource
import shutil
import tempfile
import time
import zipfile
from pathlib import Path
from collections import Counter
from urllib.parse import quote, unquote

from lxml import etree

from crosspoint.optimizer import DEVICE_PROFILES, RENAME_RE, Options, optimize_epub, process_image

TIME_LIMIT = 300  # seconds per book
MEMORY_LIMIT = 900 * 1024**2  # per book, below mem_limit in docker-compose.yml
SETTLE = 60  # seconds a file must be unchanged, so half-copied books are skipped
DEVICE = os.environ.get("DEVICE", "").upper() or "X4"  # the screen the copies are made for


def epubs(root):
    return {p.relative_to(root): p.stat() for p in Path(root).rglob("*")
            if p.suffix.lower() == ".epub" and not p.name.startswith(".") and p.is_file()}


DC = "{http://purl.org/dc/elements/1.1/}"


def check(path):
    """Kavita refuses a book when one of these files is not valid XML."""
    with zipfile.ZipFile(path) as z:
        if len(set(z.namelist())) < len(z.namelist()):
            raise ValueError("two files have the same name")
        for name in z.namelist():
            if name.lower().endswith((".opf", ".ncx")):
                etree.fromstring(z.read(name))


def fix_title(path, name):
    """Use the file name if the book has no usable title. Kavita skips it otherwise."""
    with zipfile.ZipFile(path) as z:
        items = [(i, z.read(i)) for i in z.infolist()]
    for n, (info, data) in enumerate(items):
        if not info.filename.lower().endswith(".opf"):
            continue
        root = etree.fromstring(data)
        title = root.find(f".//{DC}title")
        # A title such as "0062407805 (N)" has no word in it. "1984" is kept.
        text = (title.text or "") if title is not None else ""
        if text.strip() and not (re.search(r"\d{9}", text) and not re.search(r"[^\W\d_]{2}", text)):
            return
        if title is None:
            title = etree.SubElement(root.find("{*}metadata"), DC + "title")
        title.text = name
        items[n] = info, etree.tostring(root, xml_declaration=True, encoding="utf-8")
    with zipfile.ZipFile(path, "w") as z:
        for info, data in items:
            z.writestr(info, data)


def color_cover(path, src):
    """Put the cover back in color for Kavita. The reader turns it gray itself."""
    with zipfile.ZipFile(path) as z:
        items = [(i, z.read(i)) for i in z.infolist()]
    opf, data = next((i.filename, d) for i, d in items if i.filename.lower().endswith(".opf"))
    root = etree.fromstring(data)
    cover = next((m.get("content") for m in root.iter("{*}meta") if m.get("name") == "cover"), None)
    href = next((i.get("href") for i in root.iter("{*}item") if i.get("id") == cover), None)
    if not href:
        return
    name = posixpath.normpath(posixpath.join(posixpath.dirname(opf), unquote(href)))
    with zipfile.ZipFile(src) as z:
        # The optimizer renames images to .jpg, so compare without the extension.
        original = next(n for n in z.namelist() if posixpath.splitext(n)[0] == posixpath.splitext(name)[0]
                        and not n.lower().endswith((".html", ".xhtml", ".htm")))
        image = process_image(z.read(original), DEVICE_PROFILES[DEVICE], Options(grayscale=False))[0]
    with zipfile.ZipFile(path, "w") as z:
        for info, data in items:
            z.writestr(info, image if info.filename == name else data)


def target(path):
    """Kavita ignores books that are not in a folder, so those get their own."""
    return path if len(path.parts) > 1 else Path(path.stem) / path


def unique_images(src, folder):
    """The optimizer turns cover.png into cover.jpg, also when the book already has a cover.jpg.

    Returns a copy in which such a file is called cover-png.png, or src if there are none.
    """
    with zipfile.ZipFile(src) as z:
        names = z.namelist()
        count = Counter(RENAME_RE.sub(".jpg", n) for n in names)
        clashes = {posixpath.basename(n) for n in names
                   if RENAME_RE.search(n) and count[RENAME_RE.sub(".jpg", n)] > 1}
        if not clashes:
            return src
        new = {n: "{0}-{1}.{1}".format(*n.rsplit(".", 1)) for n in clashes}
        new |= {quote(old): quote(name) for old, name in new.items()}
        # Links hold only the name or end in /name, so mycover.png is left alone.
        link = re.compile(r"""(?<=["'(/])(%s)(?=["')#?\s])""" % "|".join(map(re.escape, new)))
        copy = Path(folder, "book.epub")
        with zipfile.ZipFile(copy, "w") as out:
            for info in z.infolist():
                data = z.read(info)
                folder_name, name = posixpath.split(info.filename)
                if name in clashes:
                    info.filename = posixpath.join(folder_name, new[name])
                elif name.lower().endswith((".opf", ".ncx", ".xhtml", ".html", ".htm", ".css")):
                    # surrogateescape gives bytes that are not UTF-8 back unchanged.
                    text = data.decode("utf-8", "surrogateescape")
                    data = link.sub(lambda m: new[m[1]], text).encode("utf-8", "surrogateescape")
                out.writestr(info, data)
    return copy


def optimize(src, tmp):
    with tempfile.TemporaryDirectory() as folder:
        optimize_unique(unique_images(src, folder), tmp, src.stem)


def optimize_unique(src, tmp, name):
    # A failed image leaves broken links in the copy, so use the original then.
    if optimize_epub(str(src), str(tmp), DEVICE_PROFILES[DEVICE], Options())["errors"]:
        raise ValueError("an image could not be converted")
    check(tmp)
    color_cover(tmp, src)
    fix_title(tmp, name)


def limited(work, *args):
    """Run in its own process, so a broken or harmful book cannot hang or crash the job."""
    def child():
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))
        try:
            work(*args)
        except Exception as exc:
            print(f"{work.__name__} failed: {exc!r}"[:300], flush=True)
            os._exit(1)

    process = multiprocessing.get_context("fork").Process(target=child)
    process.start()
    process.join(TIME_LIMIT)
    if process.is_alive():
        print(f"{work.__name__} stopped: took longer than {TIME_LIMIT} seconds")
        process.kill()
        process.join()
    return process.exitcode == 0


def convert(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.tmp")
    result = "optimized"
    if not limited(optimize, src, tmp):
        result = "copied unchanged"
        shutil.copyfile(src, tmp)
        if not limited(fix_title, tmp, src.stem):
            shutil.copyfile(src, tmp)
    # The copy gets the original's date: a different date means the book changed.
    shutil.copystat(src, tmp)
    os.replace(tmp, dst)
    print(f"{result}: {dst.name}, {src.stat().st_size / 1e6:.1f} -> {dst.stat().st_size / 1e6:.1f} MB")


def redo_if_device_changed(out, copies):
    """Date the copies back when they were made for another screen, so they are made again."""
    marker = out / ".device"
    made_for = marker.read_text() if marker.exists() else "X4"  # older versions left no note
    if made_for != DEVICE:
        print(f"the copies were made for the {made_for}, doing them again for the {DEVICE}")
        for path in copies:
            os.utime(out / path, (0, 0))
    marker.write_text(DEVICE)


def sync(books, out):
    books, out = Path(books), Path(out)
    redo_if_device_changed(out, epubs(out))
    originals, copies = epubs(books), epubs(out)
    for path, stat in originals.items():
        if time.time() - max(stat.st_mtime, stat.st_ctime) < SETTLE:
            continue
        copy = target(path)
        if copy not in copies or int(copies[copy].st_mtime) != int(stat.st_mtime):
            convert(books / path, out / copy)
    if not originals:  # more likely a missing disk than an empty library
        return
    for path in copies.keys() - {target(p) for p in originals}:
        (out / path).unlink()
        print(f"removed: {path.name}")
        for folder in (out / path).parents:
            if folder == out or any(folder.iterdir()):
                break
            folder.rmdir()


if __name__ == "__main__":
    if DEVICE not in DEVICE_PROFILES:
        raise SystemExit(f"DEVICE is {DEVICE!r} in .env, it has to be one of: {', '.join(DEVICE_PROFILES)}")
    print(f"watching /books, making copies for the {DEVICE}")
    while True:
        try:
            sync("/books", "/out")
        except Exception as exc:  # for example a disk that is briefly gone
            print(f"error, trying again: {exc!r}")
        time.sleep(60)
