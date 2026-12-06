import argparse
import io
import shutil
import struct
import zlib
from pathlib import Path


SIGNATURE = bytes.fromhex("8b1202b96a612038727b930214d7a03213f5b9e6efae3318ee3b2dce24b36aae")


def read_string(stream):
    size = 0
    shift = 0
    while True:
        value = stream.read(1)[0]
        size |= (value & 127) << shift
        if value < 128:
            return stream.read(size).decode("utf-8")
        shift += 7


def pack_string(text):
    data = text.encode("utf-8")
    size = len(data)
    prefix = bytearray()
    while size >= 128:
        prefix.append((size & 127) | 128)
        size >>= 7
    return bytes(prefix) + bytes([size]) + data


def read_bundle(source):
    data = source.read_bytes()
    marker = data.rfind(SIGNATURE)
    if marker < 8:
        raise ValueError("Not a .NET single-file bundle")
    header = struct.unpack_from("<q", data, marker - 8)[0]
    stream = io.BytesIO(data)
    stream.seek(header)
    major, minor, count = struct.unpack("<IIi", stream.read(12))
    if (major, minor) != (6, 0):
        raise ValueError("Unsupported bundle format")
    bundle_id = read_string(stream)
    metadata = stream.read(40)
    entries = []
    for index in range(count):
        offset, size, compressed = struct.unpack("<qqq", stream.read(24))
        kind = stream.read(1)[0]
        name = read_string(stream)
        entries.append([offset, size, compressed, kind, name])
    return data, marker, header, metadata, bundle_id, entries


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["extract", "package"])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    options = parser.parse_args()
    root = options.root.resolve()
    backup = root / ".runtime" / "SAME.Client.original.exe"
    backup.parent.mkdir(exist_ok=True)
    if not backup.exists():
        shutil.copy2(root / "SAME.Client.exe", backup)
    data, marker, header, metadata, bundle_id, entries = read_bundle(backup)
    if options.action == "extract":
        directory = root / "host" / "lib"
        directory.mkdir(parents=True, exist_ok=True)
        for offset, size, compressed, kind, name in entries:
            if name not in {"Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "SAME.ico"}:
                continue
            payload = data[offset:offset + (compressed or size)]
            if compressed:
                payload = zlib.decompress(payload, -15)
            if len(payload) != size:
                raise ValueError("Invalid entry size")
            (directory / name).write_bytes(payload)
        print("WebView2 references and original icon extracted locally.")
        return
    publish_dir = root / "host" / "bin" / "Release" / "net9.0-windows"
    assembly = publish_dir / "SAME.Client.dll"
    replacement = assembly.read_bytes()

    first_entry_offset = min(entry[0] for entry in entries)
    updated = bytearray(data[:first_entry_offset])
    rebuilt_entries = []
    previous_end = first_entry_offset
    for original_entry in entries:
        offset, size, compressed, kind, name = original_entry
        gap = offset - previous_end
        if gap < 0:
            raise ValueError(f"Bundle entries are not ordered: {name}")
        if gap:
            updated.extend(data[previous_end:offset])
        raw_payload = data[offset:offset + (compressed or size)]
        if name == "SAME.Client.dll":
            raw_payload = replacement
            size = len(raw_payload)
            compressed = 0
        new_offset = len(updated)
        updated.extend(raw_payload)
        rebuilt_entries.append([new_offset, size, compressed, kind, name])
        previous_end = offset + (compressed or original_entry[1])

    entry_by_name = {entry[4]: entry for entry in rebuilt_entries}
    deps_entry = entry_by_name["SAME.Client.deps.json"]
    runtime_config_entry = entry_by_name["SAME.Client.runtimeconfig.json"]
    flags = struct.unpack_from("<Q", metadata, 32)[0]
    metadata = struct.pack(
        "<qqqqQ",
        deps_entry[0],
        deps_entry[1],
        runtime_config_entry[0],
        runtime_config_entry[1],
        flags,
    )

    new_header = len(updated)
    updated.extend(struct.pack("<IIi", 6, 0, len(entries)))
    updated.extend(pack_string(bundle_id))
    updated.extend(metadata)
    for offset, size, compressed, kind, name in rebuilt_entries:
        updated.extend(struct.pack("<qqqB", offset, size, compressed, kind))
        updated.extend(pack_string(name))
    struct.pack_into("<q", updated, marker - 8, new_header)
    target = root / "SAME.Client.updated.exe"
    target.write_bytes(updated)
    print(target)


if __name__ == "__main__":
    main()
