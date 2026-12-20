"""Read current features from the Redis test database using RESP."""

import json
import os
import socket

from fastapi import HTTPException

from app.model import N_FEATURES, f32


def command(sock, stream, *args):
    parts = [str(x).encode('utf-8') for x in args]
    sock.sendall(
        b'*'
        + str(len(parts)).encode()
        + b'\r\n'
        + b''.join(b'$' + str(len(x)).encode() + b'\r\n' + x + b'\r\n' for x in parts)
    )
    line = stream.readline(65537)
    if not line.endswith(b'\r\n'):
        raise OSError('Invalid Redis response')
    if line.startswith(b'+'):
        return line[1:-2]
    if line.startswith(b'$'):
        n = int(line[1:-2])
        if n == -1:
            return None
        if not 0 <= n <= 65536:
            raise OSError('Invalid Redis value length')
        data = stream.read(n)
        if len(data) != n or stream.read(2) != b'\r\n':
            raise OSError('Incomplete Redis response')
        return data
    raise OSError('Redis command failed')


def get_features(feature_id):
    try:
        host = os.environ['DB_HOST']
        port = int(os.environ.get('DB_PORT', '6379'))
        user, password = os.environ['DB_USER'], os.environ['DB_PASSWORD']
        with (
            socket.create_connection((host, port), timeout=2) as sock,
            sock.makefile('rb') as stream,
        ):
            command(sock, stream, 'AUTH', user, password)
            raw = command(sock, stream, 'GET', 'feature:' + feature_id)
        if raw is None:
            raise HTTPException(404, 'Feature record not found')
        values = json.loads(raw)
        if not isinstance(values, list) or len(values) != N_FEATURES:
            raise ValueError('Invalid feature record')
        return [f32(x) for x in values]
    except (OSError, KeyError, ValueError, UnicodeError):
        raise HTTPException(503, 'Feature database unavailable or invalid data') from None
