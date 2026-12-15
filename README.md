# Rayo Indumentaria – E-commerce en Django

Tienda online con catálogo, carrito, favoritos, pedidos, pagos con **Mercado Pago** y
**transferencia bancaria** (con descuento opcional), cuenta del cliente (datos, pedidos y
favoritos), **panel de la tienda propio** para el dueño (pedidos, productos con talles y colores
por botones, clientes, reportes en PDF, portada) y registro de actividad.

- **Python 3.13** · **Django 5.2 LTS** (con soporte de seguridad hasta abril de 2028)
- Base de datos: **PostgreSQL** en producción y **SQLite** en desarrollo, configurada con una
  sola variable, `DATABASE_URL`
- Archivos estáticos servidos con **WhiteNoise** e imágenes subidas en **Cloudinary** (opcional)

```
web/
├── rayo_shop/        # configuración (settings, urls, wsgi)
├── core/             # home, carrusel, páginas informativas, comandos de gestión
├── aplications/
│   ├── accounts/     # registro, login, perfil, mis pedidos
│   ├── catalog/      # productos, variantes (talle/color), imágenes, favoritos
│   ├── cart/         # carrito en sesión
│   ├── orders/       # pedidos + services.py (stock, confirmación de pago)
│   ├── payments/     # Mercado Pago + transferencia
│   ├── panel/        # panel de la tienda para el dueño (/panel/)
│   ├── reports/      # reportes de ventas y PDF
│   └── auditoria/    # registro de cambios
├── templates/
├── demo/imagenes/    # fotos usadas por `cargar_demo`
├── build.sh          # script de build para el host
└── requirements.txt
```

---

## 1. Correrlo en tu PC

Necesitás Python 3.13 o superior.

```bash
cd web
python -m venv .venv
```

Activá el entorno virtual. En Windows:

```bash
.venv\Scripts\activate
```

En Linux o Mac:

```bash
source .venv/bin/activate
```

Instalá las dependencias y creá tu `.env` a partir del ejemplo (en Windows, `copy` en vez de `cp`):

```bash
pip install -r requirements.txt
cp .env.example .env
```

Después preparás la base (SQLite, no hay que instalar nada) y levantás el servidor:

```bash
python manage.py migrate
python manage.py cargar_demo
python manage.py createsuperuser
python manage.py runserver
```

`createsuperuser` te pide usuario, **email** y contraseña. Con eso tenés:

- La tienda en http://127.0.0.1:8000
- El **panel de la tienda**: entrás por el mismo *Iniciar sesión* de la tienda con tu email y
  contraseña. Si el usuario es administrador, va directo a http://127.0.0.1:8000/panel/, y en
  la tienda le aparece un botón **Panel** arriba a la derecha (los clientes no lo ven).
- El admin técnico de Django (para casos raros) en http://127.0.0.1:8000/gestion-interna/
  (se cambia con la variable `ADMIN_URL`).

> Si el `.env` no tiene `SECRET_KEY`, dejá `DEBUG=True` (así viene en el ejemplo): en modo
> desarrollo se usa una clave de prueba.

Para correr los tests automáticos (no necesitan internet ni credenciales):

```bash
python manage.py test
```

---

## 2. Publicarlo gratis (Render + Neon + Cloudinary)

