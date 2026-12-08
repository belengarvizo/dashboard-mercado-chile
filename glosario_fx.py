"""
Explicaciones en lenguaje simple para los tooltips (al pasar el mouse) de las tablas de «FX y Carry Trade».

Mismo criterio que glosario.py, glosario_renta_fija.py y glosario_renta_variable.py: cada texto se rellena con el
número REAL de la fila sobre la que está el mouse, nunca con un ejemplo genérico, y el nivel es el de alguien que está
aprendiendo el concepto por primera vez. Los umbrales de «alta/baja» son una referencia cualitativa simple, no una
clasificación estadística formal.

Las funciones devuelven HTML corto (<b>, <br>); glosario.tooltip_html los pone dentro del tooltip. Si falta el dato, el
texto lo dice en vez de inventar.
"""
from formato_numerico import fmt_cl  # Fase H: separadores chilenos en textos
from catalogo_fx import MONEDAS_CARRY, PARES_FX
import formato_numerico
from formato_numerico import cifra


def explicacion_par(ticker: str) -> str:
    datos = PARES_FX.get(ticker)
    if not datos:
        return f"<b>{ticker}</b>"
    return f"<b>{datos['nombre']}</b><br>{datos['descripcion']}<br><i>El precio es: {datos['cotiza']}.</i>"


def explicacion_movimiento(ticker: str, cambio_1m: float | None, ytd: float | None) -> str:
    datos = PARES_FX.get(ticker, {})
    if cambio_1m is None and ytd is None:
        return "Movimiento reciente no disponible todavía."
    partes = []
    if cambio_1m is not None:
        partes.append(f"en el último mes {cifra(cambio_1m, 1, True, False)}%")
    if ytd is not None:
        partes.append(f"en lo que va del año {cifra(ytd, 1, True, False)}%")
    texto = f"<b>Movimiento:</b> {' y '.join(partes)}."
    if cambio_1m is not None and datos:
        if cambio_1m > 0.05:
            texto += f"<br>En el último mes el par subió: {datos['sube']}."
        elif cambio_1m < -0.05:
            texto += f"<br>En el último mes el par bajó: {datos['baja']}."
        else:
            texto += "<br>En el último mes el par prácticamente no se movió."
    return texto + "<br>Verde o rojo solo indica si el número subió o bajó, no si fue bueno o malo para ti."


def explicacion_volatilidad(volatilidad: float | None) -> str:
    if volatilidad is None:
        return "Volatilidad no disponible todavía."
    if volatilidad > 12:
        nivel = "alta para una divisa"
    elif volatilidad > 7:
        nivel = "moderada"
    else:
        nivel = "baja"
    return (
        f"<b>Volatilidad = {fmt_cl(volatilidad, '.1f')}%</b><br>"
        f"Cuánto saltó el tipo de cambio en el último año (anualizado): aquí es {nivel}. No dice si va a subir o bajar, "
        "solo cuánto puede moverse."
    )


def explicacion_rango(rango: float | None) -> str:
    if rango is None:
        return "Rango del año no disponible todavía."
    return (
        f"<b>Rango del año = {fmt_cl(rango, '.1f')}%</b><br>"
        f"Entre el precio más bajo y el más alto del último año hubo una diferencia de {fmt_cl(rango, '.1f')}%. "
        "Sirve para ver cuánto se ha movido el tipo de cambio sin importar hacia qué lado."
    )


