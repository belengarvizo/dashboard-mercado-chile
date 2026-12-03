# Continuidad de FRI (estado al 3-dic-2026)

FRI completa y amplía el dashboard macrofinanciero original; no lo reemplaza. Es una plataforma personal de investigación y
aprendizaje: macroeconomía, mercados, valorización de derivados, riesgo, regulación y la conexión entre ellos, con datos reales.

## Publicado

- `586a796` (publicación B): CAPM, Financial Pricing Engine 1.1, Derivados, menú móvil, firma y unidades comunes. Rollback: `9274c07`.

## Entregas en curso

| Entrega | Contenido | Estado |
|---|---|---|
| 1. Recuperación funcional | Macroeconomía completa, panorama de riesgo, correlaciones y carteras, Explorar gráficos, acceso a los informes y análisis originales | Rama `entrega-1`, lista para revisión; **sin publicar** |
| 2. Integración educativa y documental | Knowledge Brain 1.2, conexiones concepto–instrumento–norma, «Comprender esta valorización», Investigación y Observatorio | No iniciada |
| 3. Informes y cierre | Mejora del generador original, primera edición semanal de prueba, archivo, conexión con Inicio, investigaciones guardadas | No iniciada |

## Dónde está cada cosa (Entrega 1)

- `fri/macro.py`: seis subpestañas de Macroeconomía sobre las series y motores existentes.
- `fri/riesgo.py`: panorama de riesgo, correlaciones y carteras (`portfolio_lab`, `renta_fija`, `renta_variable`, `market_data`).
- `fri/interfaz.py`: navegación. `ORIGINALES` abre a pedido el Laboratorio Financiero, el modelo de recesión y el Brief Premercado.
  `?s=graficos` abre el explorador original; `?s=riesgo&p=derivados` enlaza a una pestaña.
- `fri/informes.py`: las ediciones del Brief guardadas en `brief_diario` (solo lectura).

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
