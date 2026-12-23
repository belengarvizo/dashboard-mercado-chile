# Mercado Económico Chileno

Panel que consolida indicadores macroeconómicos del Banco Central de Chile,
todas las acciones del IPSA y benchmarks internacionales en un solo lugar,
actualizado diariamente.

**Dashboard en vivo:** https://dashboard-mercado-chile-production.up.railway.app/

## Qué muestra

El dashboard tiene 9 pestañas:

1. **Brief Premercado** — para revisar antes de que abra la Bolsa de Santiago.
   Sección "Importante": % de cambio de la última sesión de S&P 500, Dow
   Jones, cobre, **petróleo WTI** (`CL=F`), el bono UST a 10 años, la tasa
   de política monetaria de EEUU (Effective Federal Funds Rate, vía FRED),
   el IPSA (proxy ECH), el **tipo de cambio observado (USD/CLP, vía
   BCCh)**, la TPM de Chile, el IPC, el Imacec y la tasa de
   desempleo (INE, desestacionalizada, vía BCCh) — con flecha y color
   verde/rojo, pensado para leerse en 10 segundos. Si el dato más reciente
   de un indicador no está disponible (ej. NaN), cae automáticamente al
   último valor válido y muestra su fecha real en vez de la de hoy. Justo
   debajo, el **spread 2s10s** (UST10Y − UST2Y — UST2Y vía `2YY=F` de
   Yahoo Finance, ya que no existe un ticker "^" clásico para 2 años;
   verificado con datos reales antes de usarlo), marcado en rojo si la curva
   está invertida (spread negativo), con una nota breve y cautelosa sobre su
   asociación histórica con recesiones en EEUU — sin afirmar que sea una
   predicción garantizada. Justo debajo, el **diferencial BCP − BCU a 10
   años** (tasa nominal del BCP menos tasa real del BCU, en puntos
   porcentuales): una aproximación a la compensación por inflación
   incorporada en las tasas de mercado, no una medición directa de la
   inflación esperada (puede incluir primas por riesgo de inflación y por
   liquidez, los bonos pueden diferir en emisor, duración y cupones, y la UF
   se reajusta con rezago). Su cambio se muestra sin color y con la fecha
   común anterior con que se compara — nota metodológica visible en la propia
   pestaña y en el PDF del Brief (`diferencial_bcp_bcu.py`). A continuación,
   el **calendario económico de los
   próximos 7 días** (`calendario_economico.py`): RPM del Banco Central,
   FOMC de la Fed, publicaciones de IPC (INE) e IMACEC (BCCh), y reuniones
   ministeriales de la OPEP+, cada una con una etiqueta de color por
   organismo y, cuando corresponde, una nota de que la fecha es estimada y
   no confirmada explícitamente por la fuente — ver "Calendario económico
   2026" más abajo para el detalle de fuentes y limitaciones. Debajo de eso,
   un **resumen diario
   generado por IA** (Gemini `gemini-3.6-flash`) con cuatro secciones — "Global
   Overview" (3-5 puntos macro), "Financial Highlights" (noticias financieras
   a nivel de empresa/acción: resultados, M&A, movimientos puntuales), "Political
   & Geopolitical Events" (con Chile y Global como subgrupos separados, nunca
   mezclados) y "Possible Effects for Chile" (lenguaje cauteloso, sin
   afirmaciones causales categóricas) — cualquier sección/subgrupo se deja
   corto o casi vacío si ese día no hay nada genuinamente destacable, en vez
   de rellenarlo — armado a partir de esos mismos
   indicadores más los titulares recientes, con un disclaimer visible de que
   es contenido generado por IA. **Esta es la única pestaña del dashboard que
   se muestra en inglés** — el resto queda en español. Se genera **una vez al
   día en el cron**, no en cada visita. Los titulares crudos (24-48h de Diario
   Financiero, La Tercera Pulso, Emol Economía y Yahoo Finance — este último
   vía su feed de titulares de mercado atado a `^GSPC`, no el feed general
   que mezcla contenido de finanzas personales) quedan como detalle
   secundario colapsado, agrupados por fecha, en su idioma original (no se
   traducen) y enlazados a la fuente original (ver nota sobre las fuentes de
   noticias más abajo).
2. **Indicadores macro** — selector para explorar cualquiera de las series del
   BCCh (ver lista completa más abajo) con su gráfico histórico y último valor.
   Incluye el **diferencial BCP − BCU a 10 años (pp)** (tasa BCP nominal a 10
   años − tasa BCU real a 10 años; aproximación a la compensación por
   inflación, no la inflación esperada) como una serie calculada más del
   selector, y también los
   **indicadores de "Importante" del Brief Premercado que vienen de precios
   de acciones** (S&P 500, Dow Jones, Petróleo WTI, IPSA vía ECH) — así todos
   los indicadores de esa sección quedan explorables acá, no solo los que ya
   vivían en `series_macro` — ver detalle en el punto 1 y en "Fuentes de datos".
