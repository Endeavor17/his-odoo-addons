"""Company letterhead on a py3o template (spec 2026-12-21-hr-admin-documents, section 9.1).

A template carries its letterhead as page backgrounds: two fill images of styles.xml named
`lh_first` (first page) and `lh_next` (next pages). LibreOffice renames the picture files to a hash
on the first save and may share one file between both styles, so the images are found by their
style name, and the new ones are written to members of their own.
"""

import html
import io
import re
import zipfile

NAMES = ("lh_first", "lh_next")
FILL_IMAGE_RE = re.compile(rb"<draw:fill-image\b[^>]*>")
ATTR_RE = re.compile(rb'\b(draw:name|draw:display-name|xlink:href)="([^"]*)"')


def _style_name(tag):
    attrs = dict(ATTR_RE.findall(tag))
    # LibreOffice keeps the typed name as display-name (lh_first) and escapes the name (lh_5f_first).
    name = attrs.get(b"draw:display-name") or attrs.get(b"draw:name") or b""
    return html.unescape(name.decode(errors="replace")), attrs.get(b"xlink:href")


def letterhead_names(data):
    """The letterhead styles (`lh_first`, `lh_next`) of an .odt that point to a picture in the file."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as odt:
            members = set(odt.namelist())
            styles = odt.read("styles.xml")
    except (KeyError, zipfile.BadZipFile, OSError, ValueError):
        return set()
    found = set()
    for tag in FILL_IMAGE_RE.findall(styles):
        name, href = _style_name(tag)
        if name in NAMES and href and href.decode() in members:
            found.add(name)
    return found


def swap_letterhead(data, images):
    """The .odt with the letterhead styles pointing to `images` ({"lh_first": bytes, ...}).
    A style missing from the file, or an image missing from `images`, is left as it is."""
    images = {name: image for name, image in images.items() if name in NAMES and image}
    if not images:
        return data
    with zipfile.ZipFile(io.BytesIO(data)) as src:
        infos = src.infolist()
        parts = {info.filename: src.read(info) for info in infos}
    added = {}

    def repoint(match):
        tag = match.group(0)
        name, href = _style_name(tag)
        if name not in images or not href:
            return tag
        png = images[name].startswith(b"\x89PNG")
        member = f"Pictures/his_{name}.{'png' if png else 'jpg'}"
        added[member] = (images[name], "image/png" if png else "image/jpeg")
        return tag.replace(b'xlink:href="' + href + b'"', b'xlink:href="' + member.encode() + b'"')

    parts["styles.xml"] = FILL_IMAGE_RE.sub(repoint, parts["styles.xml"])
    if not added:
        return data
    manifest = parts["META-INF/manifest.xml"]
    for member, (_image, media_type) in added.items():
        if f'manifest:full-path="{member}"'.encode() not in manifest:
            entry = f' <manifest:file-entry manifest:full-path="{member}" manifest:media-type="{media_type}"/>\n'
            manifest = manifest.replace(b"</manifest:manifest>", entry.encode() + b"</manifest:manifest>")
    parts["META-INF/manifest.xml"] = manifest
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for info in infos:  # mimetype first and stored, as the format requires
            if info.filename not in added:
                dst.writestr(info, parts[info.filename])
        for member, (image, _media_type) in added.items():
            dst.writestr(member, image, zipfile.ZIP_STORED)
    return out.getvalue()
