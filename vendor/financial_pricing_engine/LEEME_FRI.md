# Copia fijada del Financial Pricing Engine (NO EDITAR)

- Origen: repositorio del motor `C:\Users\56986\FRI-prototipos\v1-valorizacion`, commit `0649a77` (versión 1.1.0, contrato 1.1, compatible con 1.0). Paquete `C:\Users\56986\FRI-prototipos\paquetes\fri_motor_1.1.0_0649a77`, copiado sin cambios. Ver `fri_motor/MANIFIESTO.json`.
- Versión anterior conservada para volver atrás: paquete `fri_motor_1.0.0_c3b53c0` (commit `598f8a1` de FRI).
- Generada con `python herramientas/empaquetar_para_fri.py <destino>` del repositorio del motor y copiada sin cambios. Contiene solo código: ni documentos ni datos restringidos.
- Acceso desde FRI: únicamente `fri/motor.py` (`from fri.motor import api`).
- Comprobación: `python -m fri_motor.verificar` desde esta carpeta (o `fri.motor.verificar_paquete()`).
- **Actualizar:** generar una copia nueva desde el motor, reemplazar esta carpeta en una rama, verificar y correr las pruebas de FRI.
- **Volver atrás:** `git checkout <commit_anterior> -- vendor/financial_pricing_engine`.

Procedimiento completo: `docs/INTEGRACION_FRI.md` en el repositorio del motor.
