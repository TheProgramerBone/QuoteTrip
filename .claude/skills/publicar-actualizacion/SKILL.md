---
name: publicar-actualizacion
description: Publica una nueva versión de QuoteTrip de punta a punta (subir versión, build, commit/push, GitHub release, version.json) para que todos los usuarios vean el aviso en la app y solo tengan que pulsar "Actualizar". Úsala cuando el usuario pida publicar/sacar/subir una actualización o release, o cuando confirme que un cambio con versión nueva ya funciona en el build de escritorio.
---

# Publicar actualización de QuoteTrip

Objetivo: que cualquier instalación existente vea **"⬇️ Actualizar ahora"** al abrir la app
(parche) o el aviso de descarga del instalador (completo). Detalles del mecanismo en
`README Actualizaciones.md`; aquí solo el procedimiento.

Todo se ejecuta desde la raíz del repo. Python: `.venv/Scripts/python.exe`. Script auxiliar:
`.claude/skills/publicar-actualizacion/bump_version.py` (abajo, `BUMP`).

**Nunca uses los `.bat` directamente**: terminan en `pause` y cuelgan la shell. Usa los
comandos que hay dentro (indicados abajo).

## 0. Precondiciones

- `gh auth status` OK, rama `master`, y `git status` sin cambios ajenos a esta release
  (si hay cambios sin relación, pregunta antes de incluirlos).
- El usuario ya probó el cambio con el build de escritorio (o lo pide explícitamente sin probar).
- Versión objetivo: la que diga el usuario; si no, sube el patch (`1.6.0` → `1.6.1`) o el
  minor si es una funcionalidad nueva grande.

## 1. Decidir el tipo

`git diff --stat v<última>..HEAD` (y el working tree):

- Cambió `desktop.py`, `QuoteTrip.spec`, `requirements*.txt` o cualquier dependencia →
  **`completo`**. Sin excepciones: un parche nunca puede actualizar el `.exe` ni el runtime.
- Solo `app.py` / `quotetrip/` / `assets/` → **`parche`** (preferido: es el "darle a
  actualizar y ya", sin instalador ni SmartScreen).

## 2. Subir la versión del código

```
.venv/Scripts/python.exe .claude/skills/publicar-actualizacion/bump_version.py version X.Y.Z
```

(Hazlo **antes** del build: el `.zip`/`.exe` empaqueta `quotetrip/config.py` con `APP_VERSION`.)

## 3. Build

- **parche**: `.venv/Scripts/python.exe build_patch.py` → `Output/QuoteTrip-Patch.zip`.
  Toma el sha256 de `Output/QuoteTrip-Patch.sha256.txt` (recién generado, nunca uno viejo).
- **completo**: `.venv/Scripts/python.exe -m PyInstaller --noconfirm --clean QuoteTrip.spec`,
  luego `"/c/Program Files (x86)/Inno Setup 6/ISCC.exe" installer.iss` → `Output/QuoteTrip-Setup.exe`.
  Verifica que `dist/QuoteTrip/_internal/quotetrip/config.py` tenga la versión nueva.

Si el build falla, para y reporta: no publiques nada.

## 4. Commit del código + release (ANTES de tocar version.json)

El orden importa: las apps leen `version.json` de `master`; si se publica antes de que el
release tenga el archivo, los usuarios ven el aviso y la descarga falla (404 o sha distinto).

```
git add -A   # solo lo de esta release
git commit -m "vX.Y.Z: <resumen>"    # + línea Co-Authored-By de la sesión
git push origin master
gh release create vX.Y.Z <artefacto> --title "vX.Y.Z" --notes "<notas>" --latest
```

`<artefacto>` = `Output/QuoteTrip-Patch.zip` o `Output/QuoteTrip-Setup.exe`. Las URLs usan
`releases/latest/download/...`, así que el release debe quedar como *latest*.
Si el tag ya existe (rebuild): `gh release upload vX.Y.Z <artefacto> --clobber`.

Comprueba que el asset se sirve:
`curl -sIL https://github.com/TheProgramerBone/QuoteTrip/releases/latest/download/<nombre> | grep -i "^HTTP"`
→ debe terminar en 200. Para parche, descárgalo y compara su sha256 con el local.

## 5. Activar el aviso: version.json

```
.venv/Scripts/python.exe .claude/skills/publicar-actualizacion/bump_version.py manifest X.Y.Z parche "<notas>" <sha256>
.venv/Scripts/python.exe .claude/skills/publicar-actualizacion/bump_version.py manifest X.Y.Z completo "<notas>"
.venv/Scripts/python.exe .claude/skills/publicar-actualizacion/bump_version.py check   # las tres deben coincidir
git add version.json && git commit -m "version.json: publicar vX.Y.Z" && git push origin master
```

`<notas>`: en español, para el usuario final (qué cambió y qué nota), no detalles internos.
Son las mismas del release.

## 6. Reportar

Versión, tipo, link del release, y qué verá el usuario:
- parche: "Actualizar ahora" → se aplica al cerrar y reabrir la app.
- completo: descarga del `Setup.exe` que instala encima conservando cuenta e historial.

La app cachea la comprobación ~1 h y `raw.githubusercontent.com` unos minutos: el aviso
puede tardar en aparecer en instalaciones que ya estaban abiertas.
