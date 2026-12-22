from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render

from .models import Pedido


@login_required
def detalle_pedido(request, pedido_id):
    """
    Muestra los detalles de un pedido.
    - Los clientes sólo pueden ver sus propios pedidos.
    - El staff puede ver todos.
    """
    pedido = get_object_or_404(Pedido.objects.select_related("estado", "metodo_pago"), pk=pedido_id)

    if not request.user.is_staff and pedido.usuario_id != request.user.id:
        return HttpResponseForbidden("No tenés permiso para ver este pedido.")

    detalles = pedido.detalles.select_related("variante__producto")
    return render(request, "orders/detalle_pedido.html", {"pedido": pedido, "detalles": detalles})
