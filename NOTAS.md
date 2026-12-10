# Notas del proyecto (resumen de todo lo charlado)

Proyecto final de la facultad: e-commerce real para **Rayo Indumentaria**, hecho gratis para el
cliente. La tienda tiene que quedar **funcionando en un host real** para aprobar la materia.
No se cobra dinero real: Mercado Pago puede quedar en modo prueba.

## Decisiones tomadas

| Tema | Antes | Ahora |
|---|---|---|
| Rama base | `main` (desarrollo) y otras | Todo unificado en `claude/produccion-2026` |
| Versiones | Django/Python de nov. 2025 | **Django 5.2 LTS** + **Python 3.13** |
| Base de datos | SQL Server Express (dev) y MariaDB (prod) | **SQLite** en tu PC y **PostgreSQL** en el host, con una sola variable `DATABASE_URL` |
| Mercado Pago | Sólo andaba en sandbox | Checkout Pro reescrito: consulta el pago real a la API, verifica monto y moneda, webhook con firma, idempotente. Prueba/real depende sólo del Access Token |
| Medios de pago | — | Se mantienen **los dos**: Mercado Pago y transferencia (con descuento opcional) |
| Host | No había | **Render** (app) + **Neon** (PostgreSQL) + **Cloudinary** (fotos). Todo gratis, sin tarjeta. Pasos en el README |
| Diseño | Bootstrap + Jazzmin | Rediseño completo aprobado como **diseño final**: tienda oscura con los colores del cliente (negro, blanco, rojo) y panel claro con barra lateral negra. Sólo responsive, sin app ni barra inferior tipo app |
| Admin | `/admin` de Django | **Panel propio en `/panel/`**. El dueño entra por el mismo login de la tienda con su **email**; si es administrador va directo al panel y ve un botón *Panel* en la tienda. El admin técnico de Django queda escondido en `/gestion-interna/` (variable `ADMIN_URL`) |

## Qué tiene el diseño final

- **Tienda:** inicio (portada editable, categorías, destacados, promo), catálogo con filtros
  (categoría, talle, color, precio, orden), ficha de producto (fotos por color, botones de talle
  y color, cantidad, favoritos), carrito con elección de pago, pago por transferencia,
  resultados de Mercado Pago, **Sobre nosotros**, páginas de ayuda. Footer sin la palabra
  "RAYO" gigante.
- **Cuenta del cliente:** login y registro en una misma pantalla, recuperar contraseña,
  *Mis datos* (datos personales, dirección, contraseña y preferencias, todo editable),
  *Mis pedidos* (con seguimiento Pagado → Preparando → Enviado → Entregado) y *Favoritos*.
- **Panel:** inicio con ventas, ganancia y tareas del día; pedidos (confirmar transferencia,
  enviar con número de seguimiento, entregar, cancelar); productos con **talles y colores por
  botones** y la tabla de stock/precios armada sola; categorías; clientes; reportes con PDF;
  registro de actividad; portada del inicio.

## Lo que tenés que hacer vos

1. **Regenerar el Access Token de Mercado Pago.** En el repo viejo había un `web/.env` público
   con un token: ese token hay que darlo por filtrado. Creá uno nuevo (o usá uno de un usuario
   de prueba) y cargalo sólo en tu `.env` local y en Render, nunca en el repo.
2. **Subir los cambios a GitHub.** Desde esta sesión no se pudo hacer `push` (GitHub respondió
   403: falta instalar la app de Claude en el repo o dar permiso de escritura). Opciones:
   dar ese permiso y pedírmelo de nuevo, o subir vos el código del zip.
3. **Publicar en Render + Neon + Cloudinary** siguiendo la sección 2 del README.
4. **Confirmar con el cliente** (o cambiar) estos textos y datos, que se cargan por variables
   de entorno o desde el panel:
   - WhatsApp: en las páginas viejas figuraba 11 3658-3581 → `TIENDA_WHATSAPP=5491136583581`.
   - Email: en las páginas viejas figuraba `rayoindumentaria@gmmail.com`, que parece tener un
     error de tipeo (*gmmail*). Confirmá el correcto antes de cargarlo en `TIENDA_EMAIL`.
   - Instagram, dirección, horarios y año de inicio (`TIENDA_*`): vacíos hasta confirmarlos.
   - Datos bancarios de transferencia (`TRANSFER_*`) y si se ofrece descuento
     (`DESCUENTO_TRANSFERENCIA`, en el ejemplo 10%).
   - Política de cambios: **10 días hábiles** (lo que decían las páginas originales).
   - Costo de envío: ahora dice "a coordinar" (los costos fijos viejos se sacaron).
   - Textos de *Sobre nosotros*: son de ejemplo, en `web/templates/core/nosotros.html`.
5. (Opcional) Configurar `EMAIL_URL` para que funcione *Olvidé mi contraseña* en el host.

## Usuarios de prueba sugeridos (sólo en tu PC)

- Administrador: el que crees con `python manage.py createsuperuser` (entra con su email).
- Cliente: registrate desde la tienda con cualquier email.
- Mercado Pago: usuarios de prueba vendedor y comprador (ver README, sección 3.1).
