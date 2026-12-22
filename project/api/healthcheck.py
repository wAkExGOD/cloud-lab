"""Проверка HTTPS и готовности БД для Compose."""
import json
import ssl
from urllib.request import urlopen

# Для внутренней пробы доверяем конкретному листовому сертификату.
# Хост-клиент проверяет всю цепочку через отдельный ca.crt.
context = ssl.create_default_context(cafile="/run/quantflow-tls/server.crt")
context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
with urlopen("https://127.0.0.1:8443/health", context=context, timeout=2) as response:
    if json.load(response)["status"] != "ok":
        raise RuntimeError("API is not ready")