3. **Acciones IPSA** — gráfico de precios normalizables a base 100; el
   selector permite elegir entre **las 30 acciones del IPSA** (incluida
   LATAM, `LTM.SN`), con las mismas 5 destacadas de siempre (SQM-B, Banco de
   Chile, Falabella, Copec, CMPC) preseleccionadas por defecto. Debajo, un
   **heatmap de desempeño con las 30 acciones del IPSA**: % de cambio
   1D/1W/1M/YTD (coloreado verde/rojo), **volatilidad anualizada** (rolling
   21 días hábiles × √252), **Beta** cruda y **Beta ajustada** (ajuste tipo
   Blume: (2/3) × Beta + (1/3) × 1, tira la beta hacia el "promedio de
   mercado" de largo plazo) contra el mercado chileno (regresión de retornos
   diarios del último año vs el ETF ECH, ver limitación de datos más abajo),
   **costo de capital CAPM** ("CAPM local" y "CAPM + CRP", ver nota sobre
   riesgo país más abajo) y la fecha del último precio real de cada ticker.
   Volatilidad, Beta y CAPM excluyen los días de precio congelado del
   cálculo (ver limitación de datos más abajo) — un retorno de 0% por dato
   repetido no es volatilidad real cero.

   **CAPM y prima de riesgo país (CRP):** "CAPM local" = Rf local (PDBC 14
   días, la tasa libre de riesgo de corto plazo) + Beta × prima de mercado
   local (retorno histórico anualizado del proxy del IPSA menos PDBC).
   "CAPM + CRP" suma el spread entre el **bono BCCh en pesos (BCP) a 10
   años** (tasa de mercado secundario) y el UST10Y — mismo plazo en ambos
   lados, sin descalce. PDBC se mantiene como Rf del CAPM base; el bono a 10
   años se usa únicamente para calcular el CRP, no reemplaza a PDBC. Se
   muestran **ambas versiones a propósito**, porque sumar el spread completo
   puede implicar doble conteo del riesgo país (el Beta y la Rf locales ya
   lo capturan en parte implícitamente). Es una aproximación al estilo
   Damodaran, no el EMBI+ oficial (que requiere una fuente de pago).

   **Tooltips educativos:** pasando el mouse sobre el nombre de cada ticker
   del heatmap aparece un tooltip (`glosario.py`) con el nombre completo de
   la empresa, su rendimiento del último mes en texto simple, y Beta/CAPM/
   volatilidad explicados en 2-3 líneas cada uno con los números reales de
   esa fila — más una frase que conecta la Beta de la fila con el modelo de
   "Atribución IPSA" (punto 4), sin inventar una atribución específica para
   esa acción puntual. Es CSS puro (`:hover`, sin JavaScript) insertado vía
   `st.markdown`, porque `st.dataframe` no soporta HTML dentro de las
   celdas — el heatmap completo se arma como tabla HTML propia en vez de un
   `Styler` de pandas, reproduciendo a mano el color de fondo por gradiente.
4. **Atribución IPSA** — atribución multi-factor del retorno diario de ECH
   (proxy del IPSA — no un ticker `.SN`, así que no le afecta el apagón de
   Yahoo Finance para el mercado chileno, verificado con datos reales):
   `R_ECH = α + β_cobre·R_cobre + β_SP500·R_SP500 + β_USDCLP·R_USDCLP + ε`,
   con regresión de ventana móvil de 120 días hábiles re-estimada cada día
   (los β solo usan los 120 días ANTERIORES al día evaluado, walk-forward,
   sin mirar el futuro). Sección "Atribución del Movimiento de Hoy": barras
   apiladas con la contribución de cada factor + el residual, que suman
   exactamente el retorno real del día; z-scores de cada factor y del
   residual contra los últimos 120 días, con una alerta visible si
   |z_residual| > 2 ("movimiento local inusual, no explicado por factores
   globales"; cuando esto ocurre, el brief diario generado por IA recibe
   una instrucción extra para buscar una causa local específica en los
   titulares). Gráfico de línea con el historial completo del residual, y
   una **validación out-of-sample** (primeros ~70% del histórico para
   estimar los β una sola vez, últimos ~30% para medir R² y correlación
   entre retorno predicho y real) — el resultado se reporta tal cual sale,
   sea alto o bajo. Nota metodológica visible: posible multicolinealidad
   entre cobre y S&P 500, el trade-off responsividad/estabilidad de la
   ventana de 120 días, y que el residual captura todo lo no explicado por
   estos 3 factores específicos, no necesariamente solo eventos locales.
5. **Acciones Dow Jones** — la misma estructura que "Acciones IPSA", aplicada
   a **las 30 acciones que componen el Dow Jones Industrial Average**
   (verificadas contra Wikipedia, stockanalysis.com y Yahoo Finance antes de
   agregarlas), con AAPL, MSFT, JPM, CAT y KO preseleccionadas por defecto.
   El heatmap de desempeño usa el mismo criterio de % de cambio, volatilidad
   anualizada, Beta y Beta ajustada — pero el Beta se calcula contra el
   **índice Dow Jones (`^DJI`) directamente**, no contra un proxy, porque a
   diferencia del IPSA sí tiene ticker propio en Yahoo Finance. El CAPM usa
   como Rf la Effective Federal Funds Rate (TPM EEUU) y una sola versión (sin
   la distinción "local" vs. "+ CRP" del IPSA): no aplica una prima de riesgo
   país de EEUU respecto a sí mismo. También tiene los tooltips educativos
   por ticker (ver punto 3) — sin la frase de atribución multi-factor, que
   es específica del mercado chileno.
6. **Riesgo** — Value at Risk (VaR) histórico y paramétrico, a 95% y 99%, para
   las 5 acciones principales y un portafolio hipotético equiponderado, sobre
   los últimos ~2 años (mismo filtro de días congelados); y una matriz de
   correlación de retornos diarios entre las 30 acciones del IPSA. Nota
   metodológica visible: el VaR histórico asume que el pasado representa el
   riesgo futuro (no garantizado, sobre todo en crisis); el paramétrico asume
   normalidad, que en la práctica suele subestimar eventos extremos (colas
   gordas) — se muestran ambos lado a lado para que la diferencia sea
   visible.

   **Ajuste por liquidez:** el VaR de cada acción individual (no el del
   portafolio) se multiplica por 1,3× si su liquidez cae en el cuartil más
   bajo. La liquidez se mide como el monto transado diario promedio (precio
   × volumen) de los últimos 3 meses, comparado contra las 30 acciones del
   IPSA. Es una **aproximación heurística simplificada**, no un modelo
   riguroso de impacto de mercado ni de profundidad del libro de órdenes.

   También muestra, para las 5 acciones principales, un **histograma de
   retornos diarios con la curva normal superpuesta** (misma media y
   desviación estándar), junto con su **skewness y kurtosis (exceso)** — la
   distancia visible entre el histograma real y la curva normal es evidencia
   directa de las colas gordas que menciona la nota sobre el VaR paramétrico.

   **Stress test paramétrico:** un slider simula un shock hipotético al
   mercado chileno (-30% a +30%, proxy ECH) y calcula el impacto estimado
   (Beta × shock) para cada una de las 30 acciones y para el portafolio
   equiponderado de las 5 principales. Modelo de un solo factor: ignora el
   riesgo idiosincrático y el quiebre de correlaciones típico en crisis
   reales — queda documentado en la nota metodológica.

   **Peor escenario histórico:** identifica el peor retorno acumulado de 5 y
   10 días hábiles que existe **dentro de los datos reales disponibles** del
   proxy ECH (no una cifra externa de una crisis pasada), lo aplica vía Beta
   a cada acción y al portafolio, y lo etiqueta explícitamente como el peor
   caso observado en la muestra — no el peor caso históricamente posible.
