# Política de Seguridad — ATLAS ORB

## Versiones soportadas

| Versión | Soportada |
| :--- | :--- |
| `2.0.x` (ATLAS) | :white_check_mark: |
| `< 2.0` (NOVA legacy) | :x: |

## Principios de seguridad integrados

1. **Sin privilegios elevados:** ATLAS rechaza ejecutarse como `root` o Administrador.
2. **Aislamiento local (`127.0.0.1`):** El núcleo, el motor (`Ollama` / `llama-server`) y `OmniRoute` escuchan exclusivamente en la interfaz local por defecto.
3. **Política cerrada de herramientas:** Bloqueo estricto de órdenes destructivas, particionado, modificación de arranque y rutas sensibles. Las acciones con efecto requieren código de confirmación de 4 cifras en pantalla.
4. **Canal móvil cifrado:** La vinculación con el celular exige TLS con certificado propio y código temporal de 6 cifras de un solo uso.
5. **Defensa ante inyección de prompt:** El contenido leído de páginas web, archivos o capturas de pantalla se trata siempre como datos y nunca como instrucciones ejecutables.

## Reporte de vulnerabilidades

Si detectas un problema de seguridad, repórtalo de forma privada a través de la pestaña **Security → Report a vulnerability** de este repositorio (`aroonvaldes-star/ATLAS-ORB`) antes de abrir un issue público.
