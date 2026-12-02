"""Fail-closed iOS XCFramework checks; no Apple tools or third-party packages."""
import mmap
from pathlib import Path
import plistlib
import struct


def version(value):
    parts = str(value).split('.')
    if not 1 <= len(parts) <= 3 or any(not p.isdecimal() for p in parts):
        raise RuntimeError('Invalid deployment version: ' + str(value))
    return tuple(map(int, parts)) + (0,) * (3 - len(parts))


def inspect_binary(path, maximum='16.0', simulator=False):
    """Inspect every architecture and archive member, not just dylib metadata."""
    limit = version(maximum)
    records = []
    with Path(path).open('rb') as stream:
        if not stream.seek(0, 2):
            raise RuntimeError('Empty native binary: ' + str(path))
        stream.seek(0)
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            def visit(start, size, label):
                end = start + size
                def unpack(fmt, offset):
                    length = struct.calcsize(fmt)
                    if offset < start or offset + length > end:
                        raise RuntimeError('Truncated native binary: ' + label)
                    return struct.unpack_from(fmt, data, offset)
                magic = data[start:start + 8]
                if magic == b'!<arch>\n':
                    offset = start + 8
                    before = len(records)
                    while offset < end:
                        if offset + 60 > end or data[offset + 58:offset + 60] != b'`\n':
                            raise RuntimeError('Invalid static archive: ' + label)
                        name = data[offset:offset + 16].decode('ascii').strip()
                        length = int(data[offset + 48:offset + 58])
                        body = offset + 60
                        payload = length
                        if length < 0 or body + length > end:
                            raise RuntimeError('Truncated archive member: ' + label)
                        if name.startswith('#1/'):
                            name_length = int(name[3:])
                            if not 0 <= name_length <= length:
                                raise RuntimeError('Invalid archive member name: ' + label)
                            name = data[body:body + name_length].rstrip(b'\0').decode('utf-8')
                            body += name_length
                            payload -= name_length
                        if name not in ('/', '//', '/SYM64/') and not name.startswith('__.SYMDEF'):
                            visit(body, payload, label + '(' + name + ')')
                        offset += 60 + length + (length % 2)
                    if len(records) == before:
                        raise RuntimeError('Archive has no verifiable objects: ' + label)
                    return
                fat = {b'\xca\xfe\xba\xbe': ('>', False), b'\xbe\xba\xfe\xca': ('<', False),
                       b'\xca\xfe\xba\xbf': ('>', True), b'\xbf\xba\xfe\xca': ('<', True)}
                if magic[:4] in fat:
                    endian, wide = fat[magic[:4]]
                    count, = unpack(endian + 'I', start + 4)
                    if not 0 < count <= 32:
                        raise RuntimeError('Invalid universal binary: ' + label)
                    for index in range(count):
                        fmt = endian + ('IIQQII' if wide else 'IIIII')
                        item = unpack(fmt, start + 8 + index * struct.calcsize(fmt))
                        cpu, _, offset, length = item[:4]
                        if offset < 8 + count * struct.calcsize(fmt) or offset + length > size:
                            raise RuntimeError('Invalid universal slice: ' + label)
                        before = len(records)
                        visit(start + offset, length, label + '[slice ' + str(index) + ']')
                        expected = {0x100000c: 'arm64', 0x1000007: 'x86_64'}.get(cpu)
                        if any(r['architecture'] != expected for r in records[before:]):
                            raise RuntimeError('Universal architecture mismatch: ' + label)
                    return
                thin = {b'\xcf\xfa\xed\xfe': ('<', 32), b'\xfe\xed\xfa\xcf': ('>', 32),
                        b'\xce\xfa\xed\xfe': ('<', 28), b'\xfe\xed\xfa\xce': ('>', 28)}
                if magic[:4] not in thin:
                    raise RuntimeError('Unverifiable native object (including bitcode): ' + label)
                endian, header = thin[magic[:4]]
                cpu, subtype, _, commands, command_bytes = unpack(endian + 'IIIII', start + 4)
                if cpu == 0x100000c and (subtype & 0xffffff) == 2:
                    raise RuntimeError('arm64e cannot replace generic arm64 support: ' + label)
                architecture = {0x100000c: 'arm64', 0x1000007: 'x86_64'}.get(cpu)
                if not architecture or (not simulator and architecture != 'arm64'):
                    raise RuntimeError('Unexpected iOS architecture: ' + label)
                offset = start + header
                command_end = offset + command_bytes
                if command_end > end:
                    raise RuntimeError('Truncated load commands: ' + label)
                versions = []
                for _ in range(commands):
                    command, length = unpack(endian + 'II', offset)
                    if length < 8 or offset + length > command_end:
                        raise RuntimeError('Invalid load command: ' + label)
                    if command == 0x32:  # LC_BUILD_VERSION
                        if length < 24:
                            raise RuntimeError('Invalid build-version command: ' + label)
                        platform, minimum = unpack(endian + 'II', offset + 8)
                        if platform != (7 if simulator else 2):
                            raise RuntimeError('Wrong Apple platform: ' + label)
                        versions.append(minimum)
                    elif command == 0x25:  # LC_VERSION_MIN_IPHONEOS; arm64 sim must use LC_BUILD_VERSION
                        if length < 16 or (simulator and architecture == 'arm64'):
                            raise RuntimeError('Ambiguous legacy iOS platform: ' + label)
                        minimum, = unpack(endian + 'I', offset + 8)
                        versions.append(minimum)
                    offset += length
                if offset != command_end or not versions:
                    raise RuntimeError('Missing/invalid minimum OS load command: ' + label)
                for minimum in versions:
                    actual = (minimum >> 16, (minimum >> 8) & 255, minimum & 255)
                    if actual > limit:
                        raise RuntimeError('Native minOS ' + '.'.join(map(str, actual)) +
                                           ' exceeds iOS ' + maximum + ': ' + label +
                                           '; rebuild from pinned source, never retarget the binary')
                    records.append({'architecture': architecture, 'minimum': actual})
            visit(0, len(data), str(path))
    return records