7. **Benchmark** — el IPSA (vía el ETF ECH, ver nota abajo) comparado con el
   S&P 500, MSCI Emerging Markets (EEM) y el Bovespa, normalizado a base 100.
   Debajo, la sección **7 Magníficas**: AAPL, MSFT, GOOGL, AMZN, NVDA, META y
   TSLA normalizadas a base 100 (gráfico sin cambios), más una tabla simple
   de % de cambio 1D/1W/1M/YTD (coloreada verde/rojo, mismo estilo que el
   heatmap del IPSA pero sin Beta/VaR/CAPM).
8. **Laboratorio Financiero** — pestaña pensada como herramienta interactiva de
    estudio para la tarea de Frontera Media-Varianza + LMC + Desempeño,
    sobre un universo de hasta 50 acciones del S&P 500 (con al menos 2 de
    cada uno de los sectores Energy, Financials, Health Care, Industrials,
    Information Technology y Utilities):
    - **Universo y ventana**: selección editable de acciones (con botón para
      volver a la muestra recomendada de 50) y ventana histórica de 1 a 5
      años terminando el 31-07-2026 (modo "Tarea") o en una fecha
      personalizada.
    - **Parte 1A — Frontera media-varianza**: un panel de restricciones
      ("jugar con los supuestos": venta corta, límite ±X% por acción, piso
      sectorial, ignorar covarianzas) con **presets** para saltar directo a
      cada punto de la tarea, más una sección de comparación que superpone
      las 5 fronteras (base, ingenua, ±10%, sin venta corta, sin venta corta
      + Energy/Industrials≥40%) en un solo gráfico. La frontera "base" (sin
      restricciones) se resuelve con la solución matricial cerrada de
      Markowitz/Merton; cualquier restricción de desigualdad se resuelve con
      SLSQP. Incluye un slider para explorar cualquier punto de la frontera
      y ver sus pesos.
    - **Parte 1B — LMC y desempeño**: portafolio de tangencia M (sobre la
      frontera base), Línea de Mercado de Capitales, regresión CAPM de M
      contra el S&P 500 (α, β, R², error estándar, test t bilateral de
      H0: α=0 con p-value exacto vía distribución t, IC 95%), comparación de
      Sharpe y Treynor entre M y el S&P 500, y asignación óptima según
      aversión al riesgo (x* = (E[RM]−Rf)/(c·σM²), con slider de c). Incluye
      una advertencia explícita de **sesgo in-sample**: M se optimiza y se
      evalúa con la misma ventana de datos.
    - **Tasa libre de riesgo**: Treasury Constant Maturity a 1 año (serie
      `DGS1` del H.15 de la Reserva Federal, vía FRED) — no la Effective
      Federal Funds Rate que usa el resto del dashboard.
    - **Validaciones visibles** (Σwi≈1, LMC pasa por Rf y por M, β del S&P
      500 contra sí mismo ≈1, p-value coherente con el estadístico t) y
      **exportación a CSV** de estadísticas, matriz de covarianzas, puntos
      de la frontera, pesos de M y resultados CAPM/Sharpe/Treynor.
    - Lógica separada en `portfolio_lab.py` (sin dependencias de Streamlit,
      testeable de forma aislada) para no inflar `app/dashboard.py`.

**Renta Fija (instrumentos reales, con tooltips).** Siete pasos que siguen un módulo de mercado de capitales,
con el mismo criterio que las secciones de acciones: todo son datos reales de la base y, al pasar el mouse por
el ticker de un ETF, aparece una explicación en palabras de cada indicador con los números de esa fila.

1. **El mercado:** tabla de 10 ETFs de bonos de EEUU (SHY, IEI, IEF, TLT, AGG, VCSH, LQD, HYG, EMB, TIP) con
   retornos, volatilidad, caída máxima, beta contra el S&P 500, Sharpe y **duración medida con datos**
   (cuánto cayó el precio por cada punto que subió la tasa del Tesoro, con su R² y margen de error).
2. **Valorización:** cuánto vale hoy 1 peso futuro (factores de descuento sacados de la curva real) y qué le
   pasó a un bono del Tesoro comprado a la par en el pasado, junto al ETF real del mismo tramo.
3. **Riesgo de mercado:** duración medida frente a la teórica, y el gráfico de dispersión que la sostiene.
4. **Riesgo de crédito:** spread corporativo real (BAA10Y) y crédito contra Tesoro en los precios de los ETFs.
5. **Banco Central y tasas:** TPM de Chile y de EEUU, PDBC, swap, la curva chilena (BCP 2/5/10 y BCU 5/10/30)
   y el diferencial BCP − BCU por plazo (pp; aproximación a la compensación por inflación).
6. **Curva y estrategias:** curva del Tesoro, roll-down y carteras bullet / barbell / escalera armadas con ETFs reales.
7. **Emitir un bono afuera:** los pasos de una colocación internacional y las referencias reales de tasa.

- **Origen de los datos:** los ETFs los baja el mismo script diario que las acciones
  (`scripts/actualizar_acciones.py`, lista en `constants.TICKERS_RENTA_FIJA`); los precios vienen ajustados por
  distribuciones, así que los retornos incluyen los cupones que el fondo repartió. Las series del Banco Central
  (BCP 2 y 5 años, BCU 5 y 30 años) se suman a las de `scripts/actualizar_bcch.py`.
- **Lo que no hay, la pantalla lo dice:** precios de bonos individuales, operaciones de mercado abierto,
  probabilidades de default y emisiones internacionales. No se rellenan con supuestos ni calculadoras.
- Donde una serie tiene un hueco de más de 30 días, el gráfico corta la línea y lo anota debajo en vez de unir
  los bordes.
- La matemática está en `renta_fija.py` (sin Streamlit, probada con fórmulas cerradas y datos sintéticos de
  respuesta conocida), la tabla con tooltips en `tabla_tooltips.py`, las explicaciones en
  `glosario_renta_fija.py`, los datos de cada ETF en `catalogo_renta_fija.py` y la pantalla en `renta_fija_ui.py`.
- Simplificaciones: se valoriza en fecha de cupón (sin interés devengado) y no hay convenciones de días ni
  reinversión de cupones. La duración medida usa un plazo del Tesoro de referencia aproximado por ETF.

