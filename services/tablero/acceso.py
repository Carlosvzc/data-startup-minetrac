"""Acceso privado al tablero: usuario y contraseña.

Las cuentas viven en la variable de entorno MINETRAC_USUARIOS con el formato  usuario:sal$hash;otro:sal$hash
(el hash es scrypt; la contraseña nunca se guarda). Se generan con  python scripts/crear_acceso.py.
Regla: en AWS (MINETRAC_STORAGE=s3) el tablero NO abre sin cuentas configuradas; en la demostración local abre libre.
"""
from __future__ import annotations
import hashlib
import hmac
import os
import secrets

N, R, P = 2 ** 14, 8, 1


def hash_clave(clave: str, sal: str | None = None) -> str:
    sal = sal or secrets.token_hex(16)
    h = hashlib.scrypt(clave.encode('utf-8'), salt=sal.encode(), n=N, r=R, p=P, dklen=32).hex()
    return f'{sal}${h}'


def cuentas(valor: str | None = None) -> dict[str, str]:
    valor = os.environ.get('MINETRAC_USUARIOS', '') if valor is None else valor
    out = {}
    for par in valor.split(';'):
        if ':' in par and '$' in par:
            u, resto = par.strip().split(':', 1)
            out[u.strip().lower()] = resto.strip()
    return out


def verificar(usuario: str, clave: str, tabla: dict[str, str]) -> bool:
    """Compara en tiempo constante; también gasta el mismo tiempo si el usuario no existe."""
    resto = tabla.get((usuario or '').strip().lower())
    sal, esperado = (resto.split('$', 1) if resto else ('x', '0' * 64))
    h = hashlib.scrypt((clave or '').encode('utf-8'), salt=sal.encode(), n=N, r=R, p=P, dklen=32).hex()
    return bool(resto) and hmac.compare_digest(h, esperado)


def requerido(modo_almacenamiento: str) -> bool:
    return modo_almacenamiento == 's3' or os.environ.get('MINETRAC_ACCESO', '').lower() == 'requerido' or bool(cuentas())


# ───────── sesión que sobrevive a F5 ─────────
# Token firmado con HMAC: usuario|vencimiento|firma. No contiene la contraseña. La clave de firma sale de
# MINETRAC_SESION_SECRETO o, si no existe, de las cuentas configuradas (si cambian las cuentas, las sesiones caducan).
COOKIE = 'minetrac_sesion'
HORAS_SESION = float(os.environ.get('MINETRAC_SESION_HORAS', 168))   # 7 días; se renueva al volver a entrar


def _clave(tabla: dict[str, str]) -> bytes:
    base = os.environ.get('MINETRAC_SESION_SECRETO') or ';'.join(f'{u}:{h}' for u, h in sorted(tabla.items()))
    return hashlib.sha256(('minetrac-sesion|' + base).encode('utf-8')).digest()


def emitir(usuario: str, tabla: dict[str, str], ahora: float | None = None, horas: float = HORAS_SESION) -> str:
    import time
    vence = int((time.time() if ahora is None else ahora) + horas * 3600)
    cuerpo = f'{usuario.strip().lower()}|{vence}'
    firma = hmac.new(_clave(tabla), cuerpo.encode('utf-8'), hashlib.sha256).hexdigest()
    return f'{cuerpo}|{firma}'


def validar(token: str | None, tabla: dict[str, str], ahora: float | None = None) -> str | None:
    """Devuelve el usuario si el token es auténtico, no venció y la cuenta sigue existiendo."""
    import time
    try:
        usuario, vence, firma = (token or '').rsplit('|', 2)
        esperada = hmac.new(_clave(tabla), f'{usuario}|{vence}'.encode('utf-8'), hashlib.sha256).hexdigest()
        if hmac.compare_digest(firma, esperada) and int(vence) > (time.time() if ahora is None else ahora) and usuario in tabla:
            return usuario
    except (ValueError, TypeError):
        pass
    return None