def verify_xcframework(path, maximum='16.0'):
    path = Path(path)
    info = plistlib.loads((path / 'Info.plist').read_bytes())
    coverage = set()
    summary = []
    for item in info['AvailableLibraries']:
        if item.get('SupportedPlatform') != 'ios':
            continue
        variant = item.get('SupportedPlatformVariant', '')
        if variant not in ('', 'simulator'):
            raise RuntimeError('Unsupported iOS variant: ' + variant)
        bundle = path / item['LibraryIdentifier'] / item['LibraryPath']
        if path.resolve() not in bundle.resolve().parents:
            raise RuntimeError('XCFramework path escapes bundle')
        if bundle.suffix == '.framework':
            metadata = plistlib.loads((bundle / 'Info.plist').read_bytes())
            if 'MinimumOSVersion' in metadata and version(metadata['MinimumOSVersion']) > version(maximum):
                raise RuntimeError('Framework MinimumOSVersion exceeds iOS ' + maximum + ': ' + str(bundle))
            executable = bundle / metadata.get('CFBundleExecutable', bundle.stem)
            if bundle.resolve() not in executable.resolve().parents:
                raise RuntimeError('Framework executable escapes bundle')
        else:
            executable = bundle
        records = inspect_binary(executable, maximum, variant == 'simulator')
        architectures = {r['architecture'] for r in records}
        if architectures != set(item['SupportedArchitectures']):
            raise RuntimeError('XCFramework architecture metadata mismatch: ' + str(bundle))
        coverage.update((variant, arch) for arch in architectures)
        summary.append({'slice': item['LibraryIdentifier'], 'architectures': sorted(architectures),
                        'max_minos': '.'.join(map(str, max(r['minimum'] for r in records)))})
    required = {('', 'arm64'), ('simulator', 'arm64'), ('simulator', 'x86_64')}
    if not required.issubset(coverage):
        raise RuntimeError('Missing required iOS device/simulator slices: ' + str(path))
    return summary