**Informe en PDF de Renta Fija.** Dentro de la sección hay un botón que arma un informe de unas 5 páginas, pensado
para alguien que no abrió el dashboard: un comité de inversiones o un área que necesita entender renta fija. Se genera
en el momento con lo último que hay en la base, así que nunca queda desactualizado.

- **El molde de cada hallazgo son tres partes:** qué pasó (con el número y su fecha), **por qué** (la cuenta hecha:
  cuánto del movimiento explica la duración de cada instrumento y cuánto no) y **qué error evitar**, nombrando la
  confusión típica. Esa tercera parte es la que lo vuelve didáctico y es la que casi ningún informe trae.
- **Secciones:** resumen con las conclusiones adelante; qué pasó; por qué (atribución contra la curva del Tesoro, con
  recuadro sobre por qué la duración se mide y no se calcula); el riesgo de crédito; Chile (BCP, BCU, el diferencial
  BCP − BCU como aproximación a la compensación por inflación y el diferencial con la Fed); qué pasaría si las tasas se mueven; y qué NO dice el informe.
- **Períodos:** último mes, últimos 3 meses o último año.
- **Lo que el informe se prohíbe:** recomendaciones de compra o venta (no conoce el horizonte ni el perfil de quien lo
  lee), proyecciones, y causas macroeconómicas que no se puedan medir con estos datos. Lo declara en su última sección.
- **Afirmaciones condicionadas a los datos:** por ejemplo, la observación de que el «resto» de la atribución es sobre
  todo el cupón devengado solo se escribe si el resto es positivo en todos los ETFs y su tamaño anualizado es creíble;
  si no, el informe se calla en vez de afirmarlo.
- El armado del PDF está en `informe_base.py` (estilos, tablas, recuadros y gráficos, reutilizable para las otras
  secciones) y el contenido en `informe_renta_fija.py`. Reusa la paleta del PDF del Brief Premercado, y los números
  salen de las mismas funciones que la pantalla, no de un cálculo paralelo.

**Renta Variable y ETFs (instrumentos reales, con tooltips).** Cuatro pasos con el mismo criterio que Renta Fija
y las secciones de acciones: todo son datos reales de la base y, al pasar el mouse por el ticker de un ETF, aparece
una explicación en palabras de cada indicador con los números de esa fila.

1. **El mercado de EEUU:** los cuatro mercados (SPY, QQQ, DIA, IWM) y los 11 sectores del S&P 500 (XLK, XLC, XLY,
   XLF, XLI, XLE, XLB, XLRE, XLV, XLP, XLU), con retornos, volatilidad, caída máxima, beta, correlación y Sharpe,
   y el retorno de cada uno contra el S&P 500. Los sectores se agrupan en cíclicos, sensibles y defensivos.
2. **Países y regiones:** EFA, EEM, EWJ, EWZ, FXI y ECH (Chile), en dólares, con la misma tabla.
3. **Riesgo y diversificación:** un punto por ETF (volatilidad contra retorno, con los bonos de Renta Fija en gris)
   y un mapa de correlaciones entre los ETFs que se elijan, de acciones y de bonos.
4. **¿Replica al índice?:** SPY contra el S&P 500 y DIA contra el Dow Jones: diferencia de retorno, correlación
   diaria y error de seguimiento.

- **Origen de los datos:** los ETFs los baja el mismo script diario que las acciones
  (`scripts/actualizar_acciones.py`, lista en `constants.TICKERS_ETFS_ACCIONES`); los precios vienen ajustados por
  distribuciones, así que los retornos incluyen los dividendos que el fondo repartió. Beta, correlación y retorno
  relativo se miden contra SPY (el ETF del S&P 500) y no contra el índice, para que los dos lados incluyan
  dividendos y coticen en el mismo horario.
- **Lo que no hay, la pantalla lo dice:** la composición de cada fondo, su valor liquidativo (y por lo tanto si cotiza
  con prima o descuento), las comisiones y los dividendos por separado. El índice (^GSPC, ^DJI) es de precio puro: la
  diferencia contra el ETF son en buena parte los dividendos, y la base no permite separarlos.
- La matemática está en `renta_variable.py` (sin Streamlit, probada con series de respuesta conocida y con pruebas de
  mutación), las explicaciones en `glosario_renta_variable.py`, los datos de cada ETF en `catalogo_etfs_acciones.py`
  y la pantalla en `renta_variable_ui.py`. Reutiliza la tabla de `tabla_tooltips.py` y los ayudantes de `renta_fija_ui.py`.

**FX y Carry Trade (divisas reales, con tooltips).** Cuatro pasos con el mismo criterio que Renta Fija y Renta
Variable: todo son datos reales de la base y, al pasar el mouse por el nombre de una fila, aparece una explicación en
palabras con los números de esa fila.

1. **El mercado de divisas:** los 13 pares del módulo de trading (EUR/USD, USD/CLP, USD/BRL, EUR/JPY...) y el índice
   dólar, con retornos, volatilidad, rango del año y correlación con USD/CLP, y un gráfico para compararlos. Cada tooltip
   dice cómo se cotiza el par y qué significa en palabras que suba o baje.
2. **Tasas y carry:** para las 6 monedas con tasa real en la base (euro, libra, yen, peso mexicano, real y peso chileno),
   el diferencial de tasas contra EEUU y lo que pasó en el último año al comprar esa moneda financiándose en dólares,
   separado en **spot** (cuánto se movió la moneda) y **carry** (el diferencial). Un gráfico muestra si el tipo de cambio
   anuló o no el diferencial.
3. **La estrategia y su riesgo:** la estrategia de carry (cada día larga en la moneda de tasa mayor que la de EEUU, corta
   en la de menor, decidido con el diferencial del día anterior) por moneda y como cartera de igual peso, en 1, 3 o 5 años:
   retorno anualizado, volatilidad, caída máxima, peor mes y meses ganadores.
4. **Chile: dólar, cobre y tasas:** dólar observado y cobre del Banco Central con su correlación móvil, y el dólar contra el
   diferencial TPM menos Fed funds.

