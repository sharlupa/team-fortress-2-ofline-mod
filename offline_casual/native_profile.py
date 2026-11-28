"""Independent native profile and bounded reads of Valve's saved SO snapshot."""
import hashlib
import logging
import os
import secrets
import struct
import tempfile
import time
from pathlib import Path
from .keyvalues import dumps, parse


def _atomic_bytes(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.profile-', delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data); stream.flush(); os.fsync(stream.fileno())
    temporary.replace(path)


def _empty_snapshot(identity):
    return b'\x09'+struct.pack('<Q', identity)+b'\x19'+struct.pack('<Q', 1)


def _read_snapshot(path, identity):
    if path.stat().st_size > 8 * 1024 * 1024: raise ValueError('Profile snapshot is too large')
    data = path.read_bytes()
    snapshot_rating(data, identity)
    return data


def ensure_local_profile(inventory):
    inventory = Path(inventory)
    owner_path = inventory/'owner.cfg'
    if not owner_path.exists():
        identity = 0x0110000100000000 | secrets.randbelow(0xffffffff) + 1
        _atomic_bytes(owner_path, dumps({'OfflineInventoryOwner': {'steamid': f'0x{identity:016X}', 'source': 'local'}}).encode())
    owner = parse(owner_path.read_text())['OfflineInventoryOwner']
    identity = int(owner['steamid'], 0)
    if identity >> 32 != 0x01100001 or not identity & 0xffffffff:
        raise ValueError('Invalid local profile owner')
    # Source KeyValues recognizes this exact hex form as TYPE_UINT64. Long
    # decimal values can become floating point and lose the account ID bits.
    if owner.get('source') == 'local' and not owner['steamid'].lower().startswith('0x'):
        owner['steamid'] = f'0x{identity:016X}'
        _atomic_bytes(owner_path, dumps({'OfflineInventoryOwner': owner}).encode())
    snapshot = inventory/'inventory.bin'
    backup = inventory/'inventory.last-good.bin'
    try:
        data = _read_snapshot(snapshot, identity)
    except (ValueError, FileNotFoundError) as error:
        try:
            data = _read_snapshot(backup, identity)
            recovered = True
        except (ValueError, FileNotFoundError):
            data = _empty_snapshot(identity)
            recovered = False
        if snapshot.exists(): snapshot.replace(inventory/f'inventory.rejected-{time.time_ns()}.bin')
        _atomic_bytes(snapshot, data)
        if not isinstance(error, FileNotFoundError) or recovered:
            logging.warning('Local inventory snapshot was unavailable; %s. Purchases and local progress are preserved.',
                            'restored last good snapshot' if recovered else 'using local items and saved profile metadata')
    # Keep only validated data as the recovery copy; do not overwrite an
    # imported backup with a deliberately empty fallback profile.
    if any(f == 2 for f, _ in _fields(data)) or not backup.exists():
        if not backup.exists() or backup.read_bytes() != data: _atomic_bytes(backup, data)
    return identity


def _varint(data, offset):
    value = 0
    for shift in range(0, 70, 7):
        if offset >= len(data): raise ValueError('Truncated profile snapshot')
        byte = data[offset]; offset += 1
        value |= (byte & 127) << shift
        if byte < 128: return value, offset
    raise ValueError('Invalid profile integer')


def _fields(data):
    offset = 0
    while offset < len(data):
        tag, offset = _varint(data, offset)
        field, wire = tag >> 3, tag & 7
        if not field: raise ValueError('Invalid profile field')
        if wire == 0:
            value, offset = _varint(data, offset)
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
            if offset + size > len(data): raise ValueError('Truncated profile field')
            value = int.from_bytes(data[offset:offset+size], 'little'); offset += size
        elif wire == 2:
            size, offset = _varint(data, offset)
            if offset + size > len(data): raise ValueError('Truncated profile message')
            value = data[offset:offset+size]; offset += size
        else:
            raise ValueError('Unsupported profile wire type')
        yield field, value


def snapshot_rating(data, owner):
    rating = _snapshot_casual_xp(data, owner)
    return 0 if rating is None else rating


def _snapshot_casual_xp(data, owner):
    if not data: raise ValueError('Empty profile snapshot')
    if len(data) > 8 * 1024 * 1024: raise ValueError('Profile snapshot is too large')
    fields = list(_fields(data))
    if next((v for f, v in fields if f == 1), None) != owner:
        raise ValueError('Profile snapshot owner mismatch')
    for field, group in fields:
        if field != 2 or not isinstance(group, bytes): continue
        subscribed = list(_fields(group))
        if next((v for f, v in subscribed if f == 1), None) != 2007: continue
        for f, item in subscribed:
            if f != 2 or not isinstance(item, bytes): continue
            rating = dict(_fields(item))
            if rating.get(1) == owner & 0xffffffff and rating.get(2) == 5:
                return int(rating.get(3, 0))
    return None


def sync_profile_snapshot(save, inventory):
    path = Path(inventory)/'inventory.bin'
    if not path.exists(): return save.get('native_profile_import', {})
    owner = ensure_local_profile(inventory)
    if path.stat().st_size > 8 * 1024 * 1024: raise ValueError('Profile snapshot is too large')
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    prior = save.get('native_profile_import', {})
    if prior.get('snapshot') == digest and 'has_casual_rating' in prior:
        return prior
    imported = any(f == 2 for f, _ in _fields(data))
    if not imported and prior.get('imported'):
        return prior  # Recovery must not reset a previously imported level.
    rating = _snapshot_casual_xp(data, owner)
    if rating is None and prior.get('has_casual_rating', prior.get('casual_xp', 0) > 0):
        rating = prior['casual_xp']
    result = {'snapshot': digest, 'casual_xp': 0 if rating is None else rating,
              'has_casual_rating': rating is not None,
              'updated': time.time(), 'imported': imported}
    save.put('native_profile_import', result)
    return result


def casual_level(xp):
    remaining = max(0, xp)
    for level in range(1, 1200):
        cost = (750, 1250, 2000, 3000, 4500, 7000)[((level - 1) % 150) // 25]
        if remaining < cost: return level
        remaining -= cost
    return 1200
