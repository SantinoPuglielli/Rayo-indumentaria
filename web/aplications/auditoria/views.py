from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.shortcuts import render

from .models import Auditoria


@staff_member_required
def auditoria_list(request):
    registros = Auditoria.objects.select_related("usuario").all()
    pagina = Paginator(registros, 50).get_page(request.GET.get("page"))
    return render(request, "auditoria/auditoria.html", {"registros": pagina, "page_obj": pagina})