- **Origen de los datos:** los pares los baja el script diario de acciones (`scripts/actualizar_acciones.py`) y, con permiso,
  se extendió su historia de 1 a 5 años agregando solo fechas más antiguas. Las tasas de otros países son 5 series nuevas en
  `scripts/actualizar_bcch.py` (`SERIES_TASAS_PAISES_FRED`): BCE y SONIA (diarias) y las interbancarias de corto plazo de la OCDE
  para Japón, México y Brasil (mensuales, con ~1 mes de rezago, constantes dentro de cada mes). Con la TPM de Chile y la Fed
  funds que ya estaban, completan las 6 monedas.
- **Lo que no hay, la pantalla lo dice:** tasas al día de Canadá, Suiza, Australia y Nueva Zelanda (esas monedas están en la
  tabla de divisas pero no en el carry), forwards y swaps de divisas, costos de transacción y precios de compra y venta. El carry
  es una aproximación con tasas de corto plazo de dominio público.
- **Una correlación que no se muestra, a propósito:** las barras diarias de las divisas de Yahoo (los tickers `=X`) llevan otra
  convención de fecha que las acciones y el índice dólar: en 50 % a 90 % de ellas el «cierre» es idéntico a la apertura del mismo
  día, y cada fila corresponde a la rueda anterior de las otras series (EUR/USD contra el índice dólar da -0,09 el mismo día y
  -0,88 al día siguiente, en todos los trimestres desde 2021). Por eso no se calcula ninguna correlación de una divisa con la bolsa
  o con el índice dólar, y no se «corrige» desplazando una serie: sería suponer. Es el mismo criterio de `trading_correlacion.py`.
- La matemática está en `fx_carry.py` (sin Streamlit, probada con series de respuesta conocida y con pruebas de mutación), las
  explicaciones en `glosario_fx.py`, los datos de cada par y moneda en `catalogo_fx.py` y la pantalla en `fx_carry_ui.py`.

**Commodities (futuros reales, con tooltips).** Dos pasos con el mismo criterio que las otras secciones nuevas:
todo son datos reales de la base y, al pasar el mouse por el ticker, aparece una explicación en palabras de cada
indicador con los números de esa fila.

1. **El mercado:** 9 futuros en tres grupos — energía (petróleo WTI, gas natural), metales (oro, plata, cobre) y
   agrícolas (maíz, trigo, soya, café) — con retornos, volatilidad, caída máxima, beta, correlación y Sharpe, más un
   gráfico para compararlos (en base 100, porque cada uno se cotiza en una unidad distinta).
2. **Chile y el cobre:** compara el precio del cobre que publica el Banco Central de Chile contra el futuro COMEX
   (HG=F), las dos fuentes en la misma unidad (USD por libra). La pantalla avisa cuando se distancian mucho más de
   lo normal; con 5 años o todo el historial seleccionado, muestra el episodio real de julio de 2025, cuando el
   anuncio de un arancel de EEUU al cobre importado disparó el precio en COMEX por sobre el de referencia global.

- **Por qué futuros y no ETFs:** un ETF de materias primas (USO, UNG) pierde valor cada mes al "rolar" el contrato
  (*roll decay*), lo que distorsiona su retorno de largo plazo frente al precio real del commodity. Un futuro no lo
  tiene, porque siempre se mide el contrato más cercano a vencer.
- **Origen de los datos:** los 9 futuros los baja el mismo script diario que las acciones (`scripts/actualizar_acciones.py`;
  petróleo ya estaba por `TICKER_PETROLEO_WTI`, los otros 8 en `constants.TICKERS_COMMODITIES`); el motor es el mismo de
  Renta Variable y ETFs (no hay nada específico de acciones en esas fórmulas).
- **Lo que no hay, la pantalla lo dice:** la curva completa de vencimientos de cada futuro (Yahoo solo entrega el
  contrato más cercano), así que no se calcula contango ni backwardation; costos de almacenamiento ni de transporte.
- Las explicaciones están en `glosario_commodities.py`, los datos de cada commodity en `catalogo_commodities.py` y la
  pantalla en `commodities_ui.py`.

**Derivados (cadena de opciones real, EN VIVO).** La única sección del dashboard que no lee de la base: una
opción es un contrato de strike y vencimiento fijos, así que no existe una serie histórica real que guardar día a
día (eso sería un proyecto aparte). En vez de eso, consulta a Yahoo Finance en vivo cada vez que se abre y muestra
solo el estado de **hoy**.

1. **Qué es una opción:** call, put, en/fuera de dinero, valor intrínseco y valor de tiempo.
2. **La cadena de opciones hoy:** strikes, primas, bid/ask, volumen, interés abierto y volatilidad implícita (la
   que calcula el propio Yahoo) de 5 subyacentes ya seguidos en otras secciones (SPY, QQQ, IWM, DIA, TLT).
3. **Black-Scholes contra el mercado:** para un contrato elegido, los cinco datos reales que entran al modelo
   (subyacente, strike, días al vencimiento, tasa libre de riesgo interpolada de la curva real del Tesoro, precio
   de mercado); el precio teórico con la volatilidad REALIZADA del subyacente (medida con el mismo motor de Renta
   Fija) contra el precio real; y, despejando al revés, la volatilidad IMPLÍCITA que hace que el modelo calce
   exactamente con el mercado — más las griegas (delta, gamma, theta, vega, rho) de ese contrato.

- **Por qué no hay historial:** Yahoo entrega la cadena de hoy, no la de ayer con los mismos contratos (que ya
  vencieron o cambiaron de precio). Guardar la cadena completa todos los días es un proyecto aparte, no hecho acá.
- **Un vencimiento que vence hoy mismo** (T=0) hace que Black-Scholes solo pueda explicar el valor intrínseco, no
  el precio real (que todavía tiene horas de mercado por delante): la pantalla elige por defecto otro vencimiento y
  avisa si se elige ese a propósito.
- **Lo que no hace:** no descuenta dividendos del subyacente, no corrige por ser una opción americana (se puede
  ejercer antes del vencimiento, Black-Scholes es para europeas) y asume volatilidad constante hasta el vencimiento.
- La matemática está en `black_scholes.py` (sin Streamlit, sin red, probada con los casos de libro — precio,
  paridad put-call, volatilidad implícita, griegas verificadas por diferencias finitas); el catálogo de
  subyacentes en `catalogo_derivados.py`; la pantalla y las únicas llamadas en vivo del dashboard, cacheadas con
  un TTL corto, en `derivados_ui.py`.

