# Instrucciones para agentes de IA

Este repo es parte de **Tzone** (plataforma de entrenamiento deportivo).
El contexto común de Tzone (producto, arquitectura, integraciones, reglas de
trabajo y pendientes) **no está aquí**: vive en un solo lugar para todas las
IAs, la carpeta `tzone/` del repo privado `vp13733/contexto`.

Antes de trabajar, lee ese contexto de una de estas formas:
1. Si tienes el servidor MCP `tzone-contexto`, llama a
   `tzone_contexto_completo`.
2. Si no, lee la copia local `~/Proyectos/contexto/tzone/`.
3. O ábrelo en GitHub: https://github.com/vp13733/contexto/tree/master/tzone

Reglas mínimas (el detalle está en `tzone/forma-de-trabajo.md`):
- Responder y comentar código en español.
- Hacer solo lo pedido, en una rama con pull request en borrador.
- Publicar o desplegar solo con el «sí» de Elias. Nunca `push --force`,
  `reset` ni `git add -A`.
- Nunca guardar credenciales, tokens ni datos de usuarios en el repo.

Si aprendes algo que valga para todo Tzone, propón el cambio en
`vp13733/contexto/tzone/`, no en este archivo.