| Servicio | Para qué | Plan gratuito |
|---|---|---|
| [Render](https://render.com) | Corre la aplicación Django | Web service *Free*. Se "duerme" tras 15 min sin visitas y la primera visita tarda ~1 min en despertarlo. |
| [Neon](https://neon.com) | Base de datos PostgreSQL | *Free*, **no vence**. La base de Render gratis se borra a los 30 días, por eso usamos Neon. |
| [Cloudinary](https://cloudinary.com) | Guarda las imágenes que se suben desde el admin | *Free*. Render borra los archivos subidos en cada reinicio. |

Ninguno pide tarjeta de crédito para el plan gratuito.

### 2.1 Base de datos en Neon
1. Creá una cuenta en Neon y un proyecto, en la región más cercana (por ejemplo, *AWS São Paulo*).
2. En **Connect**, copiá el *connection string*. Tiene esta forma:
   `postgresql://usuario:clave@ep-xxxx.sa-east-1.aws.neon.tech/neondb?sslmode=require`
   Usá la versión **sin pooling** (desactivá "Connection pooling"): Django ya reutiliza las conexiones.
3. Guardalo. Va a ser tu `DATABASE_URL`.

### 2.2 Imágenes en Cloudinary
1. Creá una cuenta en Cloudinary.
2. En el *Dashboard*, copiá la **API environment variable**:
   `cloudinary://API_KEY:API_SECRET@CLOUD_NAME`
3. Guardala. Va a ser tu `CLOUDINARY_URL`.

### 2.3 Aplicación en Render
1. Creá una cuenta en Render iniciando sesión con GitHub.
2. Elegí **New → Blueprint** y seleccioná este repositorio. Render lee el archivo `render.yaml`
   y arma el servicio solo.
3. Te va a pedir completar estas variables:

| Variable | Valor |
|---|---|
| `DATABASE_URL` | el connection string de Neon |
| `CLOUDINARY_URL` | la variable de Cloudinary |
| `DJANGO_SUPERUSER_EMAIL` / `DJANGO_SUPERUSER_PASSWORD` | el usuario `admin` del panel, que se crea solo en el primer deploy |
| `MP_ACCESS_TOKEN` | ver la sección 3 (se puede dejar vacía al principio) |
| `MP_WEBHOOK_SECRET` | ver la sección 3 |
| `TRANSFER_CBU`, `TRANSFER_ALIAS`, `TRANSFER_TITULAR`, `TRANSFER_CONTACTO` | los datos que ve el cliente al pagar por transferencia |

4. Hacé clic en **Apply**. El build (`web/build.sh`) instala las dependencias, aplica las
   migraciones, crea el superusuario y carga el catálogo de demo, esto último solo si la base
   no tiene productos.
5. Tu sitio queda en `https://rayo-indumentaria.onrender.com` (o el nombre que haya quedado).
   `SITE_URL`, `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS` se completan solos con ese dominio.

Desde ese momento, cada `git push` a la rama configurada vuelve a publicar el sitio.

> **Dominio propio (opcional):** en Render, en *Settings → Custom Domains*, agregás el dominio
> y después cargás estas variables: `ALLOWED_HOSTS=midominio.com,www.midominio.com`,
> `CSRF_TRUSTED_ORIGINS=https://midominio.com,https://www.midominio.com` y
> `SITE_URL=https://midominio.com`.

---

## 3. Mercado Pago

Que el pago sea **de prueba o real** depende únicamente del `MP_ACCESS_TOKEN`. El código es el mismo.

### 3.1 Modo prueba (recomendado para la entrega)
1. En [Mercado Pago Developers](https://www.mercadopago.com.ar/developers/panel), entrá a
   **Tus integraciones → Crear aplicación** (tipo: *Pagos online*, producto: *Checkout Pro*).
2. Dentro de la aplicación, en **Cuentas de prueba**, creá **dos** usuarios de prueba:
   uno **Vendedor** y uno **Comprador**. Anotá el usuario y la contraseña de cada uno.
3. Abrí una ventana de incógnito, iniciá sesión en Mercado Pago **con el vendedor de prueba**,
   entrá a Developers, creá una aplicación y copiá sus **credenciales de producción**
   (`APP_USR-...`). Ese es el `MP_ACCESS_TOKEN` de prueba.
4. Para pagar en la tienda, iniciá sesión en el checkout con el **comprador de prueba** y usá
   las [tarjetas de prueba](https://www.mercadopago.com.ar/developers/es/docs/checkout-pro/integration-test/test-cards).
   Si como nombre del titular ponés `APRO`, el pago se aprueba; con `OTHE`, se rechaza.

> **Errores comunes:** pagar con tu cuenta personal o con la misma cuenta que vende, o mezclar
> credenciales de prueba con usuarios reales. Si el vendedor y el comprador no son *ambos* de
> prueba, Mercado Pago rechaza el pago o muestra un error genérico.

### 3.2 Notificaciones (webhook)
La tienda ya le indica a Mercado Pago, en cada pago, a qué URL avisar
(`https://TU-SITIO/pago/webhook/`). Para además **validar la firma** de los avisos:
1. En tu aplicación, entrá a **Webhooks → Configurar notificaciones**.
2. En la URL de producción poné `https://TU-SITIO/pago/webhook/` y marcá el evento **Pagos**.
3. Guardá y copiá la **clave secreta** en la variable `MP_WEBHOOK_SECRET` de Render.

Con el botón *Simular notificación* podés probarlo.

### 3.3 Cobrar de verdad (producción)
1. Usá la cuenta **real** del vendedor, con la identidad verificada en Mercado Pago.
2. En su aplicación, completá los datos que pide **Activar credenciales de producción**
   (rubro y sitio web, que tiene que ser la URL HTTPS pública).
3. Reemplazá `MP_ACCESS_TOKEN` por el Access Token de producción de esa cuenta y, en
   Webhooks, configurá la URL y el `MP_WEBHOOK_SECRET` de producción.

### Cómo funciona el flujo
0. Antes de pagar, el cliente pasa por **Datos de envío** (`/pago/envio/`). Ahí tiene que
   completar nombre, apellido, DNI, teléfono, dirección, ciudad, provincia y código postal.
   Sin esos datos no se puede crear el pedido. Quedan guardados en su perfil y en el pedido.
1. El cliente toca *Ir a pagar con Mercado Pago*: se crea un pedido **Pendiente de pago** con los
   precios de la base de datos y se lo redirige al checkout.
2. Mercado Pago avisa al webhook y el cliente vuelve a `/pago/retorno/`. En ambos casos el
   sistema **consulta el pago real a la API de Mercado Pago**, verifica el monto y la moneda,
   y marca el pedido como **Pagado** y descuenta el stock.
3. Si Mercado Pago manda el mismo aviso varias veces, el pago se registra una sola vez,
   porque el ID del pago es único.

### Transferencia bancaria
El pedido queda **Pendiente de pago** y el cliente ve los datos bancarios. Cuando llega el
comprobante, en el **panel → Pedidos** (o desde el aviso *Para hacer hoy* del inicio del
panel) abrís el pedido y tocás **Confirmar pago recibido**. El stock se descuenta en ese
momento. Después podés marcarlo como **Enviado** (con número de seguimiento) y **Entregado**, y
el cliente ve el avance en *Mis pedidos*. Si cancelás un pedido que ya estaba pagado, el
stock vuelve.

Con `DESCUENTO_TRANSFERENCIA=10` el cliente paga 10% menos eligiendo transferencia; el
descuento se muestra en el carrito, en la ficha del producto y queda guardado en el pedido.

### Aviso de cada venta (mail y WhatsApp)
Cada vez que se paga un pedido con Mercado Pago, o que alguien elige transferencia, te llega
un aviso con los productos, el total y los datos de envío. Los dos canales son gratis y
opcionales; se usa el que esté configurado:

- **Mail (Resend)**: creá una cuenta en resend.com **con el mail donde querés recibir los
  avisos**, generá una API key y cargá en Render `RESEND_API_KEY` y `AVISO_VENTAS_EMAIL`.
  Sin dominio propio, Resend sólo deja mandar al mail de la cuenta, que es justo lo que hace falta.
  Se usa la API de Resend porque el plan gratis de Render bloquea el envío de mails por SMTP.
- **WhatsApp (CallMeBot)**: seguí los pasos de callmebot.com (agendar su número y mandarle
  el mensaje de autorización) y cargá `AVISO_WHATSAPP_TELEFONO` (ej. `+5491123456789`) y
  `AVISO_WHATSAPP_APIKEY`. Es un servicio gratuito no oficial: usalo junto con el mail.

Si un aviso falla, la compra sigue igual; el error queda en los logs de Render.

---

## 4. Variables de entorno

Todas están documentadas en [`web/.env.example`](web/.env.example). Las principales:

| Variable | Obligatoria en producción | Descripción |
|---|---|---|
| `DEBUG` | sí (`False`) | Nunca `True` en el servidor |
| `SECRET_KEY` | sí | Render la genera sola |
| `DATABASE_URL` | sí | `postgres://...` |
| `CLOUDINARY_URL` | recomendada | Si falta, las imágenes se guardan en el disco del servidor |
| `MP_ACCESS_TOKEN` | para Mercado Pago | Sin ella, el botón muestra que el pago no está disponible |
| `MP_WEBHOOK_SECRET` | recomendada | Valida la firma de los avisos de Mercado Pago |
| `RESEND_API_KEY`, `AVISO_VENTAS_EMAIL` | no | Aviso de cada venta por mail (ver sección 3) |
| `AVISO_WHATSAPP_TELEFONO`, `AVISO_WHATSAPP_APIKEY` | no | Aviso de cada venta por WhatsApp (ver sección 3) |
| `SITE_URL` | no en Render | URL pública, sin `/` final |
| `DESCUENTO_TRANSFERENCIA` | no | % de descuento pagando por transferencia (0 = sin descuento) |
| `TIENDA_WHATSAPP`, `TIENDA_INSTAGRAM`, `TIENDA_EMAIL`, `TIENDA_DIRECCION`, `TIENDA_HORARIOS`, `TIENDA_DESDE` | no | Contacto que se muestra en el footer y en *Nosotros* |
| `TIENDA_AVISOS` | no | Frases de la barra roja de arriba, separadas por `\|` |
| `EMAIL_URL` | para recuperar contraseña | Servidor de mail; sin ella los mails salen por consola |
| `ADMIN_URL` | no | Dirección del admin técnico de Django (por defecto `gestion-interna/`) |

## 5. Comandos útiles

| Comando | Qué hace |
|---|---|
| `python manage.py cargar_demo` | Carga el catálogo de ejemplo (`--forzar` para cargarlo aunque ya haya productos) |
| `python manage.py createsuperuser` | Crea un administrador a mano (después entra al panel con su email) |
| `python manage.py crear_admin` | Crea el superusuario definido en las variables `DJANGO_SUPERUSER_*` |
| `python manage.py test` | Corre los tests |
| `python manage.py check --deploy` | Revisa la configuración de seguridad de producción |
