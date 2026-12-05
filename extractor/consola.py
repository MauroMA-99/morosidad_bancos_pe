"""
Ajuste de la consola para que los acentos del español se vean bien en Windows.

Sin esto, la consola de Windows usa una página de códigos antigua (cp850) y
"catálogo" sale como "cat?logo". Llamar a configurar() al inicio de cada script.
"""

import sys


def configurar():
    """Pone la consola y la salida de Python en UTF-8. No falla si no se puede."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except Exception:
            pass  # si no se puede cambiar, se sigue igual: solo se verán raros los acentos

    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            pass
