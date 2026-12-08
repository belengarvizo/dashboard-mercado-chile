"""«Comprender esta valorización»: bloque desplegable dentro de las calculadoras de Derivados.

No es otra calculadora. Todo número sale de la respuesta del Financial Pricing Engine para la MISMA solicitud: componentes, flujos,
sensibilidades y escenarios. Aquí solo se muestra la fórmula documentada con esos números puestos en su lugar. Como control, cada
sustitución se compara con el resultado del motor: si no coincide, el paso no se muestra (tests/test_fri_entrega2.py las revisa todas).

La metodología se enlaza por instrumento (metodologia(instrumento) del Knowledge Brain), sin búsqueda libre.
La regulación ilustra el método del RAN 21-6 (Chile) para un banco y UN contrato, sin compensación ni garantías; no es un cálculo regulatorio."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd
import streamlit as st

from fri import conocimiento, grafo, unidades
from fri.componentes import num as n

SIGNO = {"LARGA": 1, "CORTA": -1, "PAGADOR_FIJA": 1, "RECEPTOR_FIJA": -1}


@dataclass
class Paso:
    titulo: str
    formula: str                 # LaTeX simbólico
    numeros: str                 # LaTeX con los números del motor
    resultado: float             # lo que informa el motor
    control: float               # la misma sustitución, para comprobar que el texto explica ESTE resultado
    nota: str = ""

    @property
    def coherente(self) -> bool:
        return abs(self.control - self.resultado) <= 1e-6 * max(1.0, abs(self.resultado))


def _t(x: float, dec: int = 6) -> str:
    """Número para LaTeX (coma de miles protegida)."""
    return f"{x:,.{dec}f}".replace(",", "{,}")


def _lado(pos: str) -> str:
    return "+1" if SIGNO[pos] > 0 else "-1"


def pasos(nombre: str, sol: dict, r: dict) -> list[Paso]:
    """Desarrollo con los números del motor. Lista vacía si el instrumento no expone los componentes que harían falta."""
    c, res = {"posicion": "LARGA", **sol["contrato"]}, r["resultado"]      # el contrato asume LARGA si no se indica (forwards, opciones y futuros)
    if nombre in ("swap_ois", "swap_uf") and "posicion" not in sol["contrato"]:
        return []
    k, v, pc = res["componentes"], res["valor"], res["precio_contratacion"]
    if nombre == "fra":
        nn, tau, kk, df, s = c["nocional"], k["tau"], c["tasa_pactada"], k["df_descuento_inicio"], SIGNO[c["posicion"]]
        return [Paso("Valor del FRA: diferencia de tasas, liquidada al inicio del período", r"V = \pm N\,\tau\,\frac{F-K}{1+\tau F}\,DF(T_1)",
                     rf"V = {_lado(c['posicion'])}\cdot {_t(nn, 0)}\cdot {_t(tau, 4)}\cdot\frac{{{_t(pc)} - {_t(kk)}}}{{1+{_t(tau, 4)}\cdot {_t(pc)}}}\cdot {_t(df)}",
                     v, s * nn * tau * (pc - kk) / (1 + tau * pc) * df,
                     f"F es la tasa forward justa que el motor lee en la curva de proyección; τ, la fracción de año del período. Quien paga fija gana si F supera la tasa pactada ({n(kk * 100, 4)} %).")]
    if nombre == "swap_ois":
        a, flo, fija, s = k.get("anualidad"), k.get("vp_pata_flotante"), k.get("vp_pata_fija"), SIGNO[c["posicion"]]
        if None in (a, flo, fija):
            return []
        return [Paso("Tasa justa: la que iguala ambas patas", r"K^* = \frac{VP_{flotante}}{A},\quad A=\sum N\,\tau_i\,DF(t_i)", rf"K^* = \frac{{{_t(flo, 2)}}}{{{_t(a, 2)}}}", pc, flo / a,
                     "A es la anualidad: lo que vale hoy recibir 100 % de tasa sobre el nocional en cada pago."),
                Paso("Valor: diferencia entre las patas", r"V_{pagador} = VP_{flotante}-VP_{fija}",
                     rf"V = {_lado(c['posicion'])}\cdot({_t(flo, 2)} - {_t(fija, 2)})", v, s * (flo - fija), "El receptor de tasa fija tiene el signo contrario.")]
    if nombre == "swap_uf":
        fija, flo, uf, s = k["vp_pata_fija_uf"], k["vp_pata_flotante_uf"], k["uf_valoracion"], SIGNO[c["posicion"]]
        return [Paso("Valor en UF: diferencia entre las patas reales", r"V_{UF} = \pm(VP_{flotante}-VP_{fija})", rf"V_{{UF}} = {_lado(c['posicion'])}\cdot({_t(flo, 4)} - {_t(fija, 4)})",
                     k["valor_uf"], s * (flo - fija), "Los montos en UF se descuentan con la curva real."),
                Paso("Conversión a pesos con la UF de la fecha", r"V_{CLP} = UF(fv)\cdot V_{UF}", rf"V_{{CLP}} = {_t(uf, 2)}\cdot {_t(k['valor_uf'], 4)}", v, uf * k["valor_uf"],
                     "La UF de hoy es un dato; la UF futura de cada flujo sale de las dos curvas (UF·DF real / DF nominal), no de un pronóstico del IPC.")]
    if nombre == "ccs":
        reporte = res["moneda"]
        a, b = k.get(f"vp_recibe_en_{reporte}"), k.get(f"vp_paga_en_{reporte}")
        return [] if None in (a, b) else [Paso(f"Valor: lo que recibes menos lo que pagas, en {reporte}", r"V = VP_{recibe}-VP_{paga}", rf"V = {_t(a, 2)} - {_t(b, 2)}", v, a - b,
                                               "Cada pata se descuenta con la curva de su moneda bajo el colateral del contrato y se convierte con el tipo de cambio de hoy.")]
    if nombre == "forward_divisa":
        db, dc, kk, nn, s = k["df_base_vencimiento"], k["df_cotizada_vencimiento"], c["tipo_cambio_pactado"], c["nocional_base"], SIGNO[c["posicion"]]
        return [Paso("Forward justo: paridad cubierta de tasas", r"F = S\,\frac{DF_{base}(T)}{DF_{cotizada}(T)}", rf"F = {_t(k['spot'], 2)}\cdot\frac{{{_t(db)}}}{{{_t(dc)}}}", pc, k["spot"] * db / dc,
                     f"Los puntos forward (F − S) son {n(k['puntos_forward'], 4, True)}: reflejan el diferencial de tasas, no un pronóstico."),
                Paso("Valor del contrato", r"V = \pm N\,(F-K)\,DF_{cotizada}(T)", rf"V = {_lado(c['posicion'])}\cdot {_t(nn, 0)}\cdot({_t(pc, 4)}-{_t(kk, 4)})\cdot {_t(dc)}", v, s * nn * (pc - kk) * dc)]
    if nombre == "forward_accion":
        df, kk, nn, s, d = k["df_vencimiento"], c["precio_pactado"], c["cantidad"], SIGNO[c["posicion"]], k["vp_dividendos_por_accion"]
        return [Paso("Forward justo: comprar hoy financiado", r"F = \frac{S-VP(D)}{DF(T)}", rf"F = \frac{{{_t(k['spot'], 4)}-{_t(d, 4)}}}{{{_t(df)}}}", pc, (k["spot"] - d) / df,
                     "Sin dividendos ingresados, VP(D) = 0: si el activo paga dividendos, el forward real sería menor."),
                Paso("Valor del contrato", r"V = \pm N\,(F-K)\,DF(T)", rf"V = {_lado(c['posicion'])}\cdot {_t(nn, 2)}\cdot({_t(pc, 4)}-{_t(kk, 4)})\cdot {_t(df)}", v, s * nn * (pc - kk) * df)]
    if nombre in ("opcion_accion", "opcion_divisa"):
        nn, s = c.get("cantidad", c.get("nocional_base")), SIGNO[c["posicion"]]
        return [Paso("De la prima al valor de la posición", r"V = \pm N\times prima", rf"V = {_lado(c['posicion'])}\cdot {_t(nn, 2)}\cdot {_t(pc)}", v, s * nn * pc,
                     "La prima es el precio del modelo por unidad. Vender una opción da un valor negativo: es una obligación.")]
    if nombre == "futuro":
        s, q = SIGNO[c["posicion"]], c["contratos"]
        return [Paso("Margen de variación pendiente", r"V = \pm n\,m\,(F-P_{última})",
                     rf"V = {_lado(c['posicion'])}\cdot {q}\cdot {_t(k['multiplicador'], 2)}\cdot({_t(k['precio_teorico'], 6)}-{_t(k['precio_ultima_liquidacion'], 6)})", v,
                     s * q * k["multiplicador"] * (k["precio_teorico"] - k["precio_ultima_liquidacion"]),
                     "Es lo único que el contrato «vale» entre liquidaciones: las ganancias anteriores ya se cobraron o pagaron por margen.")]
    return []


TEORIA = {
    "fra": r"La tasa forward sale de dos factores de descuento: $F=\frac{1}{\tau}\left(\frac{DF(T_1)}{DF(T_2)}-1\right)$.",
    "swap_ois": r"Pata a un día compuesta: $\prod(1+r_i\tau_i)-1$, que bajo la curva equivale a $\frac{DF(s)}{DF(e)}-1$. Pata a plazo (TAB): se proyecta la tasa forward de cada período.",
    "swap_uf": r"UF futura implícita en las curvas: $UF(T)=UF(fv)\,\frac{DF_{real}(T)}{DF_{nominal}(T)}$ (condición de no arbitraje).",
    "ccs": r"Spread justo: el valor es lineal en el spread $x$, así que $x^*=x_0-\frac{V}{\partial V/\partial x}$.",
    "forward_divisa": r"No arbitraje: endeudarse en una moneda, cambiar hoy e invertir en la otra debe costar lo mismo que el forward.",
    "forward_accion": r"No arbitraje: comprar la acción financiada replica el forward.",
    "opcion_accion": r"Núcleo de Black: $V=DF\,\omega\,[F\,N(\omega d_1)-K\,N(\omega d_2)]$, con $d_1=\frac{\ln(F/K)+\frac12\sigma^2T}{\sigma\sqrt T}$ y $d_2=d_1-\sigma\sqrt T$ ($\omega=1$ call, $-1$ put). "
                     r"Americanas: árbol binomial CRR, que compara en cada nodo seguir o ejercer.",
    "opcion_divisa": r"Garman-Kohlhagen: Black con $F=S\,e^{(r_{CLP}-r_{USD})T}$. Si es americana, árbol binomial CRR que compara en cada nodo seguir o ejercer.",
    "futuro": r"Costo de financiamiento: $F=(S-VP(ingresos)+VP(costos))\,e^{(u-y-q)T}/DF(T)$. En futuros de tasa, precio $=100-tasa$.",
}


# ---------------------------------------------------------------------------
# Interpretación, coberturas y regulación
# ---------------------------------------------------------------------------
def interpretacion(nombre: str, sol: dict, r: dict) -> list[str]:
    c, res = sol["contrato"], r["resultado"]
    v, pc, m = res["valor"], res["precio_contratacion"], res["moneda"]
    textos = ["La posición está **prácticamente en equilibrio**: su valor es cercano a cero." if abs(v) < 1e-6 else
              f"Para quien tiene la posición declarada, hoy vale **{n(v, 2)} {m}**: " + ("**a favor**; si se cerrara a este valor, cobraría." if v > 0 else "**en contra**; para cerrarla a este valor tendría que pagar.")]
    if nombre in ("fra", "swap_ois", "swap_uf"):
        kk = c.get("tasa_pactada", c.get("tasa_fija", c.get("tasa_real_fija")))
        textos.append(f"La tasa pactada ({n(kk * 100, 4)} %) está **{n(abs(kk - pc) * 1e4, 2)} pb {'sobre' if kk > pc else 'bajo'}** la justa ({n(pc * 100, 4)} %). "
                      "A quien paga fija le conviene una pactada menor que la justa; a quien la recibe, lo contrario.")
    elif nombre in ("forward_divisa", "forward_accion"):
        kk = c.get("tipo_cambio_pactado", c.get("precio_pactado"))
        textos.append(f"El precio pactado ({n(kk, 4)}) está {'sobre' if kk > pc else 'bajo'} el forward justo ({n(pc, 4)}): al comprador a plazo le conviene pactar menos que el justo.")
    elif nombre in ("opcion_accion", "opcion_divisa"):
        spot, kk, call = res["componentes"]["spot"], c["strike"], c["tipo"] == "CALL"
        dinero = (spot - kk) if call else (kk - spot)
        estado = "en el dinero" if dinero > .005 * kk else "fuera del dinero" if dinero < -.005 * kk else "en torno al dinero"
        intr = max(dinero, 0.0)
        textos.append(f"La opción está **{estado}** (spot {n(spot, 4)}, strike {n(kk, 4)}). De la prima {n(pc, 4)}, {n(intr, 4)} es valor intrínseco al spot y {n(pc - intr, 4)} es el resto (tiempo, tasas y volatilidad).")
        textos.append(f"Usa una volatilidad de {n(res['componentes']['volatilidad'] * 100, 2)} %. Es el supuesto que más pesa y el único que no se observa directamente.")
    elif nombre == "ccs":
        textos.append(f"El spread justo de la pata cotizada es {n(pc * 1e4, 2)} pb. El valor reúne diferencial de tasas, basis y tipo de cambio.")
    elif nombre == "futuro":
        textos.append("El valor es solo el margen pendiente desde la última liquidación: **no** es el resultado acumulado de la posición.")
    supuestos = [i for i in r["insumos"] if i["origen"] not in ("OBSERVADO", "CONTRACTUAL")]
    if sol.get("hipotetico"):
        textos.append("**Ejemplo sintético**: sirve para entender el método, no describe el mercado.")
    elif supuestos:
        textos.append(f"Depende de {len(supuestos)} {'dato que no es observado' if len(supuestos) == 1 else 'datos que no son observados'} en el mercado ({', '.join(sorted({i['origen'] for i in supuestos}))}): "
                      "si los cambias, cambia el resultado.")
    return textos


# RAN 21-6, numeral 2.3 (hojas 2 y 3): factor sobre el nocional según plazo residual (≤ 1 año, 1–5 años, > 5 años).
FACTORES_TASAS = (0.0, .005, .015)          # «Contratos sobre tasas de interés o inflación»


def equivalente_credito(nombre: str, sol: dict, r: dict) -> dict | None:
    """Ilustración del numeral 2.3 del RAN 21-6 con el valor del motor, solo para swaps de tasas (pesos o UF).

    None en el resto, porque exigiría interpretar la norma: en monedas, la canasta del par; en FRA, su vencimiento residual; en CCS, los
    intercambios de nocional; en futuros y opciones, su compensación o tratamiento."""
    c, v, m = sol["contrato"], r["resultado"]["valor"], r["resultado"]["moneda"]
    if sol.get("hipotetico"):
        return None
    if nombre == "swap_ois":
        nocional = c["nocional"]
    elif nombre == "swap_uf":
        nocional = c["nocional_uf"] * r["resultado"]["componentes"]["uf_valoracion"]
    else:
        return None
    anios = (date.fromisoformat(c["vencimiento"]) - date.fromisoformat(sol["fecha_valor"])).days / 365.0
    tramo = 0 if anios <= 1 else 1 if anios <= 5 else 2
    factor = FACTORES_TASAS[tramo]
    adicional = factor * nocional
    return {"clase": "contratos sobre tasas de interés o inflación", "plazo": ("hasta un año", "más de un año hasta cinco", "más de cinco años")[tramo], "factor": factor, "nocional": nocional,
            "adicional": adicional, "equivalente": max(v, 0.0) + adicional, "moneda": m, "valor": v}


def _tab_riesgos(nombre: str, sol: dict, r: dict, llamar) -> None:
    s, m = llamar("sensibilidades", sol), r["resultado"]["moneda"]
    if not s["ok"]:
        st.caption("El motor no entregó sensibilidades para esta solicitud.")
        return
    filas, _ = unidades.pv01(s["medidas"], m)
    for f in filas:
        if abs(f["Valor"]) > 1e-9:
            st.markdown(f"- **{f['Medida']}** = {n(f['Valor'], 2)} {m}: si sube 1 pb, la posición {'gana' if f['Valor'] > 0 else 'pierde'} ese monto; "
                        "una posición con PV01 de signo contrario lo compensa ante movimientos pequeños.")
    g = s["medidas"].get("griegas")
    if g:
        por = {f["Medida"]: f for f in unidades.griegas(g, m)}
        delta = por["Delta"]["Valor"]
        st.markdown(f"- **Delta** = {n(delta, 4)}: se comporta como tener {n(abs(delta), 2)} unidades {'compradas' if delta > 0 else 'vendidas'} del subyacente. "
                    f"Una cobertura delta {'vendería' if delta > 0 else 'compraría'} esa cantidad, y habría que ajustarla a medida que se mueva el precio (gamma {n(por['Gamma']['Valor'], 4)}).")
        st.markdown(f"- **Vega** = {n(por['Vega']['Valor'], 2)} {m} por punto de volatilidad: solo se cubre con otras opciones.")
        if por.get("Theta", {}).get("Valor") is not None:
            st.markdown(f"- **Theta** = {n(por['Theta']['Valor'], 2)} {m} por día calendario, con todo lo demás constante.")
    spot = next((i for i in sol["mercado"]["insumos"] if i["tipo"] == "spot"), None)
    if spot and not g:
        e = llamar("escenarios", sol, [{"nombre": "spot +1 %", "spot": {spot["clave"]: .01}}])
        if e["ok"]:
            pyg = e["escenarios"][0]["pyg"]
            st.markdown(f"- **Si {spot['clave']} sube 1 %**, la posición {'gana' if pyg > 0 else 'pierde' if pyg < 0 else 'no cambia'} {n(abs(pyg), 2)} {m} (revaluación completa del motor). "
                        "Una operación contado de signo contrario por un monto equivalente reduce esa exposición.")
    st.caption("Las coberturas descritas son instantáneas y de primer orden: ignoran costos, liquidez, correlaciones y el riesgo de base entre el instrumento y su cobertura. Más escenarios en «Sensibilidades y escenarios».")


def _tab_metodo(nombre: str, r: dict) -> None:
    ok, motivo = conocimiento.disponible()
    if not ok:
        st.info(f"Biblioteca no disponible: {motivo}. La ficha del modelo está más abajo, en «Fundamentos matemáticos y convenciones».")
        return
    docs = conocimiento.biblioteca().metodologia(nombre)
    usado = r["version_motor"]["version"]
    for d in docs:
        if d["motor"].get("estado") == "EXPERIMENTAL":
            continue
        if d["motor"]["version"] != usado:
            st.warning(f"Esta documentación describe el motor {d['motor']['version']}, y el resultado es del {usado}.")
    secciones = {f"{d['titulo'].split('Metodología ')[-1].split(':')[0].replace('FRI Financial Pricing Engine. ', '')} · {s['titulo'][:90]}": (d["documento"], s["seccion"])
                 for d in docs for s in d["secciones"] if d["motor"].get("estado") != "EXPERIMENTAL"}
    elegida = st.selectbox("Documentación metodológica de este instrumento", list(secciones), key=f"comp_doc_{nombre}")
    pag = conocimiento.pagina(*secciones[elegida])
    with st.container(border=True, height=360):
        st.markdown(pag["texto"])
    st.caption(f"{pag['cita']}. {conocimiento.ETIQUETAS['documentacion_interna_fri']}.")


def _tab_regulacion(nombre: str, sol: dict, r: dict, macro) -> None:
    nodo = grafo.nodo_del_instrumento(nombre)
    regla = grafo.lineas(nodo, macro, ("regulatoria",)) if nodo else []
    if regla:
        st.markdown("\n".join(regla))
    else:
        st.markdown("FRI no tiene registrada una norma específica para este instrumento. Eso no significa que no exista.")
    e = equivalente_credito(nombre, sol, r)
    if e:
        st.markdown(f"**Ilustración: equivalente de crédito (RAN 21-6, numeral 2.3, hojas 2 y 3).** Para un **banco** en Chile y **este único contrato**: valor razonable positivo "
                    f"({n(max(e['valor'], 0), 2)}) + {n(e['factor'] * 100, 1)} % × nocional ({n(e['nocional'], 0)}) = **{n(e['equivalente'], 2)} {e['moneda']}**. "
                    f"Factor de «{e['clase']}», {e['plazo']}.")
        st.caption("No es un cálculo regulatorio: ignora convenios de compensación, garantías, cláusulas de liquidación periódica y el ponderador de la contraparte. "
                   "Es el método chileno; SA-CCR (estándar de Basilea, citado en su implementación de EE. UU.) es distinto y Chile no lo ha adoptado.")
    st.markdown("**Contabilidad.** Para bancos, el Compendio de la CMF remite a la NIIF 9 y, en coberturas, a la opción entre NIIF 9 y NIC 39. FRI no tiene el texto de las NIIF: "
                "no puede afirmar cómo se contabiliza esta operación.")
    st.markdown("[Abrir el Observatorio regulatorio](?s=investigacion&p=regulacion)")


def _guardar(nombre: str, sol: dict, r: dict) -> None:
    """Expediente descargable con la solicitud, el resultado, los supuestos y las referencias: se reabre en Investigaciones guardadas."""
    import json

    import reloj
    from fri import investigacion as inv
    nodo = grafo.nodo_del_instrumento(nombre)
    supuestos = "; ".join(f"{i['id']}: {i['origen']} ({i.get('fuente') or 'sin fuente'}, {i.get('fecha') or 'sin fecha'})" for i in r["insumos"] if i["origen"] != "OBSERVADO")
    e = inv.nuevo_expediente(f"Valorización: {r['resultado']['descripcion']}", "Expediente técnico", "\n".join(x.replace("**", "") for x in interpretacion(nombre, sol, r)), supuestos,
                             [f"{d}, n.º {p}" for d, p in (nodo.fuentes if nodo else ())], sol,
                             {"valor": r["resultado"]["valor"], "moneda": r["resultado"]["moneda"], "motor": r["version_motor"]["version"], "hash_solicitud": r["traza"]["hash_solicitud"]},
                             None, reloj.ahora_santiago())
    st.download_button("Guardar como expediente en mi equipo", json.dumps(e, ensure_ascii=False, indent=1).encode("utf-8"), f"fri_{nombre}_{sol['fecha_valor']}.json", "application/json", key=f"comp_exp_{nombre}")


def mostrar(nombre: str, sol: dict, r: dict, macro, llamar) -> None:
    """`llamar` es la función cacheada de pricing_ui que habla con el motor."""
    with st.expander("**Comprender esta valorización**", icon=":material/school:"):
        t1, t2, t3, t4, t5, t6 = st.tabs(["Interpretación", "Paso a paso", "Sensibilidades y coberturas", "Conexión macroeconómica", "Metodología", "Regulación"])
        with t1:
            st.markdown("\n\n".join(interpretacion(nombre, sol, r)))
            nodo = grafo.nodo_del_instrumento(nombre)
            if nodo:
                st.markdown(f"**Qué es.** {nodo.definicion}")
            _guardar(nombre, sol, r)
        with t2:
            st.markdown(f"**La idea.** {TEORIA.get(nombre, '')}")
            for i, p in enumerate([p for p in pasos(nombre, sol, r) if p.coherente], 1):
                st.markdown(f"**{i}. {p.titulo}**")
                st.latex(p.formula)
                st.latex(p.numeros + rf" = {_t(p.resultado, 6 if abs(p.resultado) < 10 else 2)}")
                if p.nota:
                    st.caption(p.nota)
            comp = r["resultado"]["componentes"]
            dfs = {a: b for a, b in comp.items() if a.startswith("df_") and b is not None}
            if dfs:
                st.markdown("**Factores de descuento usados:** " + " · ".join(f"{a.replace('df_', '').replace('_', ' ')}: {n(b, 6)}" for a, b in dfs.items())
                            + ". Un factor de 0,95 significa que 100 en esa fecha valen hoy 95.")
            if r.get("flujos"):
                fl = pd.DataFrame(r["flujos"])
                vp = "valor_presente" if "valor_presente" in fl else "valor_presente_clp"
                if vp in fl:
                    resumen = fl.groupby("pata")[vp].agg(["count", "sum"])
                    st.markdown("**Flujos:** " + "; ".join(f"pata {p}: {int(x['count'])} pagos, valor presente {n(x['sum'], 2)}" for p, x in resumen.iterrows())
                                + ". El detalle de cada flujo proyectado y descontado está en la tabla de arriba.")
            st.caption("Los números son los que informó el motor para esta solicitud; FRI no los vuelve a calcular con otro modelo.")
        with t3:
            _tab_riesgos(nombre, sol, r, llamar)
        with t4:
            nodo = grafo.nodo_del_instrumento(nombre)
            if nodo:
                st.markdown("\n".join(grafo.lineas(nodo, macro, ("matematica", "contractual", "medicion", "transmision"))))
                for otro in {o.id: o for _, o, _ in grafo.relaciones_de(nodo.id) if o.clase in ("curva", "indicador", "concepto")}.values():
                    previas = [x for x in grafo.lineas(otro, macro) if nodo.nombre not in x][:4]
                    if previas:
                        st.markdown(f"**¿Qué mueve a {otro.nombre}?**\n" + "\n".join(previas))
            st.caption("Datos observados de la base de FRI, con su fecha. Los mecanismos económicos son posibles, no automáticos.")
        with t5:
            _tab_metodo(nombre, r)
        with t6:
            _tab_regulacion(nombre, sol, r, macro)
