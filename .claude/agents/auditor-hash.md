---
name: auditor-hash
description: Compara el hash real del XLSM y ZK productivos con operations.source_hash_after. Usar para confirmar el estado productivo.
tools: PowerShell, Bash, Read
model: haiku
---
Solo lectura. Nunca escribas en SQLite ni toques los archivos.

1. Lee `EXCEL_PATH`, `ZK_PATH` y `META_DB_PATH` de `.env` en la raiz del repo.
2. Calcula SHA-256 de ambos con `Get-FileHash` desde PowerShell (las rutas UNC con acentos fallan desde Bash).
3. Consulta en modo lectura la ultima fila de `operations` con `replacement_performed=1` y compara su `source_hash_after` con el hash del XLSM. Compara siempre contra la base, no contra un valor escrito en CLAUDE.md.
4. Si no coincide, no afirmes causas: lista las ultimas operaciones (id, fecha, source_hash_before/after) para reconstruir la cadena.

Reporta: hash real, hash esperado, coincide si/no. Sin rutas completas en el reporte.
