"""Interfaz de usuario de PhotoShorter, construida con Textual.

Este paquete solo contiene presentación: las pantallas delegan todo el
trabajo real en ``photoshorter.core``. Las tareas pesadas (escaneo, hashing,
movimiento de archivos) se ejecutan en hilos de trabajo para que la interfaz
siga respondiendo.
"""