Arriba de las pestañas, y también en la barra lateral, se muestra la fecha y
hora de la última actualización de cada fuente de datos.

## Fuentes de datos

**Banco Central de Chile (API REST, autenticada con `BCCH_TOKEN`):**
- Tipo de cambio observado
- Tasa de política monetaria (TPM)
- IPC (índice)
- IMACEC
- Precio del cobre (USD/lb)
- Swap Promedio Cámara nominal (90 días)
- Tasa libre de riesgo CLP (PDBC a 14 días)
- Bono BCCh en pesos (BCP) a 10 años, tasa de mercado secundario — usado
  junto al UST10Y para calcular el CRP (spread plazo contra plazo)
- Bono BCCh en UF (BCU) a 10 años, tasa de mercado secundario — tasa
  **real** (indexada a UF), usada junto al BCP nominal del mismo plazo para
  calcular el **diferencial BCP − BCU** (aproximación a la compensación por
  inflación, no la inflación esperada). Serie encontrada vía
  `SearchSeries` del catálogo del BCCh (código `F022.BUF.TIS.AN10.UF.Z.D`),
  con datos recientes y limpios verificados antes de usarla — mismo patrón
  ya usado para el cobre, el swap cámara y el BCP.
- Tasa de desocupación nacional (INE, desestacionalizada) — serie
  `F049.DES.TAS.INE.10.M`, encontrada vía `SearchSeries`, usada en
  "Importante" del Brief Premercado.

**FRED (Federal Reserve Economic Data):** por la API oficial si existe `FRED_API_KEY` (gratuita; ver `.env.example`); sin
clave, por el CSV público de la página de gráficos, que FRED a veces bloquea (403). En ambos casos se pide solo la ventana
reciente, no la historia completa. Si FRED rechaza la clave, el resto de la corrida usa el CSV y lo avisa en el log.
- Effective Federal Funds Rate (serie `DFF`) — usada como la tasa de
  política monetaria de EEUU en "Importante" del Brief Premercado; el BCCh
  no publica tasas de política de EEUU en su catálogo, y Yahoo Finance no
  tiene un ticker que la represente directamente (a diferencia de los
  rendimientos de bonos del Tesoro).
- Treasury Constant Maturity a 1 año (serie `DGS1`, del H.15 de la Reserva
  Federal) — la tasa libre de riesgo que usa "Laboratorio Financiero"
  (distinta de la Effective Federal Funds Rate: es un rendimiento de
  mercado de bonos, no la tasa de política monetaria).

**Yahoo Finance (vía `yfinance`, sin autenticación):**
- Las 30 acciones del índice IPSA
- El ETF ECH (iShares MSCI Chile) — usado como proxy del IPSA para el
  cálculo de Beta, la pestaña Benchmark y el indicador "IPSA" de
  "Importante" del Brief Premercado, porque el índice IPSA no tiene ticker
  propio en Yahoo Finance
- Benchmarks: S&P 500 (`^GSPC`), MSCI Emerging Markets (`EEM`), Bovespa (`^BVSP`)
- Las 7 Magníficas: AAPL, MSFT, GOOGL, AMZN, NVDA, META, TSLA
- Petróleo WTI (`CL=F`, futuro Crude Oil) — usado en "Importante" del Brief
  Premercado y en el prompt de Gemini, para que el resumen diario pueda
  conectar titulares geopolíticos con su efecto en el precio del petróleo
- Dow Jones Industrial Average (`^DJI`) — usado en "Importante" del Brief
  Premercado y como proxy de mercado (Beta, CAPM) en la pestaña "Acciones
  Dow Jones"
- Las 30 acciones que componen el Dow Jones Industrial Average — verificadas
  contra Wikipedia y stockanalysis.com (dos fuentes independientes y
  vigentes, la composición del índice cambia periódicamente) antes de
  agregarlas; 5 de ellas (AAPL, MSFT, GOOGL, AMZN, NVDA) ya se descargaban
  como parte de las 7 Magníficas, así que no se piden dos veces
- El bono del Tesoro de EEUU a 10 años (`^TNX`) y a 2 años (`2YY=F` — Yahoo
  no tiene un ticker "^" clásico para 2 años, verificado con datos reales
  antes de usarlo) — se descargan junto con las series del BCCh porque el
  Banco Central no publica tasas de EEUU en su catálogo
- Universo de 50 acciones del S&P 500 de "Laboratorio Financiero"
  (`constants.UNIVERSO_LABORATORIO_50`) — verificadas contra la API de
  Yahoo Finance y clasificadas por sector GICS; cubre con margen los 6
  sectores que exige la tarea (Energy, Financials, Health Care,
  Industrials, Information Technology, Utilities)

**Noticias (vía `feedparser`, RSS):**
- **Diario Financiero** — tiene RSS propio funcionando (`df.cl/noticias/site/list/port/rss.xml`).
- **La Tercera Pulso** y **Emol Economía** — se verificó que **no** tienen un
  feed RSS propio funcionando (La Tercera marca `"rss": null` en toda su
  configuración de sitio; el sistema legado de Emol en `rss.emol.com` está
  caído). Para ambas se usa como sustituto una búsqueda de Google Noticias
  filtrada por sitio (`news.google.com/rss/search?q=site:...`) — funciona y
  trae titulares reales, pero no es el feed oficial del medio.

**Resumen diario con IA (Gemini, vía `google-genai`):** `scripts/generar_brief.py`
arma un prompt con los indicadores de "Importante" y hasta 60 titulares
recientes (15 por cada una de las 4 fuentes — cupo parejo, no un solo corte
por fecha sobre todas juntas, para que ninguna fuente de bajo volumen quede
invisible), y llama a Gemini (`gemini-3.6-flash`, autenticado con
`GEMINI_API_KEY`) para generar el resumen de cuatro secciones (en inglés) que
se muestra en "Brief Premercado". Se guarda en la tabla `brief_diario` y se
regenera una vez al día en el cron — el dashboard nunca llama a Gemini
directamente, solo lee el resultado ya guardado. (Se pidió originalmente
`gemini-2.5-flash`, pero esa API key ya no tiene acceso a ese modelo — el
propio catálogo de Google devuelve `gemini-3.6-flash` como el flash vigente.)

### Calendario económico 2026 (`calendario_economico.py`)

