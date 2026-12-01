#!/usr/bin/env bash
# Falla si el PR toca una migración con operaciones que rompen el código anterior (o reescriben
# datos) y no lleva la etiqueta «contract». La etiqueta la pone el humano: es su aprobación de
# la fase «contract» de expand/contract. Lo llama la CI; en local: BASE=main bash este-archivo.
set -euo pipefail
base=${BASE:-main}
patron='RemoveField|DeleteModel|RenameField|RenameModel|RunSQL|AlterField'

hallazgos=""
while IFS= read -r archivo; do
  [ -f "$archivo" ] || continue                       # migración borrada en el PR
  lineas=$(grep -nE "migrations\.($patron)\b" "$archivo" || true)
  [ -z "$lineas" ] || hallazgos+="$archivo"$'\n'"$(sed 's/^/    /' <<<"$lineas")"$'\n'
done < <(git diff --name-only "origin/$base...HEAD" -- '*/migrations/*.py')

[ -n "$hallazgos" ] || { echo "✓ Sin migraciones destructivas"; exit 0; }
echo "Migraciones con operaciones destructivas o de riesgo:"
printf '%s' "$hallazgos"
case ",${ETIQUETAS:-}," in
  *,contract,*) echo "✓ El PR lleva la etiqueta «contract»: aprobado por el humano"; exit 0 ;;
esac
cat >&2 <<'MSG'
✗ Falta la etiqueta «contract» en el PR.
  Regla: expand/contract en dos despliegues (primero se deja de usar, días después se borra).
  AlterField y RunSQL pueden ser inofensivos: si lo son, explícalo en el PR y pide la etiqueta.
MSG
exit 1
