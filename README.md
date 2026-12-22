<div align="center">

# Rayo Indumentaria · E-commerce

Tienda online completa para una marca de ropa argentina, desarrollada en **Django** para un cliente real:
catálogo con variantes, carrito, checkout con **Mercado Pago** y transferencia, cuenta del cliente
y un **panel de administración propio** con stock, pedidos y reportes.

[![CI](https://github.com/SantinoPuglielli/Rayo-indumentaria/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SantinoPuglielli/Rayo-indumentaria/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2_LTS-092E20?logo=django&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-4169E1?logo=postgresql&logoColor=white)
![Mercado Pago](https://img.shields.io/badge/Mercado_Pago-Checkout_Pro-00B1EA)
![Ruff](https://img.shields.io/badge/code_style-ruff-261230)

<sub>Proyecto finalizado: la tienda ya no está publicada. Mercado Pago quedó configurado en modo prueba;
para cobrar de verdad solo hace falta cargar las credenciales reales del vendedor.</sub>

<img src="docs/capturas/01-inicio.jpg" alt="Inicio de la tienda" width="900">

</div>

---

## Sobre el proyecto

Proyecto final universitario: había que encontrar un **cliente real**, relevar sus necesidades y
entregarle un sistema funcionando en producción. El resultado es la tienda online de
**Rayo Indumentaria**, que permite:

- que los clientes compren desde el celular o la compu y paguen con **Mercado Pago** o **transferencia**;
- que quien administra la tienda gestione el negocio sin conocimientos técnicos: cargar productos con talles y colores,
  controlar el stock, confirmar pagos, despachar pedidos y ver cuánto vende y cuánto gana.

## Funcionalidades

**Tienda**
- Catálogo con filtros combinables (categoría, talle, color, rango de precio, búsqueda) y ordenamiento.
- Ficha de producto con **galería por color**, selección de talle y color, y stock en tiempo real por variante.
- Carrito en un **panel lateral** que se actualiza sin recargar la página.
- Checkout con **datos de envío obligatorios** y dos medios de pago: Mercado Pago o transferencia con descuento.
- Diseño propio, **responsive**, con los colores de la marca.

**Cuenta del cliente**
- Registro e inicio de sesión con email, y recuperación de contraseña.
- *Mis datos* (datos personales, dirección, contraseña y preferencias), *Mis pedidos* con el
  seguimiento del envío y *Favoritos*.

**Panel de administración** (`/panel/`)
- Inicio con ventas, ganancia estimada, gráfico diario y las tareas del día.
- Pedidos: confirmar transferencias, marcar como enviado (con número de seguimiento), entregar y cancelar.
  El stock se mantiene coherente en cada cambio de estado.
- Alta y edición de productos: **talles y colores con botones**, la **grilla de stock** se arma sola,
  un precio único por producto y fotos que se **ordenan arrastrándolas** y se asignan a cada color.
- Reportes de ventas por período, con **exportación a PDF**.
- Categorías, clientes, portada del inicio y **registro de actividad** (auditoría).
- **Aviso de cada venta** por mail y por WhatsApp.

## Capturas

| Catálogo con filtros | Ficha de producto |
|---|---|
| ![Catálogo](docs/capturas/02-catalogo.jpg) | ![Producto](docs/capturas/03-producto.jpg) |
| **Carrito lateral** | **Datos de envío y medio de pago** |
| ![Carrito](docs/capturas/04-carrito.jpg) | ![Envío](docs/capturas/05-envio.jpg) |
| **Panel: inicio** | **Panel: pedidos** |
| ![Panel](docs/capturas/06-panel-inicio.jpg) | ![Pedidos](docs/capturas/07-panel-pedidos.jpg) |
| **Panel: alta de producto** | **Panel: reportes** |
| ![Producto en el panel](docs/capturas/08-panel-producto.jpg) | ![Reportes](docs/capturas/09-panel-reportes.jpg) |

<p align="center"><img src="docs/capturas/10-responsive.jpg" alt="Versión para celular" width="900"></p>

## Stack

| Capa | Tecnologías |
|---|---|
| Backend | Python 3.13, Django 5.2 LTS |
| Base de datos | PostgreSQL (Neon) en producción, SQLite en desarrollo, configurada con `DATABASE_URL` |
| Frontend | Templates de Django, CSS propio y JavaScript sin frameworks |
| Pagos | Mercado Pago Checkout Pro (SDK oficial) y webhooks con validación de firma |
| Archivos | WhiteNoise para estáticos y Cloudinary para las imágenes subidas |
| Reportes | ReportLab (PDF con gráficos) |
| Infraestructura | Render (Blueprint en `render.yaml`) y Gunicorn |
| Calidad | Tests de Django, Ruff y GitHub Actions |

## Arquitectura

```mermaid
flowchart LR
    C[Cliente] -->|HTTPS| R[Render<br>Gunicorn + Django]
    A[Administración] -->|/panel/| R
    R --> DB[(PostgreSQL<br>Neon)]
    R --> CL[Cloudinary<br>imágenes]
    R -->|crea la preferencia<br>y consulta pagos| MP[Mercado Pago API]
    MP -->|webhook firmado| R
    R -.->|aviso de venta| N[Resend / WhatsApp]
```

La lógica de negocio está separada de las vistas, en servicios reutilizables
(`apps/orders/services.py`). Mercado Pago, la transferencia y el panel confirman y cancelan pedidos
con las mismas funciones, así el stock y los estados se comportan igual en todos los casos.

### Decisiones técnicas destacadas

- **Pagos que no confían en el navegador.** Ni la URL de retorno ni el webhook alcanzan para marcar un
  pedido como pagado: el sistema **consulta el pago a la API de Mercado Pago** y verifica estado,
  monto y moneda antes de confirmarlo.
- **Idempotencia.** Mercado Pago puede notificar el mismo pago varias veces. El pago se registra una
  sola vez (la referencia externa es única y el pedido se bloquea con `select_for_update`) y el
  stock nunca se descuenta dos veces.
- **Webhooks firmados.** Cada notificación se valida con HMAC-SHA256 (`x-signature`) usando la clave
  secreta de la aplicación.
- **Precios del lado del servidor.** El total del pedido se calcula siempre con los precios de la base
  de datos, nunca con los que vienen de la sesión o del formulario.
- **Stock coherente.** El stock se descuenta recién cuando el pago se confirma y vuelve si el pedido
  se cancela, todo dentro de transacciones.
- **Avisos que no bloquean.** El mail y el WhatsApp de cada venta se envían en segundo plano después
  del `commit` de la transacción: si el servicio externo falla, la compra no se ve afectada.
- **Seguridad en producción.** HTTPS obligatorio, HSTS, cookies seguras, protección CSRF, validación
  de redirecciones (`next`), panel restringido a usuarios staff y admin de Django en una URL configurable.
- **Configuración por variables de entorno** ([12-factor](https://12factor.net/es/config)): el mismo
  código corre en local y en producción sin cambios.

## Estructura

```
web/
├── rayo_shop/        # configuración (settings, urls, wsgi)
├── core/             # inicio, páginas informativas, template tags y comandos de gestión
├── apps/
│   ├── accounts/     # registro, login con email, perfil y mis pedidos
│   ├── catalog/      # productos, variantes (talle y color), imágenes y favoritos
│   ├── cart/         # carrito en sesión y panel lateral
│   ├── orders/       # pedidos, servicios de negocio, datos de envío y avisos de venta
│   ├── payments/     # Mercado Pago (preferencias, retorno, webhook) y transferencia
│   ├── panel/        # panel de administración propio
│   ├── reports/      # reportes de ventas y exportación a PDF
│   └── auditoria/    # registro de actividad
├── templates/
├── demo/imagenes/    # fotos del catálogo de ejemplo (`cargar_demo`)
├── build.sh          # build de producción (Render)
└── requirements.txt
docs/
├── DEPLOY.md         # guía de despliegue, Mercado Pago y variables de entorno
└── capturas/
```

## Correrlo localmente

Requiere **Python 3.13**. Sin configurar nada usa SQLite, así que no hace falta instalar una base de datos.

```bash
git clone -b produccion-2026 https://github.com/SantinoPuglielli/Rayo-indumentaria.git
cd Rayo-indumentaria/web
python -m venv .venv
source .venv/bin/activate        # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # en Windows: copy .env.example .env
python manage.py migrate
python manage.py cargar_demo     # catálogo de ejemplo con fotos
python manage.py createsuperuser # cargá un email: con él entrás al panel
python manage.py runserver
```

El archivo `.env` de ejemplo ya trae `DEBUG=True`; el resto de las variables son opcionales.
Sin credenciales de Mercado Pago la tienda funciona igual y ofrece solo el pago por transferencia.

- Tienda: http://127.0.0.1:8000
- Panel: iniciá sesión en la tienda con el email del superusuario y vas directo a http://127.0.0.1:8000/panel/

Para probar pagos, configurar los avisos de venta o publicarla, seguí la
**[guía de despliegue](docs/DEPLOY.md)**.

## Tests y calidad

```bash
cd web
pip install ruff             # solo para el lint
python manage.py test        # 57 tests: compra, pagos, webhooks, stock, panel, cuentas y catálogo
ruff check .. && ruff format --check ..
```

Los tests no necesitan internet ni credenciales: Mercado Pago y los servicios de avisos se simulan
con `unittest.mock`. En cada push, **GitHub Actions** corre el lint, los chequeos de seguridad de
Django (`check --deploy`), la verificación de migraciones y los tests con la configuración de producción.

## Autores

Equipo **Global Technology**: Andres Garcia, **Santino Puglielli** ([GitHub](https://github.com/SantinoPuglielli)),
Dante Tasende y Fabrizio Solan.

La versión 2.0 (rediseño, panel propio, Mercado Pago y despliegue) se desarrolló con asistencia de IA
(Claude Code).

Proyecto desarrollado para Rayo Indumentaria. El nombre, el logo y las fotos de la marca pertenecen
a sus dueños.