Archivo con fechas verificadas de forma manual contra la fuente oficial de
cada organismo (no se generan ni se infieren automáticamente):

- **RPM (Banco Central de Chile):** comunicado oficial de bcentral.cl
  "Banco Central publica calendario de RPM, RPF, IPoM, IEF 2026", cruzado
  contra el calendario económico de tradingeconomics.com.
- **FOMC (Reserva Federal):** verificado con fetch directo a
  `federalreserve.gov/monetarypolicy/fomccalendars.htm`.
- **IPC (INE):** verificado con el PDF oficial "Calendario 2026 —
  Indicadores de Coyuntura INE" (actualización del 10-04-2026).
- **IMACEC (Banco Central de Chile):** el Banco Central no publica un
  calendario anual con todas las fechas exactas; se usa su regla
  metodológica publicada ("primer día hábil del mes, con rezago de 31 días
  respecto al mes medido"). Solo la fecha del 1 de septiembre de 2026 está
  confirmada de forma explícita (fxstreet.com); las de octubre, noviembre y
  diciembre se calcularon aplicando la misma regla y quedan marcadas como
  no confirmadas (`confirmado=False`) en el archivo.
- **OPEP+:** a diferencia de los bancos centrales, la OPEP+ **no** publica
  un calendario anual fijo — desde 2024 el grupo de países con recortes
  voluntarios confirma cada reunión con solo semanas de anticipación. Solo
  se incluye la próxima reunión ministerial confirmada al momento de
  escribir esto (tradingeconomics.com/opec/calendar); el calendario puede
  no reflejar reuniones futuras aún no anunciadas.

El calendario completo, con la fuente y el nivel de confianza de cada
fecha, queda documentado como comentarios en el propio archivo. La pestaña
"Brief Premercado" muestra una nota de vigencia ("Calendario verificado
al...") y recuerda cuándo hay que actualizarlo: el Banco Central publica el
calendario de RPM del año siguiente en septiembre, y la Fed publica el
calendario de FOMC del año siguiente en diciembre.

El **IPoM** no se lista aparte: se deriva de las fechas de RPM (la mañana
siguiente a la RPM de marzo, junio, septiembre y diciembre), así que se
recalcula solo cuando se actualiza el calendario de RPM.

**Deuda de vencimiento anual (pendiente):** varias listas con año fijo se
vuelven incorrectas el 1 de enero de 2027 sin que nada avise —
`_RPM_2026` / `_FOMC_2026` / `_IPC_2026` / `_IMACEC_2026` / `_OPEP_2026` en
`calendario_economico.py`, y `FERIADOS_EEUU_2026` en `market_data.py` (usada
para la regla de frescura del badge de "Key indicators"). Idealmente
derivarlas de una fuente más estable, como ya se hizo con el IPoM, o al
menos automatizar el recordatorio de actualización.

### CMF "Hechos Esenciales": evaluado, no implementado

Se investigó si `cmfchile.cl/institucional/hechos/hechos.php` se podía
consultar de forma programática para mostrar los hechos esenciales
recientes de las empresas del IPSA. El formulario de búsqueda de esa página
**requiere resolver un CAPTCHA** para ejecutar la consulta, y no se
encontró una API pública, feed RSS/XML ni endpoint JSON documentado como
alternativa. Como un CAPTCHA existe específicamente para bloquear el acceso
automatizado, no se implementó esta sección — forzarlo requeriría eludir
esa protección, lo que no corresponde.

### ⚠️ Limitación conocida: precios congelados en tickers `.SN`

Yahoo Finance suele repetir el mismo precio de cierre durante varias semanas
para varios tickers de la Bolsa de Santiago (`.SN`) antes de refrescarlo — es
una limitación de su cobertura gratuita para ese mercado, no un bug del
dashboard. Por eso el heatmap de la pestaña "Acciones IPSA" no mira solo la
última fila descargada, sino la fecha del **último cambio de precio real**
para cada ticker. Si esa fecha tiene más de 5 días hábiles de atraso respecto
a hoy, la fila se marca con ⚠️ y se muestra en gris (sin el color verde/rojo
del heatmap), para dejar claro que el % de cambio mostrado para ese ticker en
particular no es confiable.

## Arquitectura de despliegue

- **Base de datos:** PostgreSQL en [Railway](https://railway.app)
  (`DATABASE_URL`, host `altaria.proxy.rlwy.net`) — el mismo Railway que
  hostea la app y el cron.
- **App + cron job:** [Railway](https://railway.app), conectado a este repo
  de GitHub.
  - El dashboard (`streamlit run app/dashboard.py`) corre como servicio web
    permanente.
  - Un **cron job diario a las 14:00 UTC** (≈10:00 hora de Chile) corre
    `python scripts/actualizar_todo.py`, que descarga los titulares de
    noticias, genera el resumen diario con Gemini, y actualiza las series
    del BCCh y los precios de acciones, en un solo paso, antes de que
    empiece el día bursátil. Necesita `GEMINI_API_KEY` configurada como
    variable de entorno en Railway. El orden (noticias y brief primero,
    luego los pulls de series/precios) es a propósito: esos pulls son los
    largos y, si el contenedor mata la corrida por tiempo, los titulares y
    el brief ya quedaron guardados.

### Nota histórica: cold-start de la base de datos

Cuando la base corría en Neon (Postgres serverless), la conexión sufría
cold-start por autosuspend serverless: hasta ~60s en la primera query tras
5 minutos de inactividad. Se evaluó un ping periódico como mitigación y se
descartó por costo. Desde la migración a Railway (Postgres plugin, siempre
activo) esta limitación ya no aplica.

Pendiente para otra sesión: varios comentarios en el código (`models.py`,
`retry_utils.py`, `scripts/actualizar_*.py`) todavía describen la conexión
como "serverless de Neon" — quedan por actualizar.

## Estructura del proyecto

```
dashboard-mercado-chile/
├── app/
│   └── dashboard.py            # La app de Streamlit (lo que ves en el navegador)
├── scripts/
│   ├── actualizar_bcch.py      # Descarga series del Banco Central (+ UST10 vía Yahoo)
│   ├── actualizar_acciones.py  # Descarga precios de acciones vía Yahoo Finance
│   ├── actualizar_noticias.py  # Descarga titulares de noticias vía RSS
│   ├── generar_brief.py        # Genera el resumen diario del Brief Premercado con Gemini
│   └── actualizar_todo.py      # Corre los cuatro anteriores en secuencia (usado por el cron de Railway)
├── constants.py                 # Listas de tickers compartidas entre scripts y dashboard
├── market_data.py                # Cálculo de los indicadores de "Importante", compartido entre el dashboard y generar_brief.py
├── portfolio_lab.py               # Frontera media-varianza, LMC y CAPM de "Laboratorio Financiero" (sin dependencias de Streamlit)
├── renta_fija.py                 # Motor de la sección Renta Fija: precio, duración, convexidad, curva (sin Streamlit)
├── renta_fija_ui.py              # Pantalla de la sección Renta Fija
├── catalogo_renta_fija.py        # Datos de cada ETF de bonos (nombre, grupo, descripción, plazo de referencia)
├── glosario_renta_fija.py        # Explicaciones de los tooltips de la tabla de ETFs de bonos
├── tabla_tooltips.py             # Tabla HTML con color por celda y tooltip por fila (reutilizable)
├── informe_base.py               # Piezas comunes de los informes en PDF: estilos, tablas, recuadros y gráficos
├── informe_renta_fija.py         # Contenido del informe en PDF de Renta Fija (atribución, sensibilidad, límites)
├── renta_variable.py             # Motor de la sección Renta Variable y ETFs: beta, correlaciones, réplica del índice (sin Streamlit)
├── renta_variable_ui.py          # Pantalla de la sección Renta Variable y ETFs
├── catalogo_etfs_acciones.py     # Datos de cada ETF de acciones (nombre, grupo, descripción) y su reparto en tablas
├── glosario_renta_variable.py    # Explicaciones de los tooltips de las tablas de ETFs de acciones
├── fx_carry.py                   # Motor de la sección FX y Carry Trade: retorno del carry, estrategia, estadísticas (sin Streamlit)
├── fx_carry_ui.py                # Pantalla de la sección FX y Carry Trade
├── catalogo_fx.py                # Datos de cada par de divisas y de las monedas con tasa para el carry
├── glosario_fx.py                # Explicaciones de los tooltips de las tablas de FX y carry
├── commodities_ui.py             # Pantalla de la sección Commodities (reutiliza el motor de renta_variable.py)
├── catalogo_commodities.py       # Datos de cada futuro de commodity (nombre, grupo, unidad, descripción)
├── glosario_commodities.py       # Explicaciones de los tooltips de la tabla de commodities
├── black_scholes.py              # Precio, griegas y volatilidad implícita de opciones europeas (sin Streamlit, sin red)
├── derivados_ui.py                # Pantalla de Derivados; las únicas llamadas en vivo a Yahoo Finance del dashboard
├── catalogo_derivados.py          # Subyacentes con cadena de opciones líquida
├── calendario_economico.py       # Fechas verificadas de RPM, FOMC, IPC, IMACEC y OPEP+ 2026
├── models.py                    # Define las tablas de la base de datos
├── requirements.txt              # Librerías necesarias
└── .env.example                  # Plantilla de variables de entorno
```

## Cómo correrlo en local (VS Code)

1. Instala las librerías:
   ```
   py -m pip install -r requirements.txt --break-system-packages
   ```

2. Copia `.env.example` a `.env` y completa tus credenciales:
   - Token de la API del BCCh (gratis): https://si3.bcentral.cl/Siete/en/Siete/API
   - Una base de datos PostgreSQL (puedes usar una gratuita de Neon o Supabase mientras no tengas Railway conectado)
   - API key de Gemini (gratis): https://aistudio.google.com/apikey — solo
     necesaria para correr `scripts/generar_brief.py`; el resto del dashboard
     funciona sin ella.

3. Crea las tablas (solo la primera vez):
   ```
   py models.py
   ```

4. Descarga los datos:
   ```
   py scripts/actualizar_todo.py
   ```

5. Corre el dashboard:
   ```
   streamlit run app/dashboard.py
   ```

## Cómo correr las pruebas

```
py -m pytest tests/
```

Funciona igual desde la raíz, desde `tests/` o con un archivo suelto.

**Las pruebas nunca se conectan a la base de producción.** `tests/_guardia_bd.py`
se importa primero en `conftest.py` y en cada archivo de prueba, y bloquea
toda conexión a PostgreSQL **antes de abrirla** mientras no exista una base de
pruebas local autorizada. Al terminar, la salida muestra cuántas conexiones se
intentaron y cuántas se bloquearon.

- Las pruebas que necesitan base de datos (las que levantan el dashboard con
  `AppTest` o leen y escriben tablas) aparecen como *skipped*, con el motivo.
  Se activarán más adelante con una base PostgreSQL local y datos sintéticos.
- Los archivos de prueba no se ejecutan con `python tests/archivo.py`: el
  guardia lo impide. Usa siempre pytest.
- No uses `TEST_DATABASE_URL` ni `FRI_PRUEBAS_POSTGRES` hasta que exista la
  base local de pruebas. Las reglas que debe cumplir están en
  `tests/_guardia_bd.py`.

**Las pruebas tampoco salen a internet.** `tests/_guardia_red.py` (lo instala
`_guardia_bd`) bloquea antes de conectar cualquier acceso a servicios
externos: sockets y DNS de Python, `curl_cffi` (lo que usa yfinance), Gemini,
`requests`, `httpx` y `aiohttp`. Además, dentro del proceso de pruebas los
proxies apuntan a un puerto local cerrado y las claves de API del `.env`
quedan vacías (el archivo `.env` no se modifica). Al terminar, la salida
muestra las conexiones intentadas, permitidas y bloqueadas.

- Una prueba que intenta salir a internet queda en rojo aunque el código
  haya capturado el error.
- Las pruebas que de verdad necesitan Yahoo u otra API llevan la marca
  `externa` y se omiten. Para correrlas hace falta una autorización explícita
  y separada de la base de datos: `FRI_PRUEBAS_EXTERNAS=1`. Aun así, las
  claves de API siguen vacías.
- Marcas disponibles (en `pytest.ini`): `externa`, `simulada`,
  `integracion_bd` e `intentos_de_red_esperados` (esta última, solo para las
  pruebas del propio guardia). Una marca mal escrita detiene la ejecución.