def explicacion_correlacion_referencia(correlacion: float | None, etiqueta: str, etiqueta_referencia: str,
                                       sin_convencion_comun: bool = False) -> str:
    if sin_convencion_comun:
        return (
            f"<b>Correlación con {etiqueta_referencia}</b><br>No se calcula para {etiqueta}: es un índice y usa otra convención de fecha "
            "que los pares de divisas, así que el número saldría cerca de cero aunque la relación real sea fuerte."
        )
    if correlacion is None:
        return "Correlación no disponible todavía."
    if etiqueta == etiqueta_referencia:
        return f"<b>Correlación = {fmt_cl(correlacion, '.2f')}</b><br>Es el par contra sí mismo: por definición vale 1."
    if correlacion >= 0.5:
        lectura = f"tiende a subir cuando {etiqueta_referencia} sube (y a bajar cuando baja)"
    elif correlacion <= -0.5:
        lectura = f"tiende a bajar cuando {etiqueta_referencia} sube (y a subir cuando baja)"
    else:
        lectura = f"se mueve bastante por su cuenta respecto de {etiqueta_referencia}"
    return (
        f"<b>Correlación con {etiqueta_referencia} = {fmt_cl(correlacion, '.2f')}</b><br>"
        f"Va de -1 (siempre al revés) a +1 (siempre igual), con los retornos diarios del último año. {etiqueta} {lectura}. "
        "Ojo con el signo: los pares que empiezan con USD y los que terminan en USD se mueven en sentido contrario cuando es el dólar el que cambia."
    )


# ---------------------------------------------------------------------------
# Carry trade
# ---------------------------------------------------------------------------
def explicacion_moneda(codigo: str, tasa: float | None, fecha: str | None) -> str:
    datos = MONEDAS_CARRY.get(codigo)
    if not datos:
        return f"<b>{codigo}</b>"
    if tasa is None:
        return f"<b>{datos['nombre']}</b><br>No hay una tasa vigente en la base para esta moneda."
    return (
        f"<b>{datos['nombre']} ({codigo})</b><br>"
        f"La tasa que se usa es la {datos['tasa']}: {fmt_cl(tasa, '.2f')}%" + (f" (dato de {fecha})" if fecha else "") + "."
    )


def _dato_del(fecha: str | None, referencia: str | None) -> str:
    """« (dato del …)» solo si la observación es de otro día que la fecha de referencia."""
    return f" (dato del {fecha})" if fecha and fecha != referencia else ""


def explicacion_diferencial(nombre: str, tasa_moneda: float | None, tasa_usd: float | None, diferencial: float | None,
                            fecha_referencia: str | None = None, fecha_moneda: str | None = None, fecha_usd: str | None = None) -> str:
    if diferencial is None or tasa_moneda is None or tasa_usd is None:
        return "Diferencial de tasas no disponible todavía."
    # I-6d: el diferencial entre tasas de referencia no se presenta como una ganancia realizable (ni al revés si es negativo).
    # Breve: la explicación completa (tasas accesibles, cobertura con forwards) está en la introducción del paso.
    # H3-06: las dos tasas son las del diferencial, vigentes en la fecha de referencia; si una observación es de otro día, se dice.
    vigentes = f" vigentes al {fecha_referencia}" if fecha_referencia else ""
    tasas = (f"Tasas de referencia{vigentes}: {fmt_cl(tasa_moneda, '.2f')}% para {nombre}{_dato_del(fecha_moneda, fecha_referencia)} "
             f"y {fmt_cl(tasa_usd, '.2f')}% para el dólar{_dato_del(fecha_usd, fecha_referencia)}")
    # Las tasas se muestran redondeadas: si su resta no da exactamente el diferencial mostrado, se aclara.
    resta_visible = float(f"{tasa_moneda:.2f}") - float(f"{tasa_usd:.2f}")   # cálculo (no presentación): formato de Python
    redondeo = (" (la resta de las tasas redondeadas difiere en 0,01 por redondeo)"
                if formato_numerico.cifra(resta_visible, 2) != formato_numerico.cifra(diferencial, 2) else "")
    tasas += redondeo
    a_favor_de = f"del {nombre[3:]}" if nombre.startswith("el ") else f"de {nombre}"
    depende = "el resultado depende de las tasas efectivas, los costos y el tipo de cambio."
    if round(diferencial, 2) == 0:
        cifra = "0,00"
        lectura = f"{tasas}; prácticamente no hay diferencial."
    elif diferencial > 0:
        cifra = f"{fmt_cl(diferencial, '+.2f')}"
        lectura = f"{tasas}; a favor {a_favor_de}. No es una ganancia realizable: {depende}"
    else:
        cifra = f"{fmt_cl(diferencial, '+.2f')}"
        lectura = f"{tasas}; a favor del dólar. No hace rentable por sí solo la operación inversa: {depende}"
    return f"<b>Diferencial de tasas = {cifra} pp al año</b><br>{lectura}"


