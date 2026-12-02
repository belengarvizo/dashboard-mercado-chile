# Copia fijada del Financial Pricing Engine (NO EDITAR)

- Origen: repositorio del motor `C:\Users\56986\FRI-prototipos\v1-valorizacion`, commit `c3b53c0` (versión 1.0.0, contrato 1.0). Ver `fri_motor/MANIFIESTO.json`.
- Generada con `python herramientas/empaquetar_para_fri.py <destino>` del repositorio del motor y copiada sin cambios. Contiene solo código: ni documentos ni datos restringidos.
- Acceso desde FRI: únicamente `fri/motor.py` (`from fri.motor import api`).
- Comprobación: `python -m fri_motor.verificar` desde esta carpeta (o `fri.motor.verificar_paquete()`).
- **Actualizar:** generar una copia nueva desde el motor, reemplazar esta carpeta en una rama, verificar y correr las pruebas de FRI.
- **Volver atrás:** `git checkout <commit_anterior> -- vendor/financial_pricing_engine`.

Procedimiento completo: `docs/INTEGRACION_FRI.md` en el repositorio del motor.
