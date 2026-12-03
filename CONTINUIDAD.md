# Continuidad de FRI (estado al 3-dic-2026, versión fri-v1.0)

FRI completa y amplía el dashboard macrofinanciero original; no lo reemplaza. Es una plataforma personal de investigación y
aprendizaje: macroeconomía, mercados, valorización de derivados, riesgo, regulación y la conexión entre ellos, con datos reales.

## Publicado

Versión estable: etiqueta **`fri-v1.0`** (3-dic-2026).

- `6aa1a42` (Entregas 2 y 3, 3-dic-2026): Knowledge Brain (15 documentos con texto y 4 referencias), red de conexiones, «Comprender
  esta valorización», Investigador, Observatorio, expedientes locales, informe semanal y su archivo. Verificado en producción:
  24 pantallas, Biblioteca, Observatorio, calculadoras con datos reales e informes originales (83 ediciones del Brief).
  Rollback: `6d7b83d`.
- `6d7b83d`: portada de Inicio sin la bajada. `6b0ba1e`: correlaciones semanales con fechas comunes y USD/CLP por fecha de transacción.
- `e4eb8b8` (Entrega 1): Macroeconomía completa, panorama de riesgo, correlaciones y carteras, Explorar gráficos, informes originales.
- Base de datos: tabla `informes_semanales` creada el 3-dic-2026 con `scripts/crear_tabla_informes_semanales.py` (aditiva, verificada;
  respaldo previo en el equipo de la propietaria). Rollback: `--revertir`, solo con la tabla vacía.

## Entregas

| Entrega | Estado |
|---|---|
| 1. Recuperación funcional | Publicada y verificada |
| 2. Integración educativa y documental | Publicada y verificada |
| 3. Informes y cierre | Publicada; tabla creada. Pendiente: primera edición oficial (domingo 6-dic, revisada por la propietaria antes de publicarse) y, después, activar la publicación dominical |

## Pendientes (en orden)

1. Primera edición oficial: `primera_edicion.ps1 revisar` → revisión → `primera_edicion.ps1 publicar` (FRI-local; lee la credencial del portapapeles).
2. Activar la publicación dominical solo después: variable `FRI_INFORME_SEMANAL_AUTOMATICO=si` en el servicio del cron y expresión
   `0 13,14 * * *`. El disparo de las 13:00 UTC nunca corre la actualización diaria ni el Brief.
3. Seguridad: la contraseña de PostgreSQL quedó expuesta el 3-dic-2026 durante la migración. Decisión de la propietaria: desactivar el
   TCP Proxy público cuando no se use o rotar la contraseña.
4. Nueva estructura e identidad visual: prevista, **no autorizada** todavía.

## Dónde está cada cosa

- `fri/macro.py`, `fri/riesgo.py`: pantallas sobre las series y motores existentes. `fri/interfaz.py`: navegación; `ORIGINALES` abre a pedido el Laboratorio, el modelo de recesión y el Brief.
- `fri/conocimiento.py`: único acceso al Financial Knowledge Brain 1.2; verifica el manifiesto antes de usarlo.
- `fri/grafo.py`: red de conexiones (conceptos, indicadores, instrumentos, sensibilidades, riesgos y normas), con tipo de relación y citas. Única fuente de definiciones cortas.
- `informe_semanal.py`: arma el informe dominical (3–4 páginas, blanco, negro y rojo) con las series de la base, el motor de valorización y la red de conexiones; usa la infraestructura PDF de `informe_base.py`.
  `archivo_semanal.py`: ediciones en la tabla `informes_semanales` del PostgreSQL existente (PDF, SHA-256, versión; un disparador impide
  modificarlas o borrarlas). Migración: `scripts/crear_tabla_informes_semanales.py` (con rollback). Manual: `scripts/generar_informe_semanal.py`.
  Automático: `scripts/publicar_informe_semanal.py`, paso del cron apagado hasta `FRI_INFORME_SEMANAL_AUTOMATICO=si` y la expresión
  `0 13,14 * * *` (domingo 10:00 de Santiago en verano e invierno).
- `fri/comprender.py`: «Comprender esta valorización», con los números que entrega el motor. `fri/investigacion.py`: Investigador, Observatorio y expedientes.

## Knowledge Brain en FRI

- `vendor/fri-knowledge-distribuible/`: derivado del paquete original 1.2 con `scripts/derivar_conocimiento_distribuible.py`. Trae el
  código y el catálogo sin cambios y el texto de solo 15 documentos (CMF 21-1, 21-6, 21-7, 21-8; Fed SR 26-2; FOMC; 9 metodologías de
  FRI). El zip original no va al repositorio.
- `fri/conocimiento_autorizacion.json`: permisos por documento y modalidad (texto o referencia; texto en el repositorio; extractos;
  páginas), cada uno con su fundamento. El Compendio CMF, el manual de la Fed y los dos SA-CCR son solo referencia: ficha, citas,
  conexiones y enlace oficial, sin texto.
- Para cambiar un documento: editar la autorización, volver a derivar y anclar el nuevo SHA-256 en `fri/conocimiento.py`.

## Limitaciones conocidas

- **Fuentes:** la variable que habilita Yahoo Finance es una configuración, **no un permiso del proveedor**. Sus términos restringen la
  obtención automatizada y la publicación (ver `politica_fuentes.py`). Las decisiones sobre esa variable son de la dueña.
- **Carry trade (H3-C):** look-ahead sin corregir en las series mensuales de la OCDE (se fechan al inicio del mes y se usan desde ahí).
  Sus resultados históricos **no son una estimación válida** de lo que se habría obtenido; la pantalla lo advierte.
- **IPSA:** la base no tiene una serie diaria directa. ECH es un ETF en dólares y no se presenta como IPSA.
- **Sin datos en la base:** PIB, apertura del Imacec, componentes del IPC, expectativas, ocupación, participación, balanza comercial,
  actividad de China, curva swap chilena completa, tasas de créditos y spreads corporativos chilenos. No se reemplazan.
- **Carteras:** resultados dentro de la muestra, sin costos de transacción; solo acciones y ETF de una misma moneda.

## Reglas vigentes

- No modificar el Financial Pricing Engine ni el Financial Knowledge Brain; usarlos mediante copias fijadas.
- Knowledge Brain: solo los 15 documentos autorizados llevan texto; el zip original no va al repositorio. No transmitir documentación a servicios externos.
- Sin push, despliegue, cambios en la base, el cron o la configuración de proveedores sin autorización. Sin costos nuevos.
- Sin Monte Carlo, XVA, nuevas familias de derivados ni chatbots. No rediseñar las pantallas aprobadas.
