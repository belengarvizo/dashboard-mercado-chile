# Continuidad de FRI (estado al 3-dic-2026)

FRI completa y amplía el dashboard macrofinanciero original; no lo reemplaza. Es una plataforma personal de investigación y
aprendizaje: macroeconomía, mercados, valorización de derivados, riesgo, regulación y la conexión entre ellos, con datos reales.

## Publicado

- `e4eb8b8` (Entrega 1, 3-dic-2026, 15:24 UTC): Macroeconomía completa, panorama de riesgo, correlaciones y carteras, Explorar gráficos, informes y análisis originales.
  Rollback: `586a796` (publicación B).

## Entregas

| Entrega | Estado |
|---|---|
| 1. Recuperación funcional | Publicada y verificada |
| 2. Integración educativa y documental | Rama `entrega-2`, lista para revisión local; **sin publicar** (requiere autorización expresa, en especial los documentos) |
| 3. Informes y cierre | En la rama `entrega-2`, local; **sin publicar**. Generador semanal, archivo inalterable y conexión con Inicio listos; edición de prueba solo fuera del repositorio. La programación dominical en el cron requiere autorización |

## Dónde está cada cosa

- `fri/macro.py`, `fri/riesgo.py`: pantallas sobre las series y motores existentes. `fri/interfaz.py`: navegación; `ORIGINALES` abre a pedido el Laboratorio, el modelo de recesión y el Brief.
- `fri/conocimiento.py`: único acceso al Financial Knowledge Brain 1.2; verifica el manifiesto antes de usarlo.
- `fri/grafo.py`: red de conexiones (conceptos, indicadores, instrumentos, sensibilidades, riesgos y normas), con tipo de relación y citas. Única fuente de definiciones cortas.
- `informe_semanal.py`: arma el informe dominical (3–4 páginas, blanco, negro y rojo) con las series de la base, el motor de valorización y la red de conexiones; usa la infraestructura PDF de `informe_base.py`.
  `archivo_semanal.py`: ediciones en `informes/semanal/` con su SHA-256 en `indice.json`; nunca reemplaza una edición. `scripts/generar_informe_semanal.py`: generación manual (no está en el cron).
- `fri/comprender.py`: «Comprender esta valorización», con los números que entrega el motor. `fri/investigacion.py`: Investigador, Observatorio y expedientes.

## Instalar el Knowledge Brain (no está en Git)

Los 19 documentos declaran `guardar_texto_en_git: false`. El paquete se descomprime en `vendor/fri_knowledge/` (ignorada por Git) o en la carpeta de `FRI_CONOCIMIENTO_DIR`.
Publicarlo exige dos decisiones de la propietaria: autorizar los documentos y elegir cómo llega el paquete al servicio sin pasar por Git ni agregar costo. Sin él, FRI funciona y lo dice.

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
- No publicar los 19 documentos del Knowledge Brain sin autorización expresa. No transmitir documentación a servicios externos.
- Sin push, despliegue, cambios en la base, el cron o la configuración de proveedores sin autorización. Sin costos nuevos.
- Sin Monte Carlo, XVA, nuevas familias de derivados ni chatbots. No rediseñar las pantallas aprobadas.
