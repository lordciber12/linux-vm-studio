"""Minimal ES/EN translations."""

EN = {
    "limits.vcpus_over": "Requested {value} vCPUs but the maximum is {max} (host has {threads} threads; one is kept for the host). Lower the vCPU count to {max} or less.",
    "limits.ram_over": "Requested {value} MiB RAM but the maximum is {max} MiB (host has {host} MiB; 25% or at least 2048 MiB is kept for the host). Lower the RAM to {max} MiB or less.",
    "limits.ram_no_host": "Requested {value} MiB RAM but this host ({host} MiB) is too small to give any to a VM while keeping {reserve} MiB for itself. Use a host with more RAM.",
    "limits.disk_under": "Requested {value} GiB disk but the minimum is {min} GiB. Raise the disk size to {min} GiB or more.",
    "limits.disk_over": "Requested {value} GiB disk but the maximum is {max} GiB (host has {free} GiB free; 10% is kept in reserve). Lower the disk size to {max} GiB or free up space.",
    "limits.disk_no_host": "Requested {value} GiB disk but only {free} GiB is free, too little for the {min} GiB minimum plus a 10% reserve. Free up disk space.",
    "limits.ok": "Request is within host limits.",
}

ES = {
    "limits.vcpus_over": "Se pidieron {value} vCPU pero el máximo es {max} (el host tiene {threads} hilos; se reserva uno para el host). Reduce las vCPU a {max} o menos.",
    "limits.ram_over": "Se pidieron {value} MiB de RAM pero el máximo es {max} MiB (el host tiene {host} MiB; se reserva el 25% o al menos 2048 MiB para el host). Reduce la RAM a {max} MiB o menos.",
    "limits.ram_no_host": "Se pidieron {value} MiB de RAM pero este host ({host} MiB) es demasiado pequeño para ceder RAM a una VM y conservar {reserve} MiB para sí mismo. Usa un host con más RAM.",
    "limits.disk_under": "Se pidieron {value} GiB de disco pero el mínimo es {min} GiB. Aumenta el disco a {min} GiB o más.",
    "limits.disk_over": "Se pidieron {value} GiB de disco pero el máximo es {max} GiB (el host tiene {free} GiB libres; se reserva el 10%). Reduce el disco a {max} GiB o menos, o libera espacio.",
    "limits.disk_no_host": "Se pidieron {value} GiB de disco pero solo hay {free} GiB libres, insuficiente para el mínimo de {min} GiB más una reserva del 10%. Libera espacio en disco.",
    "limits.ok": "La solicitud está dentro de los límites del host.",
}

STRINGS = {"en": EN, "es": ES}
LANGS = tuple(STRINGS)


def t(key: str, lang: str = "en", **fmt) -> str:
    table = STRINGS.get(lang, EN)
    text = table.get(key) or EN.get(key) or key
    try:
        return text.format(**fmt)
    except (KeyError, IndexError):
        return text