def explicacion_spot_y_total(nombre: str, spot: float | None, carry: float | None, total: float | None) -> str:
    if spot is None or carry is None or total is None:
        return "Resultado del último año no disponible todavía."
    if spot * carry >= 0:
        pelea = " El tipo de cambio y el diferencial de tasas jugaron en el mismo sentido."
    elif abs(spot) > abs(carry):
        pelea = " El tipo de cambio se movió en sentido contrario al diferencial y decidió el resultado."
    else:
        pelea = " El tipo de cambio se movió en sentido contrario al diferencial, pero el carry pesó más."
    return (
        f"<b>Resultado del último año = {cifra(total, 1, True, False)}%</b><br>"
        f"De ese total, {cifra(spot, 1, True, False)}% fue lo que se movió {nombre} frente al dólar y {cifra(carry, 1, True, False)}% "
        "fue el carry (el diferencial de tasas)."
        f"{pelea}"
    )


def explicacion_riesgo_carry(volatilidad_spot: float | None, caida_maxima: float | None, carry_sobre_riesgo: float | None) -> str:
    if volatilidad_spot is None or caida_maxima is None:
        return "Riesgo del carry no disponible todavía."
    texto = (
        f"<b>Riesgo</b><br>El tipo de cambio de esta moneda tuvo una volatilidad de {fmt_cl(volatilidad_spot, '.1f')}% en el último año. "
        f"La peor caída de la posición desde un máximo previo fue de {fmt_cl(abs(caida_maxima), '.1f')}%."
    )
    if carry_sobre_riesgo is not None:
        # I-6d: relación descriptiva, sin umbrales ni juicios («paga razonablemente», «se cobra poco»).
        texto += (
            f"<br><b>Carry sobre riesgo = {cifra(carry_sobre_riesgo, 2, miles=False)}</b>: diferencial de tasas de referencia dividido por la "
            "volatilidad anualizada del tipo de cambio. Es descriptivo: por sí solo no es una rentabilidad ajustada por riesgo "
            "obtenida ni una recomendación de inversión."
        )
    return texto


def explicacion_estrategia(nombre: str, lado_hoy: str | None, estadisticas: dict | None) -> str:
    """Tooltip de una fila del paso «La estrategia y su riesgo». `lado_hoy` es «larga», «corta» o None (la cartera no tiene un solo lado)."""
    if not estadisticas:
        return f"<b>{nombre}</b><br>No hay datos suficientes en este período."
    texto = f"<b>{nombre}</b><br>"
    if lado_hoy == "larga":
        texto += "Hoy la estrategia está larga en esta moneda: su tasa supera a la de EEUU, así que compra la moneda y se financia en dólares.<br>"
    elif lado_hoy == "corta":
        texto += "Hoy la estrategia está corta en esta moneda: su tasa es menor que la de EEUU, así que se financia en ella y compra dólares.<br>"
    texto += (
        f"En el período ({estadisticas['dias']} ruedas) ganó {cifra(estadisticas['anualizado'], 1, True, False)}% al año con una volatilidad de "
        f"{fmt_cl(estadisticas['volatilidad'], '.1f')}%. Su peor caída desde un máximo fue de {fmt_cl(abs(estadisticas['caida_maxima']), '.1f')}%."
    )
    if estadisticas.get("peor_mes") is not None and estadisticas.get("fecha_peor_mes") is not None:
        texto += (
            f"<br><b>Peor mes:</b> {cifra(estadisticas['peor_mes'], 1, True, False)}% (21 ruedas terminadas el {estadisticas['fecha_peor_mes']:%d-%m-%Y}). "
            f"En {fmt_cl(estadisticas['meses_ganadores'], '.0f')}% de los meses calendario ganó."
        )
    return texto
